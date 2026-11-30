"""
Modulo de base de datos SQLite para persistir licitaciones analizadas.
SQLite es una base de datos de archivo unico, sin servidor, incluida en Python.
"""
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from loguru import logger

from radar.settings import DB_PATH
from radar.processing.cleaner import normalize_budget
from radar.processing.fx import to_eur


# Columnas que no estaban en la primera version de la tabla tenders.
# CREATE TABLE IF NOT EXISTS no las anade a una base que ya existe: lo hace _migrate_tenders.
NEW_COLUMNS = {
    "form_type": "TEXT",
    "notice_type": "TEXT",
    "contract_nature": "TEXT",
    "budget_eur": "REAL",
}


def get_connection() -> sqlite3.Connection:
    """
    Abre y devuelve una conexion a la base de datos.
    Crea la base, y su carpeta, si no existen.
    """
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_database() -> None:
    """
    Crea las tablas necesarias si no existen todavia.
    Es seguro llamar a esta funcion varias veces.
    """
    logger.info(f"Inicializando base de datos en: {DB_PATH}")
    conn = get_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS tenders (
            id                TEXT PRIMARY KEY,
            title             TEXT,
            category          TEXT,
            cpv_codes         TEXT,
            country           TEXT,
            country_code      TEXT,
            authority         TEXT,
            publication_date  TEXT,
            is_energy_relevant INTEGER,
            source            TEXT,
            fetched_at        TEXT,
            processed_at      TEXT,
            ai_technology     TEXT,
            ai_strategic_score INTEGER,
            ai_strategic_reason TEXT,
            ai_target_company TEXT,
            ai_market_signal  TEXT,
            ai_analyzed       INTEGER DEFAULT 0,
            inserted_at       TEXT,
            ai_strategic_reason_en TEXT,
            ai_strategic_reason_ca TEXT,
            ai_market_signal_en    TEXT,
            ai_market_signal_ca    TEXT,
            ai_title_es            TEXT,
            ai_title_en            TEXT,
            ai_title_ca            TEXT,
            tender_link            TEXT,
            deadline               TEXT,
            budget                 REAL,
            description            TEXT,
            currency               TEXT,
            form_type              TEXT,
            notice_type            TEXT,
            contract_nature        TEXT,
            budget_eur             REAL
        )
    """)
    _migrate_tenders(conn)

    # Lo que la IA extrae de cada licitacion, separado de lo que viene de TED.
    # La clave incluye la version del prompt: se puede repetir la extraccion
    # con otro prompt u otro modelo y comparar los resultados.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS extractions (
            tender_id      TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            model          TEXT,
            technology     TEXT,
            scope          TEXT,
            capacity_kw    REAL,
            title_es       TEXT,
            title_en       TEXT,
            title_ca       TEXT,
            summary_es     TEXT,
            summary_en     TEXT,
            summary_ca     TEXT,
            extracted_at   TEXT,
            PRIMARY KEY (tender_id, prompt_version)
        )
    """)

    # Datos sueltos sobre la propia base: hoy, solo la fecha de los datos de demostracion
    conn.execute("""
        CREATE TABLE IF NOT EXISTS meta (
            key   TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at    TEXT,
            status        TEXT,
            raw_count     INTEGER,
            clean_count   INTEGER,
            ai_count      INTEGER,
            elapsed_secs  REAL,
            notes         TEXT
        )
    """)

    conn.commit()
    conn.close()
    logger.info("Base de datos inicializada correctamente")


def _migrate_tenders(conn: sqlite3.Connection) -> None:
    """
    Adapta una base de datos creada por una version anterior, sin perder datos.
    CREATE TABLE IF NOT EXISTS no cambia una tabla que ya existe: hay que hacerlo aqui.
    """
    columns = {row["name"]: row["type"].upper()
               for row in conn.execute("PRAGMA table_info(tenders)")}

    if "currency" not in columns:
        conn.execute("ALTER TABLE tenders ADD COLUMN currency TEXT")
        logger.info("Migracion: columna currency anadida")

    # Columnas anadidas en la fase 1: tipo de aviso de TED e importe en euros
    for name, sql_type in NEW_COLUMNS.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE tenders ADD COLUMN {name} {sql_type}")
            logger.info(f"Migracion: columna {name} anadida")

    if "budget" not in columns:
        conn.execute("ALTER TABLE tenders ADD COLUMN budget REAL")
    elif columns["budget"] != "REAL":
        _budget_to_real(conn)


def _budget_to_real(conn: sqlite3.Connection) -> None:
    """
    Antes budget era un texto con importe y moneda juntos ("12900000 CZK").
    SQLite no permite cambiar el tipo de una columna: se crea una columna numerica,
    se copian los valores y se sustituye la antigua. Todo en una transaccion:
    si algo falla a medias, la tabla queda como estaba.
    """
    rows = conn.execute("SELECT id, budget, currency FROM tenders").fetchall()
    if not conn.in_transaction:
        conn.execute("BEGIN")
    try:
        conn.execute("ALTER TABLE tenders ADD COLUMN budget_real REAL")
        for row in rows:
            amount, currency = normalize_budget(row["budget"], row["currency"])
            conn.execute(
                "UPDATE tenders SET budget_real = ?, currency = ? WHERE id = ?",
                (amount, currency or None, row["id"]),
            )
        conn.execute("ALTER TABLE tenders DROP COLUMN budget")
        conn.execute("ALTER TABLE tenders RENAME COLUMN budget_real TO budget")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    logger.info(f"Migracion: budget convertido a numero en {len(rows)} filas")


def insert_tenders(tenders: list[dict]) -> tuple[int, int]:
    """
    Inserta licitaciones en la base de datos.
    Si una licitacion ya existe (mismo id), la actualiza.
    Devuelve (insertadas_nuevas, actualizadas).
    """
    conn = get_connection()
    new_count = 0
    updated_count = 0
    now = datetime.now(timezone.utc).isoformat()

    for t in tenders:
        ai = t.get("ai_analysis") or {}
        cpv_str = json.dumps(t.get("cpv_codes", []))
        budget = t.get("budget")
        currency = t.get("currency") or None

        # Verificar si ya existe
        existing = conn.execute(
            "SELECT id FROM tenders WHERE id = ?", (t.get("id"),)
        ).fetchone()

        if existing:
            # El analisis de esta ejecucion ha fallado: la fila guardada no se toca.
            # Una ejecucion con errores no debe modificar datos que ya estaban bien
            if t.get("ai_failed"):
                continue

            # Completar campos que faltaban sin borrar los que ya habia.
            # Importe y moneda son una pareja: se actualizan juntos o ninguno
            conn.execute("""
                UPDATE tenders SET
                    tender_link = COALESCE(NULLIF(?, ''), tender_link),
                    deadline    = COALESCE(NULLIF(?, ''), deadline),
                    budget      = COALESCE(?, budget),
                    currency    = CASE WHEN ? IS NULL THEN currency ELSE ? END,
                    description = COALESCE(NULLIF(?, ''), description),
                    form_type       = COALESCE(NULLIF(?, ''), form_type),
                    notice_type     = COALESCE(NULLIF(?, ''), notice_type),
                    contract_nature = COALESCE(NULLIF(?, ''), contract_nature),
                    budget_eur      = COALESCE(?, budget_eur)
                WHERE id = ?
            """, (
                t.get("link", ""),
                t.get("deadline", ""),
                budget,
                budget, currency,
                t.get("description", ""),
                t.get("form_type"),
                t.get("notice_type"),
                t.get("contract_nature"),
                t.get("budget_eur"),
                t.get("id"),
            ))
            updated_count += 1

            # Si la IA fallo o no se llego a analizar, se conserva el analisis previo
            if not t.get("ai_analyzed"):
                continue

            conn.execute("""
                UPDATE tenders SET
                    ai_technology          = ?,
                    ai_strategic_score     = ?,
                    ai_strategic_reason    = ?,
                    ai_target_company      = ?,
                    ai_market_signal       = ?,
                    ai_analyzed            = ?,
                    ai_strategic_reason_en = ?,
                    ai_strategic_reason_ca = ?,
                    ai_market_signal_en    = ?,
                    ai_market_signal_ca    = ?,
                    ai_title_es            = ?,
                    ai_title_en            = ?,
                    ai_title_ca            = ?
                WHERE id = ?
            """, (
                ai.get("technology"),
                ai.get("strategic_score"),
                ai.get("strategic_reason"),
                ai.get("target_company"),
                ai.get("market_signal"),
                1,
                ai.get("strategic_reason_en"),
                ai.get("strategic_reason_ca"),
                ai.get("market_signal_en"),
                ai.get("market_signal_ca"),
                ai.get("title_es"),
                ai.get("title_en"),
                ai.get("title_ca"),
                t.get("id"),
            ))
        else:
            # Columnas con nombre: en una base migrada el orden fisico de las columnas
            # no es el del CREATE TABLE, y un INSERT por posicion mezclaria los datos
            row = {
                "id": t.get("id"),
                "title": t.get("title"),
                "category": t.get("category"),
                "cpv_codes": cpv_str,
                "country": t.get("country"),
                "country_code": t.get("country_code"),
                "authority": t.get("authority"),
                "publication_date": t.get("publication_date"),
                "is_energy_relevant": 1 if t.get("is_energy_relevant") else 0,
                "source": t.get("source"),
                "fetched_at": t.get("fetched_at"),
                "processed_at": t.get("processed_at"),
                "ai_technology": ai.get("technology"),
                "ai_strategic_score": ai.get("strategic_score"),
                "ai_strategic_reason": ai.get("strategic_reason"),
                "ai_target_company": ai.get("target_company"),
                "ai_market_signal": ai.get("market_signal"),
                "ai_analyzed": 1 if t.get("ai_analyzed") else 0,
                "inserted_at": now,
                "ai_strategic_reason_en": ai.get("strategic_reason_en"),
                "ai_strategic_reason_ca": ai.get("strategic_reason_ca"),
                "ai_market_signal_en": ai.get("market_signal_en"),
                "ai_market_signal_ca": ai.get("market_signal_ca"),
                "ai_title_es": ai.get("title_es"),
                "ai_title_en": ai.get("title_en"),
                "ai_title_ca": ai.get("title_ca"),
                "tender_link": t.get("link", ""),
                "deadline": t.get("deadline", ""),
                "budget": budget,
                "currency": currency,
                "description": t.get("description", ""),
                "form_type": t.get("form_type") or None,
                "notice_type": t.get("notice_type") or None,
                "contract_nature": t.get("contract_nature") or None,
                "budget_eur": t.get("budget_eur"),
            }
            conn.execute(
                f"INSERT INTO tenders ({', '.join(row)}) "
                f"VALUES ({', '.join('?' * len(row))})",
                list(row.values()),
            )
            new_count += 1

    conn.commit()
    conn.close()
    logger.info(f"Base de datos: {new_count} nuevas, {updated_count} actualizadas")
    return new_count, updated_count


def backfill_budget_eur(rates: dict[str, float]) -> int:
    """
    Calcula el importe en euros de las filas que tienen importe y aun no tienen euros
    (licitaciones guardadas antes de existir la columna). Devuelve cuantas rellena.
    """
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, budget, currency FROM tenders "
        "WHERE budget IS NOT NULL AND budget_eur IS NULL"
    ).fetchall()
    filled = 0
    for row in rows:
        amount = to_eur(row["budget"], row["currency"], rates)
        if amount is not None:
            conn.execute("UPDATE tenders SET budget_eur = ? WHERE id = ?", (amount, row["id"]))
            filled += 1
    conn.commit()
    conn.close()
    return filled


def log_pipeline_run(stats: dict) -> None:
    """
    Registra una ejecucion del pipeline en la tabla pipeline_runs.
    """
    conn = get_connection()
    conn.execute("""
        INSERT INTO pipeline_runs
            (started_at, status, raw_count, clean_count, ai_count, elapsed_secs, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        stats.get("started_at"),
        stats.get("status"),
        stats.get("raw_count", 0),
        stats.get("clean_count", 0),
        stats.get("ai_analyzed_count", 0),
        stats.get("elapsed_seconds", 0),
        "; ".join(stats.get("errors", [])),
    ))
    conn.commit()
    conn.close()


def get_meta(key: str) -> str | None:
    """Valor guardado con esa clave, o None si no existe."""
    conn = get_connection()
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else None


def set_meta(key: str, value: str) -> None:
    conn = get_connection()
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()


def delete_meta(key: str) -> None:
    conn = get_connection()
    conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    conn.commit()
    conn.close()


def last_run() -> dict | None:
    """Ultima ejecucion registrada del pipeline, o None si aun no hay ninguna."""
    conn = get_connection()
    row = conn.execute(
        "SELECT started_at, status, raw_count, ai_count, notes "
        "FROM pipeline_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return dict(row) if row else None


EXTRACTION_COLUMNS = (
    "tender_id", "prompt_version", "model", "technology", "scope", "capacity_kw",
    "title_es", "title_en", "title_ca", "summary_es", "summary_en", "summary_ca",
    "extracted_at",
)


def save_extractions(rows: list[dict]) -> int:
    """
    Guarda las extracciones de la IA. Si ya existe una con la misma licitacion
    y la misma version de prompt, la sustituye. Devuelve cuantas guarda.
    """
    conn = get_connection()
    conn.executemany(
        f"INSERT OR REPLACE INTO extractions ({', '.join(EXTRACTION_COLUMNS)}) "
        f"VALUES ({', '.join('?' * len(EXTRACTION_COLUMNS))})",
        [[row.get(column) for column in EXTRACTION_COLUMNS] for row in rows],
    )
    conn.commit()
    conn.close()
    return len(rows)


def extractions_for(prompt_version: str) -> list[dict]:
    """Todas las extracciones hechas con esa version del prompt."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM extractions WHERE prompt_version = ?", (prompt_version,)
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def tenders_without_extraction(prompt_version: str) -> list[dict]:
    """
    Licitaciones que aun no tienen extraccion con esa version del prompt.
    Devuelve todas, sin filtrar: decidir cuales merecen gastar cuota es
    trabajo de prioritize().
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT t.* FROM tenders t
        LEFT JOIN extractions e
               ON e.tender_id = t.id AND e.prompt_version = ?
        WHERE e.tender_id IS NULL
    """, (prompt_version,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def open_tenders_with_extraction(prompt_version: str, today: str) -> list[dict]:
    """
    Licitaciones abiertas (anuncio de licitacion con el plazo vacio o sin vencer),
    cada una con los hechos de su extraccion de esa version de prompt.
    Las que aun no tienen extraccion llegan con esos campos vacios.
    today va en formato AAAA-MM-DD.
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT t.*,
               e.technology, e.scope, e.capacity_kw,
               e.title_es, e.title_en, e.title_ca,
               e.summary_es, e.summary_en, e.summary_ca
        FROM tenders t
        LEFT JOIN extractions e
               ON e.tender_id = t.id AND e.prompt_version = ?
        WHERE t.form_type = 'competition'
          AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= ?)
    """, (prompt_version, today)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def get_analyzed_ids() -> set[str]:
    """
    IDs de las licitaciones que ya tienen analisis IA guardado.
    """
    conn = get_connection()
    rows = conn.execute("SELECT id FROM tenders WHERE ai_analyzed = 1").fetchall()
    conn.close()
    return {row["id"] for row in rows}


def filter_options() -> dict:
    """
    Paises y tecnologias de toda la tabla, para los desplegables del dashboard.
    """
    conn = get_connection()
    countries = [row[0] for row in conn.execute(
        "SELECT DISTINCT country FROM tenders "
        "WHERE country IS NOT NULL AND country <> '' ORDER BY country"
    )]
    technologies = [row[0] for row in conn.execute(
        "SELECT DISTINCT ai_technology FROM tenders "
        "WHERE ai_technology IS NOT NULL AND ai_technology <> '' ORDER BY ai_technology"
    )]
    conn.close()
    return {"countries": countries, "technologies": technologies}


def query_tenders(
    country: str = None,
    min_score: int = None,
    technology: str = None,
    limit: int = 50
) -> list[dict]:
    """
    Consulta licitaciones con filtros opcionales.
    Ejemplo: query_tenders(country='Germany', min_score=4)
    """
    where, params = _tender_filters(country, min_score, technology)
    query = "SELECT * FROM tenders" + where
    query += " ORDER BY ai_strategic_score DESC, publication_date DESC LIMIT ?"
    params.append(limit)

    conn = get_connection()
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def count_tenders(
    country: str = None,
    min_score: int = None,
    technology: str = None,
) -> int:
    """
    Cuenta las licitaciones que cumplen los mismos filtros que query_tenders.
    """
    where, params = _tender_filters(country, min_score, technology)
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM tenders" + where, params).fetchone()[0]
    conn.close()
    return total


def _tender_filters(country, min_score, technology) -> tuple[str, list]:
    query = " WHERE 1=1"
    params = []

    if country:
        query += " AND country = ?"
        params.append(country)
    # Score 1+ equivale a "todas": incluye las que aun no tienen analisis IA (score NULL)
    if min_score is not None and min_score > 1:
        query += " AND ai_strategic_score >= ?"
        params.append(min_score)
    if technology:
        query += " AND ai_technology LIKE ?"
        params.append(f"%{technology}%")

    return query, params

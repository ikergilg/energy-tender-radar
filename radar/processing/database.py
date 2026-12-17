"""
Modulo de base de datos SQLite: licitaciones, extracciones de la IA y ejecuciones.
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
    # Identificador del procedimiento en TED: une una fila de PLACSP con la de TED
    "procedure_id": "TEXT",
    # Condiciones del pliego que PLACSP publica como datos, en JSON (placsp_terms.py)
    "terms": "TEXT",
}


# Columnas del analisis antiguo. Ya no se usan: _migrate_tenders las borra
# de las bases creadas por versiones anteriores.
LEGACY_AI_COLUMNS = (
    "ai_technology", "ai_strategic_score", "ai_strategic_reason", "ai_target_company",
    "ai_market_signal", "ai_analyzed", "ai_strategic_reason_en", "ai_strategic_reason_ca",
    "ai_market_signal_en", "ai_market_signal_ca", "ai_title_es", "ai_title_en", "ai_title_ca",
)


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
            id                 TEXT PRIMARY KEY,
            title              TEXT,
            category           TEXT,
            cpv_codes          TEXT,
            country            TEXT,
            country_code       TEXT,
            authority          TEXT,
            publication_date   TEXT,
            is_energy_relevant INTEGER,
            source             TEXT,
            fetched_at         TEXT,
            processed_at       TEXT,
            inserted_at        TEXT,
            tender_link        TEXT,
            deadline           TEXT,
            budget             REAL,
            description        TEXT,
            currency           TEXT,
            form_type          TEXT,
            notice_type        TEXT,
            contract_nature    TEXT,
            budget_eur         REAL,
            procedure_id       TEXT,
            terms              TEXT
        )
    """)
    _migrate_tenders(conn)

    # Lo que la IA lee en el PDF del pliego. Va aparte de extractions: es otro
    # documento, otro prompt y otro ritmo (solo las licitaciones que encajan).
    # Cada dato de facts lleva la cita literal del pliego y su pagina.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pliego_readings (
            tender_id      TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            model          TEXT,
            status         TEXT,
            doc_name       TEXT,
            doc_url        TEXT,
            pages          INTEGER,
            facts          TEXT,
            read_at        TEXT,
            PRIMARY KEY (tender_id, prompt_version)
        )
    """)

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

    # Datos sueltos sobre la propia base: la fecha de los datos de demostracion
    # y hasta que fecha se ha descargado cada fichero de PLACSP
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

    # Columnas anadidas despues de la primera version (ver NEW_COLUMNS)
    for name, sql_type in NEW_COLUMNS.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE tenders ADD COLUMN {name} {sql_type}")
            logger.info(f"Migracion: columna {name} anadida")

    if "budget" not in columns:
        conn.execute("ALTER TABLE tenders ADD COLUMN budget REAL")
    elif columns["budget"] != "REAL":
        _budget_to_real(conn)

    # El analisis antiguo (un score opinado por la IA) vivia en columnas ai_*
    # dentro de tenders. Lo sustituye la tabla extractions: esas columnas se borran.
    for name in LEGACY_AI_COLUMNS:
        if name in columns:
            conn.execute(f"ALTER TABLE tenders DROP COLUMN {name}")
            logger.info(f"Migracion: columna antigua {name} borrada")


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
    Guarda licitaciones. Si una ya existe (mismo id), completa sus campos
    vacios sin borrar los que ya tenia. Devuelve (nuevas, actualizadas).

    Guardar dos veces lo mismo deja la base igual que guardarlo una vez.
    """
    conn = get_connection()
    new_count = 0
    updated_count = 0
    now = datetime.now(timezone.utc).isoformat()

    for t in tenders:
        budget = t.get("budget")
        currency = t.get("currency") or None
        # Unas condiciones vacias se guardan como NULL: asi no borran las que ya habia
        terms = json.dumps(t["terms"], ensure_ascii=False) if t.get("terms") else None

        existing = conn.execute(
            "SELECT id FROM tenders WHERE id = ?", (t.get("id"),)
        ).fetchone()

        if existing:
            # COALESCE devuelve el primer valor no vacio: un dato nuevo vacio
            # nunca borra uno antiguo bueno.
            # Importe y moneda son una pareja: se actualizan juntos o ninguno
            conn.execute("""
                UPDATE tenders SET
                    tender_link     = COALESCE(NULLIF(?, ''), tender_link),
                    deadline        = COALESCE(NULLIF(?, ''), deadline),
                    budget          = COALESCE(?, budget),
                    currency        = CASE WHEN ? IS NULL THEN currency ELSE ? END,
                    description     = COALESCE(NULLIF(?, ''), description),
                    form_type       = COALESCE(NULLIF(?, ''), form_type),
                    notice_type     = COALESCE(NULLIF(?, ''), notice_type),
                    contract_nature = COALESCE(NULLIF(?, ''), contract_nature),
                    budget_eur      = COALESCE(?, budget_eur),
                    procedure_id    = COALESCE(NULLIF(?, ''), procedure_id),
                    terms           = COALESCE(?, terms)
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
                t.get("procedure_id"),
                terms,
                t.get("id"),
            ))
            updated_count += 1
        else:
            # Columnas con nombre: en una base migrada el orden fisico de las columnas
            # no es el del CREATE TABLE, y un INSERT por posicion mezclaria los datos
            row = {
                "id": t.get("id"),
                "title": t.get("title"),
                "category": t.get("category"),
                "cpv_codes": json.dumps(t.get("cpv_codes", [])),
                "country": t.get("country"),
                "country_code": t.get("country_code"),
                "authority": t.get("authority"),
                "publication_date": t.get("publication_date"),
                "is_energy_relevant": 1 if t.get("is_energy_relevant") else 0,
                "source": t.get("source"),
                "fetched_at": t.get("fetched_at"),
                "processed_at": t.get("processed_at"),
                "inserted_at": now,
                "tender_link": t.get("link", ""),
                "deadline": t.get("deadline", ""),
                "budget": budget,
                "currency": currency,
                "description": t.get("description", ""),
                "form_type": t.get("form_type") or None,
                "notice_type": t.get("notice_type") or None,
                "contract_nature": t.get("contract_nature") or None,
                "budget_eur": t.get("budget_eur"),
                "procedure_id": t.get("procedure_id") or None,
                "terms": terms,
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


def close_tenders(ids: list[str], source: str = "PLACSP", form_type: str = "closed") -> int:
    """
    Marca como cerradas las licitaciones de esa fuente que estaban abiertas:
    dejan de salir en el radar y de ir a la IA. Devuelve cuantas cierra.
    form_type dice el motivo: "closed" (ya no esta en plazo), "duplicate"
    (la misma licitacion esta en TED) o "superseded" (un anuncio de TED que
    otro mas nuevo corrige).

    PLACSP avisa de cada cambio de estado (fuera de plazo, anulada, borrada).
    TED no lo necesita: sus filas se cierran solas cuando vence el plazo.
    Solo toca filas de la fuente indicada: los ids los da su conector y no
    deben poder cerrar una licitacion de otra fuente.
    """
    conn = get_connection()
    closed = 0
    # SQLite limita el numero de parametros de una consulta: se va por trozos
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        cursor = conn.execute(
            f"UPDATE tenders SET form_type = ? "
            f"WHERE source = ? AND form_type = 'competition' "
            f"AND id IN ({', '.join('?' * len(chunk))})",
            [form_type, source, *chunk],
        )
        closed += cursor.rowcount
    conn.commit()
    conn.close()
    return closed


def adopt_twin_terms(twins: dict[str, str]) -> int:
    """
    Copia las condiciones del pliego (terms) de cada fila de PLACSP a su
    gemela de TED: {id de PLACSP: id de TED}. TED no publica el pliego.
    Una fila de PLACSP sin condiciones no borra las que ya tenga la de TED.
    Devuelve cuantas filas de TED reciben condiciones.

    PLACSP publica uno o dos dias antes que TED: el pliego pudo leerse ya con
    el id de PLACSP. Esas lecturas pasan tambien a la fila de TED, si ella no
    tiene ninguna: asi no se gasta cuota en leer otra vez el mismo pliego.
    """
    conn = get_connection()
    adopted = 0
    for placsp_id, ted_id in twins.items():
        placsp, ted = _row(conn, placsp_id), _row(conn, ted_id)
        if not placsp or not ted or placsp["source"] != "PLACSP" or ted["source"] == "PLACSP":
            continue
        old = json.loads(ted["terms"] or "{}")
        # El plazo de la fila puede ser ya el de PLACSP: el que dio TED esta en la nota
        ted_deadline = old.get("deadlines", {}).get("ted") or ted["deadline"]
        terms = _with_deadlines(json.loads(placsp["terms"] or "null") or old, placsp["deadline"], ted_deadline)
        _save_terms(conn, ted_id, terms)
        adopted += bool(placsp["terms"])
        _copy_readings(conn, placsp_id, ted_id)
    conn.commit()
    conn.close()
    return adopted


def apply_twin_deadlines() -> None:
    """
    Si PLACSP y TED dan plazos distintos, la licitacion vale hasta el mas tardio.

    Un organismo puede ampliar el plazo en PLACSP y no corregir el anuncio de
    TED. Se aplica en cada ejecucion: la descarga de TED trae siempre su fecha,
    y PLACSP no repite la suya. La ficha ensena las dos.
    """
    conn = get_connection()
    rows = conn.execute("SELECT id, terms FROM tenders WHERE source != 'PLACSP' AND terms LIKE '%\"deadlines\"%'").fetchall()
    for row in rows:
        deadlines = json.loads(row["terms"]).get("deadlines")
        if deadlines:
            conn.execute("UPDATE tenders SET deadline = ? WHERE id = ?", (max(deadlines.values()), row["id"]))
    conn.commit()
    conn.close()


def _row(conn, tender_id: str):
    return conn.execute("SELECT source, deadline, terms FROM tenders WHERE id = ?", (tender_id,)).fetchone()


def _save_terms(conn, tender_id: str, terms: dict) -> None:
    conn.execute("UPDATE tenders SET terms = ? WHERE id = ?",
                 (json.dumps(terms, ensure_ascii=False) if terms else None, tender_id))


def _with_deadlines(terms: dict, placsp: str | None, ted: str | None) -> dict:
    """Las condiciones con la nota de los dos plazos (AAAA-MM-DD), solo si no coinciden."""
    terms = {key: value for key, value in terms.items() if key != "deadlines"}
    placsp, ted = (placsp or "")[:10], (ted or "")[:10]
    if placsp and ted and placsp != ted:
        terms["deadlines"] = {"placsp": placsp, "ted": ted}
    return terms


def inherit_terms(replaced: dict[str, str]) -> None:
    """
    Pasa las condiciones, la lectura del pliego y los hechos que extrajo la IA
    de un anuncio de TED al que lo corrige: {id del antiguo: id del vigente}.
    Es la misma licitacion, con el mismo titulo. No cambia nada de lo que el
    vigente ya tenga.
    """
    conn = get_connection()
    for old_id, new_id in replaced.items():
        old, new = _row(conn, old_id), _row(conn, new_id)
        if old and new and old["terms"] and not new["terms"]:
            terms = json.loads(old["terms"])
            placsp = terms.get("deadlines", {}).get("placsp")
            _save_terms(conn, new_id, _with_deadlines(terms, placsp, new["deadline"]))
        _copy_readings(conn, old_id, new_id)
        conn.execute(
            f"INSERT INTO extractions ({', '.join(EXTRACTION_COLUMNS)}) "
            f"SELECT ?, {', '.join(EXTRACTION_COLUMNS[1:])} FROM extractions WHERE tender_id = ? "
            "AND NOT EXISTS (SELECT 1 FROM extractions WHERE tender_id = ?)",
            (new_id, old_id, new_id),
        )
    conn.commit()
    conn.close()


def _copy_readings(conn, from_id: str, to_id: str) -> None:
    """Copia las lecturas del pliego a una fila de TED que no tenga ninguna."""
    conn.execute(
        f"INSERT INTO pliego_readings ({', '.join(PLIEGO_COLUMNS)}) "
        f"SELECT ?, {', '.join(PLIEGO_COLUMNS[1:])} FROM pliego_readings r "
        "WHERE r.tender_id = ? "
        "AND EXISTS (SELECT 1 FROM tenders WHERE id = ? AND source != 'PLACSP') "
        "AND NOT EXISTS (SELECT 1 FROM pliego_readings WHERE tender_id = ?)",
        (to_id, from_id, to_id, to_id),
    )


def tenders_by_source(source: str) -> list[dict]:
    """Los datos de las licitaciones de una fuente que hacen falta para buscar duplicados."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, title, country, deadline, form_type, procedure_id FROM tenders WHERE source = ?",
        (source,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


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


def meta_with_prefix(prefix: str) -> dict[str, str]:
    """Todos los valores guardados cuya clave empieza por prefix."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT key, value FROM meta WHERE substr(key, 1, ?) = ? ORDER BY key",
        (len(prefix), prefix),
    ).fetchall()
    conn.close()
    return {row["key"]: row["value"] for row in rows}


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


PLIEGO_COLUMNS = (
    "tender_id", "prompt_version", "model", "status", "doc_name", "doc_url", "pages", "facts", "read_at",
)


def save_pliego_readings(rows: list[dict]) -> int:
    """
    Guarda lecturas de pliegos. facts es un objeto y se guarda como JSON. Una
    lectura con la misma licitacion y la misma version de prompt sustituye a
    la anterior. Devuelve cuantas guarda.
    """
    conn = get_connection()
    conn.executemany(
        f"INSERT OR REPLACE INTO pliego_readings ({', '.join(PLIEGO_COLUMNS)}) "
        f"VALUES ({', '.join('?' * len(PLIEGO_COLUMNS))})",
        [[json.dumps(row.get("facts") or {}, ensure_ascii=False) if column == "facts" else row.get(column)
          for column in PLIEGO_COLUMNS] for row in rows],
    )
    conn.commit()
    conn.close()
    return len(rows)


def pliego_readings() -> list[dict]:
    """Todas las lecturas de pliegos, con facts ya como objeto. Un JSON roto da {}."""
    conn = get_connection()
    rows = [dict(row) for row in conn.execute("SELECT * FROM pliego_readings ORDER BY tender_id, read_at")]
    conn.close()
    for row in rows:
        try:
            facts = json.loads(row["facts"] or "{}")
        except ValueError:
            facts = {}
        row["facts"] = facts if isinstance(facts, dict) else {}
    return rows


def latest_pliego_readings() -> dict[str, dict]:
    """La lectura mas reciente de cada licitacion, por id."""
    latest: dict[str, dict] = {}
    for row in pliego_readings():
        current = latest.get(row["tender_id"])
        if current is None or (row["read_at"] or "") >= (current["read_at"] or ""):
            latest[row["tender_id"]] = row
    return latest


def tenders_with_pliego_reading(prompt_version: str) -> set[str]:
    """Ids de las licitaciones cuyo pliego ya se leyo con esa version del prompt."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT tender_id FROM pliego_readings WHERE prompt_version = ?", (prompt_version,)
    ).fetchall()
    conn.close()
    return {row["tender_id"] for row in rows}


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


# La mejor extraccion de una licitacion: la de la version pedida y, si aun no
# existe, la mas reciente de otra version. Al cambiar el prompt, las extracciones
# antiguas siguen valiendo hasta que el pipeline las sustituye: con la cuota
# diaria, rehacerlas todas lleva dias, y el radar no puede quedarse vacio mientras.
_BEST_VERSION = """(
    SELECT other.prompt_version FROM extractions other
    WHERE other.tender_id = {tender_id}
    ORDER BY (other.prompt_version = ?) DESC, other.extracted_at DESC, other.prompt_version DESC
    LIMIT 1
)"""


def best_extractions(prompt_version: str) -> list[dict]:
    """Una extraccion por licitacion: la de esa version o, si falta, la mas reciente de otra."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT e.* FROM extractions e WHERE e.prompt_version = "
        + _BEST_VERSION.format(tender_id="e.tender_id"),
        (prompt_version,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def open_tenders_with_extraction(prompt_version: str, today: str, fallback: bool = True) -> list[dict]:
    """
    Licitaciones abiertas (anuncio de licitacion con el plazo vacio o sin vencer),
    cada una con los hechos de su mejor extraccion: la de esa version de prompt
    o, si falta, la mas reciente de otra version. Con fallback=False solo vale
    la version pedida (un examen mide una version y no puede mezclarlas).
    Las que no tienen extraccion llegan con esos campos vacios.
    today va en formato AAAA-MM-DD.
    """
    wanted = _BEST_VERSION.format(tender_id="t.id") if fallback else "?"
    conn = get_connection()
    rows = conn.execute(f"""
        SELECT t.*,
               e.technology, e.scope, e.capacity_kw,
               e.title_es, e.title_en, e.title_ca,
               e.summary_es, e.summary_en, e.summary_ca
        FROM tenders t
        LEFT JOIN extractions e
               ON e.tender_id = t.id AND e.prompt_version = {wanted}
        WHERE t.form_type = 'competition'
          AND (t.deadline IS NULL OR t.deadline = '' OR t.deadline >= ?)
    """, (prompt_version, today)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def query_tenders(limit: int | None = None) -> list[dict]:
    """Licitaciones guardadas, de la mas reciente a la mas antigua."""
    query = "SELECT * FROM tenders ORDER BY publication_date DESC, id DESC"
    params: list = []
    if limit is not None:
        query += " LIMIT ?"
        params.append(limit)
    conn = get_connection()
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def count_tenders() -> int:
    """Numero de licitaciones guardadas."""
    conn = get_connection()
    total = conn.execute("SELECT COUNT(*) FROM tenders").fetchone()[0]
    conn.close()
    return total

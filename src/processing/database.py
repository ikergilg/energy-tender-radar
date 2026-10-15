"""
Modulo de base de datos SQLite para persistir licitaciones analizadas.
SQLite es una base de datos de archivo unico, sin servidor, incluida en Python.
"""
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from loguru import logger

from config.settings import DB_PATH


def get_connection() -> sqlite3.Connection:
    """
    Abre y devuelve una conexion a la base de datos.
    La crea automaticamente si no existe.
    """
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
            budget                 TEXT,
            description            TEXT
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

        # Verificar si ya existe
        existing = conn.execute(
            "SELECT id FROM tenders WHERE id = ?", (t.get("id"),)
        ).fetchone()

        if existing:
            # Completar campos que faltaban sin borrar los que ya habia
            conn.execute("""
                UPDATE tenders SET
                    tender_link = COALESCE(NULLIF(?, ''), tender_link),
                    deadline    = COALESCE(NULLIF(?, ''), deadline),
                    budget      = COALESCE(NULLIF(?, ''), budget),
                    description = COALESCE(NULLIF(?, ''), description)
                WHERE id = ?
            """, (
                t.get("link", ""),
                t.get("deadline", ""),
                t.get("budget", ""),
                t.get("description", ""),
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
            conn.execute("""
                INSERT INTO tenders VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
            """, (
                t.get("id"),
                t.get("title"),
                t.get("category"),
                cpv_str,
                t.get("country"),
                t.get("country_code"),
                t.get("authority"),
                t.get("publication_date"),
                1 if t.get("is_energy_relevant") else 0,
                t.get("source"),
                t.get("fetched_at"),
                t.get("processed_at"),
                ai.get("technology"),
                ai.get("strategic_score"),
                ai.get("strategic_reason"),
                ai.get("target_company"),
                ai.get("market_signal"),
                1 if t.get("ai_analyzed") else 0,
                now,
                ai.get("strategic_reason_en"),
                ai.get("strategic_reason_ca"),
                ai.get("market_signal_en"),
                ai.get("market_signal_ca"),
                ai.get("title_es"),
                ai.get("title_en"),
                ai.get("title_ca"),
                t.get("link", ""),
                t.get("deadline", ""),
                t.get("budget", ""),
                t.get("description", ""),
            ))
            new_count += 1

    conn.commit()
    conn.close()
    logger.info(f"Base de datos: {new_count} nuevas, {updated_count} actualizadas")
    return new_count, updated_count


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

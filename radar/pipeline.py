"""
Pipeline principal: descarga, limpieza, guardado y extraccion con IA.
Ejecutar con: radar run

Orden de las fases:
  1. Descarga de TED (solo licitaciones con el plazo abierto).
  2. Limpieza, control de calidad e importe en euros.
  3. Guardado de las licitaciones en la base de datos.
  4. Extraccion con IA de las pendientes, por orden de prioridad.

La extraccion va al final y trabaja sobre lo que hay en la base, no sobre
la descarga de hoy. Asi, lo que quedo sin extraer en dias anteriores
(cuota agotada, fallos) se procesa solo en la ejecucion siguiente.
"""
import json
from datetime import datetime, timezone

from loguru import logger

from radar.logger import setup_logger  # noqa: F401  (configura el log al importar)
from radar.ai_layer.extractor import PROMPT_VERSION, extract_batch
from radar.ai_layer.priority import prioritize
from radar.ingestion.ted_fetcher import TedFetcher
from radar.pipeline_lock import PipelineAlreadyRunning, pipeline_lock
from radar.processing.cleaner import process_raw_file
from radar.processing.database import (
    backfill_budget_eur, delete_meta, init_database, insert_tenders, log_pipeline_run,
    save_extractions, tenders_without_extraction,
)
from radar.processing.fx import load_rates
from radar.scoring.profiles import load_profiles, priority_countries
from radar.settings import PROCESSED_DIR, RAW_DIR


def run_pipeline(max_pages: int = 20, max_ai_items: int = 100) -> dict:
    # Terminal, tarea programada y boton del dashboard no deben descargar
    # ni gastar cuota de Groq a la vez: la segunda ejecucion se cancela
    try:
        with pipeline_lock():
            return _run_pipeline(max_pages, max_ai_items)
    except PipelineAlreadyRunning:
        logger.warning("Ya hay una ejecucion del pipeline en curso: esta se cancela")
        return {"status": "skipped", "errors": ["Ya habia una ejecucion en curso"]}


def _fail(stats: dict, message: str) -> dict:
    """Registra una fase fallida: la ejecucion termina aqui y queda anotada."""
    logger.error(message)
    stats["errors"].append(message)
    stats["status"] = "failed"
    log_pipeline_run(stats)
    return stats


def _run_pipeline(max_pages: int, max_ai_items: int) -> dict:
    start_time = datetime.now(timezone.utc)
    stats = {
        "started_at": start_time.isoformat(),
        "status": "running",
        "raw_count": 0,
        "clean_count": 0,
        "ai_analyzed_count": 0,
        "errors": [],
    }

    logger.info("=" * 55)
    logger.info("  ENERGY TENDER RADAR — Ejecucion completa")
    logger.info("=" * 55)

    init_database()

    # --- FASE 1: DESCARGA ---
    logger.info("[FASE 1/4] Descargando licitaciones abiertas de TED...")
    try:
        fetcher = TedFetcher(max_pages=max_pages)
        tenders_raw = fetcher.fetch()

        if not tenders_raw:
            raise ValueError("El fetcher no devolvio licitaciones")

        # Paginas que fallaron: la ejecucion sigue, pero terminara como partial
        stats["errors"].extend(fetcher.errors)

        stats["raw_count"] = len(tenders_raw)
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = start_time.strftime("%Y%m%d_%H%M%S")
        raw_path = RAW_DIR / f"tenders_ted_{timestamp}.json"
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(tenders_raw, f, ensure_ascii=False, indent=2)

        logger.info(f"[FASE 1/4] Completada — {len(tenders_raw)} licitaciones crudas")
    except Exception as e:
        return _fail(stats, f"Error en ingesta: {e}")

    # --- FASE 2: LIMPIEZA ---
    logger.info("[FASE 2/4] Limpieza, control de calidad e importe en euros...")
    try:
        rates = load_rates()
        clean_path = process_raw_file(raw_path, PROCESSED_DIR, rates)
        with open(clean_path, "r", encoding="utf-8") as f:
            clean_data = json.load(f)

        stats["clean_count"] = len(clean_data)
        logger.info(f"[FASE 2/4] Completada — {len(clean_data)} licitaciones limpias")
    except Exception as e:
        return _fail(stats, f"Error en limpieza: {e}")

    # --- FASE 3: BASE DE DATOS ---
    logger.info("[FASE 3/4] Guardando licitaciones en SQLite...")
    try:
        new, updated = insert_tenders(clean_data)
        # Con datos reales en la base, el radar deja de usar la fecha de la demostracion
        delete_meta("demo_date")
        backfilled = backfill_budget_eur(rates)
        logger.info(
            f"[FASE 3/4] Completada — {new} nuevas, {updated} actualizadas, "
            f"{backfilled} importes antiguos pasados a euros"
        )
    except Exception as e:
        # Sin licitaciones guardadas no tiene sentido gastar cuota de IA
        return _fail(stats, f"Error en base de datos: {e}")

    # --- FASE 4: EXTRACCION CON IA ---
    logger.info(f"[FASE 4/4] Extraccion con IA (maximo {max_ai_items})...")
    try:
        today = datetime.now(timezone.utc).date().isoformat()
        # Primero los paises que interesan a algun perfil de empresa
        pending = prioritize(
            tenders_without_extraction(PROMPT_VERSION), today,
            priority_countries(load_profiles().values()),
        )
        # Cada extraccion se guarda en cuanto llega, no al final del lote:
        # si el proceso se corta a mitad, lo ya extraido esta en la base
        def save_one(row: dict) -> None:
            save_extractions([row])
            stats["ai_analyzed_count"] += 1

        _, extraction_errors = extract_batch(
            pending, max_items=max_ai_items, on_extraction=save_one
        )
        stats["errors"].extend(extraction_errors)
        logger.info(
            f"[FASE 4/4] Completada — {stats['ai_analyzed_count']} extraidas, "
            f"{len(pending) - stats['ai_analyzed_count']} siguen pendientes"
        )
    except Exception as e:
        # Las licitaciones ya estan guardadas: la extraccion se reintenta en la proxima ejecucion
        message = f"Error en extraccion IA: {e}"
        logger.error(message)
        stats["errors"].append(message)

    # --- RESUMEN FINAL ---
    elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
    # partial: las licitaciones estan guardadas, pero algo no se completo
    stats["status"] = "partial" if stats["errors"] else "success"
    stats["elapsed_seconds"] = round(elapsed, 2)
    log_pipeline_run(stats)

    logger.info("=" * 55)
    logger.info("  RESUMEN FINAL")
    logger.info("=" * 55)
    logger.info(f"  Estado        : {stats['status'].upper()}")
    logger.info(f"  Descargadas   : {stats['raw_count']}")
    logger.info(f"  Procesadas    : {stats['clean_count']}")
    logger.info(f"  En base datos : {new} nuevas, {updated} actualizadas")
    logger.info(f"  Extraidas IA  : {stats['ai_analyzed_count']}")
    logger.info(f"  Tiempo total  : {elapsed:.2f} segundos")
    logger.info("=" * 55)

    return stats

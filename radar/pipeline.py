"""
Pipeline principal: ingesta + limpieza + analisis IA + base de datos.
Ejecutar con: radar run
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from loguru import logger

from radar.logger import setup_logger
from radar.ingestion.ted_fetcher import TedFetcher
from radar.processing.cleaner import process_raw_file
from radar.processing.database import (
    init_database, insert_tenders, log_pipeline_run, get_analyzed_ids,
)
from radar.ai_layer.analyzer import analyze_batch
from radar.pipeline_lock import pipeline_lock, PipelineAlreadyRunning
from radar.settings import RAW_DIR, PROCESSED_DIR


def run_pipeline(max_pages: int = 2, max_ai_items: int = 5) -> dict:
    # Terminal, tarea programada y boton del dashboard no deben descargar
    # ni gastar cuota de Groq a la vez: la segunda ejecucion se cancela
    try:
        with pipeline_lock():
            return _run_pipeline(max_pages, max_ai_items)
    except PipelineAlreadyRunning:
        logger.warning("Ya hay una ejecucion del pipeline en curso: esta se cancela")
        return {"status": "skipped", "errors": ["Ya habia una ejecucion en curso"]}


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
    logger.info("  AI ENERGY TENDERS PIPELINE — Ejecucion completa")
    logger.info("=" * 55)

    # Inicializar base de datos
    init_database()

    # --- FASE 1: INGESTA ---
    logger.info("[FASE 1/4] Iniciando ingesta de datos TED...")
    try:
        fetcher = TedFetcher(max_pages=max_pages, days_back=90)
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
        error_msg = f"Error en ingesta: {e}"
        logger.error(error_msg)
        stats["errors"].append(error_msg)
        stats["status"] = "failed"
        log_pipeline_run(stats)
        return stats

    # --- FASE 2: LIMPIEZA ---
    logger.info("[FASE 2/4] Iniciando limpieza y normalizacion...")
    try:
        clean_path = process_raw_file(raw_path, PROCESSED_DIR)

        with open(clean_path, "r", encoding="utf-8") as f:
            clean_data = json.load(f)

        stats["clean_count"] = len(clean_data)
        logger.info(f"[FASE 2/4] Completada — {len(clean_data)} licitaciones limpias")

    except Exception as e:
        error_msg = f"Error en limpieza: {e}"
        logger.error(error_msg)
        stats["errors"].append(error_msg)
        stats["status"] = "failed"
        log_pipeline_run(stats)
        return stats

    # --- FASE 3: ANALISIS IA ---
    logger.info(f"[FASE 3/4] Iniciando analisis IA (primeras {max_ai_items})...")
    try:
        enriched = analyze_batch(
            clean_data, max_items=max_ai_items, skip_ids=get_analyzed_ids()
        )
        analyzed_ok = sum(1 for r in enriched if r.get("ai_analyzed"))
        ai_failed = sum(1 for r in enriched if r.get("ai_failed"))
        stats["ai_analyzed_count"] = analyzed_ok
        if ai_failed:
            stats["errors"].append(
                f"{ai_failed} licitaciones no se pudieron analizar con IA (ver log)"
            )

        ai_path = PROCESSED_DIR / f"tenders_ai_{timestamp}.json"
        with open(ai_path, "w", encoding="utf-8") as f:
            json.dump(enriched, f, ensure_ascii=False, indent=2)

        logger.info(
            f"[FASE 3/4] Completada — {analyzed_ok} analizadas, {ai_failed} fallidas"
        )

    except Exception as e:
        error_msg = f"Error en analisis IA: {e}"
        logger.error(error_msg)
        stats["errors"].append(error_msg)
        stats["status"] = "failed"
        log_pipeline_run(stats)
        return stats

    # --- FASE 4: BASE DE DATOS ---
    logger.info("[FASE 4/4] Guardando en base de datos SQLite...")
    try:
        new, updated = insert_tenders(enriched)
        logger.info(f"[FASE 4/4] Completada — {new} nuevas, {updated} actualizadas")

    except Exception as e:
        # Sin guardar en base de datos la ejecucion no ha servido: el dashboard no cambia
        error_msg = f"Error en base de datos: {e}"
        logger.error(error_msg)
        stats["errors"].append(error_msg)
        stats["status"] = "failed"
        log_pipeline_run(stats)
        return stats

    # --- RESUMEN FINAL ---
    elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
    # partial: datos guardados, pero algo no se completo (p. ej. analisis IA fallidos)
    stats["status"] = "partial" if stats["errors"] else "success"
    stats["elapsed_seconds"] = round(elapsed, 2)
    log_pipeline_run(stats)

    logger.info("=" * 55)
    logger.info("  RESUMEN FINAL")
    logger.info("=" * 55)
    logger.info(f"  Estado        : {stats['status'].upper()}")
    logger.info(f"  Descargadas   : {stats['raw_count']}")
    logger.info(f"  Procesadas    : {stats['clean_count']}")
    logger.info(f"  Analizadas IA : {stats['ai_analyzed_count']}")
    logger.info(f"  En base datos : {new} nuevas, {updated} actualizadas")
    logger.info(f"  Tiempo total  : {elapsed:.2f} segundos")
    logger.info("=" * 55)

    scored = [r for r in enriched if r.get("ai_analyzed")]
    scored.sort(
        key=lambda x: x["ai_analysis"].get("strategic_score", 0),
        reverse=True
    )
    logger.info("Top licitaciones por score estrategico:")
    for i, t in enumerate(scored[:3], 1):
        ai = t["ai_analysis"]
        logger.info(
            f"  [{i}] Score {ai.get('strategic_score')}/5 "
            f"| {t.get('country_code','??')} "
            f"| {ai.get('technology')} "
            f"| {t.get('title','')[:45]}"
        )

    return stats


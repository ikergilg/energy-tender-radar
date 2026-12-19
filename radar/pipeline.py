"""
Pipeline principal: descarga, limpieza, guardado y extraccion con IA.
Ejecutar con: radar run

Orden de las fases:
  1. Descarga de las dos fuentes, solo licitaciones con el plazo abierto:
     TED (toda la UE, por encima de los umbrales europeos) y PLACSP
     (Espana, las que no llegan a TED).
  2. Limpieza, control de calidad e importe en euros, fuente por fuente.
  3. Guardado de las licitaciones en la base de datos.
  4. Lectura con IA de unos pocos pliegos de PLACSP: los de las licitaciones
     que encajan con algun perfil, y primero la que cierra antes.
  5. Extraccion con IA de las pendientes, por orden de prioridad y con la
     cuota repartida por turnos entre las fuentes.

TED es obligatoria: sin ella la ejecucion falla. PLACSP no: si falla, la
ejecucion sigue con TED y termina como "partial".

La extraccion va al final y trabaja sobre lo que hay en la base, no sobre
la descarga de hoy. Asi, lo que quedo sin extraer en dias anteriores
(cuota agotada, fallos) se procesa solo en la ejecucion siguiente.

Los pliegos van antes que la extraccion. La cuota diaria de la IA es una
sola: con cientos de licitaciones pendientes, la extraccion la gastaria
entera y no se leeria ningun pliego.
"""
import json
from datetime import datetime, timezone

from loguru import logger

from radar.logger import setup_logger  # noqa: F401  (configura el log al importar)
from radar.ai_layer.extractor import PROMPT_VERSION, extract_batch
from radar.ai_layer.priority import prioritize, take_turns
from radar.ingestion.placsp_fetcher import WATERMARK_PREFIX, PlacspFetcher
from radar.ingestion.ted_fetcher import TedFetcher
from radar.pipeline_lock import PipelineAlreadyRunning, pipeline_lock
from radar.pliegos.batch import pliego_candidates, read_batch
from radar.pliegos.translate import translate_others
from radar.ingestion.placsp_fetcher import SOURCE as PLACSP
from radar.processing.cleaner import process_raw_file
from radar.processing.database import (
    adopt_twin_terms, apply_twin_deadlines, backfill_budget_eur, close_tenders, delete_meta,
    inherit_terms, init_database, insert_tenders,
    log_pipeline_run, meta_with_prefix, save_extractions, save_pliego_readings, set_meta,
    tenders_by_source,
    tenders_without_extraction,
)
from radar.processing.dedupe import superseded_notices, ted_twins
from radar.processing.fx import load_rates
from radar.scoring.profiles import load_profiles, priority_countries
from radar.settings import PROCESSED_DIR, RAW_DIR


# Valor de la columna source en las filas de TED (lo pone su conector)
TED = "TED-Europa"


def run_pipeline(max_pages: int = 20, max_ai_items: int = 100, placsp_days: int = 30,
                 max_pliegos: int = 5) -> dict:
    """
    placsp_days: dias hacia atras que se descargan de PLACSP como maximo
    (la primera vez; despues solo lo nuevo). 0 = no descargar PLACSP.
    max_pliegos: pliegos que lee la IA como maximo. 0 = no leer ninguno.
    """
    # Terminal, tarea programada y boton del dashboard no deben descargar
    # ni gastar cuota de Groq a la vez: la segunda ejecucion se cancela
    try:
        with pipeline_lock():
            return _run_pipeline(max_pages, max_ai_items, placsp_days, max_pliegos)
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


def _fetch_placsp(placsp_days: int, raw_path, stats: dict):
    """
    Descarga PLACSP y deja sus filas crudas en raw_path. Devuelve el conector
    y el numero de filas, o (None, 0) si no hay nada que guardar de PLACSP.
    Nunca lanza: un fallo de PLACSP se anota y la ejecucion sigue con TED.
    """
    try:
        fetcher = PlacspFetcher(window_days=placsp_days)
        since = {key.removeprefix(WATERMARK_PREFIX): value
                 for key, value in meta_with_prefix(WATERMARK_PREFIX).items()}
        rows = fetcher.fetch(since=since)
        stats["errors"].extend(fetcher.errors)
        with open(raw_path, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)
        return fetcher, len(rows)
    except Exception as e:
        message = f"Error en la descarga de PLACSP: {e}"
        logger.error(message)
        stats["errors"].append(message)
        return None, 0


def _run_pipeline(max_pages: int, max_ai_items: int, placsp_days: int, max_pliegos: int) -> dict:
    start_time = datetime.now(timezone.utc)
    stats = {
        "started_at": start_time.isoformat(),
        "status": "running",
        "raw_count": 0,
        "clean_count": 0,
        "ai_analyzed_count": 0,
        "pliegos_read": 0,
        "sources": {"TED": 0, "PLACSP": 0},
        "duplicates": 0,
        "superseded": 0,
        "errors": [],
    }

    logger.info("=" * 55)
    logger.info("  ENERGY TENDER RADAR — Ejecucion completa")
    logger.info("=" * 55)

    init_database()

    # --- FASE 1: DESCARGA ---
    logger.info("[FASE 1/5] Descargando licitaciones abiertas de TED...")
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

        stats["sources"]["TED"] = len(tenders_raw)
        logger.info(f"[FASE 1/5] TED — {len(tenders_raw)} licitaciones crudas")
    except Exception as e:
        return _fail(stats, f"Error en ingesta: {e}")

    # PLACSP va despues de TED: si TED falla, la ejecucion acaba y no se descarga
    placsp, placsp_raw_path = None, RAW_DIR / f"tenders_placsp_{timestamp}.json"
    if placsp_days > 0:
        logger.info("[FASE 1/5] Descargando de PLACSP las licitaciones espanolas que no llegan a TED...")
        placsp, placsp_count = _fetch_placsp(placsp_days, placsp_raw_path, stats)
        if placsp is not None:
            stats["sources"]["PLACSP"] = placsp_count
            stats["raw_count"] += placsp_count
            logger.info(f"[FASE 1/5] PLACSP — {placsp_count} licitaciones crudas")

    # --- FASE 2: LIMPIEZA ---
    logger.info("[FASE 2/5] Limpieza, control de calidad e importe en euros...")
    try:
        rates = load_rates()
        clean_path = process_raw_file(raw_path, PROCESSED_DIR, rates)
        with open(clean_path, "r", encoding="utf-8") as f:
            clean_data = json.load(f)

    except Exception as e:
        return _fail(stats, f"Error en limpieza: {e}")

    if placsp is not None:
        # Cada fuente pasa su propio control de calidad: si PLACSP cambia su
        # formato, sus filas no entran, pero las de TED si
        try:
            placsp_clean_path = process_raw_file(placsp_raw_path, PROCESSED_DIR, rates)
            with open(placsp_clean_path, "r", encoding="utf-8") as f:
                clean_data.extend(json.load(f))
        except Exception as e:
            message = f"Error en la limpieza de PLACSP: {e}"
            logger.error(message)
            stats["errors"].append(message)
            # Sin filas guardadas, ni se cierran licitaciones ni avanza la fecha de descarga
            placsp = None

    stats["clean_count"] = len(clean_data)
    logger.info(f"[FASE 2/5] Completada — {len(clean_data)} licitaciones limpias")

    # --- FASE 3: BASE DE DATOS ---
    logger.info("[FASE 3/5] Guardando licitaciones en SQLite...")
    try:
        new, updated = insert_tenders(clean_data)
        # Con datos reales en la base, el radar deja de usar la fecha de la demostracion
        delete_meta("demo_date")
        backfilled = backfill_budget_eur(rates)
        if placsp is not None:
            closed = close_tenders(placsp.closed_ids)
            # La fecha de descarga se guarda despues de las filas: si avanzara
            # antes y el guardado fallara, esas licitaciones no volverian a bajarse
            for feed_key, moment in placsp.watermarks.items():
                set_meta(WATERMARK_PREFIX + feed_key, moment)
            logger.info(f"[FASE 3/5] PLACSP — {closed} licitaciones cerradas")
        # Un anuncio de TED que otro mas nuevo corrige no debe verse: su plazo es el antiguo.
        # La marca viene en lo recien descargado. Pero el antiguo puede estar solo en la base:
        # TED deja de devolverlo casi siempre, y la foto diaria lo conservaba abierto
        fetched = {row["id"] for row in tenders_raw}
        stored = [row for row in tenders_by_source(TED)
                  if row["form_type"] == "competition" and row["id"] not in fetched]
        replaced = superseded_notices(tenders_raw + stored)
        inherit_terms(replaced)
        stats["superseded"] = close_tenders(sorted(replaced), source=TED, form_type="superseded")
        logger.info(f"[FASE 3/5] {stats['superseded']} anuncios de TED ocultos: otro mas nuevo los corrige")
        # La misma licitacion puede estar en las dos fuentes: se queda la de TED.
        # Se mira en cada ejecucion, tambien sin descarga de PLACSP: TED publica
        # uno o dos dias despues, cuando la fila de PLACSP ya esta guardada
        twins = ted_twins(
            [row for row in tenders_by_source(PLACSP) if row["form_type"] == "competition"],
            [row for row in tenders_by_source(TED) if row["form_type"] != "superseded"],
        )
        # TED no publica el pliego: la fila de TED se queda con el de su gemela antes de ocultarla
        adopted = adopt_twin_terms(twins)
        apply_twin_deadlines()
        duplicates = close_tenders(sorted(twins), form_type="duplicate")
        stats["duplicates"] = duplicates
        logger.info(f"[FASE 3/5] {duplicates} licitaciones de PLACSP ocultas por estar tambien en TED; "
                    f"{adopted} filas de TED reciben su pliego")
        logger.info(
            f"[FASE 3/5] Completada — {new} nuevas, {updated} actualizadas, "
            f"{backfilled} importes antiguos pasados a euros"
        )
    except Exception as e:
        # Sin licitaciones guardadas no tiene sentido gastar cuota de IA
        return _fail(stats, f"Error en base de datos: {e}")

    today = datetime.now(timezone.utc).date().isoformat()

    # --- FASE 4: LECTURA DE PLIEGOS ---
    if max_pliegos > 0:
        logger.info(f"[FASE 4/5] Lectura de pliegos con IA (maximo {max_pliegos})...")
        try:
            # Cada lectura se guarda en cuanto llega, como las extracciones
            def save_reading(row: dict) -> None:
                save_pliego_readings([row])
                stats["pliegos_read"] += 1

            _, pliego_errors = read_batch(
                pliego_candidates(today, load_profiles().values()),
                max_items=max_pliegos, on_reading=save_reading,
            )
            stats["errors"].extend(pliego_errors)
            # Los "otros requisitos" salen en castellano: una llamada mas los pasa al ingles y al
            # catalan. Sin cuota no se intenta: esperan a la proxima ejecucion
            if not any("Cuota diaria" in error for error in pliego_errors):
                translate_others()
            logger.info(f"[FASE 4/5] Completada — {stats['pliegos_read']} pliegos leidos")
        except Exception as e:
            # Un pliego raro no puede dejar la ejecucion sin etiquetas
            message = f"Error en la lectura de pliegos: {e}"
            logger.error(message)
            stats["errors"].append(message)

    # --- FASE 5: EXTRACCION CON IA ---
    logger.info(f"[FASE 5/5] Extraccion con IA (maximo {max_ai_items})...")
    try:
        # Primero los paises que interesan a algun perfil de empresa.
        # Despues, una de cada fuente por turnos: ninguna deja a la otra sin cuota
        pending = take_turns(prioritize(
            tenders_without_extraction(PROMPT_VERSION), today,
            priority_countries(load_profiles().values()),
        ))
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
            f"[FASE 5/5] Completada — {stats['ai_analyzed_count']} extraidas, "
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
    logger.info(f"  Descargadas   : {stats['raw_count']} "
                f"(TED {stats['sources']['TED']}, PLACSP {stats['sources']['PLACSP']})")
    logger.info(f"  Procesadas    : {stats['clean_count']}")
    logger.info(f"  En base datos : {new} nuevas, {updated} actualizadas")
    logger.info(f"  Pliegos leidos: {stats['pliegos_read']}")
    logger.info(f"  Extraidas IA  : {stats['ai_analyzed_count']}")
    logger.info(f"  Tiempo total  : {elapsed:.2f} segundos")
    logger.info("=" * 55)

    return stats

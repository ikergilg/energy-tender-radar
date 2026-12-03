"""
La tanda diaria de lectura de pliegos.

Cada ejecucion lee unos pocos: un pliego gasta la cuota de unas ocho
extracciones de etiquetas. Van primero las licitaciones que mejor encajan
con algun perfil de empresa.

Que se guarda en cada caso:
  - "ok": la IA leyo el pliego. facts lleva los datos que pasaron la comprobacion.
  - "no_passages": el pliego no tiene los apartados que se buscan.
  - "no_text": el PDF es un escaneado, sin texto que leer.
  - "unreadable": el documento no es un PDF, esta roto o es demasiado largo.
Los tres ultimos no llaman a la IA. Un fallo de descarga o de la IA no
guarda nada: esa licitacion se intenta otra vez en la ejecucion siguiente.
"""
import json
import time
from collections.abc import Callable, Iterable
from datetime import datetime, timezone

from groq import Groq
from loguru import logger

from radar.ai_layer.extractor import PROMPT_VERSION, DailyQuotaExceeded
from radar.ingestion.placsp_fetcher import SOURCE as PLACSP
from radar.pliegos.fetch import DownloadError, allowed, download_pliego
from radar.pliegos.reader import PLIEGO_PROMPT_VERSION, read_pliego
from radar.pliegos.text import has_text, pdf_pages
from radar.processing.database import open_tenders_with_extraction, tenders_with_pliego_reading
from radar.scoring.profiles import Profile
from radar.scoring.score import score_tender
from radar.settings import GROQ_API_KEY, GROQ_MAX_RETRIES, GROQ_MODEL

# Descargas fallidas seguidas de mas: la plataforma esta caida y no se insiste
MAX_FAILED_DOWNLOADS = 5


def pcap_document(terms) -> dict | None:
    """
    El pliego de clausulas administrativas de una licitacion, o None si no lo
    tiene o no esta en la plataforma. Es el documento que dice la solvencia,
    la clasificacion y las garantias. El pliego tecnico no se lee.
    """
    documents = terms.get("documents") if isinstance(terms, dict) else None
    if not isinstance(documents, list):
        return None
    for document in documents:
        if isinstance(document, dict) and document.get("kind") == "pcap" and allowed(document.get("url")):
            return document
    return None


def _terms(raw) -> dict:
    try:
        terms = json.loads(raw) if isinstance(raw, str) and raw else raw
    except ValueError:
        return {}
    return terms if isinstance(terms, dict) else {}


def pliego_candidates(today: str, profiles: Iterable[Profile]) -> list[dict]:
    """
    Licitaciones abiertas de PLACSP con pliego administrativo y sin leer con
    el prompt actual. Cada fila lleva en "pcap" el documento que se lee.

    Orden: primero la mejor nota para cualquiera de los perfiles; con la
    misma nota, el plazo mas proximo. Las que aun no tienen etiquetas de la
    IA no tienen nota y van al final.
    """
    profiles = list(profiles)
    done = tenders_with_pliego_reading(PLIEGO_PROMPT_VERSION)
    rows = []
    for tender in open_tenders_with_extraction(PROMPT_VERSION, today):
        if tender.get("source") != PLACSP or tender["id"] in done:
            continue
        document = pcap_document(_terms(tender.get("terms")))
        if document is None:
            continue
        scores = [score_tender(tender, profile, today)["score"] for profile in profiles]
        best = max((score for score in scores if score is not None), default=-1)
        rows.append({**tender, "pcap": document, "best_score": best})
    rows.sort(key=lambda row: (-row["best_score"], row.get("deadline") or "9999", row["id"]))
    return rows


def _row(tender: dict, status: str, pages: int | None, facts: dict) -> dict:
    document = tender["pcap"]
    return {
        "tender_id": tender["id"],
        "prompt_version": PLIEGO_PROMPT_VERSION,
        "model": GROQ_MODEL,
        "status": status,
        "doc_name": document.get("name"),
        "doc_url": document.get("url"),
        "pages": pages,
        "facts": facts,
        "read_at": datetime.now(timezone.utc).isoformat(),
    }


def read_batch(
    candidates: list[dict],
    max_items: int,
    *,
    client=None,
    download: Callable[[str], bytes] = download_pliego,
    read: Callable = read_pliego,
    on_reading: Callable[[dict], None] | None = None,
    delay_seconds: float = 1.0,
) -> tuple[list[dict], list[str]]:
    """
    Lee los pliegos de las primeras licitaciones de candidates, hasta hacer
    max_items llamadas a la IA. Devuelve (lecturas, avisos). on_reading se
    llama con cada lectura en cuanto esta lista, para guardarla al momento.
    """
    if max_items <= 0 or not candidates:
        return [], []
    if client is None:
        if not GROQ_API_KEY:
            # La fase de etiquetas ya avisa de que falta la clave: aqui basta el registro
            logger.warning("GROQ_API_KEY no configurada: no se lee ningun pliego")
            return [], []
        client = Groq(api_key=GROQ_API_KEY, max_retries=GROQ_MAX_RETRIES)

    logger.info(f"Lectura de pliegos ({GROQ_MODEL}, prompt {PLIEGO_PROMPT_VERSION}): "
                f"hasta {max_items} de {len(candidates)} pendientes")
    rows, errors = [], []
    calls = failed_downloads = failed_reads = 0

    def keep(row: dict) -> None:
        rows.append(row)
        if on_reading:
            on_reading(row)

    for tender in candidates:
        if calls >= max_items or failed_downloads >= MAX_FAILED_DOWNLOADS:
            break
        title = (tender.get("title") or "")[:60]
        try:
            data = download(tender["pcap"]["url"])
        except DownloadError as error:
            failed_downloads += 1
            logger.error(f"Pliego sin descargar ({tender['id']}): {error}")
            continue
        try:
            pages = pdf_pages(data)
        except ValueError as error:
            logger.info(f"Pliego que no se puede leer ({tender['id']}): {error}")
            keep(_row(tender, "unreadable", None, {}))
            continue
        if not has_text(pages):
            logger.info(f"Pliego escaneado, sin texto ({tender['id']})")
            keep(_row(tender, "no_text", len(pages), {}))
            continue

        logger.info(f"Leyendo pliego [{calls + 1}/{max_items}], {len(pages)} paginas: {title}")
        calls += 1
        try:
            reading = read(tender, pages, client)
        except DailyQuotaExceeded as error:
            logger.error(f"Cuota diaria de Groq agotada al leer pliegos: {error}")
            errors.append("Cuota diaria de Groq agotada: quedan pliegos sin leer")
            break
        if reading is None:
            failed_reads += 1
        else:
            keep(_row(tender, reading["status"], len(pages), reading.get("facts") or {}))
        time.sleep(delay_seconds)

    if failed_downloads:
        errors.append(f"{failed_downloads} pliegos sin descargar (ver log)")
    if failed_reads:
        errors.append(f"{failed_reads} lecturas de pliego fallidas (ver log)")
    logger.info(f"Lectura de pliegos terminada: {len(rows)} guardadas")
    return rows, errors

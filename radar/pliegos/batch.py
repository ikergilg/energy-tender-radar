"""
La tanda diaria de lectura de pliegos.

Cada ejecucion lee unos pocos: un pliego gasta la cuota de unas tres
extracciones de etiquetas. Van primero las licitaciones que encajan con
algun perfil de empresa, y entre ellas la que cierra antes.

Que se guarda en cada caso:
  - "ok": la IA leyo el pliego. facts lleva los datos que pasaron la comprobacion.
  - "no_passages": el pliego no tiene los apartados que se buscan.
  - "no_text": el PDF es un escaneado, sin texto que leer.
  - "unreadable": el documento no es un PDF, esta roto o es demasiado largo.
Los tres ultimos no llaman a la IA. Un fallo de descarga o de la IA no
guarda nada: esa licitacion se intenta otra vez en la ejecucion siguiente.

Muchos pliegos son un modelo general y dejan las cifras de este contrato en
un anexo aparte ("Anexo I", "cuadro de caracteristicas"). Si la licitacion lo
publica, se lee a continuacion del pliego. Un dato que sale del anexo lleva
"doc": "annex" y su pagina dentro del anexo.
"""
import json
import re
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timezone

from groq import Groq
from loguru import logger

from radar.ai_layer.extractor import PROMPT_VERSION, DailyQuotaExceeded
from radar.ingestion.placsp_fetcher import SOURCE as PLACSP
from radar.pliegos.fetch import DownloadError, allowed, download_pliego, open_now
from radar.pliegos.reader import PLIEGO_PROMPT_VERSION, STILL_VALID_VERSIONS, read_pliego
from radar.pliegos.text import has_text, pdf_pages
from radar.processing.database import open_tenders_with_extraction, tenders_with_pliego_reading
from radar.scoring.profiles import Profile
from radar.scoring.score import REVIEW_THRESHOLD, score_tender
from radar.settings import GROQ_API_KEY, GROQ_MAX_RETRIES, GROQ_MODEL

# Descargas fallidas seguidas de mas: la plataforma esta caida y no se insiste
MAX_FAILED_DOWNLOADS = 5
# Con menos dias que estos hasta el cierre no da tiempo a preparar una oferta:
# esa lectura vale menos y va detras de las que si dejan tiempo
MIN_DAYS_TO_BID = 2


def pcap_document(terms) -> dict | None:
    """
    El pliego de clausulas administrativas de una licitacion, o None si no lo
    tiene o no esta en una plataforma de la lista. Es el documento que dice la solvencia,
    la clasificacion y las garantias. El pliego tecnico no se lee.
    """
    documents = terms.get("documents") if isinstance(terms, dict) else None
    if not isinstance(documents, list):
        return None
    for document in documents:
        if isinstance(document, dict) and document.get("kind") == "pcap" and allowed(document.get("url")):
            return document
    return None


# El documento con las cifras del contrato: "Anexo I", "Anexos PCAP", "cuadro de
# caracteristicas"... "Anexo II" y siguientes son modelos de oferta y declaraciones.
_ANNEX_NAME = re.compile(
    r"\banexos? (?:i|1|unico|único)\b|\banexos?\b.*\bpcap\b|\bpcap\b.*\banexos?\b"
    r"|\bcuadro (?:de )?(?:caracter[ií]sticas|resumen)\b|\bcar[aá]tula\b"
)


def annex_document(terms) -> dict | None:
    """
    El anexo del pliego administrativo, o None si la licitacion no publica
    uno en PDF y en la plataforma. Se reconoce por el nombre del documento.
    """
    documents = terms.get("documents") if isinstance(terms, dict) else None
    if not isinstance(documents, list):
        return None
    for document in documents:
        if not isinstance(document, dict) or document.get("kind") != "other":
            continue
        name = document.get("name")
        if not isinstance(name, str) or not name.lower().endswith(".pdf") or not allowed(document.get("url")):
            continue
        if _ANNEX_NAME.search(re.sub(r"[_\-.]+", " ", name.lower())):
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
    una version que valga. Cada fila lleva en "pcap" el documento que se lee.

    Orden (ver _reading_order): las que encajan con algun perfil, la que
    cierra antes primero; despues las que cierran hoy o manana; al final
    las que no encajan con ninguno y las que aun no tienen nota.
    """
    profiles = list(profiles)
    done = set().union(*(tenders_with_pliego_reading(version)
                         for version in (PLIEGO_PROMPT_VERSION, *STILL_VALID_VERSIONS)))
    rows = []
    for tender in open_tenders_with_extraction(PROMPT_VERSION, today):
        if tender.get("source") != PLACSP or tender["id"] in done:
            continue
        terms = _terms(tender.get("terms"))
        document = pcap_document(terms)
        if document is None:
            continue
        scores = [score_tender(tender, profile, today)["score"] for profile in profiles]
        best = max((score for score in scores if score is not None), default=-1)
        rows.append({**tender, "pcap": document, "annex": annex_document(terms), "best_score": best})
    rows.sort(key=lambda row: _reading_order(row, today))
    return rows


def _reading_order(row: dict, today: str) -> tuple:
    """
    La clave que ordena la tanda. Un pliego leido sirve mientras la licitacion
    esta abierta, y se leen pocos al dia: entre las que encajan con algun
    perfil ("encaja" o "a revisar"), la que cierra antes no puede esperar.

      0. Encaja y deja tiempo para ofertar: por plazo; con el mismo plazo, mejor nota.
      1. Encaja y cierra hoy o manana: la que mas tiempo deja, primero.
      2. No encaja con ningun perfil, o aun no tiene nota: mejor nota, y despues plazo.
    """
    deadline = row.get("deadline") or ""
    score = row["best_score"]
    try:
        days = (date.fromisoformat(deadline[:10]) - date.fromisoformat(today)).days
    except ValueError:
        days = None  # sin plazo conocido: va al final de su grupo
    if score < REVIEW_THRESHOLD:
        return (2, -score, deadline or "9999", row["id"])
    if days is not None and days < MIN_DAYS_TO_BID:
        return (1, -days, -score, row["id"])
    return (0, deadline[:10] or "9999", -score, row["id"])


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


def _annex_pages(tender: dict, download: Callable[[str], bytes]) -> list[str]:
    """El texto del anexo, o [] si no hay anexo o no se puede leer. No para la lectura del pliego."""
    annex = tender.get("annex")
    if not annex:
        return []
    try:
        pages = pdf_pages(download(annex["url"]))
    except (DownloadError, ValueError) as error:
        logger.info(f"Anexo del pliego sin leer ({tender['id']}): {error}")
        return []
    return pages if has_text(pages) else []


def _with_annex(facts: dict, pliego_pages: int, annex: dict | None) -> dict:
    """
    El lector numera las paginas del pliego y del anexo seguidas. Aqui cada
    dato del anexo recibe su pagina dentro del anexo y la marca "doc": "annex".
    """
    used = False

    def place(fact):
        nonlocal used
        page = fact.get("page") if isinstance(fact, dict) else None
        if isinstance(page, int) and page > pliego_pages:
            used = True
            return {**fact, "page": page - pliego_pages, "doc": "annex"}
        return fact

    placed = {key: [place(item) for item in value] if isinstance(value, list) else place(value)
              for key, value in facts.items()}
    if used and annex:
        placed["annex"] = {"name": annex.get("name"), "url": annex.get("url")}
    return placed


def read_batch(
    candidates: list[dict],
    max_items: int,
    *,
    client=None,
    download: Callable[[str], bytes] = download_pliego,
    read: Callable = read_pliego,
    on_reading: Callable[[dict], None] | None = None,
    delay_seconds: float = 1.0,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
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
    calls = failed_downloads = failed_reads = closed = 0

    def keep(row: dict) -> None:
        rows.append(row)
        if on_reading:
            on_reading(row)

    for tender in candidates:
        if calls >= max_items or failed_downloads >= MAX_FAILED_DOWNLOADS:
            break
        if not open_now(tender["pcap"]["url"], now()):
            closed += 1
            continue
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

        annex_pages = _annex_pages(tender, download)
        logger.info(f"Leyendo pliego [{calls + 1}/{max_items}], {len(pages)} paginas"
                    f"{f' y {len(annex_pages)} de anexo' if annex_pages else ''}: {title}")
        calls += 1
        try:
            reading = read(tender, pages + annex_pages, client)
        except DailyQuotaExceeded as error:
            logger.error(f"Cuota diaria de Groq agotada al leer pliegos: {error}")
            errors.append("Cuota diaria de Groq agotada: quedan pliegos sin leer")
            break
        if reading is None:
            failed_reads += 1
        else:
            facts = _with_annex(reading.get("facts") or {}, len(pages), tender.get("annex"))
            keep(_row(tender, reading["status"], len(pages), facts))
        time.sleep(delay_seconds)

    if closed:
        logger.info(f"{closed} pliegos esperan: su plataforma pide que no se la visite a esta hora")
    if failed_downloads:
        errors.append(f"{failed_downloads} pliegos sin descargar (ver log)")
    if failed_reads:
        errors.append(f"{failed_reads} lecturas de pliego fallidas (ver log)")
    logger.info(f"Lectura de pliegos terminada: {len(rows)} guardadas")
    return rows, errors

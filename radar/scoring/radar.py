"""
El radar: licitaciones abiertas, puntuadas para un perfil de empresa.

El score se calcula aqui, al leer, y no se guarda en la base de datos.
Con unas mil filas tarda milisegundos, nunca queda desfasado, y cambiar
de perfil no gasta cuota de IA.
"""
import json
from datetime import datetime, timezone

from radar.ai_layer.extractor import PROMPT_VERSION
from radar.pliegos.corrections import correct_facts
from radar.pliegos.fetch import allowed
from radar.processing.cleaner import normalize_country
from radar.processing.database import get_meta, latest_pliego_readings, open_tenders_with_extraction
from radar.scoring.profiles import Profile
from radar.scoring.score import score_tender

# Campos de cada fila del radar, ademas de score, label y reasons.
# No va la descripcion: es larga y el resumen de la IA la sustituye.
ROW_FIELDS = (
    "id", "title", "title_es", "title_en", "title_ca",
    "summary_es", "summary_en", "summary_ca",
    "country", "authority", "publication_date", "deadline",
    "budget", "currency", "budget_eur", "contract_nature",
    "technology", "scope", "capacity_kw",
    # De donde viene la fila: "TED-Europa" o "PLACSP". La pagina lo ensena
    "source",
)


def _sort_key(row: dict) -> tuple:
    """Mayor score primero; sin score al final; despues el plazo mas proximo."""
    score = row["score"]
    return (
        score is None,                 # False (con score) va antes que True
        -(score or 0),
        row["deadline"] or "9999",     # sin plazo, al final de su grupo
        row["id"],
    )


def current_day() -> str:
    """
    El "hoy" del radar, en formato AAAA-MM-DD. Con datos de demostracion es la
    fecha en que se creo el archivo: asi sus licitaciones no vencen con el tiempo.
    Con datos propios es la fecha real, en UTC.
    """
    return get_meta("demo_date") or datetime.now(timezone.utc).date().isoformat()


def _terms(raw: str | None) -> dict | None:
    """Condiciones del pliego guardadas como JSON. Vacias o rotas: None."""
    try:
        terms = json.loads(raw) if raw else None
    except ValueError:
        return None
    return terms if isinstance(terms, dict) and terms else None


def _pliego(reading: dict | None, tender: dict) -> dict | None:
    """Lo que la pagina necesita de una lectura del pliego."""
    if reading is None:
        return None
    row = {key: reading.get(key) for key in
           ("status", "doc_name", "doc_url", "pages", "facts", "model", "prompt_version", "read_at")}
    row["facts"] = correct_facts(row["facts"] or {}, tender)
    return row


def _readable(terms: dict | None) -> bool | None:
    """Si el radar puede descargar el pliego administrativo. None si la licitacion no lo publica."""
    documents = terms.get("documents") if terms else None
    urls = [document.get("url") for document in documents if isinstance(document, dict)
            and document.get("kind") == "pcap"] if isinstance(documents, list) else []
    return any(allowed(url) for url in urls) if urls else None


def build_radar(profile: Profile, today: str | None = None) -> list[dict]:
    """
    Devuelve las licitaciones abiertas con su score, etiqueta y motivos para
    ese perfil, ya ordenadas. today (AAAA-MM-DD) es current_day() por defecto.
    """
    today = today or current_day()
    readings = latest_pliego_readings()
    rows = []
    for tender in open_tenders_with_extraction(PROMPT_VERSION, today):
        # Una fila antigua puede llevar el codigo ("NOR") en lugar del nombre ("Norway").
        # Se corrige al leer: asi vale para la nota, para los filtros y para la pagina.
        if tender.get("country"):
            tender["country"] = normalize_country(tender["country"])
        row = {field: tender.get(field) for field in ROW_FIELDS}
        row["link"] = tender.get("tender_link")
        # Condiciones publicadas en PLACSP y lectura del PDF por la IA. Una fila de TED
        # las tiene si las heredo de su gemela de PLACSP (ver processing/dedupe.py)
        row["terms"] = _terms(tender.get("terms"))
        row["pliego"] = _pliego(readings.get(tender["id"]), tender)
        row["pliego_readable"] = _readable(row["terms"])
        row.update(score_tender(tender, profile, today))
        rows.append(row)
    rows.sort(key=_sort_key)
    return rows

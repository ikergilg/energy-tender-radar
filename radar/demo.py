"""
Datos de demostracion.

El paquete lleva un archivo con licitaciones reales ya extraidas.
Con el, cualquiera puede arrancar el radar con un comando, sin clave de IA
y sin esperar a una descarga.

Los plazos del archivo vencen con el tiempo. Por eso el archivo guarda su
fecha (demo_date) y el radar la usa como "hoy" mientras los datos sean de
demostracion: dentro de un ano la demo se vera igual que el dia que se creo.
"""
import json
from pathlib import Path

from radar.ai_layer.extractor import PROMPT_VERSION
from radar.ingestion.placsp_fetcher import SOURCE as PLACSP, WATERMARK_PREFIX
from radar.processing.database import (
    PLIEGO_COLUMNS, best_extractions, count_tenders, init_database, insert_tenders,
    latest_pliego_readings, meta_with_prefix, open_tenders_with_extraction, save_extractions,
    save_pliego_readings, set_meta,
)

# Estados de una lectura de pliego que se aceptan al cargar un archivo
READING_STATUS = ("ok", "no_passages", "no_text", "unreadable")

DEMO_PATH = Path(__file__).parent / "demo_data.json"

# Campos de cada licitacion que se guardan en el archivo.
# No va la descripcion: es lo que mas ocupa y el radar no la usa.
TENDER_FIELDS = (
    "id", "title", "category", "country", "country_code", "authority",
    "publication_date", "source", "deadline", "budget", "currency", "budget_eur",
    "form_type", "notice_type", "contract_nature", "procedure_id",
)


def build_snapshot(today: str, with_pending: bool = False) -> dict:
    """
    Foto de la base actual: licitaciones abiertas que ya tienen extraccion,
    con una extraccion cada una (la del prompt actual o, si falta, la mas
    reciente de otro). today (AAAA-MM-DD) queda guardado como demo_date.

    Cada licitacion lleva las condiciones de su pliego (terms), si las tiene.
    "pliegos" lleva la ultima lectura del pliego de cada una, con su version
    de prompt: asi no se lee otra vez un pliego ya leido.

    with_pending=True es la foto que usa la demo en linea para recordar su
    estado de un dia para otro. Lleva dos cosas mas:
      - las licitaciones de PLACSP que aun esperan a la IA, con su descripcion.
        TED se descarga entero cada dia, pero PLACSP solo da lo nuevo desde la
        ultima fecha: una pendiente que no viaje aqui no volveria a bajarse.
        Por lo mismo viajan las de TED que tomaron el pliego de PLACSP;
      - esa ultima fecha de descarga de PLACSP.
    """
    rows = [
        row for row in open_tenders_with_extraction(PROMPT_VERSION, today)
        if row.get("technology") or (with_pending and (row.get("source") == PLACSP or _terms(row.get("terms"))))
    ]
    rows.sort(key=lambda row: row["id"])
    extracted = {row["id"] for row in rows if row.get("technology")}

    tenders = []
    for row in rows:
        tender = {field: row.get(field) for field in TENDER_FIELDS}
        # En la base, los CPV son un texto JSON y el enlace se llama tender_link
        tender["cpv_codes"] = json.loads(row.get("cpv_codes") or "[]")
        tender["link"] = row.get("tender_link")
        terms = _terms(row.get("terms"))
        if terms:
            tender["terms"] = terms
        if row["id"] not in extracted:
            # La IA la necesita para extraer los hechos
            tender["description"] = row.get("description") or ""
        tenders.append(tender)

    extractions = [e for e in best_extractions(PROMPT_VERSION) if e["tender_id"] in extracted]
    extractions.sort(key=lambda e: e["tender_id"])
    kept = {row["id"] for row in rows}
    pliegos = sorted((reading for reading in latest_pliego_readings().values() if reading["tender_id"] in kept),
                     key=lambda reading: reading["tender_id"])
    snapshot = {"demo_date": today, "tenders": tenders, "extractions": extractions, "pliegos": pliegos}
    if with_pending:
        snapshot["meta"] = meta_with_prefix(WATERMARK_PREFIX)
    return snapshot


def _terms(raw: str | None) -> dict:
    try:
        terms = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return terms if isinstance(terms, dict) else {}


def _valid_readings(rows, tender_ids: set[str]) -> list[dict]:
    """Lecturas de pliego del archivo que se pueden guardar: las de sus licitaciones y bien formadas."""
    valid = []
    for row in rows if isinstance(rows, list) else []:
        if (isinstance(row, dict) and row.get("tender_id") in tender_ids
                and isinstance(row.get("prompt_version"), str)
                and row.get("status") in READING_STATUS
                and isinstance(row.get("facts"), dict)):
            valid.append({column: row.get(column) for column in PLIEGO_COLUMNS})
    return valid


def load_demo(path: Path = DEMO_PATH) -> bool:
    """
    Carga los datos de demostracion si la base no tiene ninguna licitacion.
    Devuelve True si los carga. Con datos propios en la base no toca nada.
    """
    init_database()
    if count_tenders() > 0:
        return False

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    insert_tenders(data["tenders"])
    save_extractions(data["extractions"])
    save_pliego_readings(_valid_readings(data.get("pliegos"), {tender["id"] for tender in data["tenders"]}))
    set_meta("demo_date", data["demo_date"])
    # El archivo puede venir de una rama publica: solo se aceptan las claves esperadas
    for key, value in (data.get("meta") or {}).items():
        if key.startswith(WATERMARK_PREFIX) and isinstance(value, str):
            set_meta(key, value)
    return True

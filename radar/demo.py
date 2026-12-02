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
    best_extractions, count_tenders, init_database, insert_tenders, meta_with_prefix,
    open_tenders_with_extraction, save_extractions, set_meta,
)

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

    with_pending=True es la foto que usa la demo en linea para recordar su
    estado de un dia para otro. Lleva dos cosas mas:
      - las licitaciones de PLACSP que aun esperan a la IA, con su descripcion.
        TED se descarga entero cada dia, pero PLACSP solo da lo nuevo desde la
        ultima fecha: una pendiente que no viaje aqui no volveria a bajarse;
      - esa ultima fecha de descarga de PLACSP.
    """
    rows = [
        row for row in open_tenders_with_extraction(PROMPT_VERSION, today)
        if row.get("technology") or (with_pending and row.get("source") == PLACSP)
    ]
    rows.sort(key=lambda row: row["id"])
    extracted = {row["id"] for row in rows if row.get("technology")}

    tenders = []
    for row in rows:
        tender = {field: row.get(field) for field in TENDER_FIELDS}
        # En la base, los CPV son un texto JSON y el enlace se llama tender_link
        tender["cpv_codes"] = json.loads(row.get("cpv_codes") or "[]")
        tender["link"] = row.get("tender_link")
        if row["id"] not in extracted:
            # La IA la necesita para extraer los hechos
            tender["description"] = row.get("description") or ""
        tenders.append(tender)

    extractions = [e for e in best_extractions(PROMPT_VERSION) if e["tender_id"] in extracted]
    extractions.sort(key=lambda e: e["tender_id"])
    snapshot = {"demo_date": today, "tenders": tenders, "extractions": extractions}
    if with_pending:
        snapshot["meta"] = meta_with_prefix(WATERMARK_PREFIX)
    return snapshot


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
    set_meta("demo_date", data["demo_date"])
    # El archivo puede venir de una rama publica: solo se aceptan las claves esperadas
    for key, value in (data.get("meta") or {}).items():
        if key.startswith(WATERMARK_PREFIX) and isinstance(value, str):
            set_meta(key, value)
    return True

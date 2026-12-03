"""
Modulo de limpieza y normalizacion de licitaciones crudas (TED y PLACSP).
Transforma datos raw en datos estructurados y consistentes.
"""
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from loguru import logger

from radar.processing.fx import to_eur


# --- DICCIONARIOS DE NORMALIZACION ---

COUNTRY_CODES = {
    "AUT": "Austria", "BEL": "Belgium", "BGR": "Bulgaria",
    "CYP": "Cyprus", "CZE": "Czech Republic", "DEU": "Germany",
    "DNK": "Denmark", "ESP": "Spain", "EST": "Estonia",
    "FIN": "Finland", "FRA": "France", "GRC": "Greece",
    "HRV": "Croatia", "HUN": "Hungary", "IRL": "Ireland",
    "ITA": "Italy", "LTU": "Lithuania", "LUX": "Luxembourg",
    "LVA": "Latvia", "MLT": "Malta", "NLD": "Netherlands",
    "POL": "Poland", "PRT": "Portugal", "ROU": "Romania",
    "SVK": "Slovakia", "SVN": "Slovenia", "SWE": "Sweden",
    # Paises de fuera de la UE que tambien publican en TED
    "ALB": "Albania", "BIH": "Bosnia and Herzegovina", "CHE": "Switzerland",
    "GBR": "United Kingdom", "GEO": "Georgia", "ISL": "Iceland",
    "LIE": "Liechtenstein", "MDA": "Moldova", "MKD": "North Macedonia",
    "MNE": "Montenegro", "NOR": "Norway", "SRB": "Serbia",
    "TUR": "Turkey", "UKR": "Ukraine",
}

CPV_PREFIXES = {
    "09": "Energy & Fuels",
    "45315": "Electrical & Electromechanical Works",
    "71314": "Energy Engineering Services",
    "09310": "Electricity",
    "09100": "Fuels",
    "09330": "Solar Energy",
    "09320": "Gas",
}


def normalize_date(raw_date: str) -> str:
    """
    Convierte fechas con zona horaria o formatos variables a YYYY-MM-DD.
    Ejemplo: "2016-04-12+02:00" -> "2016-04-12"
    """
    if not raw_date:
        return ""
    # Eliminar zona horaria si existe
    clean = re.sub(r"[+-]\d{2}:\d{2}$", "", raw_date.strip())
    # Eliminar Z final si existe
    clean = clean.rstrip("Z")
    # Tomar solo los primeros 10 caracteres (YYYY-MM-DD)
    return clean[:10] if len(clean) >= 10 else clean


def normalize_country(code: str) -> str:
    """
    Convierte codigo ISO 3166-1 alpha-3 a nombre en ingles.
    Ejemplo: "DEU" -> "Germany"
    """
    if not code:
        return "Unknown"
    return COUNTRY_CODES.get(code.upper(), code)


def decode_cpv(cpv_codes: list) -> str:
    """
    Convierte lista de codigos CPV en categoria legible.
    Ejemplo: ["09310000"] -> "Electricity"
    """
    if not cpv_codes:
        return "Uncategorized"

    for code in cpv_codes:
        code_str = str(code)
        # Buscar coincidencia de mas especifica a mas general
        for prefix in sorted(CPV_PREFIXES.keys(), key=len, reverse=True):
            if code_str.startswith(prefix):
                return CPV_PREFIXES[prefix]

    return f"Other ({cpv_codes[0]})"


def extract_authority_name(authority_raw) -> str:
    """
    Extrae el nombre de la entidad contratante del dict multilingue.
    Ejemplo: {"deu": ["Stadtwerke München"]} -> "Stadtwerke München"
    """
    if not authority_raw:
        return "Unknown Authority"

    if isinstance(authority_raw, str):
        return authority_raw.strip()

    if isinstance(authority_raw, dict):
        # Prioridad: ingles, espanol, cualquier otro
        for lang in ("eng", "spa", "fra", "deu", "ita", "pol"):
            val = authority_raw.get(lang)
            if val:
                if isinstance(val, list):
                    return val[0].strip()
                return str(val).strip()
        # Tomar el primero disponible
        first_val = next(iter(authority_raw.values()), "")
        if isinstance(first_val, list):
            return first_val[0].strip() if first_val else "Unknown Authority"
        return str(first_val).strip()

    return "Unknown Authority"


def is_energy_relevant(tender: dict) -> bool:
    """
    Determina si una licitacion es relevante para el sector energetico.
    Criterio: tiene al menos un codigo CPV del sector energia/electricidad.
    """
    energy_prefixes = ("09", "4531", "7131")
    for code in tender.get("cpv_codes", []):
        if any(str(code).startswith(p) for p in energy_prefixes):
            return True
    return False


def normalize_budget(raw_budget, raw_currency: str = "") -> tuple[float | None, str]:
    """
    Devuelve (importe, moneda). El importe es un numero, o None si no hay dato util.
    Acepta tambien el formato antiguo, todo en un texto: "12900000 CZK".
    En TED un importe 0 significa "no informado": se guarda como None, no como 0.
    Ejemplo: (12900000.0, "czk") -> (12900000.0, "CZK")
    """
    currency = (raw_currency or "").strip().upper()
    if isinstance(raw_budget, str):
        amount_text, _, old_currency = raw_budget.strip().partition(" ")
        raw_budget = amount_text
        currency = currency or old_currency.strip().upper()
    try:
        amount = float(raw_budget)
    except (TypeError, ValueError):
        return None, ""
    if not math.isfinite(amount) or amount <= 0:
        return None, ""
    return amount, currency


def clean_tender(raw: dict, rates: dict[str, float] | None = None) -> dict:
    """
    Transforma una licitacion cruda en una licitacion limpia y normalizada.
    rates: tipos de cambio para calcular el importe en euros (sin ellos queda vacio).
    """
    budget, currency = normalize_budget(raw.get("budget"), raw.get("currency", ""))
    return {
        "id": raw.get("id", "").strip(),
        "title": raw.get("title", "Sin titulo").strip(),
        "category": decode_cpv(raw.get("cpv_codes", [])),
        "cpv_codes": raw.get("cpv_codes", []),
        "country": normalize_country(raw.get("country", "")),
        "country_code": raw.get("country", ""),
        "authority": extract_authority_name(raw.get("authority", {})),
        "publication_date": normalize_date(raw.get("publication_date", "")),
        "is_energy_relevant": is_energy_relevant(raw),
        "source": raw.get("source", ""),
        "fetched_at": raw.get("fetched_at", ""),
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "link": raw.get("link", ""),
        "deadline": normalize_date(raw.get("deadline", "")),
        "form_type": raw.get("form_type", ""),
        "notice_type": raw.get("notice_type", ""),
        "contract_nature": raw.get("contract_nature", ""),
        "procedure_id": raw.get("procedure_id") or "",
        "budget": budget,
        "currency": currency,
        "budget_eur": to_eur(budget, currency, rates or {}),
        "description": raw.get("description", ""),
        # Condiciones del pliego (solo PLACSP). Si no vienen o no son un objeto, vacio
        "terms": raw["terms"] if isinstance(raw.get("terms"), dict) else {},
    }


def deduplicate(tenders: list[dict]) -> list[dict]:
    """
    Elimina licitaciones duplicadas basandose en el campo 'id'.
    Conserva la primera aparicion de cada id.
    """
    seen = set()
    unique = []
    for t in tenders:
        tid = t.get("id", "")
        if tid and tid not in seen:
            seen.add(tid)
            unique.append(t)
    duplicates = len(tenders) - len(unique)
    if duplicates > 0:
        logger.warning(f"Eliminados {duplicates} duplicados")
    return unique


class DataQualityError(Exception):
    """La descarga ha llegado con datos que no sirven: no se debe guardar."""


def check_quality(tenders: list[dict]) -> None:
    """
    Comprueba que la descarga tiene sentido antes de guardarla.
    Lanza DataQualityError si mas de la mitad de las licitaciones llegan
    sin id o sin titulo. Si una fuente cambia su formato, su conector no falla:
    devuelve campos vacios. Sin este control, esos vacios acabarian en la base.
    """
    if not tenders:
        return

    total = len(tenders)
    missing = {
        "id": sum(1 for t in tenders if not (t.get("id") or "").strip()),
        "title": sum(1 for t in tenders
                     if (t.get("title") or "").strip() in ("", "Sin titulo")),
    }
    for field, count in missing.items():
        if count * 2 > total:
            raise DataQualityError(
                f"{count} de {total} licitaciones ({count / total:.0%}) llegan sin {field}"
            )


def process_raw_file(input_path: Path, output_dir: Path,
                     rates: dict[str, float] | None = None) -> Path:
    """
    Pipeline completo: lee un JSON crudo, limpia y guarda el resultado.
    """
    logger.info(f"Procesando archivo: {input_path.name}")

    # Leer datos crudos
    with open(input_path, "r", encoding="utf-8") as f:
        raw_tenders = json.load(f)

    logger.info(f"Licitaciones crudas leidas: {len(raw_tenders)}")

    # Limpiar cada licitacion
    cleaned = [clean_tender(t, rates) for t in raw_tenders]

    # Antes de quitar duplicados: deduplicate descarta las que no tienen id
    check_quality(cleaned)

    # Eliminar duplicados
    cleaned = deduplicate(cleaned)

    # Estadisticas
    energy_count = sum(1 for t in cleaned if t["is_energy_relevant"])
    logger.info(f"Licitaciones despues de limpieza: {len(cleaned)}")
    logger.info(f"Relevantes para energia: {energy_count}/{len(cleaned)}")

    # Guardar resultado
    output_dir.mkdir(parents=True, exist_ok=True)
    # tenders_ted_<fecha> -> tenders_clean_<fecha> (como siempre);
    # tenders_placsp_<fecha> -> tenders_clean_placsp_<fecha>
    suffix = input_path.stem.removeprefix("tenders_").removeprefix("ted_")
    output_path = output_dir / f"tenders_clean_{suffix}.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)

    logger.info(f"Datos limpios guardados en: {output_path}")
    return output_path

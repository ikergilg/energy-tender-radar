"""
El radar: licitaciones abiertas, puntuadas para un perfil de empresa.

El score se calcula aqui, al leer, y no se guarda en la base de datos.
Con unas mil filas tarda milisegundos, nunca queda desfasado, y cambiar
de perfil no gasta cuota de IA.
"""
from datetime import datetime, timezone

from radar.ai_layer.extractor import PROMPT_VERSION
from radar.processing.database import get_meta, open_tenders_with_extraction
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


def build_radar(profile: Profile, today: str | None = None) -> list[dict]:
    """
    Devuelve las licitaciones abiertas con su score, etiqueta y motivos para
    ese perfil, ya ordenadas. today (AAAA-MM-DD) es current_day() por defecto.
    """
    today = today or current_day()
    rows = []
    for tender in open_tenders_with_extraction(PROMPT_VERSION, today):
        row = {field: tender.get(field) for field in ROW_FIELDS}
        row["link"] = tender.get("tender_link")
        row.update(score_tender(tender, profile, today))
        rows.append(row)
    rows.sort(key=_sort_key)
    return rows

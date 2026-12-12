"""
Los datos que pide la pagina, como funciones.

Los usan dos sitios: la API local (app.py) y la exportacion a web estatica
(radar/site.py). Al salir de las mismas funciones, la pagina recibe la misma
forma de datos en local y en la demo en linea.
"""
from dataclasses import asdict

from radar.pipeline_lock import is_pipeline_running
from radar.ingestion.placsp_fetcher import WATERMARK_PREFIX
from radar.processing.database import get_meta, init_database, last_run, meta_with_prefix
from radar.scoring.profiles import load_profiles
from radar.scoring.radar import build_radar, current_day

# Etiquetas posibles de una licitacion en el radar, en el orden en que se cuentan
LABELS = ("fit", "review", "no_fit", "discarded", "pending")


def profiles_payload() -> list[dict]:
    """Perfiles de empresa disponibles, con sus criterios."""
    return [asdict(profile) for profile in load_profiles().values()]


def radar_payload(slug: str) -> dict:
    """
    Licitaciones abiertas con su score para un perfil. El score se calcula
    aqui: no esta guardado. Lanza KeyError si el perfil no existe.
    """
    profile = load_profiles()[slug]
    init_database()
    today = current_day()
    tenders = build_radar(profile, today)
    counts = {"open": len(tenders), **{label: 0 for label in LABELS}}
    for tender in tenders:
        counts[tender["label"]] += 1
    return {"profile": slug, "today": today, "counts": counts, "tenders": tenders}


def status_payload(static: bool = False) -> dict:
    """
    Estado del sistema: si hay una ejecucion en marcha y como fue la ultima.
    static=True es la web estatica: no hay servidor, asi que nunca hay nada en marcha
    y la pagina no ofrece el boton de actualizar.
    """
    init_database()
    # Dia hasta el que estan completos los datos de PLACSP. Sus condiciones de
    # reutilizacion piden decir la fecha de la ultima actualizacion de los datos.
    # Cada fichero oficial guarda el dia de su entrada mas reciente, y vale el mas
    # atrasado: si uno deja de publicar, la fecha del otro esconderia el retraso
    placsp_dates = [moment[:10] for moment in meta_with_prefix(WATERMARK_PREFIX).values()]
    return {
        "running": False if static else is_pipeline_running(),
        "last_run": last_run(),
        "demo_date": get_meta("demo_date"),
        "static": static,
        "placsp_updated": min(placsp_dates) if placsp_dates else None,
    }

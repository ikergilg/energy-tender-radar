"""
Servidor del dashboard: la pagina y la API que la alimenta.
Ejecutar: radar serve

    GET  /                  la pagina
    GET  /api/profiles      perfiles de empresa disponibles
    GET  /api/radar         licitaciones abiertas con su score para un perfil
    GET  /api/status        estado del sistema
    POST /api/run-pipeline  lanza una actualizacion de datos
"""
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse

from radar.pipeline_lock import is_pipeline_running
from radar.processing.database import get_meta, init_database, last_run
from radar.scoring.profiles import load_profiles
from radar.scoring.radar import build_radar, current_day

app = FastAPI(title="Energy Tender Radar")

# Etiquetas posibles de una licitacion en el radar, en el orden en que se cuentan
LABELS = ("fit", "review", "no_fit", "discarded", "pending")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/profiles")
def get_profiles():
    """Perfiles de empresa disponibles, con sus criterios."""
    return [asdict(profile) for profile in load_profiles().values()]


@app.get("/api/radar")
def get_radar(profile: str = Query(None)):
    """
    Licitaciones abiertas con su score para un perfil. Sin perfil, usa el primero.
    El score se calcula en esta llamada: no esta guardado.
    """
    init_database()
    profiles = load_profiles()
    slug = profile or next(iter(profiles))
    if slug not in profiles:
        raise HTTPException(status_code=404, detail=f"Perfil desconocido: {slug}")

    today = current_day()
    tenders = build_radar(profiles[slug], today)
    counts = {"open": len(tenders), **{label: 0 for label in LABELS}}
    for tender in tenders:
        counts[tender["label"]] += 1
    return {"profile": slug, "today": today, "counts": counts, "tenders": tenders}


@app.get("/api/status")
def get_status():
    """Estado del sistema: si hay una ejecucion en marcha y como fue la ultima."""
    init_database()
    return {
        "running": is_pipeline_running(),
        "last_run": last_run(),
        "demo_date": get_meta("demo_date"),
    }


@app.post("/api/run-pipeline")
def run_pipeline_endpoint():
    # El pipeline tambien se bloquea solo; aqui se comprueba antes para avisar al usuario
    if is_pipeline_running():
        return JSONResponse(content={"status": "running"}, status_code=409)
    try:
        # La misma orden que usa una persona en la terminal: radar run
        subprocess.Popen([sys.executable, "-m", "radar", "run"])
        return JSONResponse(content={"status": "started"})
    except Exception as e:
        return JSONResponse(content={"status": "error", "detail": str(e)}, status_code=500)

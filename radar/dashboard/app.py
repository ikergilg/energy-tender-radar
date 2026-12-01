"""
Servidor del dashboard: la pagina y la API que la alimenta.
Ejecutar: radar serve

    GET  /                        la pagina
    GET  /api/profiles.json       perfiles de empresa disponibles
    GET  /api/radar/<perfil>.json licitaciones abiertas con su score para un perfil
    GET  /api/status.json         estado del sistema
    POST /api/run-pipeline        lanza una actualizacion de datos

Las tres direcciones GET terminan en .json a proposito: la demo en linea no
tiene servidor, y alli son archivos con ese mismo nombre (ver radar/site.py).
La pagina es la misma en los dos sitios.
"""
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from radar.dashboard.payloads import profiles_payload, radar_payload, status_payload
from radar.pipeline_lock import is_pipeline_running

app = FastAPI(title="Energy Tender Radar")


@app.get("/", response_class=HTMLResponse)
def dashboard():
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/profiles.json")
def get_profiles():
    return profiles_payload()


@app.get("/api/radar/{slug}.json")
def get_radar(slug: str):
    try:
        return radar_payload(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Perfil desconocido: {slug}")


@app.get("/api/status.json")
def get_status():
    return status_payload()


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

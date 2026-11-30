"""
Dashboard web profesional para Energy Tenders Intelligence.
Servidor: FastAPI + uvicorn
Ejecutar: radar serve
"""
import json
import sqlite3
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse

from radar.settings import DB_PATH
from radar.processing.database import (
    init_database, query_tenders, count_tenders, filter_options, last_run,
)
from radar.pipeline_lock import is_pipeline_running
from radar.scoring.profiles import load_profiles
from radar.scoring.radar import build_radar

app = FastAPI(title="Energy Tenders Intelligence")

# Etiquetas posibles de una licitacion en el radar, en el orden en que se cuentan
LABELS = ("fit", "review", "no_fit", "discarded", "pending")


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

    today = datetime.now(timezone.utc).date().isoformat()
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
        "demo_date": None,
    }


@app.get("/", response_class=HTMLResponse)
def dashboard():
    html_path = Path(__file__).parent / "index.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/tenders")
def get_tenders(
    country: str = Query(None),
    technology: str = Query(None),
    min_score: int = Query(1),
    limit: int = Query(200),
):
    init_database()
    filters = {
        "country": country if country and country != "all" else None,
        "technology": technology if technology and technology != "all" else None,
        "min_score": min_score,
    }
    results = query_tenders(**filters, limit=limit)
    # Total con los mismos filtros, para que la tabla indique si se ha cortado
    total = count_tenders(**filters)
    return JSONResponse(content=results, headers={"X-Total-Count": str(total)})


@app.get("/api/filters")
def get_filters():
    # Opciones de toda la tabla: no dependen del filtro seleccionado
    init_database()
    return JSONResponse(content=filter_options())


@app.get("/api/stats")
def get_stats():
    init_database()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    total = conn.execute("SELECT COUNT(*) as n FROM tenders").fetchone()["n"]
    analyzed = conn.execute(
        "SELECT COUNT(*) as n FROM tenders WHERE ai_analyzed=1"
    ).fetchone()["n"]
    avg_score = conn.execute(
        "SELECT AVG(ai_strategic_score) as s FROM tenders WHERE ai_analyzed=1"
    ).fetchone()["s"]
    top_country = conn.execute(
        "SELECT country, COUNT(*) as n FROM tenders GROUP BY country ORDER BY n DESC LIMIT 1"
    ).fetchone()
    last_run = conn.execute(
        "SELECT started_at FROM pipeline_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()

    conn.close()
    return JSONResponse(content={
        "total": total,
        "analyzed": analyzed,
        "avg_score": round(avg_score, 1) if avg_score else 0,
        "top_country": dict(top_country) if top_country else {},
        "last_run": last_run["started_at"][:10] if last_run else "—",
    })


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


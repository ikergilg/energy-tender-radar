"""
Dashboard web profesional para Energy Tenders Intelligence.
Servidor: FastAPI + uvicorn
Ejecutar: venv/Scripts/python src/dashboard/app.py
"""
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from config.settings import DB_PATH
from src.processing.database import (
    init_database, query_tenders, count_tenders, filter_options,
)
from src.pipeline_lock import is_pipeline_running

app = FastAPI(title="Energy Tenders Intelligence")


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
        python = str(Path(sys.executable))
        pipeline = str(Path(__file__).resolve().parent.parent.parent / "run_pipeline.py")
        subprocess.Popen([python, pipeline])
        return JSONResponse(content={"status": "started"})
    except Exception as e:
        return JSONResponse(content={"status": "error", "detail": str(e)}, status_code=500)


if __name__ == "__main__":
    init_database()
    uvicorn.run(app, host="127.0.0.1", port=8501, reload=False)

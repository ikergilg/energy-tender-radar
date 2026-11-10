# AI Energy Tenders Pipeline

Pipeline automatizado de inteligencia sobre licitaciones
energeticas europeas.

## Inicio rapido
1. Descargar, limpiar, analizar y guardar: `venv\Scripts\python run_pipeline.py`
2. Ver el dashboard: doble clic en `start_pipeline.bat` (solo arranca el
   dashboard en http://localhost:8501; el boton "Actualizar datos" lanza
   el pipeline desde ahi)

## Stack tecnico
- Python 3.15
- TED Europa API (fuente de datos oficial UE)
- Groq API, modelo configurable con GROQ_MODEL en .env (analisis IA)
- SQLite (base de datos)
- FastAPI + uvicorn (dashboard web, http://localhost:8501)
- CSV para Power BI (exportacion)

## Estructura
- src/ingestion/    — descarga de datos TED
- src/processing/   — limpieza y base de datos
- src/ai_layer/     — analisis con IA y validacion de la respuesta
- src/dashboard/    — dashboard web con FastAPI (API + pagina HTML)
- export_powerbi.py — exporta la base de datos a CSV para Power BI
- sql/consultas.sql — consultas de analisis sobre la base de datos
- tests/            — 142 tests automatizados

## Flujo de datos
1. `run_pipeline.py` descarga de TED, limpia, analiza con IA y guarda en `pipeline.db`
2. `src/dashboard/app.py` sirve el dashboard (FastAPI) leyendo `pipeline.db`
3. `export_powerbi.py` genera `data/export/licitaciones_powerbi.csv`

## Exportar a Power BI
    venv\Scripts\python export_powerbi.py

En Power BI: Obtener datos > Texto o CSV > `data/export/licitaciones_powerbi.csv`.
El presupuesto va en la moneda de cada licitacion (columna `moneda`):
filtra o agrupa por moneda antes de sumar.

## Ejecucion de tests
    venv\Scripts\python -m pytest tests/ -v

Consulta docs/GUIA_USO.md para instrucciones completas.

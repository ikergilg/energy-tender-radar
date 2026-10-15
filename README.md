# AI Energy Tenders Pipeline

Pipeline automatizado de inteligencia sobre licitaciones
energeticas europeas.

## Inicio rapido
Doble clic en `start_pipeline.bat`

## Stack tecnico
- Python 3.14
- TED Europa API (fuente de datos oficial UE)
- Groq API, modelo configurable con GROQ_MODEL en .env (analisis IA)
- SQLite (base de datos)
- Streamlit (dashboard)

## Estructura
- src/ingestion/    — descarga de datos TED
- src/processing/   — limpieza y base de datos
- src/ai_layer/     — analisis con IA
- src/dashboard/    — interfaz visual
- tests/            — 32 tests automatizados

## Ejecucion de tests
    venv\Scripts\python -m pytest tests/ -v

Consulta docs/GUIA_USO.md para instrucciones completas.

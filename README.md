# Energy Tender Radar

Pipeline de datos sobre licitaciones públicas de energía de la Unión Europea.
Descarga los avisos de TED, los limpia, los analiza con un modelo de IA y los
muestra en un dashboard.

> El proyecto está en rediseño. El diseño y las fases están en
> `docs/superpowers/specs/`. Las decisiones técnicas, con su motivo, están en
> `docs/decisiones.md`.

## Inicio rápido

Con Python 3.11 o posterior:

    pip install -e .
    radar run        # descarga, limpia, analiza y guarda
    radar serve      # dashboard en http://localhost:8501
    radar export     # CSV para Power BI

Sin instalar Python, con Docker:

    docker compose up

Cada orden acepta `--help`.

## Configuración

- **Clave de IA.** Crea un archivo `.env` con `GROQ_API_KEY=...`. Sin clave, el
  pipeline descarga y guarda las licitaciones, pero no las analiza.
- **Modelo.** `GROQ_MODEL` en `.env`. Por defecto, `openai/gpt-oss-120b`.
- **Carpeta de datos.** La base de datos, los datos y los logs se guardan en la
  carpeta desde la que ejecutas la orden. Para elegir otra, define `RADAR_HOME`.

## Cómo funciona

1. `radar run` descarga de TED, limpia, analiza con IA y guarda en `pipeline.db`.
2. `radar serve` sirve el dashboard, que lee `pipeline.db`.
3. `radar export` escribe `data/export/licitaciones_powerbi.csv`.

| Carpeta | Contenido |
| --- | --- |
| `radar/ingestion/` | Descarga de TED, con reintentos |
| `radar/processing/` | Limpieza, control de calidad y base de datos SQLite |
| `radar/ai_layer/` | Análisis con IA y validación de la respuesta |
| `radar/dashboard/` | API con FastAPI y página web |
| `radar/cli.py` | La orden `radar` |
| `sql/consultas.sql` | Consultas de análisis sobre la base de datos |
| `tests/` | Tests automáticos. No llaman a TED ni a la IA |

## Tests

    pip install -e ".[dev]"
    pytest

## Datos

Fuente: TED (Tenders Electronic Daily), https://ted.europa.eu. Diario oficial
de licitaciones de la Unión Europea.

En el CSV, el presupuesto va en la moneda de cada licitación (columna
`moneda`). Filtra o agrupa por moneda antes de sumar.

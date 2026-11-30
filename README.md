# Energy Tender Radar

Pipeline de datos sobre licitaciones públicas de energía de la Unión Europea.
Descarga de TED las licitaciones con el plazo abierto, las limpia, calcula su
importe en euros y extrae con IA hechos de listas cerradas: qué tecnología es y
qué se compra.

> El proyecto está en rediseño. El diseño y las fases están en
> `docs/superpowers/specs/`. Las decisiones técnicas, con su motivo, están en
> `docs/decisiones.md`.

## Inicio rápido

Con Python 3.11 o posterior:

    pip install -e .
    radar run        # descarga, limpia, guarda y extrae hechos con IA
    radar serve      # dashboard en http://localhost:8501
    radar export     # CSV para Power BI

Sin instalar Python, con Docker:

    docker compose up

Cada orden acepta `--help`.

## Configuración

- **Clave de IA.** Crea un archivo `.env` con `GROQ_API_KEY=...`. Sin clave, el
  pipeline descarga y guarda las licitaciones, pero no extrae hechos.
- **Modelo.** `GROQ_MODEL` en `.env`. Por defecto, `openai/gpt-oss-120b`.
- **Carpeta de datos.** La base de datos, los datos y los logs se guardan en la
  carpeta desde la que ejecutas la orden. Para elegir otra, define `RADAR_HOME`.

## Cómo funciona

1. `radar run` descarga de TED las licitaciones abiertas, las limpia y las guarda
   en `pipeline.db`. Después envía a la IA las que aún no tienen hechos
   extraídos, por orden de prioridad.
2. `radar serve` sirve el dashboard, que lee `pipeline.db`.
3. `radar export` escribe `data/export/licitaciones_powerbi.csv`.

| Carpeta | Contenido |
| --- | --- |
| `radar/ingestion/` | Descarga de TED, con reintentos |
| `radar/processing/` | Limpieza, control de calidad, euros y base de datos SQLite |
| `radar/ai_layer/` | Orden de prioridad, extracción con IA y validación |
| `radar/dashboard/` | API con FastAPI y página web |
| `radar/cli.py` | La orden `radar` |
| `sql/consultas.sql` | Consultas de análisis sobre la base de datos |
| `tests/` | Tests automáticos. No llaman a TED ni a la IA |

## Perfiles y score

Un perfil describe qué busca una empresa: países, tecnologías, tipo de trabajo
y tamaño de contrato. Hay tres perfiles de ejemplo en
`radar/scoring/bundled_profiles/`. Para añadir uno propio, crea un archivo
`.toml` en la carpeta `profiles/` de tu carpeta de datos.

Cada licitación abierta recibe un score de 0 a 100 para el perfil elegido, con
un motivo por criterio. La misma licitación tiene un score distinto para cada
perfil. La API lo ofrece en dos direcciones:

- `GET /api/profiles`: los perfiles disponibles.
- `GET /api/radar?profile=epc_fotovoltaico`: las licitaciones abiertas con su
  score, su etiqueta y sus motivos.

El dashboard todavía no usa estas direcciones. Lo hará en la fase siguiente.

## Tests

    pip install -e ".[dev]"
    pytest

## Datos

Fuente: TED (Tenders Electronic Daily), https://ted.europa.eu. Diario oficial
de licitaciones de la Unión Europea.

En el CSV, el presupuesto va en la moneda de cada licitación (columna
`moneda`). Filtra o agrupa por moneda antes de sumar.

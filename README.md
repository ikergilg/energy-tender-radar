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
    radar demo       # dashboard en http://localhost:8501, con datos de demostración

Sin instalar Python, con Docker:

    docker compose up

`radar demo` no necesita clave ni descarga: el paquete incluye licitaciones
reales de TED ya extraídas. Para trabajar con datos propios:

    radar run        # descarga, limpia, guarda y extrae hechos con IA
    radar serve      # dashboard con tus datos
    radar export     # CSV para Power BI, con el score de un perfil

![El radar para el perfil de una ingeniería](docs/img/dashboard.jpg)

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
2. `radar serve` sirve el dashboard. El score de cada licitación se calcula al
   leer, para el perfil elegido.
3. `radar export --profile epc_fotovoltaico` escribe
   `data/export/licitaciones_powerbi.csv` con el score de ese perfil.

| Carpeta | Contenido |
| --- | --- |
| `radar/ingestion/` | Descarga de TED, con reintentos |
| `radar/processing/` | Limpieza, control de calidad, euros y base de datos SQLite |
| `radar/ai_layer/` | Orden de prioridad, extracción con IA y validación |
| `radar/scoring/` | Perfiles de empresa, score y lectura del radar |
| `radar/dashboard/` | API con FastAPI y página web, sin librerías |
| `radar/evaluation/` | Muestra, regla CPV de referencia y métricas |
| `radar/demo.py` | Datos de demostración |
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

El dashboard usa estas dos direcciones. Al cambiar de perfil, la lista se
reordena sin volver a llamar a la IA.

## Evaluación

El sistema se mide contra etiquetas puestas a mano, y contra una regla sin IA
que solo mira el código CPV:

    radar label-sheet   # elige la muestra y escribe evaluation/etiquetas.csv
    radar evaluate      # compara la hoja rellenada y escribe evaluation/resultados.md

Cómo se etiqueta y cómo se eligió la muestra: [evaluation/LEEME.md](evaluation/LEEME.md).

## Tests

    pip install -e ".[dev]"
    pytest

## Datos

Fuente: TED (Tenders Electronic Daily), https://ted.europa.eu. Diario oficial
de licitaciones de la Unión Europea.

En el CSV, el presupuesto va en la moneda de cada licitación (columna
`moneda`). Filtra o agrupa por moneda antes de sumar.

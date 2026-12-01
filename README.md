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
| `radar/site.py` | Exportación a web estática |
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

- `GET /api/profiles.json`: los perfiles disponibles.
- `GET /api/radar/epc_fotovoltaico.json`: las licitaciones abiertas con su
  score, su etiqueta y sus motivos.

El dashboard usa estas dos direcciones. Al cambiar de perfil, la lista se
reordena sin volver a llamar a la IA.

## Demo en línea

El radar también se publica como web estática, sin servidor:

    radar site       # escribe la página y un JSON por perfil en site/

Una tarea diaria de GitHub Actions (`.github/workflows/demo.yml`) ejecuta el
pipeline, exporta la web y la publica en la rama `gh-pages`. El estado entre
ejecuciones viaja en esa misma rama. La tarea solo corre cuando el
repositorio es público, y necesita el secreto `GROQ_API_KEY`.

## Evaluación

¿Cuántas veces acierta la IA? Se mide con 60 licitaciones y unas respuestas de
referencia. Al lado va una regla sin IA, que solo mira el código CPV: si
acertara lo mismo, la IA sobraría.

| Medida | IA | Regla CPV |
| --- | --- | --- |
| Tecnología correcta | 92 % (55 de 60) | 74 % (42 de 60) |
| Alcance correcto | 93 % (54 de 60) | 82 % (46 de 60) |
| "Encaja" con el EPC: precisión | 60 % (3 de 5) | 25 % (1 de 4) |
| "Encaja" con el EPC: cobertura | 75 % (3 de 4) | 25 % (1 de 4) |

Precisión: de lo que el radar marca, cuánto es bueno. Cobertura: de lo bueno,
cuánto marca el radar.

Lo que dice la tabla:

- La IA lee mejor que el código CPV. La diferencia es grande en tecnología.
- **Donde la IA no aporta, se dice.** Para la comercializadora, la regla CPV
  marca casi lo mismo que la IA: comprar electricidad o gas tiene un código
  CPV claro. Para el EPC y la ingeniería no: de lo que marca la regla CPV,
  3 de cada 4 o más son falsas alarmas.
- El radar todavía da falsas alarmas: 2 de las 5 licitaciones que marca como
  "encaja" para el EPC no lo son.

Fallos encontrados, pendientes para la siguiente versión del prompt:

1. "Suministro e instalación" sale como suministro de equipos. Es una obra.
2. Aceites y lubricantes salen como combustible.
3. Las subastas de ayudas a productores solares salen como obra fotovoltaica.
   Los hechos son correctos, pero un EPC no puede ofertar ahí. El score no
   distingue quién es el cliente.

**Límites.** La referencia la puso un segundo modelo, más capaz, que no veía
las respuestas del radar. No la puso una persona, y nadie con experiencia en
licitaciones la ha revisado. La tabla mide el acuerdo con ese modelo, no la
verdad. Son 60 casos, y solo 4 encajan con el EPC: un caso cambia mucho esos
porcentajes.

El método completo, la muestra y cada etiqueta: [evaluation/LEEME.md](evaluation/LEEME.md).
La tabla completa: [evaluation/resultados.md](evaluation/resultados.md).

    radar label-sheet   # elige la muestra y escribe evaluation/etiquetas.csv
    radar evaluate      # compara la hoja con el radar y escribe evaluation/resultados.md

## Tests

    pip install -e ".[dev]"
    pytest

## Datos

Fuente: TED (Tenders Electronic Daily), https://ted.europa.eu. Diario oficial
de licitaciones de la Unión Europea.

En el CSV, el presupuesto va en la moneda de cada licitación (columna
`moneda`). Filtra o agrupa por moneda antes de sumar.

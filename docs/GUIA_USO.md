# Guía de uso

## Qué hace este proyecto

Descarga las licitaciones de energía publicadas en TED en los últimos 90 días,
las analiza con IA y las muestra en un dashboard.

## Instalación

Necesitas Python 3.11 o posterior. En la carpeta del proyecto:

    pip install -e .

La instalación crea la orden `radar`.

## Uso diario

1. Ejecuta `radar serve` y abre http://localhost:8501.
2. Pulsa "Actualizar datos". El botón lanza `radar run`, que:
   1. Descarga las licitaciones nuevas de TED.
   2. Limpia los datos y comprueba su calidad.
   3. Analiza con IA las que aún no tienen análisis.
   4. Guarda en la base de datos.

Si ya hay una ejecución en marcha, no se lanza otra.

## Órdenes

| Orden | Qué hace |
| --- | --- |
| `radar run` | Ejecuta el pipeline completo. |
| `radar run --pages 2 --max-ai 20` | Menos páginas de TED (100 licitaciones cada una) y menos análisis. |
| `radar serve` | Arranca el dashboard. `--port` cambia el puerto. |
| `radar export` | Escribe `data/export/licitaciones_powerbi.csv`. `--out` cambia la ruta. |

`radar run` termina con código 1 si la ejecución falla. Sirve para que una
tarea programada sepa que algo fue mal.

## Con Docker

    docker compose up

Arranca el dashboard en http://localhost:8501. Los datos se guardan en un
volumen de Docker y no se pierden al parar el contenedor. Para ejecutar el
pipeline dentro del contenedor:

    docker compose exec radar radar run

## Estados de una ejecución

| Estado | Significa |
| --- | --- |
| `success` | Todo bien. |
| `partial` | Los datos se guardaron, pero algo no se completó: análisis de IA fallidos o una página de TED sin respuesta. |
| `failed` | Una fase falló y no se guardó nada nuevo. También si más de la mitad de los avisos llegan sin identificador o sin título. |
| `skipped` | Ya había otra ejecución en marcha. |

## Automatización en Windows (no configurada)

Hoy el pipeline solo se ejecuta a mano. Para ejecutarlo cada día:

1. Abre "Programador de tareas".
2. Crea una tarea básica, diaria, a las 07:00.
3. Programa: ruta completa a `venv\Scripts\radar.exe`.
4. Argumentos: `run`.
5. Iniciar en: ruta completa de la carpeta del proyecto.

Con el plan gratuito de Groq caben unos 100 análisis al día. Una ejecución
diaria es suficiente.

## Consultas y exportación

- `sql/consultas.sql` contiene consultas de análisis. Se abren con DB Browser
  for SQLite sobre `pipeline.db`.
- `radar export` genera el CSV para Power BI: Obtener datos > Texto o CSV.

## Fuente de datos y modelo

- TED (Tenders Electronic Daily), https://ted.europa.eu.
- Groq API. El modelo se elige con `GROQ_MODEL` en `.env`.

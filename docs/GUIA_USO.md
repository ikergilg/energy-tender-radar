# Guía de uso

## Qué hace este proyecto

Descarga las licitaciones de energía con el plazo abierto de dos fuentes: TED
(toda la Unión Europea, por encima de los umbrales europeos) y PLACSP (España,
las que no llegan a TED). Calcula su importe en euros, extrae con IA qué
tecnología es y qué se compra, y las muestra en un dashboard.

## Instalación

Necesitas Python 3.11 o posterior. En la carpeta del proyecto:

    pip install -e .

La instalación crea la orden `radar`.

## Probarlo sin clave ni descarga

    radar demo

Arranca el dashboard con licitaciones reales ya extraídas. La pantalla avisa de
que son datos de demostración y de su fecha.

## El dashboard

Tiene seis páginas. Cinco están en el menú de arriba. La del perfil propio se abre desde la portada.

- **Radar.** La portada. Cada punto es una licitación: cuanto más cerca del
  centro, mejor encaja con el perfil. El sector es la tecnología y el tamaño es
  el importe. Elige el perfil de empresa a la izquierda.
- **Tu propio perfil.** Debajo de los perfiles de ejemplo está "Crear mi
  perfil". Elige países, tecnologías, tipos de trabajo e importes, y la página
  recalcula el score en tu navegador, sin IA y sin servidor. El perfil se
  guarda solo en ese navegador. Desde el formulario puedes descargarlo como
  archivo `.toml`: guárdalo en la carpeta `profiles/` de tu carpeta de datos y
  `radar export` también lo usa.
- **Licitaciones.** La lista completa, con filtros por etiqueta, país,
  tecnología y texto. El botón "Exportar CSV" guarda la lista que ves, con sus
  filtros. Las licitaciones con el pliego ya leído llevan la marca "pliego
  leído", y la casilla "Con pliego leído" deja solo esas.
- **Ficha.** Al pulsar un punto o una fila se abre la licitación, con el motivo
  de cada punto del score. La ficha dice de qué fuente viene (TED o PLACSP) y
  el botón lleva a la plataforma de esa fuente. En las licitaciones de PLACSP
  la ficha tiene dos partes más:
  - **Lo que dice el pliego.** Lo que una IA ha leído en el pliego
    administrativo: volumen de negocio exigido, trabajos similares,
    clasificación, visita y otros requisitos. Cada dato lleva la frase del
    pliego, su página y un enlace al documento. Comprueba la frase antes de
    decidir. Si el pliego aún no se ha leído, o es un escaneado, la ficha lo dice.
    También lo dice si el pliego está en una plataforma que el radar no lee,
    como la de Madrid. Si el pliego pide un múltiplo del "valor anual medio", la
    ficha no da una cifra en euros: el anuncio no publica el valor de un año.
    Si la licitación publica el anexo del pliego ("Anexo I", "cuadro de
    características"), la IA lo lee también, y el dato dice "Anexo del pliego"
    y enlaza al anexo. Si el pliego dice que no se exige solvencia, la ficha
    lo enseña como un dato más, con su frase.
  - **Condiciones del pliego.** Datos oficiales que el organismo publica con
    el anuncio, sin IA: criterios de adjudicación y sus pesos, solvencia,
    garantías, duración, lotes y los enlaces a los pliegos.
- **Mercado.** Qué se compra, dónde, cuándo cierra y de qué tamaño. Al pulsar
  una barra se abre la lista con ese filtro.
- **Método.** Cómo funciona el radar, cuánto acierta la IA y qué fallos tiene.

Arriba a la derecha hay dos botones: el idioma (castellano, inglés, catalán) y
el tema claro u oscuro.

## Uso diario

1. Ejecuta `radar serve` y abre http://localhost:8501.
2. Pulsa "Actualizar datos". El botón lanza `radar run`, que:
   1. Descarga las licitaciones con el plazo abierto: de TED, todas; de
      PLACSP, lo publicado desde la última descarga.
   2. Limpia los datos, comprueba su calidad y calcula el importe en euros.
   3. Guarda en la base de datos, cierra las licitaciones de PLACSP que ya no
      están en plazo y oculta las que están también en TED.
   4. Lee con IA unos pocos pliegos (5 por defecto). Una licitación de TED
      tiene pliego si su gemela de PLACSP lo publicó. Lee los de las
      licitaciones que encajan con algún perfil, y primero la que cierra antes.
      Los pliegos de la plataforma catalana solo se descargan de 18:00 a 07:00
      (UTC), como pide su `robots.txt`. Fuera de esas horas esperan.
   5. Extrae con IA los hechos de las que aún no los tienen, por orden de
      prioridad y con la cuota repartida por turnos entre las dos fuentes.

La primera descarga de PLACSP lee 30 días: unos 170 ficheros y unos 2 GB. En
una prueba real tardó unos 10 minutos; con el servidor lento, más de una hora.
El radar descarga cuatro ficheros a la vez y para a los 90 minutos con lo que
tenga: lo que falta lo intenta la ejecución siguiente. Las siguientes leen
solo lo nuevo (unos 100 MB por día laborable).

Si ya hay una ejecución en marcha, no se lanza otra.

## Órdenes

| Orden | Qué hace |
| --- | --- |
| `radar run` | Ejecuta el pipeline completo. |
| `radar run --pages 2 --max-ai 20` | Menos páginas de TED (100 licitaciones cada una; por defecto 20) y menos extracciones. |
| `radar run --max-pliegos 10` | Pliegos de PLACSP que lee la IA en esa ejecución (por defecto 5). Un pliego gasta la cuota de unas tres licitaciones. Con `0` no se lee ninguno. |
| `radar run --placsp-days 7` | Días de PLACSP que se leen la primera vez (por defecto 30). Con `0` no se descarga PLACSP. |
| `radar serve` | Arranca el dashboard. `--port` cambia el puerto. |
| `radar demo` | Arranca el dashboard. Si la base está vacía, carga los datos de demostración. |
| `radar export` | Escribe `data/export/licitaciones_powerbi.csv` con el score de un perfil. `--profile` elige el perfil y `--out` la ruta. |
| `radar snapshot` | Guarda la base actual como datos de demostración. Con `--with-pending` guarda también las licitaciones de PLACSP sin extraer y la fecha de su última descarga: es el estado que usa la demo en línea. |
| `radar site` | Exporta el dashboard a una web estática en `site/`: la página y un JSON por perfil. Es lo que publica la demo en línea. |
| `radar restore` | Carga un archivo de `radar snapshot` en una base vacía. Lo usa la tarea diaria para recuperar el estado. |
| `radar label-sheet` | Elige la muestra de evaluación y escribe `evaluation/etiquetas.csv` para rellenar a mano. No sobrescribe una hoja existente sin `--force`. |
| `radar evaluate` | Compara la hoja rellenada con el sistema y escribe `evaluation/resultados.md`. |
| `radar retake --from evaluation/v1 --dir evaluation` | Repite un examen con el prompt actual: las mismas licitaciones, con respuestas nuevas de la IA. Gasta cuota de IA. Si la cuota se acaba, se repite la orden y sigue donde quedó. |

`radar run` termina con código 1 si la ejecución falla. Sirve para que una
tarea programada sepa que algo fue mal.

## Con Docker

    docker compose up

Arranca el dashboard en http://localhost:8501, con los datos de demostración
si la base está vacía. Los datos se guardan en un
volumen de Docker y no se pierden al parar el contenedor. Para ejecutar el
pipeline dentro del contenedor:

    docker compose exec radar radar run

## Estados de una ejecución

| Estado | Significa |
| --- | --- |
| `success` | Todo bien. |
| `partial` | Las licitaciones se guardaron, pero algo no se completó: extracciones fallidas, cuota diaria agotada, falta la clave de IA, una página de TED sin respuesta o un fallo de PLACSP. Si PLACSP falla, la ejecución sigue con TED y la descarga siguiente lo intenta otra vez. |
| `failed` | TED no respondió, o una fase falló y no se guardó nada nuevo. También si más de la mitad de los avisos de TED llegan sin identificador o sin título. |
| `skipped` | Ya había otra ejecución en marcha. |

## Automatización en Windows (no configurada)

Hoy el pipeline solo se ejecuta a mano. Para ejecutarlo cada día:

1. Abre "Programador de tareas".
2. Crea una tarea básica, diaria, a las 07:00.
3. Programa: ruta completa a `venv\Scripts\radar.exe`.
4. Argumentos: `run`.
5. Iniciar en: ruta completa de la carpeta del proyecto.

Con el plan gratuito de Groq caben unas 120 extracciones al día y entran unas
60 licitaciones nuevas (unas 50 de TED y unas 10 de PLACSP). Una ejecución
diaria es suficiente. Lo que no cabe hoy
se extrae en la ejecución siguiente.

## Consultas y exportación

- `sql/consultas.sql` contiene consultas de análisis. Se abren con DB Browser
  for SQLite sobre `pipeline.db`.
- `radar export` genera el CSV para Power BI: Obtener datos > Texto o CSV.

## Fuente de datos y modelo

- TED (Tenders Electronic Daily), https://ted.europa.eu.
- PLACSP (Plataforma de Contratación del Sector Público), ficheros de datos
  abiertos. Origen de los datos: Ministerio de Hacienda. Detalles y medidas en
  `docs/fuente-placsp.md`.
- Groq API. El modelo se elige con `GROQ_MODEL` en `.env`.

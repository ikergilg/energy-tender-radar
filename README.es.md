# Energy Tender Radar

[![tests](https://github.com/ikergilg/energy-tender-radar/actions/workflows/tests.yml/badge.svg)](https://github.com/ikergilg/energy-tender-radar/actions/workflows/tests.yml)
[![Licencia: AGPL v3](https://img.shields.io/badge/Licencia-AGPL_v3-blue.svg)](LICENSE)

**¿Qué licitaciones públicas de energía de la UE merecen una oferta de mi empresa?**

El radar descarga todas las licitaciones de energía abiertas de dos fuentes:
TED, el diario oficial de licitaciones de la Unión Europea, y PLACSP, la
Plataforma de Contratación del Sector Público, para las licitaciones españolas
que no llegan a TED por tamaño. Una IA lee cada una y extrae dos hechos. Después, código normal da a cada licitación un score de 0 a 100 para
un perfil de empresa, con un motivo por cada punto.

En las licitaciones españolas el radar va un paso más allá: [lee el pliego](#leer-el-pliego).
Dice qué solvencia pide, si exige clasificación y si hay visita obligatoria,
y enseña al lado la frase del pliego y su página.

**Demo en línea:** https://ikergilg.github.io/energy-tender-radar/ (se actualiza cada día)
· [English version](README.md)

![El radar para un EPC fotovoltaico: cada punto es una licitación, y cuanto más cerca del centro, mejor encaja](docs/img/dashboard-es.jpg)

## La idea: la IA extrae, el código decide

Preguntar a un modelo de lenguaje "¿es buena esta licitación, del 1 al 5?" da
un número que nadie puede comprobar. Este proyecto parte el trabajo en dos:

1. **La IA extrae hechos de listas cerradas.** Qué tecnología es (11 valores)
   y qué se compra (6 valores). Un hecho es correcto o no lo es, así que se
   puede medir.
2. **El código calcula el score.** Una función pura suma puntos fijos por
   criterio. Cada punto tiene un motivo visible y un test.

Cambiar de perfil de empresa reordena todas las licitaciones sin volver a
llamar a la IA.

```mermaid
flowchart LR
    TED[API de TED<br/>UE, sobre los umbrales] --> CLEAN[Limpieza<br/>control de calidad<br/>importes en EUR]
    PLACSP[Datos abiertos de PLACSP<br/>España, bajo los umbrales] --> CLEAN
    CLEAN --> DB[(SQLite)]
    DB --> LLM[La IA extrae<br/>tecnología y alcance]
    LLM --> DB
    PLACSP -. enlace al pliego .-> PDF[Pliego en PDF]
    PDF --> READ[La IA lee los párrafos<br/>de solvencia]
    READ --> CHECK[El código comprueba<br/>cada cita en el PDF]
    CHECK --> DB
    DB --> SCORE[Score 0-100<br/>por perfil de empresa]
    SCORE --> WEB[Dashboard<br/>local o web estática]
    SCORE --> CSV[CSV para Power BI]
```

## Inicio rápido

Con Python 3.11 o posterior:

    pip install -e .
    radar demo       # dashboard en http://localhost:8501, con datos de demostración

Sin instalar Python, con Docker:

    docker compose up

`radar demo` no necesita clave ni descarga: el paquete incluye licitaciones
reales ya extraídas. Para trabajar con datos propios:

    radar run        # descarga, limpia, guarda, lee pliegos y extrae hechos con IA
    radar serve      # dashboard con tus datos
    radar export     # CSV para Power BI, con el score de un perfil

Cada orden acepta `--help`. La guía completa está en [docs/GUIA_USO.md](docs/GUIA_USO.md).

El primer `radar run` lee los últimos 30 días de PLACSP: unos 170 ficheros y
unos 2 GB. El tiempo depende del servidor: unos 10 minutos un día rápido y más
de una hora un día lento. El radar descarga cuatro ficheros a la vez y para a
los 90 minutos con lo que tenga. Después solo lee lo nuevo, unos 100 MB por
día laborable. `radar run --placsp-days 0` no descarga PLACSP.

### Configuración

- **Clave de IA.** Crea un archivo `.env` con `GROQ_API_KEY=...`. Sin clave, el
  pipeline descarga y guarda las licitaciones, pero no extrae hechos.
- **Modelo.** `GROQ_MODEL` en `.env`. Por defecto, `openai/gpt-oss-120b`.
- **Carpeta de datos.** La base de datos, los datos y los logs se guardan en la
  carpeta desde la que ejecutas la orden. Para elegir otra, define `RADAR_HOME`.

## Perfiles y score

Un perfil describe qué busca una empresa: países, tecnologías, tipo de trabajo
y tamaño de contrato. Hay tres perfiles de ejemplo en
`radar/scoring/bundled_profiles/`. Para añadir uno propio, crea un archivo
`.toml` en la carpeta `profiles/` de tu carpeta de datos.

| Criterio | Puntos |
| --- | --- |
| La tecnología es una de las del perfil | 35 |
| El tipo de trabajo es uno de los del perfil | 25 |
| País principal (país secundario: 10) | 20 |
| Importe dentro del rango del perfil (importe desconocido: 7) | 15 |
| Importe muy fuera del rango: menos de la mitad del mínimo o más del doble del máximo | -20 |
| Quedan días suficientes para preparar la oferta | 5 |

Con 70 o más, la licitación **encaja**. De 40 a 69 hay que **revisarla**. Una
licitación con el importe muy fuera del rango nunca encaja: sin el importe
suma 85 como mucho, y pierde 20. Una
licitación se descarta, con su motivo, si el plazo ha vencido, el país está
fuera del perfil o el tipo de trabajo es uno que la empresa no hace.

Los pesos son una propuesta inicial, no una verdad medida. Están en un solo
sitio (`radar/scoring/score.py`) para poder cambiarlos y probarlos.

### Tu propio perfil, en el navegador

La demo no se queda en los tres ejemplos. Pulsa **Crear mi perfil**, elige tus
países, tecnologías, tipos de trabajo y tamaño de contrato, y la página ordena
todas las licitaciones para tu empresa.

- El score se calcula en tu navegador. Sin servidor, sin llamar a la IA y sin
  clave.
- El perfil se guarda solo en tu navegador. No se envía a ningún sitio.
- Puedes copiar un enlace que lleva el perfil, descargarlo como archivo
  `.toml` para tu propia instalación y exportar la lista filtrada a CSV.

Esto funciona por la separación de arriba: la IA lee cada licitación una vez,
para todos, y el score es una cuenta barata que se repite para cualquier
empresa. La página repite el cálculo del score en JavaScript, y un test
ejecuta las dos versiones con más de 4.000 casos por perfil y falla si un
resultado no coincide.

Límites: los hechos los pone la IA, así que un hecho mal leído da un score
malo a todos. La IA lee primero las licitaciones de los países de los perfiles
de ejemplo, y en otros países puede haber licitaciones "pendientes". Las
listas son cerradas: una empresa de fuera de estas 11 tecnologías no se
describe bien.

## Leer el pliego

Las etiquetas dicen de qué va una licitación. Lo que decide si una empresa se
puede presentar está en el pliego: de 30 a 80 páginas en PDF. En las
licitaciones de PLACSP, la ficha enseña dos cosas más.

**Condiciones del pliego, sin IA.** PLACSP publica con cada anuncio los datos
que el organismo escribió en el formulario: criterios de adjudicación y sus
pesos, solvencia, garantías, duración, lotes y los enlaces a los pliegos. El
radar los guarda tal cual. Son campos con nombre: no hay nada que interpretar.

**Lo que dice el pliego, leído por IA y comprobado por código.** Cada día el
radar descarga unos pocos pliegos administrativos. Muchos pliegos son un modelo
general y dejan las cifras del contrato en un anexo ("Anexo I", "cuadro de
características"). Si la licitación publica ese anexo, el radar lo lee también.
Una IA busca seis cosas: el volumen anual de negocio exigido, los trabajos
similares exigidos, si el pliego dice que no se exige solvencia, la
clasificación de contratista, la visita a las instalaciones y otros requisitos
concretos (un seguro, una norma ISO, una habilitación de empresa instaladora).

![Ficha de una licitación real: el volumen de negocio exigido, la clasificación y la habilitación de instalador, cada dato con su frase, su página y el enlace al pliego](docs/img/pliego-es.jpg)

La regla es la del resto del proyecto, aplicada a un texto largo: la IA
propone y el código comprueba.

1. El código elige los párrafos de solvencia, clasificación y visita. La IA no
   ve el resto del documento: un pliego entero no cabe en la cuota gratuita.
2. La IA devuelve cada dato con la frase del documento que lo dice.
3. El código busca esa frase en el PDF. Un dato se guarda solo si la frase
   está en el documento, habla de ese dato y lleva escrita la cifra. Lo demás
   se tira y se cuenta.
4. La ficha enseña el dato con la frase tal como está en el documento, su
   página y un enlace al PDF. Comprobarlo cuesta un minuto.

El código tira también lo que parece un dato y no lo es:

- **Un formulario sin responder.** "La visita es obligatoria: NO SÍ" no dice
  qué casilla está marcada. "Seguro por importe mínimo de ______ €" es una
  opción del modelo que el organismo no rellenó.
- **Una frase general de la ley.** "La habilitación que, en su caso, sea
  exigible" vale para cualquier contrato y no dice nada de este.
- **"No se exige solvencia" en un contrato grande.** La ley solo lo permite
  por debajo de 80.000 € de valor estimado en obras (Ley 9/2017, art. 159.6,
  texto consolidado del BOE). Con más importe, la frase es del modelo.

La IA no calcula. Si el pliego pide "una vez y media el valor estimado", la
multiplicación la hace el código con el importe oficial, y la ficha la marca
con "≈".

Un dato inventado no llega a la página: como mucho, falta.

### Prueba con pliegos reales

El 3 de diciembre de 2026 el radar leyó los pliegos de las cinco licitaciones
de energía abiertas de PLACSP que mejor encajaban con los perfiles de ejemplo.
Después se comprobó a mano cada dato contra su frase y su documento.

| | Primera lectura | Con las reglas de hoy |
|---|---|---|
| Datos enseñados | 12 | 9 |
| Correctos | 7 | 8 |
| Sin poder confirmar | 1 | 1 |
| Incorrectos | 2 | 0 |
| Relleno (frases generales) | 2 | 0 |
| Pliegos con algún dato | 4 de 5 | 5 de 5 |
| Datos que dio la IA y el código tiró | 4 | 10 |

Lo que enseñó la primera lectura, y lo que se cambió:

- Un dato incorrecto era una visita "obligatoria" leída en un formulario de
  casillas. Ahora esa cita no vale.
- El otro era un "compromiso de adscribir medios". En el pliego, la frase
  siguiente decía que no se establece ninguno. Ahora esa frase no cuenta.
- El relleno eran frases generales de la ley. Ahora "otro requisito" tiene que
  nombrar algo concreto.
- Dos pliegos dejaban las cifras en un anexo aparte. Ahora el anexo se lee: de
  ahí salen el volumen de negocio y las habilitaciones de la imagen.
- Un pliego de una instalación fotovoltaica de 78.000 € decía "No se exige
  solvencia". El radar no sabía decirlo. Ahora lo dice, con su frase.

El dato sin confirmar es una norma ISO 14001. La frase está en el pliego, pero
está en una lista de opciones, y el texto del PDF no dice si está marcada.

Esta prueba es pequeña y tiene límites claros: son cinco pliegos de un solo
día, y quien comprobó los datos es quien hizo el programa, no una persona
experta en contratación. No mide los datos que faltan. No es un examen como
los de la sección siguiente.

Límites de la lectura:

- **Solo PLACSP.** TED no publica el documento junto al anuncio. El fichero de
  plataformas autonómicas agregadas trae menos datos: sus licitaciones salen
  con menos condiciones o sin ellas.
- **Pocos pliegos al día.** Con la cuota gratuita se leen 5 por ejecución,
  primero los de las licitaciones que mejor encajan con algún perfil de
  ejemplo. La ficha dice si un pliego aún no se ha leído.
- **Un dato puede faltar.** La comprobación tira lo dudoso, y un requisito
  escrito en un apartado sin las palabras que se buscan no se encuentra.
  Nadie ha medido aún cuántos faltan.
- **La IA no contesta siempre igual.** Con el mismo pliego, una lectura dio el
  importe de obras similares y otra no. Lo que se enseña pasa siempre la misma
  comprobación.
- **Una casilla marcada con un dibujo no se ve.** El texto de un PDF no trae
  la marca. El código tira los formularios que reconoce, pero no todos.
- **El anexo se reconoce por su nombre.** Si el documento con las cifras se
  llama de otra forma, no se lee. De 38 licitaciones con pliego, 3 tenían un
  anexo con un nombre reconocible.
- **La cita prueba que la frase está en el documento, no que la IA la haya
  entendido.** Por eso la frase va siempre al lado del dato.
- **Los pliegos escaneados no se pueden leer.** La ficha lo dice.
- **Una lectura por licitación.** En una licitación por lotes, la solvencia
  puede cambiar en cada lote.
- **El formulario no es el pliego.** Las condiciones oficiales son lo que el
  organismo escribió en el anuncio. El documento que obliga es el pliego. En
  la prueba, un anuncio describía la solvencia y su pliego decía que no se exige.

## Evaluación

¿Cuántas veces acierta la IA? Se mide con unas respuestas de referencia. Al
lado van dos reglas sin IA. Una solo mira el código CPV. La otra busca
palabras en el título y en la descripción, en cuatro idiomas. Si acertaran lo
mismo, la IA sobraría.

Hay dos exámenes, de 60 licitaciones cada uno.

### Examen 2: licitaciones que el prompt no ha visto

El prompt v2 se ajustó con las licitaciones del examen 1, así que esa cifra
era optimista. El examen 2 usa otras 60 licitaciones: 40 de TED y 20 de
PLACSP, la fuente española. Ninguna se usó para escribir el prompt.

| Medida | IA, prompt v2 | Regla CPV | Regla de palabras |
| --- | --- | --- | --- |
| Tecnología correcta | 97 % (58 de 60) | 77 % (44 de 60) | 86 % (51 de 60) |
| Alcance correcto | 98 % (59 de 60) | 84 % (50 de 60) | 93 % (55 de 60) |

La IA, por fuente de datos:

| Fuente | Tecnología correcta | Alcance correcto |
| --- | --- | --- |
| TED | 97 % (39 de 40) | 97 % (39 de 40) |
| PLACSP | 97 % (19 de 20) | 100 % (20 de 20) |

Lo que dice el examen 2:

- **La IA gana a una búsqueda por palabras, pero por menos que al código
  CPV.** La regla de palabras falla en 12 de las 60 licitaciones; la IA, en
  3. La regla no acierta ninguna que la IA falle. En las decisiones la
  diferencia es menor: para la comercializadora y para el EPC, la regla de
  palabras da las mismas etiquetas "encaja" que la IA. Para la ingeniería
  pierde 3 de 12 oportunidades. De los 12 fallos, 4 son títulos en catalán:
  la regla se escribió en español, francés, portugués e italiano, y cada
  idioma nuevo pide su lista de palabras. La IA no la necesita. La historia
  completa de esta medida está en `evaluation/LEEME.md`.
- **Los hechos aguantan con licitaciones nuevas.** La IA no lee PLACSP peor
  que TED, aunque PLACSP le da poco más que un título.
- **La etiqueta "encaja" falló para el EPC fotovoltaico, y la causa es el
  score, no la IA.** El radar marcó 5 licitaciones como "encaja". La
  referencia acepta 1. Tres de las cuatro falsas alarmas son instalaciones
  solares pequeñas, de 37.000 a 78.000 EUR, para una empresa que busca
  300.000 EUR o más. El tamaño del contrato vale 15 puntos de 100, y una
  licitación muy por debajo del mínimo llega igual a "encaja". TED nunca lo
  enseñó, porque sus licitaciones son grandes.
- **El score se cambió después del examen.** Un importe muy fuera del rango
  resta ahora 20 puntos, y esa licitación queda como mucho en "a revisar". Con
  la regla nueva, las cuatro falsas alarmas salen de la lista "encaja" del
  EPC. No es una medida nueva: la regla se escribió mirando estos mismos
  casos.
- La IA cometió tres fallos. Unas obras de "energía renovable" en un
  polideportivo salieron como fotovoltaica, y los códigos CPV dicen
  climatización: es la cuarta falsa alarma. El Bio GNC para vehículos salió
  como combustible, y las definiciones dicen gas. Unos suministros para obras
  que un ayuntamiento hace con medios propios salieron como obra.

Límites del examen 2:

- Solo usa licitaciones que la IA ya había leído con el prompt v2: 133 de
  unas 330 abiertas en los cuatro países. La tarea diaria lee primero las más
  nuevas, así que la muestra se inclina hacia las recientes.
- La referencia la puso un segundo modelo, el mismo asistente que escribió el
  prompt. Discrepó del radar en 4 licitaciones, y en 1 cambió su propia
  respuesta después de ver la del radar.
- Solo 1 licitación encaja de verdad. El dato es "1 de 5"; un porcentaje
  sobre eso dice poco.
- En la referencia, una licitación con un importe muy fuera del rango del
  perfil no encaja. Esa regla es de quien etiquetó, y nadie con experiencia
  en licitaciones la ha revisado.

### Examen 1: el prompt v1 contra el prompt v2

El primer examen se hizo dos veces con las mismas 60 licitaciones de TED: con
el prompt v1, y con el prompt v2, que se escribió para corregir los fallos de
v1.

| Medida | IA, prompt v2 | IA, prompt v1 | Regla CPV |
| --- | --- | --- | --- |
| Tecnología correcta | 96 % (58 de 60) | 92 % (55 de 60) | 74 % (42 de 60) |
| Alcance correcto | 96 % (58 de 60) | 93 % (54 de 60) | 82 % (46 de 60) |
| "Encaja" con el EPC: precisión | 100 % (4 de 4) | 60 % (3 de 5) | 25 % (1 de 4) |
| "Encaja" con el EPC: cobertura | 100 % (4 de 4) | 75 % (3 de 4) | 25 % (1 de 4) |

Precisión: de lo que el radar marca, cuánto es bueno. Cobertura: de lo bueno,
cuánto marca el radar.

**La columna de v2 del examen 1 es optimista.** El prompt v2 se escribió
después de ver los fallos de v1 en esa misma muestra, y se ajustó tres veces
contra ella. Dice que los fallos conocidos están corregidos. La cifra de la
que fiarse es la del examen 2.

Lo que dice el examen 1:

- La IA lee mejor que el código CPV. La diferencia es grande en tecnología.
- **Donde la IA no aporta, se dice.** Para la comercializadora, la regla CPV
  marca casi lo mismo que la IA: comprar electricidad o gas tiene un código
  CPV claro. Para el EPC y la ingeniería no.
- Medir encontró problemas reales. Con el prompt v1, 2 de las 5 licitaciones
  marcadas como "encaja" para el EPC eran falsas alarmas.

Lo que cambió el prompt v2, después del examen de v1:

1. "Suministro e instalación" salía como suministro de equipos. La definición
   de `build` dice ahora que un suministro con instalación es una obra.
2. Aceites y lubricantes salían como combustible. Ahora van a `other`.
3. Las subastas de ayudas a productores solares salían como obra fotovoltaica.
   Un EPC no puede ofertar ahí. Hay un valor nuevo de alcance, `support`, y
   los tres perfiles de ejemplo lo descartan.

En el examen 1, v2 todavía comete tres fallos, y dos son nuevos: un lote que
mezcla neumáticos y productos petrolíferos sale como combustible, las tarjetas
de combustible salen como suministro de equipos, y un contrato de alumbrado
público sale como compra de electricidad. Además, v2 pide las respuestas con
temperatura 0 y v1 no: parte de la diferencia entre los dos puede venir de
ahí.

**En los dos exámenes** la referencia la puso un modelo, no una persona. Las
tablas miden el acuerdo con ese modelo, no la verdad.

El método completo, las muestras y cada etiqueta: [evaluation/LEEME.md](evaluation/LEEME.md).
Las tablas completas: [examen 2](evaluation/examen2/resultados.md),
[examen 1 con v2](evaluation/resultados.md) y [examen 1 con v1](evaluation/v1/resultados.md).
Un test falla si estos números dejan de salir de los archivos.

## Demo en línea

El radar también se publica como web estática, sin servidor:

    radar site       # escribe la página y un JSON por perfil en site/

Una tarea diaria de GitHub Actions (`.github/workflows/demo.yml`) ejecuta el
pipeline, exporta la web y la publica en la rama `gh-pages`. El estado entre
ejecuciones viaja en esa misma rama, que se sustituye cada día con un solo
commit. La página es el mismo archivo en local y en línea: pide las mismas
rutas relativas `.json` en los dos sitios.

## Decisiones de diseño

[docs/decisiones.md](docs/decisiones.md) recoge más de 90 decisiones. Cada una tiene
su motivo, la alternativa descartada y cuándo cambiaría. Algunas:

- Hechos de listas cerradas en vez de un score opinado por la IA.
- El score se calcula al leer y no se guarda: nunca queda desfasado.
- El score también se calcula en el navegador para el perfil propio del
  visitante, y un test lo compara con el de Python caso por caso.
- Una sola página sin librerías y sin `innerHTML`: el texto de una licitación
  nunca se ejecuta como código.
- Cada extracción se guarda al producirse: un corte no pierde nada.
- Una fila de PLACSP se oculta como duplicado solo si TED ha dado de verdad la
  misma licitación. Fiarse de la marca "enviada a TED" perdía 2 de 5
  licitaciones reales en una comprobación.
- TED deja abierto un anuncio antiguo aunque otro nuevo lo corrija. El antiguo
  se oculta solo si el propio TED marca el nuevo como corrección.
- Los importes se pasan a euros con los tipos de referencia del BCE.
- Un dato leído en un pliego solo se guarda si su cita está en el documento, y
  la cita que se enseña es la del pliego, no la de la IA.
- El pliego se descarga solo de los servidores de la plataforma, por https y
  con un tope de tamaño. Del PDF solo se saca texto.

## Límites reconocidos

- **Una sola fuente nacional.** TED publica las licitaciones que superan los
  umbrales europeos. Por debajo, el radar solo lee España (PLACSP). Las
  licitaciones pequeñas de otros países siguen sin estar. Los contratos
  menores españoles tampoco: son otro conjunto de datos.
- **Las licitaciones españolas traen poco texto.** PLACSP da el título y los
  nombres de los lotes, sin descripción. El acierto de la IA se midió solo con
  licitaciones de TED; con licitaciones de PLACSP aún no se ha medido.
- **La misma licitación en las dos fuentes.** Una licitación española sobre el
  umbral está en TED y en PLACSP. El radar se queda con la fila de TED y oculta
  la de PLACSP, por el identificador del procedimiento en TED o por título y
  plazo. PLACSP publica uno o dos días antes: durante ese tiempo la licitación
  se ve como fila de PLACSP. Antes de ocultarla, sus condiciones y sus
  documentos pasan a la fila de TED, que así puede tener el pliego leído.
  Las licitaciones ocultadas antes de este cambio no lo tienen.
- **Perfiles de ejemplo.** Los tres perfiles son ilustrativos. Ninguna empresa
  real los ha validado.
- **Cuota gratuita de IA.** Unas 120 extracciones al día con el prompt actual
  (200.000 tokens al día, unos 1.650 por licitación). TED publica unas 47
  licitaciones de energía nuevas cada día laborable, y PLACSP añade unas 10.
  Van primero las licitaciones nuevas de los países de los perfiles, y las dos
  fuentes se turnan: ninguna se queda con toda la cuota. Los 5 pliegos de
  cada día gastan unos 22.000 tokens, lo mismo que unas 13 licitaciones.
- **Evaluación pequeña**, con un modelo como referencia. Ver arriba.

## Estructura

| Carpeta | Contenido |
| --- | --- |
| `radar/ingestion/` | Descargas de TED y de PLACSP, con reintentos y límites de tamaño |
| `radar/processing/` | Limpieza, control de calidad, euros, duplicados entre fuentes y base de datos SQLite |
| `radar/ai_layer/` | Orden de prioridad, extracción con IA y validación |
| `radar/pliegos/` | Descarga del pliego, texto del PDF, lectura con IA y comprobación de cada cita |
| `radar/scoring/` | Perfiles de empresa, score y lectura del radar |
| `radar/dashboard/` | API con FastAPI y una página web sin librerías: radar, lista, ficha, perfil propio, mercado y método |
| `radar/evaluation/` | Muestra, regla CPV de referencia y métricas |
| `radar/site.py` | Exportación a web estática |
| `radar/cli.py` | La orden `radar` |
| `sql/consultas.sql` | Consultas de análisis sobre la base de datos |
| `tests/` | Más de 700 tests automáticos. No salen a la red: una protección bloquea cualquier petición |

## Tests

    pip install -e ".[dev]"
    pytest

Se ejecutan en GitHub Actions, en Linux y Windows, con Python 3.11 y 3.13.

## Fuentes de datos

- TED (Tenders Electronic Daily), https://ted.europa.eu, el diario oficial de
  la contratación pública de la Unión Europea.
- PLACSP (Plataforma de Contratación del Sector Público), ficheros de datos
  abiertos publicados en https://www.hacienda.gob.es (Gobierno Abierto, Datos
  Abiertos). Origen de los datos: Ministerio de Hacienda. Los ficheros se
  reutilizan con las condiciones del aviso legal del Ministerio: se cita la
  fuente, la página enseña la fecha de los datos, y el Ministerio no participa
  en este proyecto ni lo apoya. Lo medido sobre la fuente real está en
  [docs/fuente-placsp.md](docs/fuente-placsp.md).

En el CSV de `radar export`, el presupuesto va en la moneda de cada licitación
(columna `moneda`). Filtra o agrupa por moneda antes de sumar.

## Cómo se hizo

Lo ha construido Iker Gil, ingeniero de la energía, con ayuda de IA (Claude
Code) para el código y los documentos. Cada decisión está escrita con su
motivo, para poder explicarla y discutirla.

## Licencia

[AGPL-3.0](LICENSE). Puedes usar, estudiar y cambiar este código. Si ofreces
como servicio una versión modificada, debes publicar tus cambios.

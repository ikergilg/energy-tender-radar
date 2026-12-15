# La fuente PLACSP: qué es, qué se midió y qué no se pudo confirmar

Investigación hecha el 2026-12-02 con las páginas oficiales y con datos reales
descargados ese día. Las decisiones que salen de aquí están en
[decisiones.md](decisiones.md), de la 68 a la 79.

## Qué es

PLACSP es la Plataforma de Contratación del Sector Público de España. Publica
datos abiertos de todas las licitaciones como ficheros de sindicación ATOM. Los
datos de cada licitación van dentro, en el formato CODICE.

Páginas oficiales consultadas:

- Página de datos abiertos de la plataforma:
  https://contrataciondelsectorpublico.gob.es/wps/portal/DatosAbiertos
- Portal de datos abiertos del Ministerio de Hacienda, con los ficheros:
  https://www.hacienda.gob.es/es-ES/GobiernoAbierto/Datos%20Abiertos/Paginas/licitaciones_plataforma_contratacion.aspx
- Especificación del formato (versión 1.10, de 17/09/2024, 250 páginas):
  https://contrataciondelsectorpublico.gob.es/datosabiertos/especificacion-sindicacion.pdf
- Ficha en el catálogo nacional, datos.gob.es: frecuencia diaria, tarifa
  gratuita, y las condiciones de uso apuntan al aviso legal del Ministerio.

## Los ficheros que usa el radar

El Ministerio publica seis conjuntos de datos. El radar lee dos:

| Conjunto | Dirección actual | Clave en el código |
| --- | --- | --- |
| Licitaciones de los perfiles del contratante alojados en la plataforma, sin contratos menores | `https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom` | `perfiles` |
| Licitaciones de las plataformas agregadas (comunidades con plataforma propia), sin contratos menores | `https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1044/PlataformasAgregadasSinMenores.atom` | `agregadas` |

Quedan fuera los contratos menores, los encargos a medios propios, las
consultas preliminares de mercado y la lista de órganos de contratación.

## Formato, según la especificación oficial

- Cada fichero tiene 500 entradas como máximo. El enlace `rel="next"` lleva al
  fichero anterior en el tiempo.
- Las entradas van ordenadas por su fecha `updated`, de la más reciente a la
  más antigua, también de un fichero al siguiente (apartado 3.2).
- La misma licitación sale una vez por cada cambio. Solo cuenta la entrada más
  reciente (apartado 3.3.2).
- Una licitación que deja de estar en la plataforma sale como
  `at:deleted-entry`, con su fecha (apartado 3.1.2).
- El estado va en `ContractFolderStatusCode`: `PRE` anuncio previo, `PUB` en
  plazo, `EV` pendiente de adjudicación, `ADJ` adjudicada, `RES` resuelta,
  `ANUL` anulada.
- `UUID schemeName="TED"` es el identificador del anuncio en TED. Es
  obligatorio desde el 31/01/2024 para todo anuncio publicado en TED.
- `OverThresholdIndicator` dice si el contrato supera el umbral europeo.
- No hay un campo de descripción. El texto disponible es el título (objeto del
  contrato) y los nombres de los lotes.

## Lo medido con datos reales (2026-12-02)

Tamaño y frecuencia:

| Medida | `perfiles` | `agregadas` |
| --- | --- | --- |
| Tamaño de un fichero de 500 entradas | de 14 a 17 MB | de 4 a 5,5 MB |
| Entradas de un lote | lunes 30/11: 3.176, en 7 ficheros, unos 100 MB | lote del 02/12 (día y medio): 1.569, en 4 ficheros, unos 16 MB |
| Hora de publicación del lote diario | sobre las 20:15, hora peninsular | sobre las 03:00 |
| Tiempo de descarga por fichero (02/12; el 04/12 fue diez veces más lento, ver más abajo) | de 3 a 4 segundos | de 1 a 3 segundos |

- El servidor no comprime los ficheros, aunque el cliente lo pida.
- El servidor contesta bien a las peticiones `GET`. Las peticiones `HEAD`
  recibieron un corte de conexión las dos veces que se probaron.
- Los enlaces `next` de dentro de los ficheros apuntan al dominio antiguo
  (`contrataciondelestado.es`). El radar usa siempre el dominio de la página
  oficial y solo toma del enlace el nombre del fichero.

Contenido de un día (`perfiles`, 30/11):

- 88 entradas de 3.176 tienen un CPV de energía (2,8 %).
- De esas 88, 15 están en plazo. El resto son resueltas, adjudicadas o
  pendientes de adjudicación.
- Una entrada de energía pesa 26 KB de mediana. La mayor, 115 KB.

Prueba de `radar run` con la ventana de 30 días (2026-12-02, sin IA):

| Medida | Resultado |
| --- | --- |
| Ficheros leídos | 172 |
| Entradas leídas | 83.558 |
| Tiempo total de `radar run` (TED incluido) | 9 minutos y 27 segundos |
| Tamaño descargado | unos 2 GB. Es una estimación por el tamaño medio de los ficheros: no se midió byte a byte |
| Licitaciones de energía en estado `PUB` y abiertas a cualquier empresa | 230 |
| Ocultas por estar también en TED | 53 (52 por el identificador de TED y 1 por título y plazo) |
| Filas de PLACSP que se quedan | 177 |
| De ellas, con el plazo sin vencer | 104 (el radar ya no enseña las otras 73) |
| Importe mediano | unos 154.000 EUR. 123 de 175 están por debajo de 300.000 EUR |

Antigüedad de las 104 que siguen en plazo, en días desde su publicación: 34 de
0 a 7 días, 36 de 8 a 14, 20 de 15 a 21, 9 de 22 a 30 y 5 de más de 30. La
cola es corta: una ventana de 30 días recoge casi todas, y alguna licitación
con un plazo muy largo puede quedar fuera.

Una segunda ejecución sobre la misma base, minutos después, leyó 2 ficheros y
tardó 7 segundos: la descarga por fechas funciona.

Los cinco casos conocidos salieron como se esperaba: tres ocultos como
duplicados (están en TED) y dos a la vista (TED los tiene, pero la descarga de
TED del radar no los trae).

Duplicados con TED:

- El `UUID schemeName="TED"` de PLACSP es el campo `procedure-identifier` de
  TED. Comprobado con la API de TED en 4 licitaciones de 4.
- La licitación `LIC-13234` tenía la marca de TED en PLACSP el 29/11 y salió en
  TED el 01/12: PLACSP va uno o dos días por delante.
- De 5 licitaciones de energía en plazo que PLACSP marca como enviadas a TED o
  sobre el umbral, 3 estaban en la descarga de TED del radar y 2 no:
  - `831646-2026` (electrificación en un aeropuerto, 5,8 M EUR): en TED no trae
    plazo por lote, y la consulta del radar a TED pide ese plazo.
  - `806741-2026` (alumbrado público, 3,2 M EUR): en TED tiene otros CPV, que
    el filtro de energía no recoge. Además venía del fichero `agregadas`, sin
    marca de TED.
- Por eso la regla final oculta una fila de PLACSP solo si TED nos ha dado la
  misma licitación (decisión 70).

## Condiciones de reutilización

Aviso legal del Ministerio de Hacienda
(https://www.hacienda.gob.es/es-ES/Paginas/AvisoLegal.aspx), apartado
"Condiciones generales para la reutilización de información". Permite la
reutilización con fines comerciales y no comerciales. Condiciones:

- No desnaturalizar el sentido de la información.
- Citar la fuente. El aviso propone: "Origen de los datos: Ministerio de
  Hacienda".
- Mencionar la fecha de la última actualización, si el documento original la
  incluye.
- No indicar ni sugerir que el Ministerio participa, patrocina o apoya la
  reutilización.
- Conservar los metadatos de fecha de actualización y de condiciones de
  reutilización.

El Ministerio no garantiza la continuidad de los ficheros, ni en contenido ni
en forma. El radar cumple las condiciones en el pie de la página y en los
README (decisión 78).

Normas que cita la plataforma: Ley 37/2007, de 16 de noviembre, sobre
reutilización de la información del sector público, y Real Decreto 1495/2011,
de 24 de octubre.

## Condiciones y pliegos: lo medido el 03/12/2026

Muestra: 33 licitaciones abiertas del fichero `perfiles`, leídas el 03/12/2026.
Es una muestra pequeña y de un solo día.

| Dato en el fichero | Licitaciones que lo traen |
|---|---|
| Pliego administrativo (PCAP) con enlace | 33 de 33 (32 en PDF) |
| Criterios de adjudicación | 30 de 33 |
| Pesos de los criterios que suman 100 | 29 de 33 |
| Clasificación de contratista | 2 de 33 |
| Umbral de solvencia como cifra | 3 de unas 17 que describen la solvencia |

Conclusión: el fichero trae casi siempre el documento y los criterios. La
cifra de solvencia casi nunca llega como dato. Está en el pliego. Por eso el
radar lee el pliego con IA y no se queda en el fichero.

Los pliegos administrativos vistos tienen de 28 a 78 páginas y de 19.000 a
52.000 tokens. No caben enteros en una llamada de la cuota gratuita de Groq
(8.000 tokens por minuto). El radar elige los apartados de solvencia,
clasificación y visita, hasta 12.000 caracteres, y manda solo eso.

El fichero `agregadas` (plataformas autonómicas) trae menos campos. Sus
licitaciones salen con menos condiciones, o sin ellas.

El pliego de esas licitaciones está en el servidor de cada comunidad. En la demo
del 14/12/2026 eran 17 de 79. Lo medido el 15/12/2026:

| Plataforma | Pliegos | `robots.txt` | El radar |
|---|---|---|---|
| `contractaciopublica.cat` | 14 | Permite. Pide visitas de 18:00 a 07:00 | Los lee a esas horas (UTC) |
| `contratacion.euskadi.eus` | 2 | Permite esa ruta | Los lee. Tarda más de 50 segundos en contestar |
| `contratos-publicos.comunidad.madrid` | 1 | Prohíbe la carpeta de los pliegos | No los lee |

Los 17 son PDF con texto, de 21 a 168 páginas. Los catalanes están en catalán.

Muchos pliegos son un modelo general y dejan las cifras en un anexo aparte. De
38 licitaciones abiertas con pliego, 3 publicaban un anexo con un nombre
reconocible ("ANEXO I PCAP", "ANEXOS_PCAP"). El radar lee ese anexo detrás del
pliego.

La descarga es lenta desde un ordenador de casa: unos 360 KB por segundo. Diez
ficheros de `perfiles` tardaron entre 3 y 7 minutos. La primera ejecución con
la ventana de 30 días tarda bastante más que las siguientes.

## Velocidad de descarga: lo medido el 04/12/2026

El 02/12 un fichero de 15 MB bajaba en 3 o 4 segundos. El 03/12 y el 04/12 el
mismo servidor fue mucho más lento, y la tarea diaria de la demo lo pagó:

| Ejecución de la tarea diaria (GitHub Actions) | Ficheros de `perfiles` | Tiempo | Resultado |
| --- | --- | --- | --- |
| 03/12, ventana de 30 días | 110 | 40 minutos | acabó, 56 minutos en total |
| 04/12, ventana de 30 días | 110 | 85 minutos | cancelada a los 90 minutos, sin publicar |
| 04/12, cuatro a la vez y tope de 45 minutos | 108 | 45 minutos | tope agotado cerca del final de la ventana; publicó, 63 minutos en total |

Medidas del 04/12 desde un ordenador de casa:

| Medida | Resultado |
| --- | --- |
| Un fichero de 5,3 MB, una conexión | de 31 a 35 segundos: de 150 a 180 kB/s |
| Leer ese fichero una vez descargado | 0,1 segundos |
| El mismo fichero pidiendo compresión | igual: el servidor no comprime |
| Cuatro ficheros distintos a la vez | de 190 a 220 kB/s cada uno: 667 kB/s en total |
| Los primeros 4 KB de un fichero | 0,7 segundos. Ahí está el enlace `next` (byte 1.100 a 1.400) |
| Petición por rangos (`Range`) | el servidor la ignora y envía el fichero entero |
| El conector nuevo, 11 ficheros (159 MB), cuatro a la vez | 249 segundos: 639 kB/s, sin errores |

Lo que se deduce:

- El tiempo es de red. El límite de velocidad es por conexión, no por cliente.
- El enlace `next` está al principio del fichero. Con los primeros bytes se
  sabe qué fichero viene después, sin esperar a descargar el actual.

Por eso el conector descarga hasta cuatro ficheros a la vez y tiene un tope de
tiempo. Si el tope se agota, se queda con lo leído (lo más reciente), lo
anota como error y no guarda la fecha: la descarga siguiente lo intenta otra
vez. Antes, un día lento dejaba la tarea diaria sin acabar y sin publicar.

Desde GitHub Actions la mejora fue menor que desde casa: 25 segundos por
fichero con cuatro a la vez, frente a 46 esa misma mañana con uno. Son 1,9
veces, no 3,5. Con el primer tope, de 45 minutos, la lectura de 30 días no
acababa: `perfiles` se quedó cerca del final y de `agregadas` solo entró
el fichero más reciente. Como la fecha no se guarda, la ejecución siguiente
habría repetido lo mismo. Dos cambios:

- El tope es de 90 minutos. A esa velocidad, la lectura entera se estima en
  unos 55: no está medida.
  La tarea diaria tiene 150.
- `agregadas` se lee primero. Sus ficheros son pequeños: acaba en pocos
  minutos y guarda su fecha aunque el tiempo se agote después en `perfiles`.

Lo que no se sabe:

- Por qué el servidor va más lento desde el 03/12, ni si es pasajero.
- Si la lectura de 30 días acaba dentro de los 90 minutos. Se verá en la
  primera ejecución con este cambio. Después, cada día son unos 10 ficheros.
- El 04/12 la entrada más reciente de `perfiles` era del 30/11 a las 20:07. El
  fichero `agregadas` sí tenía entradas del 03/12. No se sabe por qué
  `perfiles` llevaba esos días sin lote nuevo.

## Diez días sin entradas nuevas en `perfiles`: del 30/11 al 10/12/2026

La tarea diaria de la demo lee cada día el fichero más reciente de cada
fichero oficial. Esto es lo que encontró:

| Tarea diaria | Entrada más reciente de `perfiles` al empezar | Entrada más reciente de `agregadas` al empezar | Ficheros leídos | Tiempo de PLACSP |
| --- | --- | --- | --- | --- |
| 05/12 | sin fecha guardada: ventana de 30 días | sin fecha guardada | 153 | 9 minutos |
| 06/12 | 30/11, 20:07 | 04/12, 12:00 | 2 | menos de 1 minuto |
| 07/12 | 30/11, 20:07 | 06/12, 00:00 | 2 | menos de 1 minuto |
| 08/12 | 30/11, 20:07 | 07/12, 00:00 | 2 | menos de 1 minuto |
| 09/12 | 30/11, 20:07 | 08/12, 00:00 | 2 | 1 minuto |
| 10/12 | 30/11, 20:07 | 09/12, 00:00 | 37 | 28 minutos |
| 11/12 | 10/12, 20:12 | 10/12, 00:06 | 8 | 4 minutos |

- `perfiles` no tuvo ninguna entrada nueva entre el 30/11 a las 20:07 y la
  tarea del 09/12. El 10/12 llegaron de golpe 37 ficheros: 18.096 entradas,
  453 de energía, 61 en plazo. No se sabe la causa. Entre el 05/12 y el 08/12
  hubo dos festivos nacionales, pero el retraso empezó antes.
- `agregadas` tuvo entradas nuevas en cada tarea del 06/12 al 11/12, también
  en los dos festivos (6 y 8 de diciembre).
- Ninguna tarea falló: el radar recuperó los diez días el 10/12. Pero durante
  esos días el pie de la página enseñó la fecha de `agregadas`, la más
  reciente de las dos. Desde la decisión 103 enseña la más antigua, y avisa si
  queda más de tres días atrás.
- La primera lectura de 30 días tardó 9 minutos el 05/12: 3,5 segundos por
  fichero. El 10/12 cada fichero tardó 45 segundos. La velocidad del servidor
  sigue cambiando mucho de un día a otro.
- GitHub lanza la tarea con retraso. Está programada a las 05:17 UTC. Del
  05/12 al 11/12 empezó entre las 14:25 y las 21:59 UTC, cada día más tarde.
  El radar no controla esa hora.

## Lo que no se pudo confirmar

- **El lote del 01/12 de `perfiles`.** El 02/12 a las 20:20 el fichero seguía
  con fecha del 30/11 a las 20:15. La página oficial dice que se actualiza
  cada día. El fichero `agregadas` sí tenía el lote del 02/12. No sé si fue un
  fallo de ese día o si pasa a menudo. El radar lo tolera: baja lo que haya.
- **La descarga desde GitHub Actions.** Todas las pruebas salieron de un
  ordenador en España. No sé si el servidor contesta igual a las máquinas de
  GitHub, ni si limita el número de peticiones. Si no contesta, la tarea
  diaria sigue con TED y termina como `partial`.
- **Los ids de los dos ficheros.** Los números parecen de la misma serie, pero
  no hay prueba de que no se repitan. Por eso cada fichero tiene su prefijo
  (`PLACSP-` y `PLACSP-AG-`).
- **El código de procedimiento 14.** Sale en los datos y no está en la lista
  oficial 2.07. El radar lo trata como un procedimiento abierto.
- **La cobertura real de España.** No he contado qué parte de las
  licitaciones españolas de energía llega a estos dos ficheros. La ley manda
  publicar en la plataforma o en una plataforma autonómica agregada, pero no
  lo he medido.
- **El acierto de la IA con licitaciones de PLACSP.** El examen de 60
  licitaciones es de TED. Con PLACSP la IA recibe menos texto. La prueba con
  IA real del 02/12 no sirvió: la cuota gratuita del día se agotó en la
  segunda licitación, que era la primera de PLACSP. Sí se vio el reparto por
  turnos: primero una de TED y después una de PLACSP.
- **La especificación entera.** Leí los apartados de paginación, entradas
  repetidas, entradas borradas e identificador de TED. El resto de la
  estructura sale de entradas reales y de las listas de códigos oficiales.

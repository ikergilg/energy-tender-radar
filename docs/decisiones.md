# Decisiones técnicas

Cada entrada explica una decisión del proyecto: qué se decidió, por qué, qué
alternativa se descartó y cuándo habría que cambiarla. Este archivo se
actualiza al cerrar cada fase.

## 1. SQLite como base de datos

- **Motivo.** Un solo proceso escribe y hay unas mil filas. No necesita servidor y la base es un archivo.
- **Alternativa descartada.** PostgreSQL.
- **Cuándo cambiaría.** Con varios usuarios que escriben a la vez, o al desplegar en la nube.

## 2. Groq con modelo configurable

- **Motivo.** Tiene plan gratuito. Groq retira modelos con el tiempo, así que el modelo se elige en `.env`.
- **Alternativa descartada.** Un modelo fijo escrito en el código.
- **Cuándo cambiaría.** Si la evaluación demuestra que hace falta un modelo mejor.

## 3. Modo JSON más validación propia

- **Motivo.** El modo JSON garantiza JSON válido. No garantiza JSON útil: el modelo puede omitir un campo o dar un score fuera de rango.
- **Alternativa descartada.** Fiarse de la respuesta del modelo.
- **Cuándo cambiaría.** Nunca. En la fase 1 se amplía con listas cerradas de valores.

## 4. Análisis incremental

- **Motivo.** La cuota diaria de la IA es el límite real. Lo ya analizado no se repite.
- **Alternativa descartada.** Reanalizar todo en cada ejecución.
- **Cuándo cambiaría.** Al cambiar la versión del prompt: entonces sí hay que repetir.

## 5. Una llamada por licitación, en serie

- **Motivo.** Un fallo queda aislado en una licitación. El límite es la cuota por minuto, no la velocidad.
- **Alternativa descartada.** Lotes de varias licitaciones, o llamadas en paralelo.
- **Cuándo cambiaría.** Con un plan de pago sin límite por minuto.

## 6. Bloqueo del sistema operativo sobre un archivo

- **Motivo.** El sistema lo libera solo si el proceso muere. No queda un bloqueo huérfano.
- **Alternativa descartada.** Un archivo "en ejecución" que se crea al empezar y se borra al acabar.
- **Cuándo cambiaría.** Con varios servidores: bloqueo en la base de datos.

## 7. Capas raw y processed en disco

- **Motivo.** Permite depurar y volver a limpiar sin descargar de nuevo.
- **Alternativa descartada.** Guardar solo en la base de datos.
- **Cuándo cambiaría.** Si el volumen hace caro guardar todo.

## 8. Paquete `radar` instalable

- **Motivo.** Se instala igual en cualquier sistema. No hacen falta trucos con las rutas de importación.
- **Alternativa descartada.** Scripts sueltos y `sys.path.insert`.
- **Cuándo cambiaría.** No previsto.

## 9. Una sola orden con subórdenes

- **Motivo.** Hay un solo sitio que aprender. El botón del dashboard usa la misma orden que una persona.
- **Alternativa descartada.** Tres scripts y un `.bat` de Windows.
- **Cuándo cambiaría.** No previsto.

## 10. Carpeta de datos por `RADAR_HOME`

- **Motivo.** El código instalado no sabe dónde están tus datos. Docker necesita elegir la carpeta.
- **Alternativa descartada.** Rutas relativas al archivo de código.
- **Cuándo cambiaría.** No previsto.

## 11. Reintentos con espera creciente (1, 2, 4 segundos)

- **Motivo.** Un fallo de red corto no debe cortar la descarga. La espera creciente no insiste sobre un servidor saturado.
- **Alternativa descartada.** No reintentar, o esperar siempre lo mismo.
- **Cuándo cambiaría.** Si TED envía una cabecera con el tiempo de espera: respetarla.

## 12. No reintentar errores 4xx, salvo el 429

- **Motivo.** La petición está mal formada. Repetirla da el mismo error. El 429 es distinto: significa "demasiadas peticiones" y se arregla esperando.
- **Alternativa descartada.** Reintentar cualquier error.
- **Cuándo cambiaría.** No previsto.

## 13. Una página de TED fallida deja la ejecución en `partial`

- **Motivo.** Se conserva lo descargado, pero el estado dice la verdad: falta algo.
- **Alternativa descartada.** Terminar como `success` con datos incompletos.
- **Cuándo cambiaría.** No previsto.

## 14. Control de calidad que para la ejecución

- **Motivo.** Si TED cambia su formato, la extracción devuelve campos vacíos sin dar error. Es mejor fallar con ruido que guardar basura.
- **Alternativa descartada.** Guardar lo que llegue.
- **Cuándo cambiaría.** Al añadir más campos críticos: entran en el control.

## 15. Escapar todo texto externo en la página

- **Motivo.** Un título puede traer HTML y el navegador lo ejecutaría. Los enlaces solo se aceptan si empiezan por `https://`.
- **Alternativa descartada.** Confiar en TED y en la IA.
- **Cuándo cambiaría.** Nunca.

## 16. Descargar solo licitaciones con el plazo abierto

- **Motivo.** Un contrato adjudicado no es una oportunidad. Antes, la mitad de lo descargado eran resultados. Medido el 2026-11-30: TED tiene 8.977 avisos de energía en 90 días y solo 1.207 son licitaciones abiertas. El filtro va en la consulta a TED, así que se ven todas las abiertas y ninguna adjudicada.
- **Alternativa descartada.** Descargar todo y filtrar después.
- **Cuándo cambiaría.** Si se quiere analizar quién gana los contratos: se añadiría otra descarga para los resultados.

## 17. La IA extrae hechos y el código decide

- **Motivo.** Un hecho es correcto o no lo es, y por eso se puede medir. Un score opinado por un modelo no se puede comprobar.
- **Alternativa descartada.** Pedir a la IA un score del 1 al 5.
- **Cuándo cambiaría.** Nunca.

## 18. Listas cerradas de valores

- **Motivo.** Con texto libre había 20 etiquetas para la misma idea (`Electricity Grid` y `Electrical Grid`). Una lista cerrada se puede filtrar y validar. La validación descarta cualquier valor fuera de la lista.
- **Alternativa descartada.** Texto libre.
- **Cuándo cambiaría.** Al añadir un valor a una lista: sube la versión del prompt.

## 19. La potencia no numérica se deja vacía

- **Motivo.** Si el modelo responde "2 MW" en vez de un número, adivinar la unidad sería inventar un dato. El resto de la extracción se conserva.
- **Alternativa descartada.** Descartar toda la extracción, o interpretar el texto.
- **Cuándo cambiaría.** Si la potencia pasa a ser un criterio del score: se pediría con unidad explícita.

## 20. Tabla `extractions` con modelo y versión de prompt

- **Motivo.** Separa lo que dice TED de lo que dice la IA. Permite repetir la extracción con otro prompt u otro modelo y comparar.
- **Alternativa descartada.** Columnas `ai_*` dentro de `tenders`.
- **Cuándo cambiaría.** No previsto.

## 21. Guardar primero, extraer después

- **Motivo.** La extracción trabaja sobre la base de datos, no sobre la descarga de hoy. Lo que quedó sin extraer otros días se procesa solo. Si la IA falla, las licitaciones ya están guardadas.
- **Alternativa descartada.** Extraer antes de guardar.
- **Cuándo cambiaría.** No previsto.

## 22. Prioridad por reglas antes de la IA

- **Motivo.** La cuota diaria es de unas 100 extracciones y hay más de mil licitaciones abiertas. Primero van los países de interés y las más recientes. Una licitación vencida o adjudicada nunca gasta cuota.
- **Alternativa descartada.** Enviar en el orden de llegada.
- **Cuándo cambiaría.** Con cuota sin límite.

## 23. Importe en euros con tipos de cambio del BCE

- **Motivo.** Importes en monedas distintas no se pueden comparar ni filtrar por tamaño de contrato. El BCE publica tipos de referencia gratis y sin clave.
- **Alternativa descartada.** Guardar solo la moneda original.
- **Cuándo cambiaría.** Si hace falta el tipo de cambio del día de publicación y no el de hoy.

## 24. Copia de los tipos de cambio dentro del paquete

- **Motivo.** Si el BCE no responde, la ejecución no se para. Un tipo de hace unos días es mejor que ningún dato.
- **Alternativa descartada.** Fallar sin red.
- **Cuándo cambiaría.** No previsto.

## 25. La descarga termina en la primera página incompleta

- **Motivo.** TED sigue enviando un token de paginación después de la última página y vuelve a empezar desde el principio. Con el token como única señal, 1.046 licitaciones llegaban como 1.846 avisos. Lo detectó la ejecución real, no los tests.
- **Alternativa descartada.** Parar solo cuando no hay token.
- **Cuándo cambiaría.** Si TED corrige ese comportamiento, la regla sigue siendo válida.

## 26. Perfiles de empresa en archivos TOML

- **Motivo.** Un perfil es configuración, no código: se edita sin tocar el programa. TOML se lee con la librería estándar de Python desde la versión 3.11, sin instalar nada.
- **Alternativa descartada.** YAML, que pide instalar una librería, o perfiles escritos en Python.
- **Cuándo cambiaría.** Si los perfiles los edita un usuario desde la web: irían a la base de datos.

## 27. Un error en el perfil detiene la carga

- **Motivo.** Una errata como `solar_pb` haría que el perfil no encajara con ninguna licitación, sin avisar. El error nombra el archivo y el valor.
- **Alternativa descartada.** Ignorar los valores desconocidos.
- **Cuándo cambiaría.** Nunca.

## 28. El score se calcula al leer

- **Motivo.** Con mil filas tarda milisegundos y nunca queda desfasado. Cambiar de perfil no gasta cuota de IA.
- **Alternativa descartada.** Guardar el score en la base de datos.
- **Cuándo cambiaría.** Con cientos de miles de filas.

## 29. Score por suma de puntos con pesos fijos

- **Motivo.** Cada punto tiene un motivo que se puede enseñar y probar con un test. Los pesos (tecnología 35, alcance 25, país 20, importe 15, plazo 5) son una propuesta inicial, no un valor medido: están en un solo sitio para poder cambiarlos.
- **Alternativa descartada.** Un modelo que aprende los pesos, o un score opinado por la IA.
- **Cuándo cambiaría.** Cuando haya datos de qué licitaciones se ganaron: se podrían ajustar los pesos con ellos.

## 30. Descartes antes de puntuar

- **Motivo.** País fuera del perfil, plazo vencido o tipo de trabajo excluido hacen inútil la licitación. Un 0 con su motivo es más claro que un 35.
- **Alternativa descartada.** Puntuar todo.
- **Cuándo cambiaría.** No previsto.

## 31. Importe desconocido da puntos parciales

- **Motivo.** La mayoría de las licitaciones no informa el importe. Descartarlas escondería oportunidades reales. Reciben 7 puntos de 15.
- **Alternativa descartada.** 0 puntos, o descarte.
- **Cuándo cambiaría.** Si el importe se extrae de los pliegos.

## 32. Sin extracción no hay score

- **Motivo.** Un score sin hechos sería un número inventado. La licitación se muestra como pendiente. Sí se descarta si los datos de TED bastan: plazo vencido o país fuera.
- **Alternativa descartada.** Puntuar solo con el código CPV.
- **Cuándo cambiaría.** La fase 3 mide cuánto aporta la IA frente al código CPV.

## 33. Los motivos viajan como códigos

- **Motivo.** La API devuelve `technology_match` y sus puntos, no una frase. Así la API no depende del idioma y la página traduce cada código.
- **Alternativa descartada.** Frases ya traducidas dentro de la API.
- **Cuándo cambiaría.** No previsto.

## 34. Página sin librerías y sin cargar nada de internet

- **Motivo.** Es una sola página HTML con CSS y JavaScript propios. No hay paso de compilación ni dependencias que mantener, funciona sin conexión y cualquiera puede leer el código entero.
- **Alternativa descartada.** React u otra librería, con su compilación.
- **Cuándo cambiaría.** Si la interfaz crece a varias pantallas con estado compartido.

## 35. La página nunca construye HTML con texto

- **Motivo.** Los títulos vienen de TED y los resúmenes de la IA: podrían traer HTML. La página crea cada elemento con `createElement` y escribe el texto con `textContent`. Un test comprueba que la palabra `innerHTML` no aparece.
- **Alternativa descartada.** Escapar el texto antes de insertarlo con `innerHTML`: funciona, pero basta olvidarlo una vez.
- **Cuándo cambiaría.** Nunca.

## 36. Los textos de la interfaz están en un bloque JSON

- **Motivo.** Los tests leen ese bloque y comprueban que cada código de motivo, tecnología y etiqueta tiene texto en los tres idiomas. Si se añade un motivo al score y falta su traducción, un test falla.
- **Alternativa descartada.** Textos repartidos por el código de la página.
- **Cuándo cambiaría.** No previsto.

## 37. Los filtros se aplican en el navegador

- **Motivo.** El radar tiene unas mil filas. Filtrar en el navegador es instantáneo y la API queda con una sola pregunta: el radar de un perfil.
- **Alternativa descartada.** Una llamada al servidor por cada cambio de filtro.
- **Cuándo cambiaría.** Con decenas de miles de filas.

## 38. Las descartadas y las pendientes no salen por defecto

- **Motivo.** De mil licitaciones abiertas, la mayoría se descarta para cada perfil. Enseñarlas primero taparía las que importan. Siguen a un clic, con su motivo.
- **Alternativa descartada.** Enseñar todo.
- **Cuándo cambiaría.** No previsto.

## 39. Datos de demostración con fecha fija

- **Motivo.** El paquete lleva licitaciones reales ya extraídas, para arrancar sin clave ni descarga. Sus plazos vencen con el tiempo, así que el radar usa la fecha del archivo como "hoy" mientras los datos sean de demostración, y lo dice en pantalla.
- **Alternativa descartada.** Una demo que se vacía sola cuando vencen los plazos, o plazos inventados.
- **Cuándo cambiaría.** La primera ejecución real borra esa fecha.

## 40. Cada extracción se guarda al producirse

- **Motivo.** Un lote de extracciones tarda minutos. Antes se guardaba todo al final: si el proceso se cortaba, se perdía el trabajo y la cuota gastada.
- **Alternativa descartada.** Guardar al terminar el lote.
- **Cuándo cambiaría.** No previsto.

## 41. Borrar las columnas del análisis antiguo

- **Motivo.** El score opinado por la IA ya no se usa. Dejar sus 13 columnas vacías en la tabla confunde a quien lea el esquema. La migración las borra y conserva las licitaciones.
- **Alternativa descartada.** Dejarlas sin usar.
- **Cuándo cambiaría.** No previsto.

## 42. La muestra de evaluación es estratificada y lleva pesos

- **Motivo.** Las licitaciones que encajan con un perfil son pocas: de las primeras 100 extraídas, 2 eran fotovoltaicas. En 60 al azar saldría una o ninguna, y la precisión y la cobertura de "encaja" no dirían nada. Entran todas las candidatas y una parte del resto al azar. Cada licitación lleva un peso (a cuántas de la población representa) y los porcentajes lo usan.
- **Alternativa descartada.** 60 licitaciones al azar, como decía el diseño. Es más simple, pero no mide lo que importa.
- **Cuándo cambiaría.** Si la población tuviera muchos casos positivos, una muestra al azar bastaría.

## 43. La hoja de etiquetas no enseña las respuestas del sistema

- **Motivo.** Quien ve la respuesta de la IA antes de etiquetar tiende a darle la razón. La hoja lleva solo datos de TED: ni tecnología, ni alcance, ni score, ni los títulos traducidos por la IA. Las definiciones que lee la persona son las del prompt.
- **Alternativa descartada.** Enseñar el resumen en castellano de la IA para etiquetar más rápido.
- **Cuándo cambiaría.** Nunca.

## 44. La muestra se congela en un archivo

- **Motivo.** `evaluation/muestra.json` guarda las licitaciones de la muestra y lo que dijo la IA ese día. La evaluación se puede repetir aunque la base cambie, y cualquiera que clone el repositorio obtiene la misma tabla.
- **Alternativa descartada.** Leer la muestra de la base de datos al evaluar.
- **Cuándo cambiaría.** No previsto.

## 45. La referencia es una regla con el código CPV, y el score es el mismo

- **Motivo.** Sin una referencia no se sabe si la IA aporta algo. La regla deduce tecnología y alcance del CPV, sin leer el texto. Después, el mismo score puntúa con los hechos de la IA, con los del CPV y con los de la persona. Así la diferencia entre resultados viene solo de los hechos.
- **Alternativa descartada.** Comparar la IA solo contra las etiquetas humanas.
- **Cuándo cambiaría.** Si la regla CPV acierta tanto como la IA, se dice y se quita la IA.

## 46. "Encaja" se mide de dos maneras

- **Motivo.** El juicio directo de la referencia pone a prueba todo: hechos, pesos y umbrales. Pero tiene pocos casos positivos. La segunda medida compara la etiqueta con los hechos del sistema contra la etiqueta con los hechos de la referencia, para los tres perfiles. Tiene más casos y dice si un fallo de hechos cambia la decisión.
- **Alternativa descartada.** Solo el juicio directo para un perfil.
- **Cuándo cambiaría.** No previsto.

## 47. La referencia de la evaluación la pone un segundo modelo, no una persona

- **Motivo.** Decisión de Iker del 2026-12-01. Etiquetar 60 licitaciones a mano pide una hora y experiencia en licitaciones. Un segundo modelo, distinto y más capaz, etiqueta sin ver las respuestas del radar. Los desacuerdos (10 de 60) se resuelven con las definiciones y el motivo queda escrito en la hoja. La misma IA no puede corregirse: coincidiría siempre consigo misma.
- **Alternativa descartada.** 60 etiquetas humanas, como decía el diseño. Son más sólidas.
- **Cuándo cambiaría.** Antes de dar una cifra como garantía a un cliente. Una persona con experiencia en licitaciones debería revisar al menos los casos que encajan.

## 48. La demo en línea es una web estática

- **Motivo.** GitHub Pages sirve archivos: la página y un JSON por perfil con el score ya calculado. Cuesta cero, no se duerme y no hay servidor que atacar. Los filtros ya se aplicaban en el navegador, así que la página no pierde nada.
- **Alternativa descartada.** Alojar el servidor en un plan gratuito. Se duerme y tarda medio minuto en despertar: mala primera impresión.
- **Cuándo cambiaría.** Si la página necesita escribir datos o tener usuarios.

## 49. La página pide las mismas direcciones en local y en la demo

- **Motivo.** Son tres rutas relativas terminadas en `.json`. En local las contesta la API; en la demo son archivos con ese nombre. Las dos salen de las mismas funciones (`payloads.py`), y un test compara cada archivo con la respuesta de la API. Las rutas son relativas porque la demo vive en una subruta (`usuario.github.io/repositorio/`).
- **Alternativa descartada.** Una página con dos modos y un `if` por cada llamada.
- **Cuándo cambiaría.** No previsto.

## 50. El estado de la tarea diaria viaja en la rama publicada

- **Motivo.** Lo caro son las extracciones de la IA. La tarea las guarda en `state/snapshot.json`, dentro de la misma rama `gh-pages` que sirve la web, y al día siguiente parte de ahí. La rama se sustituye entera cada día con un solo commit: no acumula historial y `main` no recibe datos.
- **Alternativa descartada.** La caché de GitHub Actions: se borra a los 7 días sin uso y habría que volver a extraer todo. Guardar la base en `main`: llena el historial de datos.
- **Cuándo cambiaría.** Si el estado pasa de unos pocos MB.

## 51. La tarea diaria no se dispara con pull requests

- **Motivo.** Usa la clave de Groq, guardada como secreto. Si un pull request pudiera lanzarla, alguien de fuera podría ejecutar código que viera la clave. Solo se lanza por horario o a mano, y no corre mientras el repositorio es privado.
- **Alternativa descartada.** Lanzarla también en cada pull request, para probarla.
- **Cuándo cambiaría.** Nunca.

## 52. Licencia AGPL-3.0

- **Motivo.** Es una licencia de código abierto reconocida: cualquiera puede usar el código y aprender de él. Quien ofrezca como servicio una versión modificada debe publicar sus cambios, así que no sirve para montar un producto cerrado con este trabajo.
- **Alternativa descartada.** MIT: más común, pero permite el producto cerrado. Sin licencia: nadie podría usarlo, y se ve poco profesional.
- **Cuándo cambiaría.** Si el proyecto pasa a ser un producto comercial con otra licencia para clientes.

## 53. README en inglés, con versión en español

- **Motivo.** El inglés es lo que espera quien llega a un repositorio público. La versión en español sirve al público del sector en España. Un test comprueba que los dos llevan los números de la evaluación que salen de los archivos.
- **Alternativa descartada.** Un solo README en español.
- **Cuándo cambiaría.** No previsto.

## 54. La portada es un radar de verdad

- **Motivo.** El proyecto se llama radar y la portada lo dibuja: cada licitación con score es un punto. La distancia al centro es el score, el sector es la tecnología y el tamaño es el importe. Las descartadas son el polvo de fuera. De un vistazo se ve cuántas encajan y en qué. Cada punto es un enlace, así que también se abre con el teclado.
- **Alternativa descartada.** Solo una tabla. Es correcta, pero no enseña nada de un vistazo ni deja huella en quien la abre.
- **Cuándo cambiaría.** Si un perfil tuviera cientos de licitaciones con score, los puntos se taparían: habría que agrupar.

## 55. Varias páginas dentro de un solo archivo

- **Motivo.** Radar, Licitaciones, la ficha de cada licitación, Mercado y Método. La dirección después de `#` decide qué se pinta (`#/licitaciones`, `#/licitacion/ID`). Sigue siendo un archivo sin librerías: funciona igual en local y en la web estática, y cada licitación tiene un enlace que se puede compartir.
- **Alternativa descartada.** Un archivo HTML por página, o una librería de rutas.
- **Cuándo cambiaría.** Si la página crece tanto que un solo archivo deja de leerse bien.

## 56. La página Método explica el proyecto y enseña sus límites

- **Motivo.** Quien abre la demo no lee el README. La página cuenta la idea (la IA extrae, el código decide), los pesos del score, cuánto acierta la IA frente a la regla sin IA, y los fallos conocidos. Esos números viven en un bloque JSON de la página, y los tests comprueban que coinciden con el código del score y con los archivos de la evaluación.
- **Alternativa descartada.** Dejar la explicación solo en el README.
- **Cuándo cambiaría.** No previsto.

## 57. Un solo botón para el tema, y otro para el idioma

- **Motivo.** Petición de Iker: un botón por ajuste ocupa menos que una fila de opciones. El del tema cambia el sol por la luna; el del idioma pasa al siguiente. El primer tema sale del sistema de quien visita, y la elección se recuerda.
- **Alternativa descartada.** Un botón por cada opción.
- **Cuándo cambiaría.** Con más de tres idiomas, el del idioma pasaría a ser un menú.

## 58. El movimiento tiene un motivo y se puede apagar

- **Motivo.** Los números cuentan, las barras crecen y los puntos del radar aparecen por orden de score: el movimiento dirige la mirada a lo que importa. Todas las animaciones están dentro de `prefers-reduced-motion: no-preference`, y un test lo comprueba: quien pide menos movimiento en su sistema no ve ninguna.
- **Alternativa descartada.** Animaciones siempre activas.
- **Cuándo cambiaría.** Nunca.

## 59. Un valor nuevo de alcance, `support`, para las subastas de ayudas

- **Motivo.** En una subasta de ayudas a productores, el organismo no compra nada: concede una prima o un contrato de remuneración. Con la lista de v1, la IA decía "obra fotovoltaica", y era lo correcto con esas definiciones. El score no podía descartarla. Un valor nuevo mantiene la regla del proyecto: la IA extrae el hecho y el código decide. Los tres perfiles de ejemplo lo excluyen.
- **Alternativa descartada.** Un tercer hecho ("quién es el cliente"), que pide más esquema e interfaz para el mismo efecto. O dejarlo como límite escrito.
- **Cuándo cambiaría.** Si aparecen más tipos de aviso que no son una compra.

## 60. Dos prompts se comparan con las mismas licitaciones

- **Motivo.** `radar retake` vuelve a pedir a la IA los hechos de las 60 licitaciones del examen anterior. Así la diferencia entre v1 y v2 viene solo del prompt, no de la muestra. El examen de v1 queda archivado en `evaluation/v1/` tal como se publicó, y un test comprueba que los dos exámenes hacen las mismas preguntas. Cada respuesta se guarda al llegar: si la cuota se acaba, la orden sigue donde quedó.
- **Alternativa descartada.** Una muestra nueva para v2. No se sabría si la mejora viene del prompt o de que la muestra es más fácil.
- **Cuándo cambiaría.** No previsto.

## 61. El resultado de v2 se publica como optimista

- **Motivo.** El prompt v2 se escribió viendo los fallos de la muestra, y se ajustó tres veces contra ella. Acertar un examen cuyas respuestas ya se han visto no demuestra nada sobre licitaciones nuevas. La cifra se publica con ese aviso al lado, en el README, en la página y en `evaluation/LEEME.md`.
- **Alternativa descartada.** Publicar la cifra sin avisar. O no publicar nada hasta tener una muestra nueva.
- **Cuándo cambiaría.** Cuando haya un examen con licitaciones nuevas y su propia referencia: esa cifra sustituye a esta.

## 62. Temperatura 0 en la extracción

- **Motivo.** Con el valor por defecto, la respuesta tiene azar: dos licitaciones con el mismo texto dieron hechos distintos. Con temperatura 0 el modelo da la respuesta más probable. La misma licitación da la misma respuesta, y un examen se puede repetir.
- **Alternativa descartada.** Dejar el valor por defecto, o pedir varias respuestas y votar (gasta más cuota).
- **Cuándo cambiaría.** No previsto.

## 63. Al cambiar el prompt, la extracción antigua vale hasta que llega la nueva

- **Motivo.** El radar solo enseñaba extracciones de la versión actual del prompt. Con unas 100 extracciones al día, cambiar a v2 habría dejado el radar y la demo pública vacíos durante días. Ahora cada licitación usa su extracción de la versión actual y, si aún no existe, la más reciente de otra versión. El pipeline las va sustituyendo, con la prioridad de siempre. La foto del estado de la demo guarda una extracción por licitación. La muestra de un examen no mezcla: usa solo la versión actual.
- **Alternativa descartada.** Enseñar solo la versión actual, como antes. O rehacer todas las extracciones de golpe, que la cuota gratuita no permite.
- **Cuándo cambiaría.** Si un prompt nuevo cambia tanto las listas que mezclar versiones confunde: entonces se rehace todo antes de activarlo.

## 64. El prompt v2 se activa, con tres fallos conocidos y sin más ajustes

- **Motivo.** La regla era activar v2 solo si no salía peor que v1. Con las mismas 60 licitaciones, v2 acierta la tecnología en 58 (v1: 55) y el alcance en 58 (v1: 54). Para el EPC marca las 4 licitaciones buenas y ninguna falsa alarma (v1: 3 buenas, 2 falsas alarmas, 1 perdida). v2 comete tres fallos, y dos son nuevos: las tarjetas de combustible salen como suministro de equipos, y un contrato mixto de alumbrado sale como compra de electricidad. Ninguno cambia una etiqueta "encaja". El prompt no se ajusta otra vez para ellos: cada ajuste contra la misma muestra hace la cifra menos creíble (decisión 61).
- **Alternativa descartada.** Una cuarta ronda de ajustes hasta acertar los 60 casos. Daría un 100 % que no dice nada.
- **Cuándo cambiaría.** Con un examen nuevo, de licitaciones que el prompt no ha visto. Si v2 sale ahí peor que v1, se vuelve a v1.

## 65. El visitante escribe su propio perfil, y el score se calcula en su navegador

- **Motivo.** El diseño separa lo caro de lo personal: la IA lee cada licitación una vez, para todos, y el score es una cuenta barata. La consecuencia lógica es que cualquier empresa vea su propio ranking, no solo los tres perfiles de ejemplo. La demo no tiene servidor, así que la cuenta se hace en el navegador. No gasta cuota de IA, no pide registro y sirve igual a un visitante que a mil. El perfil se guarda en el navegador (`localStorage`) y no se envía a ningún sitio.
- **Alternativa descartada.** Un servidor que calcule el score: la demo dejaría de ser gratuita y habría algo que mantener y que atacar. O ejecutar Python en el navegador (Pyodide): unos 10 MB de descarga y cargar código de internet, contra dos decisiones del proyecto.
- **Cuándo cambiaría.** Si el producto guarda perfiles para avisar por correo: entonces hace falta un servidor y una cuenta, y el perfil deja de vivir solo en el navegador.

## 66. El score existe en dos sitios, y un test los compara caso por caso

- **Motivo.** El cálculo de `radar/scoring/score.py` se repite en JavaScript dentro de la página (bloque `score-core`). Dos implementaciones se pueden separar sin que nadie lo note. Por eso `tests/test_score_js.py` saca el bloque de la página, lo ejecuta con Node y lo compara con Python en una rejilla de más de 4.000 licitaciones por perfil: la nota, la etiqueta, los motivos, el orden y los recuentos. Los pesos no se copian a mano: la página los lee de su bloque de datos fijos, y otro test los compara con `WEIGHTS`. Los tres perfiles de ejemplo siguen saliendo de Python.
- **Alternativa descartada.** Confiar en que las dos versiones se mantienen iguales a mano. O mover todo el cálculo a la página y quitar el de Python: el CSV, la evaluación y la demo sin JavaScript dependen de Python.
- **Cuándo cambiaría.** Si el cálculo crece tanto que mantenerlo dos veces cuesta más que un servidor.

## 67. Todo lo que entra como perfil pasa por una sola función de limpieza

- **Motivo.** El perfil propio llega de tres sitios: el formulario, el navegador (`localStorage`) y un enlace compartido. Un enlace lo puede escribir cualquiera. La función `cleanProfile` copia solo los campos conocidos, acepta solo tecnologías y alcances de las listas cerradas, limita longitudes e importes, y devuelve `null` si no hay un país principal. El texto se pinta siempre con `textContent`, así que un nombre con HTML se ve como texto. Un perfil que llega por enlace rellena el formulario, pero no se guarda solo: no pisa el perfil del visitante.
- **Alternativa descartada.** Validar en cada sitio por separado.
- **Cuándo cambiaría.** No previsto.

## 68. Segunda fuente: PLACSP, por sus ficheros oficiales de datos abiertos

- **Motivo.** TED solo publica licitaciones por encima de los umbrales europeos. Una instaladora pequeña española no encuentra ahí la mayoría de las suyas. La Plataforma de Contratación del Sector Público (PLACSP) publica todas, y ofrece ficheros de datos abiertos pensados para programas: formato ATOM con CODICE, actualización diaria y reutilización permitida, también comercial. Se leen los dos ficheros oficiales: el de los organismos alojados en la plataforma y el de las plataformas autonómicas agregadas (Cataluña, Madrid, País Vasco y otras). Lo medido sobre la fuente real está en `docs/fuente-placsp.md`.
- **Alternativa descartada.** Leer el buscador web de la plataforma: es una página para personas, cambia sin aviso y no es la vía que la plataforma ofrece. Leer solo el primer fichero: dejaría fuera las comunidades con plataforma propia.
- **Cuándo cambiaría.** Si la plataforma publica una API de consulta por CPV y estado: bajar 100 MB al día para quedarse con el 3 % dejaría de tener sentido.

## 69. De PLACSP solo entran licitaciones de energía, en plazo y abiertas a cualquier empresa

- **Motivo.** El filtro de energía es el mismo que en TED: los prefijos CPV `09`, `45315` y `71314`, en el contrato o en alguno de sus lotes. Solo entra el estado `PUB` (en plazo): una licitación adjudicada no es una oportunidad. Quedan fuera cuatro procedimientos a los que una empresa nueva no puede presentarse: negociado sin publicidad, derivado de acuerdo marco, derivado de asociación para la innovación y basado en un sistema dinámico de adquisición (códigos 3, 7, 11 y 12 de la lista oficial `SyndicationTenderingProcessCode-2.07`).
- **Alternativa descartada.** Guardar todos los estados, como hace la base con los avisos antiguos de TED: son unas 90 filas de energía al día que el radar nunca enseña.
- **Cuándo cambiaría.** Si un perfil necesita ver los contratos derivados de acuerdos marco (por ejemplo, una comercializadora que ya está dentro de uno).

## 70. Duplicados: la fila de PLACSP se oculta solo si TED nos ha dado la misma licitación

- **Motivo.** Una licitación española sobre el umbral europeo sale en los dos sitios. La ley obliga a publicarla en el DOUE (artículo 135.1 de la Ley 9/2017, de Contratos del Sector Público; texto consolidado del BOE, última actualización de 21/11/2026). En el radar se queda la fila de TED y la de PLACSP pasa a `duplicate`. La regla tiene dos pasos. Primero, el identificador del procedimiento: PLACSP lo da en `UUID schemeName="TED"` y TED en `procedure-identifier`; comprobado con la API de TED en 4 licitaciones de 4. Segundo, sin identificador (las plataformas autonómicas no lo envían): mismo día de plazo y mismo título, con 25 letras o más. La primera versión de la regla ocultaba todo lo que PLACSP marca como enviado a TED. La prueba con datos reales del 2026-12-02 la tumbó: de 5 licitaciones marcadas, 2 no estaban en nuestra descarga de TED (una no tiene plazo por lote en TED; la otra tiene allí otros CPV). Ocultarlas las dejaba fuera del radar.
- **Alternativa descartada.** Fiarse de las marcas de PLACSP (enviada a TED, publicada en el DOUE, sobre el umbral). Emparejar solo por título e importe: los importes no coinciden entre las dos fuentes.
- **Cuándo cambiaría.** Si aparecen duplicados a la vista con títulos cortos o traducidos: habría que comparar también el organismo. Límite conocido: PLACSP publica uno o dos días antes que TED; en ese hueco la fila de PLACSP está en el radar y puede gastar una extracción que después no se usa (2 o 3 al día como mucho).

## 71. Cada fila dice de qué fuente viene

- **Motivo.** La columna `source` ya existía: vale `TED-Europa` o `PLACSP`. El id de una fila de PLACSP empieza por `PLACSP-` (o `PLACSP-AG-` en el fichero de plataformas agregadas), así que no puede chocar con un número de TED. La página enseña la fuente en la lista y en la ficha, y el botón lleva a la plataforma de esa fuente. El pie cita el origen de los datos españoles y su fecha: lo piden las condiciones de reutilización (decisión 77).
- **Alternativa descartada.** Una tabla por fuente: el score, la extracción y la página tendrían que leer de dos sitios.
- **Cuándo cambiaría.** Con una tercera fuente, `source` pasaría a ser una lista cerrada con su test, como las tecnologías.

## 72. PLACSP se descarga por fechas, con una ventana máxima y límites de tamaño

- **Motivo.** TED se pregunta entero cada día (unas 1.000 licitaciones abiertas). PLACSP no deja preguntar: publica todos los cambios de todas las licitaciones, unos 100 MB por día laborable. Por eso se guarda la fecha de la última entrada leída de cada fichero (tabla `meta`) y la siguiente descarga llega solo hasta ahí. La primera vez, o si la fecha guardada es muy antigua, se recorren 30 días como máximo (`--placsp-days`): los plazos de las licitaciones que no van a TED suelen ser de 15 a 26 días. La prueba real de 30 días leyó 172 ficheros en menos de 10 minutos, y la segunda ejecución leyó 2. Hay tres límites: 64 MB por fichero, 250 ficheros por cada fichero oficial y reintentos con espera creciente, como en TED. El enlace al fichero siguiente viene dentro del propio fichero: solo se usa su nombre, dentro de la carpeta oficial. La fecha se guarda después de guardar las filas: si avanzara antes y el guardado fallara, esas licitaciones no volverían a bajarse.
- **Alternativa descartada.** Recorrer siempre los 30 días: más de 2 GB cada día. Usar los ficheros comprimidos mensuales: obligan a manejar dos formatos de descarga.
- **Cuándo cambiaría.** Si la primera descarga resulta demasiado lenta para quien prueba el proyecto: entonces, los comprimidos mensuales para la primera vez.

## 73. De cada licitación de PLACSP manda su versión más reciente, y un cambio de estado la cierra

- **Motivo.** PLACSP publica una entrada por cada cambio. La misma licitación sale varias veces: se compara la fecha de cada entrada y se queda la última. Si la última ya no está en plazo (pendiente de adjudicación, adjudicada, anulada) o es una entrada borrada, la fila guardada pasa a `closed` y deja de verse. TED no lo necesita: sus filas se cierran solas al vencer el plazo. La función que cierra solo toca filas de PLACSP.
- **Alternativa descartada.** Fiarse solo del plazo: una licitación anulada seguiría en el radar hasta el día de su plazo.
- **Cuándo cambiaría.** No previsto.

## 74. PLACSP no es obligatoria: si falla, la ejecución sigue con TED

- **Motivo.** TED es la fuente de todos los países: sin TED la ejecución falla, como antes. PLACSP añade España: si no responde, si un fichero llega roto o si su control de calidad falla, el error se anota, la ejecución termina como `partial` y la web se publica con TED. Cada fuente pasa su propio control de calidad. Lo que sí llegó de PLACSP se guarda (son las entradas más recientes), pero la fecha de descarga no avanza: la siguiente ejecución lo intenta otra vez.
- **Alternativa descartada.** Fallar la ejecución entera: un mal día de PLACSP dejaría la demo sin actualizar.
- **Cuándo cambiaría.** Si PLACSP pasa a ser la fuente principal del producto.

## 75. La cuota de IA se reparte por turnos entre las fuentes

- **Motivo.** La cuota gratuita da para unas 120 extracciones al día. Al empezar, PLACSP trae de golpe un centenar de licitaciones españolas en plazo (104 en la prueba real del 2026-12-02): con el orden de siempre (país preferido y fecha) irían todas delante y TED se quedaría días sin cuota. Ahora, después de ordenar por prioridad, se toma una licitación de cada fuente por turnos. El reparto vale para cualquier corte de la lista, porque la cuota puede acabarse antes de lo previsto. Cuando una fuente se queda sin pendientes, la otra usa todo lo que sobra.
- **Alternativa descartada.** Un porcentaje fijo por fuente: hay que elegir el número, y la cuota sobrante de una fuente se pierde. Dar prioridad a PLACSP por ser España: los tres perfiles tienen también países de TED.
- **Cuándo cambiaría.** Con una cuota de pago, el reparto deja de importar.

## 76. El estado de la demo en línea lleva lo pendiente de PLACSP y su fecha de descarga

- **Motivo.** La demo guarda su estado en una foto dentro de la rama publicada (decisión 50). Hasta ahora llevaba solo licitaciones ya extraídas, porque TED se vuelve a descargar entero cada día. PLACSP solo da lo nuevo: una licitación que la IA no lee hoy no volvería a bajarse mañana. Por eso `radar snapshot --with-pending` añade las licitaciones de PLACSP sin extraer, con su descripción, y la fecha de la última descarga. Al cargar la foto solo se aceptan las claves de fecha esperadas. El archivo de demostración del paquete sigue como antes: solo licitaciones extraídas.
- **Alternativa descartada.** Recorrer 30 días de PLACSP en cada ejecución de la demo: más de 2 GB diarios.
- **Cuándo cambiaría.** Si la demo pasa a tener una base de datos persistente.

## 77. El importe de PLACSP es el valor estimado, y la descripción son los nombres de los lotes

- **Motivo.** TED da el valor estimado del procedimiento. En PLACSP el dato equivalente es `EstimatedOverallContractAmount`; si falta, se usa el presupuesto base sin impuestos. Así el criterio de importe del score compara lo mismo en las dos fuentes. CODICE no tiene un campo de descripción: el único texto de más son los nombres de los lotes, y se envían a la IA como descripción. Los títulos de PLACSP son el objeto del contrato y suelen bastar.
- **Alternativa descartada.** Descargar los pliegos para dar más texto a la IA: son PDF, uno o varios por licitación.
- **Cuándo cambiaría.** Si el examen de la extracción con licitaciones de PLACSP sale peor que con TED. Ese examen no está hecho: las 60 licitaciones medidas son de TED.

## 78. Las condiciones de reutilización de PLACSP se cumplen en la página

- **Motivo.** El aviso legal del Ministerio de Hacienda permite reutilizar los datos con fines comerciales y no comerciales, con estas condiciones: no desnaturalizar la información, citar la fuente, decir la fecha de la última actualización y no sugerir que el Ministerio apoya la reutilización. El pie de la página cita el origen ("Origen de los datos de España: Ministerio de Hacienda") y la fecha de los datos de PLACSP. Los README lo repiten.
- **Alternativa descartada.** Citar solo en el README: quien ve la demo no lo lee.
- **Cuándo cambiaría.** Si el aviso legal cambia. Hay que revisarlo antes de cobrar por el producto.

## 79. Ningún test puede salir a la red

- **Motivo.** Con dos fuentes es más fácil que un test olvide sustituir un conector. `tests/conftest.py` bloquea cualquier petición de `requests`: el test falla con un mensaje claro en vez de llamar a TED o a PLACSP. Los tests de PLACSP leen entradas reales recortadas, guardadas en `tests/fixtures/placsp/`.
- **Alternativa descartada.** Confiar en que cada test pone su conector falso.
- **Cuándo cambiaría.** No previsto.

## 80. El examen 2 usa licitaciones que el prompt no ha visto, y sus cifras sustituyen a las del examen 1

- **Motivo.** La decisión 61 dejó dicho que la cifra de v2 era optimista hasta tener un examen con licitaciones nuevas. El examen 2 son 60 licitaciones que no estaban en el examen 1: 40 de TED y 20 de PLACSP. La IA acierta la tecnología en 58 y el alcance en 59. La página "Método" y la tabla principal del README enseñan ahora estas cifras. El examen 1 se queda como historia de v1 contra v2. La orden `radar label-sheet` tiene una opción nueva, `--exclude-from`, para que un examen no repita las licitaciones de otro.
- **Alternativa descartada.** Seguir publicando el 96 % del examen 1 con su aviso. O repetir el examen 1 con más ajustes.
- **Cuándo cambiaría.** Con un examen más grande, o con una referencia revisada por una persona con experiencia en licitaciones.

## 81. El examen 2 no gasta cuota: usa las lecturas que la tarea diaria ya ha hecho

- **Motivo.** La cuota gratuita da para unas 120 lecturas al día y la demo tiene cientos pendientes. El examen toma su muestra de las licitaciones que ya tienen lectura con el prompt v2, restauradas del estado publicado de la demo. El coste es un sesgo conocido: la población son 133 licitaciones, las más recientes, y no todas las abiertas. Se dice junto a la tabla.
- **Alternativa descartada.** Leer para el examen licitaciones elegidas al azar entre todas las abiertas: gasta medio día de cuota y retrasa la demo.
- **Cuándo cambiaría.** Cuando la demo esté al día con v2: entonces la población es todo lo abierto y el sesgo desaparece.

## 82. La evaluación separa el acierto por fuente de datos

- **Motivo.** TED y PLACSP dan a la IA textos distintos: PLACSP no trae descripción. Un acierto global puede esconder que una fuente va peor. La muestra guarda la fuente de cada licitación, y el informe añade una tabla por fuente cuando hay más de una. En el examen 2 no hay diferencia: 97 % en tecnología con las dos.
- **Alternativa descartada.** Un examen aparte para cada fuente: dos muestras pequeñas dicen menos que una.
- **Cuándo cambiaría.** No previsto.

## 83. Fallo conocido: el score deja como "encaja" licitaciones muy por debajo del tamaño que busca el perfil

- **Motivo.** El examen 2 lo encontró al entrar PLACSP, que trae licitaciones pequeñas. El importe vale 15 puntos de 100. Una instalación fotovoltaica de 37.000 EUR en España suma 85 puntos para un perfil que busca 300.000 EUR o más, y 70 ya es "encaja". De las 5 licitaciones que el radar marcó para el EPC, la referencia acepta 1. Se publica como fallo conocido antes de arreglarlo: cambiar el score a la vista de este examen y volver a medir con él repetiría el error de la decisión 61.
- **Alternativa descartada.** Cambiar los pesos sin decir nada y publicar una precisión mejor.
- **Cuándo cambiaría.** Es el siguiente arreglo. La opción que se propone: un importe conocido muy fuera del rango deja la licitación como mucho en "a revisar".

## 84. Un importe muy fuera del rango del perfil resta 20 puntos

- **Motivo.** Arregla el fallo de la decisión 83. Antes, un importe fuera del rango solo dejaba de sumar 15 puntos, y una obra de 37.000 EUR llegaba a 85, "encaja", para un perfil que busca 300.000 EUR o más. Ahora hay dos escalones. Fuera del rango por poco: 0 puntos, como antes. Muy fuera, que es menos de la mitad del mínimo o más del doble del máximo: resta 20. Sin el importe, lo máximo es 85, así que una licitación muy fuera del rango nunca pasa de 65, "a revisar". No se descarta: el importe de una licitación es una estimación y a veces suma varios lotes, y perder una oportunidad cuesta más que revisar una de más. La resta nunca deja el total por debajo de 0, y la suma de los motivos sigue siendo la nota. El cálculo está en Python y en la página, y el test de paridad compara los dos. Con los datos del 2026-12-03, el perfil EPC pasa de 10 licitaciones "encaja" a 6.
- **Alternativa descartada.** Descartar la licitación, como con el país o el alcance excluido: un importe mal informado la escondería. Subir el peso del importe y bajar los demás: cambia todas las notas y sigue sin impedir el "encaja". Dejar la nota igual y cambiar solo la etiqueta: una nota de 85 con la etiqueta "a revisar" no se entiende.
- **Cuándo cambiaría.** El factor 2 y los 20 puntos son una propuesta, como los demás pesos. Con un examen nuevo, o con la opinión de una empresa real, se ajustan. Esta regla se escribió mirando los casos del examen 2: ese examen no sirve para medirla.

## 85. Primero se lee el pliego; la comparación de la IA con una búsqueda por palabras queda pendiente

- **Motivo.** La pregunta de partida fue si el radar es algo más que un filtro. Hoy, casi no: la IA pone dos etiquetas, y el examen ya la compara con una regla sin IA que mira el código CPV (decisión 45). Lo que un filtro no puede hacer es leer el pliego: 30 a 80 páginas en PDF donde está lo que decide si una empresa se puede presentar. Se construyó eso primero. Una medida más de las etiquetas no cambia lo que el radar hace por quien lo usa.
- **Alternativa descartada.** Medir antes las etiquetas contra una búsqueda por palabras en el título, y decidir después. Se descartó como primer paso, no para siempre: la medida sigue pendiente.
- **Cuándo cambiaría.** Si esa medida dice que las palabras aciertan lo mismo que la IA, las etiquetas se pueden poner sin IA y toda la cuota va a los pliegos.

## 86. Las condiciones que PLACSP publica como datos se guardan sin IA

- **Motivo.** Cada anuncio de PLACSP lleva, además del título y el importe, lo que el organismo escribió en el formulario: criterios de adjudicación con su peso, solvencia, garantías, duración, lotes y los enlaces a los pliegos. El radar lo tiraba. Son campos con nombre: leerlos es traducir, no interpretar, y no gasta cuota. En 33 anuncios abiertos de energía del 2026-12-03, los 33 traen el enlace al pliego administrativo (32 en PDF) y 30 traen los criterios de adjudicación; en 29, los pesos suman 100.
- **Alternativa descartada.** Sacar estos datos del PDF con IA: más caro y menos fiable que leer un campo.
- **Cuándo cambiaría.** Si PLACSP cambia el formato. El fichero de plataformas agregadas trae menos campos: sus licitaciones salen con menos condiciones o sin ellas.
- **Límite.** Es lo que el organismo escribió en el formulario, no el pliego. De unos 17 anuncios con solvencia, solo 3 dan un umbral; los demás remiten a una cláusula. En una licitación por lotes los criterios van en cada lote: se enseñan los del primero y la página lo dice.

## 87. La IA lee solo los párrafos del pliego que el código elige

- **Motivo.** Un pliego administrativo tiene de 19.000 a 52.000 tokens (5 pliegos reales, de 28 a 78 páginas). La cuota gratuita admite 8.000 por minuto. El código busca las palabras de solvencia, clasificación, visita y habilitación, en castellano, catalán y gallego, y envía hasta 12.000 caracteres alrededor. Si no cabe todo, entran primero los párrafos con una cifra o un grupo de clasificación: el texto general de la ley repite las mismas palabras sin dar ningún número. Una lectura cuesta unos 4.500 tokens, como tres licitaciones de etiquetas.
- **Alternativa descartada.** Enviar el pliego entero en varias llamadas: diez veces más cuota por pliego. Buscar las cifras con expresiones regulares y sin IA: las encuentra, pero no distingue el requisito de este contrato del texto de la ley que el pliego copia.
- **Cuándo cambiaría.** Con una cuota mayor se puede enviar más texto. Si un requisito está en un apartado sin esas palabras, no se encuentra: es un límite conocido.

## 88. Un dato del pliego solo se guarda si su cita está en el documento

- **Motivo.** Es la misma idea que "la IA extrae, el código decide", aplicada a un texto largo: la IA propone y el código comprueba. Un dato pasa tres filtros. La frase que cita la IA tiene que estar en el pliego, con casi todas sus palabras, en el mismo orden y juntas. La frase tiene que hablar de ese dato. Y la cifra tiene que estar escrita en la frase. Lo que no pasa se tira y se cuenta. La cita que se guarda y se enseña es el texto del pliego, con su página, no el texto de la IA. Así, un dato inventado no llega a la página: como mucho, falta. Y quien lee puede abrir el PDF en esa página y comprobarlo en un minuto.
- **Alternativa descartada.** Exigir que la cita sea idéntica letra por letra: en la primera prueba real tiró datos verdaderos, porque la IA cambia un guion o se salta unas palabras. Fiarse de la IA sin cita: un requisito de solvencia inventado puede costar una oferta.
- **Cuándo cambiaría.** No previsto. Los umbrales de parecido (85 % de las palabras) se ajustarían con más casos reales.
- **Límite.** La comprobación prueba que la frase está en el pliego. No prueba que la IA la haya entendido bien. La prueba real encontró dos casos y cada uno tiene ya su regla y su test: la IA tomó el tope que marca la ley ("no excederá de una vez y media") por el requisito, y tomó el título de un apartado por un requisito.

## 89. La IA no calcula: la multiplicación la hace el código

- **Motivo.** Muchos pliegos piden la solvencia como un múltiplo: "una vez y media el valor estimado". La IA devuelve el múltiplo, que está escrito en la cita, y el código lo multiplica por el importe oficial de la licitación. La página enseña el resultado con el signo "≈" y dice que es un cálculo: el pliego puede usar otra base, por ejemplo el valor de un lote o de una anualidad. Si el pliego escribe el importe en euros, se enseña ese y no se calcula nada.
- **Alternativa descartada.** Pedir a la IA el importe ya calculado: es una cifra que no está en el pliego y que nadie puede comprobar con la cita.
- **Cuándo cambiaría.** No previsto.

## 90. Los pliegos se leen antes que las etiquetas, pocos al día y primero los que mejor encajan

- **Motivo.** La cuota diaria de IA es una sola, y hay cientos de licitaciones esperando etiquetas: si las etiquetas fueran primero, no se leería ningún pliego. Cada ejecución lee 5 como máximo (`--max-pliegos`), unos 22.000 tokens de 200.000. Van primero las licitaciones con mejor nota para cualquiera de los perfiles y, con la misma nota, las de plazo más próximo. Cada lectura se guarda en cuanto llega.
- **Alternativa descartada.** Leer el pliego cuando alguien abre la ficha: la demo es una web estática, sin servidor y sin clave en el navegador. Leer todos: la cuota gratuita no llega.
- **Cuándo cambiaría.** Con una cuota de pago se leen todos los pliegos de PLACSP el día que se publican.
- **Límite.** Un visitante con un perfil propio puede ver arriba una licitación cuyo pliego aún no se ha leído: el orden de lectura sale de los tres perfiles de ejemplo. La ficha lo dice.

## 91. El pliego se descarga solo de los servidores de la plataforma, y solo se saca texto

- **Motivo.** La dirección del pliego viene dentro de un dato publicado por terceros. La descarga acepta solo https y solo los dominios de la Plataforma de Contratación, también después de una redirección, con un tope de 15 MB. Del PDF solo se extrae texto, en memoria: no se abre, no se ejecuta y no se guarda en disco. En la página, los enlaces a los documentos pasan el mismo filtro de https que el resto.
- **Alternativa descartada.** Seguir cualquier dirección: un anuncio manipulado podría hacer que la tarea diaria pidiera una dirección interna o descargara un fichero enorme.
- **Cuándo cambiaría.** Si se añaden pliegos de plataformas autonómicas, cada dominio entra en la lista a mano.

## 92. Un pliego que no se puede leer se anota con su motivo; un fallo pasajero no se anota

- **Motivo.** Hay cuatro resultados que se guardan: leído, sin apartados que buscar, PDF escaneado sin texto y documento que no es un PDF. Los tres últimos no llaman a la IA y no se reintentan: mañana seguirán igual. La ficha enseña cada uno con su frase, porque un pliego escaneado no puede parecer un pliego sin requisitos. Un fallo de descarga o de la IA no guarda nada, y esa licitación se intenta otra vez en la ejecución siguiente. Cinco descargas fallidas en una ejecución paran la tanda: la plataforma está caída.
- **Alternativa descartada.** Leer los escaneados con OCR: otra dependencia pesada y textos con erratas que romperían la comprobación de citas.
- **Cuándo cambiaría.** Si los escaneados resultan ser muchos, se mide cuántos y se decide.

## 93. La fecha de descarga de PLACSP cambia de clave para releer el mes una vez

- **Motivo.** PLACSP se descarga por fechas: solo lo nuevo desde la última vez. Las licitaciones guardadas antes de leer las condiciones no las tenían, y nunca las tendrían. La clave de esa fecha en la base cambia de nombre (`placsp_since2:`): la fecha antigua deja de usarse y la primera ejecución lee otra vez la ventana de 30 días, una sola vez. Las filas que ya estaban reciben sus condiciones y no pierden sus etiquetas.
- **Alternativa descartada.** Una orden aparte para rellenar: un paso manual más, que la demo en línea no puede dar. Borrar las filas de PLACSP: se perderían sus etiquetas y la cuota que costaron.
- **Cuándo cambiaría.** La próxima vez que el conector lea un campo nuevo, el número de la clave sube otra vez.
- **Límite.** Una licitación publicada hace más de 30 días y sin cambios desde entonces se queda sin condiciones hasta que cierre.

## 94. Las condiciones y las lecturas viajan en la copia de estado de la demo

- **Motivo.** La demo en línea reconstruye su base cada día desde un archivo. Si las lecturas no viajaran en él, cada día se leerían otra vez los mismos pliegos. Al cargar el archivo solo se aceptan lecturas de sus propias licitaciones, con un estado conocido y con la forma esperada: el archivo sale de una rama pública.
- **Alternativa descartada.** Guardar las lecturas en otro archivo: dos archivos de estado que pueden quedar desparejados.
- **Cuándo cambiaría.** Si el archivo de estado crece demasiado, las lecturas de licitaciones cerradas ya no viajan (hoy ya es así: solo viajan las abiertas).

## 95. Una frase general de la ley no cuenta como requisito del contrato

- **Motivo.** En la primera prueba con pliegos reales, la IA dio como "otro requisito" frases que copian la ley y valen para cualquier contrato: "la habilitación que, en su caso, sea exigible", no estar en prohibición de contratar, tener capacidad de obrar. La cita era real y pasaba la comprobación, pero no decía nada de este contrato. El código descarta esas frases por su texto y las cuenta entre los datos descartados. "En su caso" es la marca más clara: el propio pliego no dice que se exija aquí.
- **Alternativa descartada.** Pedirlo solo en el prompt: la IA lo cumpliría casi siempre, y "casi siempre" no se puede probar con un test.
- **Cuándo cambiaría.** Si aparecen otras frases de relleno, se añaden a la regla con su prueba.
- **Límite.** La regla puede descartar un requisito real escrito con "en su caso". Se prefiere que falte un dato a enseñar relleno: el pliego está a un clic.

## 96. El anexo del pliego se lee a continuación del pliego

- **Motivo.** En la prueba con cinco pliegos reales, dos eran un modelo general: "la solvencia será la que señale el Anexo I". Las cifras estaban en otro documento de la misma licitación ("ANEXO I PCAP", "ANEXOS_PCAP"). Sin el anexo, la lectura salía casi vacía justo en lo que importa. La tanda busca un documento con ese nombre, lo descarga con el mismo filtro que el pliego y pasa sus páginas al lector detrás de las del pliego. Un dato que sale del anexo lo dice y enlaza al anexo.
- **Alternativa descartada.** Leer todos los documentos de la licitación: la mayoría son modelos de oferta y declaraciones, y gastarían descarga y cuota.
- **Cuándo cambiaría.** Si el anexo se llama de muchas formas distintas, la lista de nombres crece con casos reales.
- **Límite.** El anexo se reconoce por su nombre. De 38 licitaciones con pliego, 3 tenían un anexo reconocible. Un anexo que no se puede descargar o leer no para la lectura del pliego.

## 97. "No se exige solvencia" es un dato, y el código comprueba que la ley lo permite

- **Motivo.** El pliego de una instalación fotovoltaica de 78.000 € decía "SOLVENCIA: No se exige, al utilizarse el procedimiento abierto supersimplificado". Para una empresa pequeña es el dato más útil del pliego, y el radar no sabía decirlo: solo sabía cifras. La IA lo propone con su frase. El código lo acepta si la frase habla de solvencia, dice que no se exige en presente, y el valor estimado de la licitación está por debajo de 80.000 €. Ese es el umbral más alto del artículo 159.6 de la Ley 9/2017 (texto consolidado del BOE, consultado el 03/12/2026): obras de menos de 80.000 € y suministros y servicios de menos de 60.000 €.
- **Alternativa descartada.** Aceptar la frase sin mirar el importe: un pliego modelo copia la regla ("se eximirá a los licitadores") aunque el contrato vaya por otro procedimiento.
- **Cuándo cambiaría.** Si la ley cambia el umbral, cambia una constante.
- **Límite.** Si el pliego da además una cifra de solvencia comprobada, gana la cifra y este dato se tira.

## 98. Un formulario sin responder no es un dato

- **Motivo.** Muchos pliegos y anexos son formularios. Tres casos reales dieron datos falsos o vacíos: "La asistencia a la visita es obligatoria: NO SÍ" (el texto del PDF no trae la casilla marcada), "seguro por importe mínimo de ______ €" (una opción del modelo sin rellenar) e "Indicar en caso afirmativo" (la instrucción, no la respuesta). El código tira una cita que lleva un par SÍ/NO, que va seguida de un campo en blanco o que es una instrucción.
- **Alternativa descartada.** Leer las casillas con visión por computador: otra dependencia y otro modelo, para un caso que hoy se resuelve tirando el dato.
- **Cuándo cambiaría.** Si aparecen otras formas de campo en blanco, se añaden con su prueba.
- **Límite.** Una casilla marcada con un dibujo, sin "SÍ" ni "NO" escritos, no se detecta. En la prueba quedó un dato así: una norma ISO 14001 en una lista de opciones.

## 99. "Otro requisito" tiene que nombrar algo concreto

- **Motivo.** En la primera lectura real, 4 de los 6 "otros requisitos" eran generales, relleno o estaban mal: registros generales, "estar legalmente habilitado", un alta en la plataforma, un "compromiso de adscribir medios" que el propio pliego dejaba en "no se establecen". Ahora la cita tiene que nombrar un seguro, una póliza, una norma ISO o UNE, una empresa instaladora, un carné o el registro de empresas acreditadas. Con esa regla, la segunda lectura dio tres: una norma ISO y dos habilitaciones de empresa instaladora (RITE y baja tensión).
- **Alternativa descartada.** Quitar "otro requisito": las habilitaciones de empresa instaladora son, para una empresa de energía, de lo más útil del pliego.
- **Cuándo cambiaría.** Si falta un tipo de requisito concreto y frecuente, entra en la lista con su prueba.
- **Límite.** Un requisito real escrito con otras palabras no se enseña. Se prefiere que falte.

## 100. PLACSP se descarga con cuatro ficheros a la vez y con un tope de tiempo

- **Motivo.** El 04/12/2026 la tarea diaria de la demo se canceló a los 90 minutos sin publicar nada: la descarga de PLACSP gastó 85 minutos en 110 ficheros y la IA no llegó a empezar. Lo medido: leer un fichero cuesta 0,1 segundos; todo el tiempo es de red. El servidor envía a unos 200 kB/s por conexión y no comprime. Cuatro conexiones a la vez dieron 667 kB/s en total. El enlace al fichero siguiente está en los primeros 1.400 bytes, así que se puede pedir el siguiente sin esperar al actual. Con el conector nuevo, 11 ficheros reales (159 MB) bajaron en 249 segundos, 3,5 veces más rápido que con una conexión.
- **Qué hace.** El conector lee el principio de cada fichero para saber cuál viene después y pide hasta cuatro a la vez. Empieza con uno y sube: el día normal acaba en el primer o el segundo fichero y no pide nada de más. La descarga entera tiene un tope de tiempo (45 minutos al principio; 90 desde la decisión 101). Si se agota, vale lo leído (lo más reciente), se anota como error y la fecha no se guarda, igual que con el límite de ficheros.
- **Alternativa descartada.** Subir el límite de la tarea diaria: un día más lento volvería a dejar la web sin publicar. Guardar la descarga a medias y seguir al día siguiente: una versión antigua de una licitación podría pisar a la nueva, y habría que guardar más estado. Más de cuatro conexiones: es un servidor público y cuatro es menos que lo que abre un navegador.
- **Cuándo cambiaría.** Si el servidor vuelve a comprimir o a ir rápido, el cambio no molesta. Si corta las conexiones simultáneas, el número baja a 1 con un parámetro.
- **Límite.** No está medido desde GitHub Actions. Al final de un recorrido largo sobran hasta tres ficheros pedidos por adelantado. Con el tope agotado todos los días, las licitaciones más antiguas de la ventana no recibirían sus condiciones.

## 101. La primera lectura de PLACSP tiene 90 minutos, y el fichero pequeño va primero

- **Motivo.** La primera tarea diaria con la decisión 100 (04/12/2026) acabó y publicó en 63 minutos, pero la descarga agotó sus 45 minutos: `perfiles` se quedó cerca del final de la ventana y de `agregadas` solo entró el fichero más reciente. Desde GitHub, cuatro conexiones dieron 1,9 veces la velocidad de una, no las 3,5 medidas desde casa. Con la fecha sin guardar, cada día se habría repetido la misma lectura a medias.
- **Qué hace.** El tope sube a 90 minutos y la tarea diaria a 150. `agregadas`, que son ficheros de 4 a 5 MB, se lee antes que `perfiles`: acaba en pocos minutos y guarda su fecha aunque el tiempo se agote después. Cuando una lectura entera acaba, las siguientes son de unos 10 ficheros al día.
- **Alternativa descartada.** Guardar la descarga a medias y seguirla al día siguiente: una versión antigua de una licitación podría pisar a la nueva, y el estado tendría que llevar los ids ya vistos. Es más código y más riesgo que dar tiempo a una lectura que se hace una vez.
- **Cuándo cambiaría.** Si el servidor va aún más lento y la lectura de 30 días no cabe en 90 minutos, hará falta la descarga por partes.
- **Límite.** No está comprobado que quepa: se verá en la primera ejecución.

## 102. Una casilla justo detrás de la cita también anula el dato

- **Motivo.** La demo del 04/12/2026 enseñó "Visita: opcional" con la cita "La asistencia a la visita es obligatoria: NO". El pliego dice "NO SÍ": son dos casillas y el texto del PDF no trae cuál está marcada. La regla de la decisión 98 miraba solo dentro de la cita, y la IA la cortó justo antes de "SÍ". En la prueba del 03/12 la IA había citado las dos palabras y el dato se tiró.
- **Qué hace.** La regla busca las casillas en la cita y en los 14 caracteres siguientes. La versión de las reglas pasa a `p2`: los pliegos ya leídos se leen otra vez, y la lectura nueva sustituye a la antigua en la ficha.
- **Alternativa descartada.** Borrar a mano la lectura publicada: el fallo volvería con otro pliego.
- **Cuándo cambiaría.** Si aparece una casilla justo delante de la cita, la regla mira también delante, con su prueba.
- **Límite.** Hasta la ejecución siguiente, la ficha publicada conserva el dato equivocado. Una casilla marcada con un dibujo sigue sin verse.

## 103. La fecha de PLACSP es la del fichero más atrasado, y la página avisa si es vieja

- **Motivo.** Del 30/11 al 10/12/2026 el fichero oficial `perfiles` no publicó ninguna entrada nueva; `agregadas` sí avanzó cada día. El pie de la página enseñaba la fecha más reciente de las dos. Decía que los datos de PLACSP estaban al día cuando al fichero grande le faltaban diez días. Las tareas diarias terminaron como correctas, porque nada del radar falló. Las medidas están en `docs/fuente-placsp.md`.
- **Qué hace.** `placsp_updated` es la fecha más antigua de los dos ficheros: el día hasta el que los datos están completos. Si esa fecha queda más de tres días por detrás del día del radar, el pie cambia de texto y lo dice: "Aviso: el radar no tiene datos nuevos de una parte de PLACSP desde el…".
- **Alternativa descartada.** Marcar la ejecución como parcial: el radar no falló, y la nota de la ejecución no se ve en la página. Enseñar una fecha por fichero: más texto en el pie para el mismo aviso.
- **Cuándo cambiaría.** Si el aviso sale en un puente sin que falte nada, el margen de tres días sube.
- **Límite.** El aviso no dice la causa: el retraso puede ser de PLACSP o de una descarga del radar que no terminó. El margen de tres días es una decisión, no una medida.

## 104. La IA se mide también contra una búsqueda por palabras: gana en los hechos y por poco en las decisiones

- **Motivo.** Era la medida pendiente de la decisión 85. La regla CPV es una referencia fácil de ganar. Un filtro de palabras bien hecho es lo que una empresa usaría en vez del radar. Si acertara lo mismo, la IA de las etiquetas sobraría y toda la cuota iría a los pliegos.
- **Qué hace.** `radar/evaluation/words.py` busca unas 200 palabras y expresiones en el título y en la descripción, en español, francés, portugués e italiano. El examen enseña tres columnas: IA, regla CPV y regla de palabras. Resultado en el examen 2: tecnología 97 % la IA, 86 % las palabras, 77 % el CPV; alcance 98 %, 93 % y 84 %. La IA falla en 3 licitaciones de 60 y la regla en 12. En las etiquetas "encaja", la regla iguala a la IA para la comercializadora y el EPC, y pierde 3 de 12 para la ingeniería. La IA se queda para las etiquetas: lee idiomas que nadie ha preparado (4 de los 12 fallos son títulos en catalán) y no necesita mantener listas. Pero el valor que un filtro no puede dar está en la lectura de pliegos, no aquí.
- **Alternativa descartada.** Usar el código CPV cuando ninguna palabra decide la tecnología: fue la primera versión, y en el examen 1 acierta 50 de 60 contra 56 sin el CPV. Añadir palabras en catalán después de ver los fallos del examen 2: la cifra dejaría de ser de licitaciones no vistas. Publicar solo la comparación con el CPV: hace parecer la IA más necesaria de lo que es.
- **Cuándo cambiaría.** Si la cuota de IA no alcanza, las compras de electricidad, gas y combustible se pueden etiquetar por palabras, porque ahí las tres columnas dan lo mismo, y la IA queda para el resto. Un test falla si alguna regla alcanza a la IA en el examen 2, para que la cifra publicada no se quede vieja.
- **Límite.** Son 60 licitaciones. La regla se midió dos veces en el examen 2: la primera versión dio 48 y 54 de 60, y se corrigió con una comprobación en el examen 1. Quien escribió la regla escribió también el prompt y la referencia. Una regla con más trabajo acertaría más. La medida no cubre la lectura de pliegos. La historia completa está en `evaluation/LEEME.md`.

## 105. Cada licitación tiene una decisión del visitante, y la lista enseña lo que falta por decidir

- **Motivo.** La lista ordenaba por score, pero no recordaba nada. Una licitación "a revisar" seguía igual después de leerla, y al día siguiente había que acordarse de cuáles estaban vistas. Además, el formulario del perfil enseñaba 31 botones de país dos veces, con nombres en inglés y dos códigos sueltos (`NOR`, `CHE`). Y el mercado decía "119 leídas por la IA" sin decir de cuántas.
- **Qué hace.** Cada licitación tiene un estado del visitante: sin abrir, vista, guardada o descartada. Abrir la ficha la marca como vista. La lista tiene cuatro bandejas con su número: por decidir, guardadas, descartadas por ti y todas. La portada enseña las guardadas, con la que antes cierra arriba, y las mejores por decidir. La ficha tiene los dos botones y un enlace a la siguiente por decidir. Cada decisión se puede deshacer. Una fila recién guardada o descartada se queda en su sitio, con su dibujo cambiado, hasta que el visitante cambia de página o de bandeja: si desaparece al pulsar, no se ve qué ha pasado. El CSV añade la columna `mi_estado`. Una guardada que se cierra no desaparece: queda aparte, con su título y su enlace. Los países se eligen en un buscador con el nombre en el idioma de la página; los tipos de trabajo son una lista con tres respuestas. El mercado dice "93 %" y "912 de 973", y cuántas faltan. La portada enseña la fecha de la última actualización, no la del día.
- **Alternativa descartada.** Cuentas de usuario con las marcas en un servidor: la página es estática y no guarda nada de nadie; un servidor es otro producto. Cambiar la etiqueta "a revisar" a "revisada": la etiqueta es la nota del radar y la decisión es del visitante; son dos cosas y se enseñan las dos. Una lista desplegable de países sin buscador: con 41 países obliga a recorrerla entera.
- **Cuándo cambiaría.** Si hay cuentas de pago, las marcas pasan a la cuenta y el aviso por correo usa las guardadas.
- **Límite.** Las marcas viven en el navegador (`radar-marks`): otro ordenador u otro navegador no las ve, y borrar los datos del navegador las borra. No hay notas por licitación. En el móvil, los botones de la fila no salen: se decide dentro de la ficha. Las filas viejas con código de país se corrigen al leerlas (`normalize_country` en `build_radar`), no en la base de datos.

## 106. El titular de una fila es el resumen de la IA, no el título oficial

- **Motivo.** El título oficial está escrito para un boletín: 186 caracteres de media en las licitaciones con nota, a veces en mayúsculas, y con el procedimiento antes que el objeto ("Procedimiento telemático abierto, conforme a los artículos 71 y 179..."). La lista era una pared de texto y nadie la leía. Al entrar en una ficha para leer el título entero y volver, la lista empezaba otra vez arriba.
- **Qué hace.** La fila enseña el resumen que la IA ya escribe para cada licitación (97 caracteres de media), sin sus primeras palabras: "Se compra la ampliación de..." queda en "Ampliación de...". El título oficial sale al pasar el ratón y sigue en la ficha. El buscador también busca en el resumen. En pantallas estrechas, la tecnología y el importe van en la línea de abajo, porque sus columnas no caben. Al volver de una ficha a la lista o a la portada, la página queda donde estaba. La cabecera enseña solo el logo, y un marcador con el número de guardadas que lleva a su bandeja desde cualquier página.
- **Alternativa descartada.** Resaltar palabras del título oficial: hace falta una lista de palabras por idioma, y el título sigue igual de largo. Cortar el título a una línea: corta justo el objeto, que va al final.
- **Cuándo cambiaría.** Si los resúmenes pierden un dato que decide (el lugar, la potencia), el prompt del resumen lo pide y la fila no cambia.
- **Límite.** El resumen es texto de la IA y puede dejar fuera un detalle del título. Las 61 licitaciones que la IA aún no ha leído enseñan el título oficial. En inglés el resumen no se recorta: no empieza siempre con las mismas palabras.

## 107. "¿Puedes presentarte?": dos datos de la empresa contra el pliego leído

- **Motivo.** El perfil ordena la lista, y eso lo hace cualquier buscador. Lo que un buscador no hace es leer el pliego y decir si una empresa concreta llega a lo que pide. Los datos ya estaban: la IA lee la facturación exigida y la clasificación, con su frase y su página (decisiones 85 a 99).
- **Qué hace.** El visitante escribe su facturación anual y sus clasificaciones de contratista. Se guardan al escribir, solo en su navegador, y aparte del perfil: valen con cualquier perfil. La ficha de una licitación con pliego leído responde arriba "Llegas a lo comprobado", "No llegas" o "Sin comprobar", con una línea por requisito: lo que pide el pliego y lo que tiene la empresa. La fila de la lista lo dice en una palabra. Lo que el código no puede comparar (trabajos similares, visita obligatoria, otros requisitos en texto libre) sale como "Compruébalo tú".
- **La regla de la clasificación.** Artículo 77.1 de la Ley 9/2017, de Contratos del Sector Público (BOE-A-2017-12902, texto consolidado consultado el 13/12/2026). La clasificación en el grupo o subgrupo del contrato, con categoría igual o superior, acredita la solvencia: cubre la facturación y los trabajos similares, sea obligatoria o no. Si el pliego la exige y la empresa no la tiene, el resultado es "No llegas", aunque la facturación sobre.
- **Alternativas descartadas.** Restar puntos a la nota: mezcla el encaje con la solvencia, y los perfiles de ejemplo no tienen facturación. Un filtro "puedo presentarme": no enseña el motivo. Pedir también los trabajos similares: es un tercer dato que solo 6 de 27 pliegos piden con cifra.
- **Coste.** Ninguno: se calcula en el navegador, sin IA y sin servidor. La regla está en el bloque `bid-core` de la página y se prueba con Node (`tests/test_bid_js.py`).
- **Cuándo cambiaría.** Si la mayoría de los pliegos leídos pide trabajos similares con cifra, se añade ese dato.
- **Límite.** Solo licitaciones de PLACSP con pliego leído (27 de 83 en la demo del 12/12/2026; 21 con un dato comparable). El dato del pliego lo leyó una IA y puede estar mal: por eso la frase está debajo. No se cuentan los lotes (el radar guarda una cifra por pliego), ni una UTE, ni la solvencia con medios de otra empresa. Con varios códigos de clasificación, el código no sabe si el pliego pide todos o uno: si la empresa tiene solo una parte, no decide. Las categorías con letra, anteriores a 2015, no se comparan. Un campo de clasificaciones vacío cuenta como "no tengo ninguna".

## 108. Entre las licitaciones que encajan, se lee antes el pliego de la que cierra antes

- **Motivo.** La decisión 90 leía primero los pliegos de mejor nota. Con cinco lecturas al día, eso deja para el final licitaciones que encajan y cierran en dos o tres días, y varias se cierran sin leer. Un pliego leído sirve mientras la licitación está abierta: la que cierra en un mes puede esperar una semana, y la que cierra el jueves no. Desde la decisión 107, además, una licitación sin pliego leído no puede decir si el visitante llega a lo que pide.
- **Qué hace.** Tres grupos, en este orden. Primero, las que encajan con algún perfil ("encaja" o "a revisar", nota de 40 o más) y dejan al menos dos días hasta el cierre: por plazo, y con el mismo plazo, mejor nota. Después, las que encajan y cierran hoy o mañana. Al final, las que no encajan con ningún perfil y las que aún no tienen nota, como antes: mejor nota y después plazo.
- **Medida.** Con la demo del 12/12/2026 hay 51 pliegos sin leer, 42 de licitaciones que encajan. Simulación de 30 días, cinco lecturas al día, sin licitaciones nuevas y sin fallos: el orden anterior lee 38 de las 42, 32 de ellas con dos días o más por delante, y 4 se cierran sin leer. El orden nuevo lee las 42, todas con dos días o más.
- **Alternativa descartada.** Leer más pliegos al día: gasta la cuota gratuita de las etiquetas (un pliego cuesta unas tres extracciones). Ordenar solo por plazo: leería pliegos de licitaciones que no encajan con nadie.
- **Cuándo cambiaría.** Si entran más licitaciones que encajan de las que se leen al día, el orden por plazo lee siempre las que están a punto de cerrar. Entonces hay que subir el mínimo de días o leer más.
- **Límite.** La simulación no cuenta las licitaciones que entran cada día, ni las descargas que fallan. Los dos días de margen son una cifra elegida, no medida. La nota es la mejor de los tres perfiles de ejemplo: un visitante con perfil propio puede querer otra licitación.

## 109. El radar lee también los pliegos de Cataluña y Euskadi, y no los de Madrid

- **Motivo.** PLACSP publica las licitaciones de las plataformas autonómicas, pero el pliego está en el servidor de cada comunidad. El radar solo descargaba de los servidores del Estado. En la demo del 14/12/2026, 17 de 79 licitaciones decían "aún no se ha leído", y no se iban a leer nunca.
- **Qué hace.** La lista de servidores permitidos (`ALLOWED_HOSTS`) admite `contractaciopublica.cat` y `contratacion.euskadi.eus`. Una plataforma entra si es oficial y si su `robots.txt` deja descargar los pliegos. El de Madrid prohíbe esa carpeta: el radar no la toca, y la ficha manda al enlace del documento. El de Cataluña pide visitas de 18:00 a 07:00. El radar interpreta esas horas como UTC, y fuera de ellas el pliego espera a otra ejecución, sin contar como fallo.
- **El catalán.** Las reglas que comprueban a la IA buscan frases: "una vez y media", "no excederá", "en su caso". Ahora las buscan también en catalán. La versión pasa a `p3`. Lo leído con `p2` sigue valiendo: repetirlo gastaría una semana de cuota sin cambiar ningún dato.
- **Dos errores corregidos.** Aparecieron al preparar esto, y afectaban a fichas publicadas. Primero: "una vez y media el valor anual medio" se multiplicaba por el importe de todos los años, y la página podía decir "No llegas" a una empresa que sí llega. Ahora sale el múltiplo, sin euros. Segundo: dos contratos de menos de 500.000 € salían con la clasificación obligatoria. El artículo 77.1 de la Ley 9/2017 (BOE-A-2017-12902, texto consolidado consultado el 15/12/2026) solo la exige en obras desde esa cifra. Las dos correcciones están en `radar/pliegos/corrections.py` y se aplican también al publicar, sin gastar cuota.
- **Prueba.** Seis pliegos reales leídos con la IA, cinco en catalán y uno de Euskadi. De ahí salieron tres reglas más: "valor anual estimat", las casillas "Sí/No" y la frase general sobre la clasificación.
- **Alternativas descartadas.** Descargar de cualquier servidor: la dirección viene de un dato de terceros, y la lista es la protección. Dividir el importe entre los años: el importe puede incluir prórrogas, y en PLACSP-21061582 la cuenta sale el doble de la real. Leer Madrid por otra vía: su plataforma ha dicho que no.
- **Cuándo cambiaría.** Si aparecen pliegos de otra comunidad, se mira su `robots.txt` y se añade con una línea y una prueba.
- **Límite.** La prueba es pequeña y no mide cuántos datos faltan. Cuando la IA une dos frases separadas en una cita, el dato se pierde: pasó con una facturación de 89.850 €. Si la tarea diaria empieza antes de las 18:00 UTC, ese día no se leen pliegos catalanes.

## 110. Una licitación de TED toma el pliego de su gemela de PLACSP

- **Motivo.** Una crítica de la web como usuario (17/12/2026) vio que el filtro "Con pliego leído" deja 11 de 967 licitaciones, y ninguna de las que sacan 100 para la comercializadora. La causa no era el orden de lectura (decisión 108): era la regla de duplicados. Una licitación española sobre el umbral europeo está en TED y en PLACSP. El radar se queda con la fila de TED y oculta la de PLACSP. TED no publica el pliego, así que el pliego se ocultaba con la fila. En la foto publicada del 16/12/2026 hay 898 filas de TED y 69 de PLACSP. De las 81 licitaciones que encajan o están a revisar para la comercializadora, 60 son de TED (44 de España) y 21 de PLACSP. De las 28 que encajan, 27 son de TED.
- **Qué hace.** `ted_twins` dice, de cada duplicado, cuál es su fila de TED. Antes de ocultar la fila de PLACSP, `adopt_twin_terms` copia sus condiciones (documentos, criterios, garantías) a la fila de TED. La lectura de pliegos ya no pide que la fila sea de PLACSP: basta con que tenga el pliego en una plataforma permitida. Una descarga de TED no borra esas condiciones: el guardado ya conservaba el valor anterior cuando llega uno vacío.
- **Medida (17/12/2026).** Se descargaron 30 días de PLACSP (174 licitaciones abiertas) y se cruzaron con la foto de TED. De 55 licitaciones españolas de TED, 42 tienen gemela, y las 42 gemelas traen el pliego administrativo. Para la comercializadora ganan el pliego 14 de las 16 españolas de TED que encajan, y 12 de las 14 que sacan 100. 41 parejas salen por el identificador y una por título y plazo. El importe coincide en las 41 que lo tienen en las dos fuentes.
- **Alternativas descartadas.** Quedarse con la fila de PLACSP en vez de la de TED: cambia el id, el enlace y el título de licitaciones ya vistas, y pierde el texto de TED que lee la IA de etiquetas. Enseñar las dos filas: el usuario vería la misma licitación dos veces.
- **Cuándo cambiaría.** Si TED empieza a publicar el pliego junto al anuncio.
- **Límite.** Solo vale para los duplicados que se detectan desde ahora. Las filas de PLACSP ocultadas antes no viajan en la foto diaria, y sus condiciones no se recuperan sin volver a descargar PLACSP. Con cinco lecturas al día, la cola crece: el orden de la decisión 108 decide cuáles van primero.
- **Corregido después.** En 1 de las 42 parejas el organismo amplió el plazo en PLACSP y no corrigió el anuncio de TED. Lo arregla la decisión 114.

## 111. El inicio cuenta y abre lo mismo; el score no cambia

- **Motivo.** La misma crítica vio tres cosas. El titular decía "28 encajan" y el botón "Ver las 98 con score". La cabecera decía "datos del 16 dic" y el pie "PLACSP del 14 dic". Y las 15 primeras de la lista sacan 100, con una que cierra hoy en el puesto 16.
- **Qué hace.** El botón dice y abre "las 81 que encajan o están a revisar", con un filtro nuevo, "Encaja o a revisar". Si PLACSP no respondió en la última descarga, la cabecera da la fecha de cada fuente. El texto de la lista explica el orden: a igual score, primero la que cierra antes, y con menos días de los que pide el perfil el plazo no suma.
- **Por qué el score no cambia.** El orden ya era score y, con el mismo score, plazo. La que cierra hoy tiene 95 a propósito: con menos de 7 días la comercializadora no prepara una oferta (`min_days_to_deadline`). Que muchas saquen 100 dice que el perfil es estrecho (dos tecnologías, un tipo de trabajo), no que la nota falle. Cambiar los pesos obliga a cambiar también la nota del navegador, la página Método y los umbrales que usa la lectura de pliegos, sin una medida que diga que los nuevos pesos son mejores.
- **Cuándo cambiaría.** Si un usuario real dice que necesita separar las que sacan 100, la primera opción es un criterio que hoy no existe (por ejemplo, el importe dentro del rango, graduado), medido antes con un examen.

## 112. Un anuncio de TED corregido por otro más nuevo se oculta

- **Motivo.** TED publica una corrección como un anuncio nuevo, con otro número, y deja el antiguo en la búsqueda de abiertos. `onlyLatestVersions` no siempre lo quita. En la foto del 16/12/2026 había 64 procedimientos con dos o tres anuncios abiertos: 66 filas repetidas entre 898 de TED. En 41 de los 64 el plazo del anuncio nuevo es distinto: el radar enseñaba también un plazo que ya no vale. Se preguntó a la API de TED por los 130 anuncios. En 63 procedimientos el más nuevo lleva la marca de corrección (`change-notice-version-identifier`): en 60 apunta al anterior que el radar tiene, en 2 los dos corrigen al mismo original y en 1 apunta a otro anuncio del mismo procedimiento.
- **Qué hace.** `superseded_notices` agrupa por procedimiento y título. Si el anuncio más nuevo lleva la marca, los otros pasan a `superseded` y dejan de salir. Antes, `inherit_terms` pasa al nuevo las condiciones y la lectura del pliego, si no tiene. Con los datos reales oculta 65 filas. Además, `ted_twins` empareja la fila de PLACSP con el anuncio de TED que da su mismo plazo o, si no hay, con el más nuevo; antes valía uno cualquiera.
- **Alternativas descartadas.** Ocultar por procedimiento y título sin mirar la marca: hay un caso real (Morón de la Frontera, 824847-2026 y 826861-2026) con dos plazos y sin marca, y no se sabe cuál vale; se enseñan los dos. Quedarse con el plazo más largo: es una suposición, y la marca de TED es un dato.
- **Límite.** Si la corrección adelanta el plazo, el anuncio nuevo vence antes, sale de la descarga y el antiguo puede volver a verse unos días. En los 63 procedimientos con marca no hay ningún caso. Quien guardó el anuncio antiguo en su navegador conserva su copia, con el plazo antiguo.
- **Cuándo cambiaría.** Si TED retira de la búsqueda los anuncios corregidos.

## 113. La ficha empieza por importe, plazo y organismo; la portada, por las licitaciones

- **Motivo.** Una crítica de diseño (17/12/2026) midió la página a 1440 × 900. En la portada no se veía ninguna licitación sin bajar. En la ficha, los títulos de sección medían 12 px, menos que el texto, y "¿Puedes presentarte?" empezaba en el píxel 912, detrás de una tabla con datos repetidos o "no informado".
- **Qué hace.** En la portada, las mejores licitaciones van antes que las cifras, y el botón lleva al lado cuántas cierran en 7 días. En la ficha, primero van el resumen (con su aviso de que es de la IA), el importe, el plazo y el organismo; después "¿Puedes presentarte?" y el pliego; la tabla completa queda plegada al final. El plazo corto tiene un color propio: el verde queda para lo que encaja. En el móvil, al bajar queda solo el menú.
- **Alternativa descartada.** Hacer el radar más pequeño o bajarlo: es la imagen del producto. Se queda igual, con los rótulos más grandes.
- **Cuándo cambiaría.** Si alguien que usa la página busca en la tabla plegada un dato que debería estar arriba.

## 114. El ensayo de la tarea diaria: plazos ampliados, anuncios que TED ya no devuelve y descarga entera

- **Motivo.** Las decisiones 110 y 112 se midieron por piezas. El 17/12/2026 se ensayó la tarea diaria completa en local, dos días seguidos, con la foto publicada, TED en directo y 30 días de PLACSP, sin IA. Salieron cuatro fallos que los tests no veían:
  1. Un plazo ampliado solo en PLACSP se perdía en la siguiente descarga de TED (Ávila, alumbrado público, 48 M€: 17/12/2026 en TED y 21/12/2026 en PLACSP).
  2. La regla de los anuncios corregidos miraba solo lo recién descargado. TED había dejado de devolver 75 anuncios corregidos, pero la foto diaria los conservaba abiertos: la regla ocultaba 4. En 54 de los 75 el plazo que se enseñaba ya no valía.
  3. Las filas de PLACSP ocultadas antes del 17/12/2026 no volvían a descargarse: su pliego no llegaba a la fila de TED.
  4. Una licitación de TED pendiente de la IA no viaja en la foto. Si había tomado el pliego de PLACSP, lo perdía.
- **Qué hace.** (1) Si los plazos no coinciden, `adopt_twin_terms` guarda los dos dentro de las condiciones, que sí viajan, y `apply_twin_deadlines` pone el más tardío en cada ejecución. La ficha enseña los dos. (2) `superseded_notices` recibe también las filas abiertas de la base que TED no ha devuelto, y el anuncio vigente hereda la nota de la IA si no tiene una. (3) La clave de la fecha de descarga pasa a `placsp_since3:`, y la primera ejecución baja otra vez la ventana de 30 días, una sola vez. (4) Esas filas viajan.
- **Medida.** Con el arreglo: 42 parejas, 85 anuncios ocultos, 21 vigentes que heredan su nota, 0 licitaciones que desaparecen sin motivo, y la misma foto el segundo día.
- **Por qué el plazo más tardío.** Cerrar antes de tiempo una licitación abierta esconde una oportunidad. Enseñarla unos días de más, con el aviso de que se compruebe en PLACSP, cuesta un clic.
- **Alternativa descartada.** Ocultar toda fila que TED ya no devuelva: una descarga incompleta vaciaría el radar.
- **Límite.** 3 licitaciones de TED (808816, 828356 y 859836-2026) ya no salen como versión vigente y no tienen sustituta en la descarga. Se siguen enseñando hasta su plazo. La primera ejecución con la clave nueva baja la ventana entera. Desde GitHub tardó 9 minutos el 05/12/2026, pero el 04/12/2026 se cortó a los 46 sin acabar. Si llega al tope de 90 minutos, guarda lo más reciente y lo intenta otra vez al día siguiente.
- **Cuándo cambiaría.** Si TED publica qué anuncio sustituye a cada uno.

## 115. Las explicaciones largas se abren con un botón de información

- **Motivo.** Crítica de uso del 17/12/2026: los párrafos bajo los títulos ocupan mucho, van a media pantalla y tanta letra da sensación de texto de IA. La información no debe perderse, pero tampoco estorbar.
- **Qué hace.** A la vista queda el título o una frase corta. El botón "i" de al lado abre el texto completo a todo el ancho (`titled` en la página). En Método, las cuatro listas largas son desplegables y los pesos del score son barras. En la ficha sigue a la vista, sin abrir nada, qué parte leyó la IA y qué parte es dato oficial.
- **Alternativas descartadas.** Borrar texto: se pierden los límites, que son lo que hace creíble el radar. Un globo flotante: tapa el contenido y en el móvil no hay cursor.
- **Cuándo cambiaría.** Si alguien que usa la página pregunta algo que ya está detrás de un botón.

## 116. Los "otros requisitos" del pliego se traducen en un paso aparte, y la cita no se traduce

- **Motivo.** Con la página en inglés o en catalán, el título de cada "otro requisito" salía en castellano. Es el único texto libre que la IA escribe al leer un pliego: el resto son cifras, códigos y la cita literal.
- **Qué hace.** Después de leer los pliegos, `radar/pliegos/translate.py` pide a la IA la traducción al inglés y al catalán de los requisitos pendientes, 10 por llamada y 3 llamadas como máximo. Las guarda en la lectura como `text_en` y `text_ca`. La página enseña la del idioma elegido y, si falta, el castellano. Debajo de cada cita pone "Texto original": la cita es la prueba y va con las palabras del pliego.
- **Comprobación.** La traducción solo se guarda si lleva los mismos números que el castellano, comparados por sus dígitos ("62.537,74 €" y "€62,537.74" son el mismo). Si no, se guarda vacía y la página enseña el castellano.
- **Medida.** El 19/12/2026, con los 17 requisitos de la foto publicada el 17/12/2026: con todos en una llamada, la IA devolvió 10 y calló 7. Con 10 por llamada devolvió los 17 en 2 llamadas, y ninguna traducción cambió una cifra.
- **Alternativa descartada.** Pedir la traducción en el prompt del lector: cambia un prompt ya medido, y las lecturas guardadas no la tendrían sin leer otra vez cada pliego (una semana de cuota).
- **Límite.** El código comprueba las cifras, no las palabras: una mala traducción sin cifras pasa. Por eso la cita original va siempre debajo. Un requisito guardado antes de este cambio y cortado a 200 caracteres sigue cortado; los nuevos se cortan entre dos palabras y acaban en "…".
- **Cuándo cambiaría.** Si la página añade otro idioma, o si alguien encuentra una traducción que cambia el sentido.

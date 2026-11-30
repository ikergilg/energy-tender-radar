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

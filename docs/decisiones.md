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

# Evaluación del radar

Esta carpeta guarda el examen del radar: cuántas veces acierta la IA.

| Archivo | Qué es |
| --- | --- |
| `muestra.json` | Las 60 licitaciones del examen, con lo que dijo la IA con el prompt actual (v2). |
| `etiquetas.csv` | Las respuestas de referencia: tecnología, alcance y si encaja. |
| `resultados.md` | La tabla de resultados. La escribe `radar evaluate`. |
| `v1/` | El examen del prompt v1, tal como se publicó. No se toca. |
| `examen2/` | El segundo examen: otras 60 licitaciones, que el prompt no ha visto, con PLACSP. |

## Para qué sirve

El radar dice "esta licitación es fotovoltaica y es una obra". Sin un examen, nadie sabe cuántas veces acierta.

El examen compara tres cosas con una referencia:

- la IA del radar, que lee el texto;
- una regla sin IA, que solo mira el código CPV;
- otra regla sin IA, que busca palabras en el texto (ver "La regla de palabras").

Si una regla sin IA acierta lo mismo, la IA sobra. Por eso se miden las tres.

Se hace una vez por versión del prompt o del modelo. Lo hace quien construye el radar, nunca quien lo usa.

## Dos versiones del prompt, las mismas 60 licitaciones

El examen del prompt v1 encontró tres fallos. El prompt v2 los corrige:

| Fallo de v1 | Cambio en v2 |
| --- | --- |
| "Suministro e instalación" salía como suministro de equipos | La definición de `build` dice que un suministro con instalación es una obra |
| Aceites y lubricantes salían como combustible | La definición de `fuels` pide que se queme para dar energía. Los lubricantes van a `other` |
| Las subastas de ayudas a productores salían como obra | Valor nuevo de alcance, `support`. Los tres perfiles de ejemplo lo excluyen |

Para comparar las dos versiones con las mismas preguntas, la orden `radar retake` vuelve a pedir a la IA los hechos de las mismas 60 licitaciones. Las licitaciones y los pesos no cambian.

La referencia es la misma, salvo dos etiquetas. Las dos subastas de ayudas pasan de `build` a `support`, porque ese valor no existía en v1. Cada versión se mide con su referencia: v1 con la de `v1/`, v2 con la de esta carpeta.

### Resultado

| Medida | IA, prompt v2 | IA, prompt v1 |
| --- | --- | --- |
| Tecnología correcta | 96 % (58 de 60) | 92 % (55 de 60) |
| Alcance correcto | 96 % (58 de 60) | 93 % (54 de 60) |
| "Encaja" con el EPC: aciertos, falsas alarmas, perdidas | 4, 0, 0 | 3, 2, 1 |

v1 fallaba en 8 licitaciones. v2 falla en 3:

| Licitación | Qué es | Qué dice v2 | Referencia | ¿Fallaba v1? |
| --- | --- | --- | --- | --- |
| 747518-2026 | Lote de neumáticos, mangueras, aceites y productos petrolíferos | Tecnología `fuels` | `other` | Sí |
| 808721-2026 | Tarjetas de combustible | Alcance `equipment` | `commodity` | No: es un fallo nuevo |
| 819558-2026 | Alumbrado público: suministro eléctrico, obra y mantenimiento | `electricity_supply` y `build` | `grid` y `maintenance` | No: es un fallo nuevo |

Ninguno de los tres cambia una etiqueta "encaja" en ninguno de los tres perfiles.

El prompt no se ha vuelto a ajustar para estos tres casos. Cada ajuste contra la muestra hace la cifra menos creíble.

### Límite importante de esta comparación

**El prompt v2 se escribió después de ver los fallos de esta misma muestra, y se ajustó tres veces contra ella.** La primera redacción corrigió los lubricantes y el biometano, pero no las subastas de ayudas. La segunda y la tercera se probaron con unos pocos casos de la muestra antes de repetir el examen entero. Su resultado aquí es optimista: es normal acertar un examen cuyas respuestas ya se han visto. La cifra de v2 dice que los fallos conocidos están corregidos. No dice cuánto acertará v2 con licitaciones nuevas. Para eso hace falta otra muestra, con su propia referencia.

Otros límites:

- v2 pide las respuestas con temperatura 0, para que la misma licitación dé siempre la misma respuesta. v1 usaba el valor por defecto, con azar: dos licitaciones con el mismo texto dieron hechos distintos. Parte de la diferencia entre v1 y v2 puede venir de ahí.
- `support` se mide con 2 casos, y los dos son del mismo organismo.
- La regla CPV no puede decir `support`: ningún código CPV distingue una subasta de ayudas. Esos 2 casos cuentan como fallo de alcance de la regla.

## Examen 2: licitaciones que el prompt no ha visto

Hecho el 2026-12-03. Está en la carpeta `examen2/`, con los mismos tres archivos.

**Por qué.** La cifra del examen 1 con v2 es optimista: el prompt se ajustó con esas mismas 60 licitaciones. Además, desde el 2026-12-02 el radar lee PLACSP, la fuente española, y nadie había medido cuánto acierta la IA con ella. PLACSP no trae descripción: la IA recibe el título y, si los hay, los nombres de los lotes.

**Cómo se eligió la muestra.**

- La orden fue `radar label-sheet --dir evaluation/examen2 --exclude-from evaluation --n 60 --seed 2026`.
- La población son las licitaciones abiertas de España, Portugal, Francia e Italia que la tarea diaria ya había leído con el prompt v2: 133. No se llamó a la IA para el examen.
- Quedan fuera las 24 que ya estaban en el examen 1.
- Entran las 7 candidatas y 53 del resto, al azar. Cada una de las 53 representa a 2,4 licitaciones.
- Salen 40 de TED y 20 de PLACSP.

**Quién puso la referencia.** El mismo segundo modelo que en el examen 1 (Claude Fable 5.2), sin ver las respuestas del radar. Leyó el título, la descripción de TED, el organismo, el importe y el plazo. En los títulos dudosos miró también los códigos CPV. La hoja se guardó en el repositorio antes de ejecutar `radar evaluate`: el historial lo prueba.

**Desacuerdos.** El radar y la referencia coincidieron en 56 de 60 licitaciones. Los 4 desacuerdos se resolvieron con las definiciones, viendo las dos respuestas. En 3 quedó la referencia y en 1 la respuesta del radar. El motivo está en la columna `notas`, después de "Resuelto:".

| Medida | Antes de resolver | Después |
| --- | --- | --- |
| Tecnología correcta | 57 de 60 | 58 de 60 |
| Alcance correcto | 59 de 60 | 59 de 60 |

**Resultado.**

| Medida | IA, prompt v2 | Regla CPV |
| --- | --- | --- |
| Tecnología correcta | 97 % (58 de 60) | 77 % (44 de 60) |
| Alcance correcto | 98 % (59 de 60) | 84 % (50 de 60) |
| Tecnología, solo TED | 97 % (39 de 40) | 79 % (31 de 40) |
| Tecnología, solo PLACSP | 97 % (19 de 20) | 72 % (13 de 20) |
| Alcance, solo TED | 97 % (39 de 40) | 85 % (34 de 40) |
| Alcance, solo PLACSP | 100 % (20 de 20) | 83 % (16 de 20) |
| "Encaja" con el EPC, con el score del día del examen: aciertos, falsas alarmas, perdidas | 1, 4, 0 | 0, 2, 1 |

**Los tres fallos de la IA.**

| Licitación | Qué es | Qué dice la IA | Referencia |
| --- | --- | --- | --- |
| PLACSP-21017774 | "Obras de sustitución de energía renovable" en un polideportivo. Los CPV son de climatización | Tecnología `solar_pv` | `heat` |
| 825999-2026 | Bio GNC para vehículos municipales | Tecnología `fuels` | `gas_supply` |
| 819094-2026 | Suministros y servicios para obras que el ayuntamiento hace con medios propios | Alcance `build` | `equipment` |

**El hallazgo: el score marca como "encaja" licitaciones demasiado pequeñas.** Para el perfil EPC, el radar marcó 5 licitaciones. La referencia acepta 1. De las 4 falsas alarmas, 3 son instalaciones fotovoltaicas en España de 36.832, 62.065 y 78.224 EUR. El perfil busca contratos de 300.000 EUR o más. Con la tecnología, el alcance, el país y el plazo, la licitación suma 85 puntos aunque el importe quede fuera del rango, y 70 ya es "encaja". La cuarta falsa alarma es el fallo de lectura de PLACSP-21017774. En el examen 1 esto no se veía: las licitaciones de TED son grandes.

**El arreglo, hecho después del examen (decisión 84).** Un importe conocido muy fuera del rango del perfil resta 20 puntos: menos de la mitad del mínimo o más del doble del máximo. Con la regla nueva, las 4 falsas alarmas pasan a "a revisar" y queda 1 acierto, 0 falsas alarmas y 0 perdidas. El archivo `resultados.md` se calcula siempre con el score actual, así que enseña ya esos números. **No es una medida nueva:** la regla se escribió mirando estos mismos casos. Para saber si acierta hace falta otro examen.

**Regla de la referencia para "encaja".** Una licitación con un importe conocido muy fuera del rango del perfil no encaja, aunque la tecnología y el alcance sean los suyos. La regla es de quien etiquetó.

**Límites del examen 2.**

- La población no es todo lo abierto: son las 133 licitaciones ya leídas con v2, de unas 330 abiertas en los cuatro países. La tarea diaria lee primero las más nuevas.
- La muestra guarda la descripción de las licitaciones de TED, descargada el mismo día. De PLACSP guarda solo el título: los nombres de los lotes que vio la IA no están en la muestra.
- Quien puso la referencia es el mismo asistente que escribió el prompt v2 y que resolvió los desacuerdos.
- Solo 1 licitación encaja con el EPC. Los porcentajes de "encaja" no son estables.
- En PLACSP-21017774 nadie ha leído el pliego. Puede que ni la IA ni la referencia acierten.
- Es una sola fecha, y las 20 licitaciones de PLACSP son todas de España.

Para reproducir la tabla: `radar evaluate --dir evaluation/examen2`.

## La regla de palabras: ¿basta un filtro sin IA?

La regla CPV es una referencia fácil de ganar: solo mira un código. La pregunta seria es otra. ¿Acierta la IA más que un filtro de palabras bien hecho? Si no, las etiquetas se pueden poner sin IA.

**Qué hace la regla** (`radar/evaluation/words.py`). Lee el mismo texto que recibe la IA: el título y 500 caracteres de la descripción. Busca unas 200 palabras y expresiones en español, francés, portugués e italiano. Primero decide el título; si no dice nada, la descripción. Sin palabras de energía, dice que la licitación no es de energía. Lleva dentro tres reglas que el prompt también tiene: los lubricantes no son combustible, un suministro con instalación es una obra, y una subasta de ayudas no es una compra.

**Resultado en el examen 2**, con licitaciones que no se usaron para escribir el prompt ni la regla:

| Medida | IA, prompt v2 | Regla CPV | Regla de palabras |
| --- | --- | --- | --- |
| Tecnología correcta | 97 % (58 de 60) | 77 % (44 de 60) | 86 % (51 de 60) |
| Alcance correcto | 98 % (59 de 60) | 84 % (50 de 60) | 93 % (55 de 60) |
| Licitaciones con algún fallo | 3 | 21 | 12 |
| "Encaja" para el EPC, con los hechos de cada una: aciertos, falsas alarmas, perdidas | 1, 0, 0 | 0, 2, 1 | 1, 0, 0 |
| "Encaja" para la ingeniería: aciertos, falsas alarmas, perdidas | 12, 0, 0 | 12, 3, 0 | 9, 0, 3 |
| "Encaja" para la comercializadora: aciertos, falsas alarmas, perdidas | 8, 0, 1 | 8, 0, 1 | 8, 0, 1 |

Aciertos de la regla de palabras en los dos exámenes:

| Examen | Tecnología | Alcance |
| --- | --- | --- |
| Examen 1 | 56 de 60 | 54 de 60 |
| Examen 2 | 51 de 60 | 55 de 60 |

**Lo que dice.**

- La IA gana en los hechos: falla en 3 licitaciones y la regla de palabras en 12. La regla no acierta ninguna que la IA falle.
- En las decisiones la IA gana por poco. Para la comercializadora las tres columnas dan lo mismo: "suministro de energía eléctrica" se reconoce por una palabra o por un código. Para el EPC, la regla de palabras da la misma etiqueta que la IA, con una sola licitación que encaja. Para la ingeniería, la regla pierde 3 de 12 oportunidades.
- La regla de palabras es mucho mejor que la regla CPV. Comparar la IA solo con el CPV, como hacía este examen hasta ahora, la hacía parecer más necesaria de lo que es.
- Cuatro fallos son títulos en catalán de PLACSP. La regla no tiene palabras en catalán. Con ellas acertaría más, pero ese es el coste de una regla: cada idioma pide su lista. La IA leyó el catalán sin que nadie se lo pidiera.
- Cuatro fallos son trabajos eléctricos o térmicos que el texto nombra con palabras que la lista no tiene: "systèmes électriques du tunnel", "minicentrales", "energía renovable". En el último falla también la IA.
- Tres fallos son gases: gas para vehículos ("metano CNG", "Bio GNC"), que la regla toma por combustible, y gas licuado en portugués, que no reconoce. La IA falla uno de los tres.

**Cómo se escribió, con sus dos medidas.** La regla se escribió y se ajustó mirando solo el examen 1, igual que el prompt. La primera versión usaba la regla CPV cuando ninguna palabra decidía la tecnología. Se midió en el examen 2: 48 de 60 en tecnología y 54 de 60 en alcance. Al mirar sus fallos se vio que muchos venían del CPV. Se comprobó entonces en el examen 1, y allí la regla acertaba 56 tecnologías sin el CPV y 50 con él: era un fallo de quien escribió la regla, que no lo había comprobado. Se quitó el CPV de la tecnología y se midió otra vez en el examen 2. Esa segunda medida es la de la tabla. No se ha vuelto a tocar: ni catalán ni palabras nuevas.

**Límites.**

- La cifra de la regla en el examen 2 es algo optimista para la regla: el cambio se decidió con el examen 1, pero la idea salió de mirar los fallos del examen 2. Ese sesgo va contra la IA, no a su favor.
- Quien escribió la regla es el mismo asistente que escribió el prompt y puso la referencia. Antes de escribirla ya conocía la tabla de resultados del examen 2.
- Los 4 desacuerdos del examen 2 se resolvieron viendo la respuesta de la IA, no la de las reglas. Eso favorece un poco a la IA.
- Una persona con más tiempo escribiría una regla mejor. Esta es la de una tarde de trabajo.
- Son 60 licitaciones. En tecnología la diferencia es de 58 contra 51; en alcance, de 59 contra 55. No es una garantía.
- La medida es de las etiquetas de tecnología y alcance. No dice nada de la lectura de pliegos, que una regla de palabras no puede hacer.

## Quién puso la referencia

**Un segundo modelo, no una persona.** Decisión del 2026-12-01.

1. Un segundo modelo (Claude Fable 5.2) etiquetó las 60 licitaciones. No vio las respuestas del radar. Leyó las definiciones de v1.
2. Coincidió con el radar (v1) en 50 licitaciones. En 10 hubo desacuerdo.
3. Los 10 desacuerdos se resolvieron con las definiciones, viendo las dos respuestas. En 9 quedó la respuesta del segundo modelo y en 1 la del radar. El motivo de cada uno está en la columna `notas` de la hoja, después de "Resuelto:".

La misma IA no puede corregir su propio examen: coincidiría siempre consigo misma.

### Límites de este método

- **Nadie con experiencia en licitaciones ha revisado las etiquetas.** La tabla mide el acuerdo con un modelo más capaz. No mide la verdad.
- Quien resolvió los desacuerdos fue el mismo asistente que puso la referencia, y es también quien escribió el prompt v2. Puede haber un sesgo a favor de sus propias decisiones.
- Son 60 casos, y solo 4 encajan con el perfil EPC. Un caso cambia mucho los porcentajes de "encaja".
- Es una sola fecha y cuatro países: España, Portugal, Francia e Italia.

Una persona puede corregir cualquier etiqueta: se cambia la celda en `etiquetas.csv` y se ejecuta `radar evaluate`.

## Cómo se eligió la muestra

La muestra no es al azar del todo. Las licitaciones que encajan con un perfil son pocas. En 60 al azar saldría una o ninguna.

Por eso entran todas las candidatas y una parte del resto, elegida al azar con semilla fija. Una candidata es una licitación que la IA (con el prompt v1) o la regla CPV dejan en "encaja", o que según una de las dos tiene una tecnología del perfil.

En esta muestra hay 10 candidatas y 50 del resto. La población son las 234 licitaciones abiertas de los cuatro países el 2026-11-30. Cada una de las 50 representa a 4,5 licitaciones, y los porcentajes usan ese peso.

## Valores de `tecnologia`

Son las definiciones que lee la IA del radar con el prompt v2.

| Valor | Significado |
| --- | --- |
| `solar_pv` | Fotovoltaica. |
| `wind` | Eólica. |
| `storage` | Baterías o almacenamiento. |
| `grid` | Redes, líneas, subestaciones, alumbrado público e instalaciones eléctricas, como la conexión eléctrica de buques en puerto. |
| `ev_charging` | Recarga de vehículos. |
| `efficiency` | Rehabilitación energética, auditorías, gestión energética. |
| `heat` | Calefacción urbana, calderas, bombas de calor, biomasa para calor. |
| `electricity_supply` | Compra de electricidad. Construir una instalación eléctrica no lo es. |
| `gas_supply` | Compra de gas natural, biogás o biometano. |
| `fuels` | Combustibles que se queman para dar energía: gasóleo, gasolina, carbón, pellets. |
| `other` | No es de energía o no encaja en lo anterior. Aquí van los aceites, las grasas y los lubricantes, los neumáticos, los repuestos y los materiales de construcción. |

## Valores de `alcance`

| Valor | Significado |
| --- | --- |
| `build` | Diseñar, construir o instalar. Si el contrato incluye la instalación, el montaje o la puesta en marcha, es `build`, aunque el título diga suministro. |
| `equipment` | Suministrar bienes sin instalarlos: equipos, materiales, repuestos, lubricantes. La energía y el combustible nunca son `equipment`. |
| `commodity` | Comprar energía que se consume: electricidad, gas o combustible, se entregue como se entregue. |
| `maintenance` | Operar o mantener algo que ya existe. |
| `consulting` | Estudios, auditorías o ingeniería sin obra. |
| `support` | El organismo no compra nada ni encarga una obra. Convoca una subasta o un régimen de ayudas: los productores elegidos reciben una prima, una tarifa o un contrato de remuneración por la energía que producen. Es `support` aunque el texto hable de construir y explotar instalaciones. |

Antes de elegir el alcance se mira si es un régimen de ayudas: si los candidatos elegidos reciben una prima, una tarifa de compra o un contrato de remuneración por la energía que producen, es `support` y no `build`.

Si hay duda entre dos valores, vale el que describe la mayor parte del contrato. Decide el texto del título y de la descripción: un código CPV suelto no basta.

## Columna `encaja`

Vale `si` o `no`. La pregunta es:

> Trabajas en la empresa del perfil. ¿Merece esta licitación que alguien prepare una oferta?

El perfil juzgado es `epc_fotovoltaico`:

- Diseña y construye instalaciones fotovoltaicas y de almacenamiento.
- No compra ni vende energía.
- Trabaja sobre todo en España y Portugal. También mira Francia e Italia.
- Busca contratos de entre 300.000 y 20 millones de euros.
- Necesita unos 10 días para preparar una oferta.

"Hoy" es la fecha de la muestra: 2026-11-30.

## Un caso que sigue abierto

| Caso | Decisión |
| --- | --- |
| Plazo de 9 días con un mínimo de 10 | La referencia dice que encaja: un día no cambia la decisión de mirarla. El score le quita los 5 puntos del plazo. |

## Órdenes

    radar label-sheet     # elige una muestra nueva y escribe la hoja vacía
    radar evaluate        # compara la hoja con el radar y escribe resultados.md
    radar retake --from evaluation/v1 --dir evaluation
                          # repite un examen con el prompt actual: mismas licitaciones

`radar label-sheet` no sobrescribe una hoja que ya existe, salvo con `--force`.
`radar retake` no sobrescribe el examen anterior ni una hoja que ya existe. Si la cuota de la IA se acaba a medias, se repite la orden y sigue donde quedó.

Para reproducir la tabla de v1: `radar evaluate --dir evaluation/v1`.

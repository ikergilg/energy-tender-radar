# Evaluación del radar: examen del prompt v1

**Examen archivado.** Esta carpeta guarda el examen del prompt v1, tal como se publicó el 2026-12-01. El examen vigente, del prompt v2, está en la carpeta de arriba: [../LEEME.md](../LEEME.md). Las definiciones y las órdenes de este documento son las de v1.

| Archivo | Qué es |
| --- | --- |
| `muestra.json` | Las 60 licitaciones del examen, con lo que dijo la IA del radar. |
| `etiquetas.csv` | Las respuestas de referencia: tecnología, alcance y si encaja. |
| `resultados.md` | La tabla de resultados. La escribe `radar evaluate`. |

## Para qué sirve

El radar dice "esta licitación es fotovoltaica y es una obra". Sin un examen, nadie sabe cuántas veces acierta.

El examen compara dos cosas con una referencia:

- la IA del radar, que lee el texto;
- una regla sin IA, que solo mira el código CPV.

Si la regla sin IA acierta lo mismo, la IA sobra. Por eso se miden las dos.

Se hace una vez por versión del prompt o del modelo. Lo hace quien construye el radar, nunca quien lo usa.

## Quién puso la referencia

**Un segundo modelo, no una persona.** Decisión del 2026-12-01.

1. Un segundo modelo (Claude Fable 5.2) etiquetó las 60 licitaciones. No vio las respuestas del radar. Leyó las mismas definiciones que lee la IA del radar (`openai/gpt-oss-120b`).
2. Coincidió con el radar en 50 licitaciones. En 10 hubo desacuerdo.
3. Los 10 desacuerdos se resolvieron con las definiciones de abajo, viendo las dos respuestas. En 9 quedó la respuesta del segundo modelo y en 1 la del radar. El motivo de cada uno está en la columna `notas` de la hoja, después de "Resuelto:".

La misma IA no puede corregir su propio examen: coincidiría siempre consigo misma.

### Límites de este método

- **Nadie con experiencia en licitaciones ha revisado las etiquetas.** La tabla mide el acuerdo con un modelo más capaz. No mide la verdad.
- Quien resolvió los desacuerdos fue el mismo asistente que puso la referencia. Puede haber un sesgo a favor del segundo modelo.
- Son 60 casos, y solo 4 encajan con el perfil EPC. Un caso cambia mucho los porcentajes de "encaja".
- Es una sola fecha y cuatro países: España, Portugal, Francia e Italia.

Una persona puede corregir cualquier etiqueta: se cambia la celda en `etiquetas.csv` y se ejecuta `radar evaluate`.

## Cómo se eligió la muestra

La muestra no es al azar del todo. Las licitaciones que encajan con un perfil son pocas. En 60 al azar saldría una o ninguna.

Por eso entran todas las candidatas y una parte del resto, elegida al azar con semilla fija. Una candidata es una licitación que la IA o la regla CPV dejan en "encaja", o que según una de las dos tiene una tecnología del perfil.

En esta muestra hay 10 candidatas y 50 del resto. La población son las 234 licitaciones abiertas de los cuatro países el 2026-11-30. Cada una de las 50 representa a 4,5 licitaciones, y los porcentajes usan ese peso.

## Valores de `tecnologia`

Son las mismas definiciones que lee la IA del radar.

| Valor | Significado |
| --- | --- |
| `solar_pv` | Fotovoltaica. |
| `wind` | Eólica. |
| `storage` | Baterías o almacenamiento. |
| `grid` | Redes, líneas, subestaciones, alumbrado público. |
| `ev_charging` | Recarga de vehículos. |
| `efficiency` | Rehabilitación energética, auditorías, gestión energética. |
| `heat` | Calefacción urbana, calderas, bombas de calor, biomasa para calor. |
| `electricity_supply` | Compra de electricidad. |
| `gas_supply` | Compra de gas natural. |
| `fuels` | Gasóleo, gasolina, carbón, pellets y otros combustibles. |
| `other` | No es de energía o no encaja en lo anterior. |

## Valores de `alcance`

| Valor | Significado |
| --- | --- |
| `build` | Diseñar o construir una instalación. |
| `equipment` | Suministrar equipos sin instalarlos. |
| `commodity` | Comprar electricidad, gas o combustible. |
| `maintenance` | Operar o mantener algo que ya existe. |
| `consulting` | Estudios, auditorías o ingeniería sin obra. |

Si hay duda entre dos valores, vale el que describe la mayor parte del contrato.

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

## Casos que las definiciones no cubrían

Estos casos obligaron a decidir. Son mejoras pendientes para el prompt.

| Caso | Decisión |
| --- | --- |
| Suministro con instalación | `build`. `equipment` es solo "sin instalarlos". |
| Aceites y lubricantes | `other`. No se queman para dar energía. |
| Biometano que sustituye al gas natural | `gas_supply`. |
| Subasta de ayudas a productores solares | Tecnología y alcance correctos, pero no encaja: ningún cliente contrata la obra. |
| Plazo de 9 días con un mínimo de 10 | Encaja. Un día no cambia la decisión de mirarla. |

## Órdenes

    radar label-sheet     # elige la muestra y escribe la hoja vacía
    radar evaluate        # compara la hoja con el radar y escribe resultados.md

`radar label-sheet` no sobrescribe una hoja que ya existe, salvo con `--force`.

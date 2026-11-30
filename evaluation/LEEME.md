# Evaluación: cómo etiquetar

Esta carpeta guarda la prueba del sistema contra el juicio de una persona.

| Archivo | Qué es |
| --- | --- |
| `etiquetas.csv` | La hoja que rellena una persona. |
| `muestra.json` | La muestra congelada, con lo que dijo la IA. No se abre mientras se etiqueta. |
| `resultados.md` | La tabla de resultados. La escribe `radar evaluate`. |

## Cómo rellenar la hoja

1. Abre `etiquetas.csv` con Excel.
2. En cada fila, lee el título y la descripción. Si no basta, abre el enlace de TED.
3. Rellena tres columnas: `tecnologia`, `alcance` y `encaja`. La columna `notas` es libre.
4. Guarda el archivo con el mismo nombre y como CSV.
5. Ejecuta `radar evaluate`.

Reglas:

- No mires el dashboard mientras etiquetas. Si ves la respuesta del sistema, tu etiqueta deja de ser independiente.
- Escribe los valores tal como están en las listas de abajo. Las mayúsculas no importan.
- Si dudas entre dos valores, elige el que describe la mayor parte del contrato. La IA tiene la misma regla.
- Puedes dejar una fila en blanco. No cuenta ni a favor ni en contra del sistema.
- Si un valor está mal escrito, `radar evaluate` te dice la fila y los valores válidos.

## Valores de `tecnologia`

Son las mismas definiciones que lee la IA.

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

## Columna `encaja`

Escribe `si` o `no`. La pregunta es:

> Trabajas en la empresa del perfil. ¿Merece esta licitación que alguien prepare una oferta?

El perfil por defecto es `epc_fotovoltaico`:

- Diseña y construye instalaciones fotovoltaicas y de almacenamiento.
- No compra ni vende energía.
- Trabaja sobre todo en España y Portugal. También mira Francia e Italia.
- Busca contratos de entre 300.000 y 20 millones de euros.
- Necesita al menos 10 días para preparar una oferta.

Juzga con la fecha de la muestra como "hoy". Está en `muestra.json`, en `sample_date`.

## Cómo se eligió la muestra

La muestra no es al azar del todo. Las licitaciones que encajan con un perfil son pocas. En 60 al azar saldría una o ninguna.

Por eso entran todas las candidatas y una parte del resto, elegida al azar con semilla fija. Una candidata es una licitación que la IA o la regla CPV dejan en "encaja", o que según una de las dos tiene una tecnología del perfil.

Cada licitación lleva un peso que corrige esa diferencia al calcular los porcentajes.

## Órdenes

    radar label-sheet     # elige la muestra y escribe la hoja
    radar evaluate        # compara la hoja con el sistema

`radar label-sheet` no sobrescribe una hoja que ya existe, salvo con `--force`.

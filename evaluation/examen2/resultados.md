# Evaluación del radar

Muestra del 2026-12-03: 60 licitaciones, 60 con etiqueta de referencia, de una población de 133. Perfil juzgado: `epc_fotovoltaico`.

## Acierto por campo

| Campo | IA | Regla CPV | Regla de palabras |
| --- | --- | --- | --- |
| Tecnología | 97 % (58 de 60) | 77 % (44 de 60) | 86 % (51 de 60) |
| Alcance | 98 % (59 de 60) | 84 % (50 de 60) | 93 % (55 de 60) |

## Acierto de la IA por fuente de datos

TED y PLACSP dan a la IA textos distintos: PLACSP no trae descripción.

| Fuente | Campo | IA | Regla CPV | Regla de palabras |
| --- | --- | --- | --- | --- |
| PLACSP | Tecnología | 97 % (19 de 20) | 72 % (13 de 20) | 83 % (16 de 20) |
| PLACSP | Alcance | 100 % (20 de 20) | 83 % (16 de 20) | 95 % (18 de 20) |
| TED-Europa | Tecnología | 97 % (39 de 40) | 79 % (31 de 40) | 87 % (35 de 40) |
| TED-Europa | Alcance | 97 % (39 de 40) | 85 % (34 de 40) | 92 % (37 de 40) |

## ¿Encaja con el perfil `epc_fotovoltaico`? Juicio directo de la referencia

| Hechos | El sistema dice sí con | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |
| --- | --- | --- | --- | --- | --- | --- |
| IA | encaja | 100 % | 100 % | 1 | 0 | 0 |
| IA | encaja o revisar | 3 % | 100 % | 1 | 16 | 0 |
| Regla CPV | encaja | 0 % | 0 % | 0 | 2 | 1 |
| Regla CPV | encaja o revisar | 3 % | 100 % | 1 | 15 | 0 |
| Regla de palabras | encaja | 100 % | 100 % | 1 | 0 | 0 |
| Regla de palabras | encaja o revisar | 3 % | 100 % | 1 | 17 | 0 |

## Efecto de los fallos de hechos en la etiqueta "encaja", por perfil

Se compara con la etiqueta que da el mismo score con los hechos de la referencia.

| Perfil | Hechos | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |
| --- | --- | --- | --- | --- | --- | --- |
| comercializadora | IA | 100 % | 89 % | 8 | 0 | 1 |
| comercializadora | Regla CPV | 100 % | 89 % | 8 | 0 | 1 |
| comercializadora | Regla de palabras | 100 % | 89 % | 8 | 0 | 1 |
| epc_fotovoltaico | IA | 100 % | 100 % | 1 | 0 | 0 |
| epc_fotovoltaico | Regla CPV | 0 % | 0 % | 0 | 2 | 1 |
| epc_fotovoltaico | Regla de palabras | 100 % | 100 % | 1 | 0 | 0 |
| ingenieria | IA | 100 % | 100 % | 12 | 0 | 0 |
| ingenieria | Regla CPV | 74 % | 100 % | 12 | 3 | 0 |
| ingenieria | Regla de palabras | 100 % | 78 % | 9 | 0 | 3 |

## Fallos de la IA

| Licitación | Campo | Referencia | IA |
| --- | --- | --- | --- |
| 819094-2026 | alcance | equipment | build |
| 825999-2026 | tecnología | gas_supply | fuels |
| PLACSP-21017774 | tecnología | heat | solar_pv |

## Cómo leer estos números

- Los porcentajes usan pesos: la muestra tiene todas las candidatas y solo una parte del resto.
  Los recuentos son de la muestra, sin peso.
- Precisión: de lo que el sistema marca, cuánto es bueno. Cobertura: de lo bueno, cuánto marca.
- Regla CPV: solo mira el código CPV. Regla de palabras: busca palabras en el título y en la
  descripción, en cuatro idiomas; si ninguna decide, usa la regla CPV. Ninguna de las dos usa IA.
- Es una muestra pequeña. Da una idea, no una garantía.
- Quién puso las etiquetas de referencia y cómo: `evaluation/LEEME.md`.

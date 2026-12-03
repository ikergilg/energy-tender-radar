# Evaluación del radar

Muestra del 2026-11-30: 60 licitaciones, 60 con etiqueta de referencia, de una población de 234. Perfil juzgado: `epc_fotovoltaico`.

## Acierto por campo

| Campo | IA | Regla CPV |
| --- | --- | --- |
| Tecnología | 92 % (55 de 60) | 74 % (42 de 60) |
| Alcance | 93 % (54 de 60) | 82 % (46 de 60) |

## ¿Encaja con el perfil `epc_fotovoltaico`? Juicio directo de la referencia

| Hechos | El sistema dice sí con | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |
| --- | --- | --- | --- | --- | --- | --- |
| IA | encaja | 60 % | 75 % | 3 | 2 | 1 |
| IA | encaja o revisar | 19 % | 100 % | 4 | 7 | 0 |
| Regla CPV | encaja | 25 % | 25 % | 1 | 3 | 3 |
| Regla CPV | encaja o revisar | 8 % | 50 % | 2 | 9 | 2 |

## Efecto de los fallos de hechos en la etiqueta "encaja", por perfil

Se compara con la etiqueta que da el mismo score con los hechos de la referencia.

| Perfil | Hechos | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |
| --- | --- | --- | --- | --- | --- | --- |
| comercializadora | IA | 100 % | 100 % | 10 | 0 | 0 |
| comercializadora | Regla CPV | 98 % | 100 % | 10 | 1 | 0 |
| epc_fotovoltaico | IA | 100 % | 83 % | 5 | 0 | 1 |
| epc_fotovoltaico | Regla CPV | 25 % | 17 % | 1 | 3 | 5 |
| ingenieria | IA | 100 % | 100 % | 3 | 0 | 0 |
| ingenieria | Regla CPV | 6 % | 67 % | 2 | 8 | 1 |

## Fallos de la IA

| Licitación | Campo | Referencia | IA |
| --- | --- | --- | --- |
| 747518-2026 | tecnología | other | fuels |
| 747518-2026 | alcance | equipment | commodity |
| 752308-2026 | alcance | equipment | commodity |
| 770783-2026 | tecnología | other | heat |
| 770783-2026 | alcance | equipment | commodity |
| 772156-2026 | alcance | build | equipment |
| 776749-2026 | tecnología | gas_supply | fuels |
| 784099-2026 | alcance | build | equipment |
| 817721-2026 | tecnología | grid | electricity_supply |
| 818782-2026 | tecnología | other | fuels |
| 818782-2026 | alcance | equipment | commodity |

## Cómo leer estos números

- Los porcentajes usan pesos: la muestra tiene todas las candidatas y solo una parte del resto.
  Los recuentos son de la muestra, sin peso.
- Precisión: de lo que el sistema marca, cuánto es bueno. Cobertura: de lo bueno, cuánto marca.
- Es una muestra pequeña. Da una idea, no una garantía.
- Quién puso las etiquetas de referencia y cómo: `evaluation/LEEME.md`.

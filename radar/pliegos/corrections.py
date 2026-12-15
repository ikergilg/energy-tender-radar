"""
Dos correcciones sobre lo que la IA leyo en un pliego. Las hace el codigo.

1. "Una vez y media el valor anual medio del contrato" no se puede calcular.
   El importe oficial de la licitacion es el de todos los anos y puede incluir
   prorrogas. El valor de un ano no se publica como dato. Multiplicar el importe
   entero da una exigencia mas alta que la real, y la pagina diria "No llegas" a
   una empresa que si llega. Dividir por la duracion tampoco vale: PLACSP-21061582
   dura un ano segun el anuncio, vale 33.000 euros y su anualidad media es de
   16.500. Se quita la cuenta y el dato se marca con "base": "annual".

2. La clasificacion solo puede ser obligatoria en obras de 500.000 euros o mas:
   Ley 9/2017, art. 77.1 (BOE-A-2017-12902, texto consolidado consultado el
   15/12/2026). La IA a veces la da por obligatoria en contratos mas pequenos.

Se llama al leer un pliego y tambien al publicar: asi se corrigen las lecturas
que se guardaron antes, sin gastar cuota en repetirlas.
"""
import re

from radar.pliegos.text import normalize

CLASSIFICATION_FROM_EUR = 500_000

_AMOUNT = r"(?:valor|importe?|preci?o|preu|presupuesto|pressupost)"
_AVERAGE = r"(?:medio|mig|mitj[aà])"
_ESTIMATED = r"estima(?:do|t)"
_YEARLY_VALUE = re.compile(
    # "valor anual medio", "valor estimado medio anual", "valor anual mig", "valor anual estimat"
    rf"\b{_AMOUNT}(?: {_ESTIMATED})? (?:anual (?:{_AVERAGE}|{_ESTIMATED})|{_AVERAGE} anual)\b"
    # "anualidad media", "anualitat mitjana"
    r"|\banualidad(?:es)? medias?\b|\banualitats? mitj(?:ana|a|anes|es)\b"
)


def _yearly(fact):
    if not isinstance(fact, dict) or fact.get("eur") is not None or fact.get("times") is None:
        return fact
    if not _YEARLY_VALUE.search(normalize(str(fact.get("quote") or ""))):
        return fact
    return {**{name: value for name, value in fact.items() if name != "computed_eur"}, "base": "annual"}


def _classification(fact, tender: dict):
    if not isinstance(fact, dict) or fact.get("required") is not True:
        return fact
    nature, budget = tender.get("contract_nature"), tender.get("budget_eur")
    possible = (not nature or "works" in nature) and (budget is None or budget >= CLASSIFICATION_FROM_EUR)
    return fact if possible else {**fact, "required": False}


def correct_facts(facts: dict, tender: dict) -> dict:
    """Los mismos datos, con las dos correcciones. No cambia el objeto que recibe."""
    corrected = dict(facts)
    for key in ("annual_turnover", "similar_work"):
        if key in corrected:
            corrected[key] = _yearly(corrected[key])
    if "classification" in corrected:
        corrected["classification"] = _classification(corrected["classification"], tender)
    return corrected

"""
Score de una licitacion para un perfil de empresa.

Es una funcion pura: recibe los hechos de la licitacion y el perfil, y
devuelve un total de 0 a 100 con un motivo por cada criterio. No llama a la
IA ni a la base de datos, asi que se puede probar con tests y explicar
punto por punto.

Los pesos son una propuesta inicial, no una verdad medida. Estan en un solo
sitio (WEIGHTS) para poder cambiarlos y ver el efecto.
"""
from datetime import date

from radar.scoring.profiles import Profile

WEIGHTS = {
    "technology": 35,          # la tecnologia es la del perfil
    "scope": 25,               # el tipo de trabajo es el del perfil
    "country_home": 20,        # pais principal
    "country_secondary": 10,   # pais secundario
    "value_in_range": 15,      # importe dentro del tamano de contrato que busca
    "value_unknown": 7,        # importe no informado: ni se premia ni se descarta
    "value_far_out": -20,      # importe muy fuera del rango: resta, y ya no puede ser "encaja"
    "deadline": 5,             # queda margen para preparar la oferta
}

# "Muy fuera del rango": menos de la mitad del minimo o mas del doble del maximo.
# El examen 2 lo pidio: una obra de 37.000 EUR sumaba 85 puntos para un perfil
# que busca 300.000 EUR o mas (docs/decisiones.md, decision 84).
FAR_FACTOR = 2

# Etiquetas segun el total
FIT_THRESHOLD = 70       # "fit": encaja
REVIEW_THRESHOLD = 40    # "review": hay que mirarla; por debajo, "no_fit"


def _reason(code: str, points: int = 0) -> dict:
    return {"code": code, "points": points}


def _discarded(code: str) -> dict:
    return {"score": 0, "label": "discarded", "reasons": [_reason(code)]}


def _days_until(deadline: str, today: str) -> int:
    """Dias desde hoy hasta el plazo. Solo cuenta la fecha: el plazo puede traer hora."""
    return (date.fromisoformat(deadline[:10]) - date.fromisoformat(today)).days


def _is_far_out(value: float, low: float | None, high: float | None) -> bool:
    return (low is not None and value < low / FAR_FACTOR) or (high is not None and value > high * FAR_FACTOR)


def score_tender(tender: dict, profile: Profile, today: str) -> dict:
    """
    Puntua una licitacion para un perfil.

    tender: country, deadline, budget_eur, technology, scope.
            technology vacio significa que la IA aun no ha extraido los hechos.
    today:  fecha en formato AAAA-MM-DD.

    Devuelve {"score": int | None, "label": str, "reasons": [{"code", "points"}]}.
    Etiquetas: fit, review, no_fit, discarded, pending.
    """
    country = tender.get("country")
    deadline = tender.get("deadline") or ""
    days_left = _days_until(deadline, today) if deadline else None

    # 1. Descartes que solo necesitan datos de TED. Van antes de mirar si hay
    #    extraccion: una licitacion vencida no merece esperar a la IA.
    if days_left is not None and days_left < 0:
        return _discarded("deadline_passed")
    is_home = country in profile.home_countries
    if not is_home and country not in profile.secondary_countries:
        return _discarded("country_outside")

    # 2. Sin hechos de la IA no hay score: seria un numero inventado.
    technology, scope = tender.get("technology"), tender.get("scope")
    if not technology:
        return {"score": None, "label": "pending", "reasons": []}

    # 3. Descarte por tipo de trabajo que la empresa no hace.
    if scope in profile.exclude_scopes:
        return _discarded("scope_excluded")

    # 4. Puntos: un motivo por criterio, siempre en el mismo orden.
    reasons = []

    if technology in profile.technologies:
        reasons.append(_reason("technology_match", WEIGHTS["technology"]))
    else:
        reasons.append(_reason("technology_no_match"))

    if scope in profile.scopes:
        reasons.append(_reason("scope_match", WEIGHTS["scope"]))
    else:
        reasons.append(_reason("scope_no_match"))

    if is_home:
        reasons.append(_reason("country_home", WEIGHTS["country_home"]))
    else:
        reasons.append(_reason("country_secondary", WEIGHTS["country_secondary"]))

    if days_left is None:
        deadline_reason = _reason("deadline_unknown")
    elif days_left >= profile.min_days_to_deadline:
        deadline_reason = _reason("deadline_ok", WEIGHTS["deadline"])
    else:
        deadline_reason = _reason("deadline_short")

    value = tender.get("budget_eur")
    low, high = profile.min_value_eur, profile.max_value_eur
    if value is None:
        reasons.append(_reason("value_unknown", WEIGHTS["value_unknown"]))
    elif (low is None or value >= low) and (high is None or value <= high):
        reasons.append(_reason("value_in_range", WEIGHTS["value_in_range"]))
    elif _is_far_out(value, low, high):
        # La resta no pasa de lo que suman los demas criterios: el total nunca baja de 0
        others = sum(reason["points"] for reason in reasons) + deadline_reason["points"]
        reasons.append(_reason("value_far_out", max(WEIGHTS["value_far_out"], -others)))
    else:
        reasons.append(_reason("value_out_of_range"))

    reasons.append(deadline_reason)

    # 5. Total y etiqueta
    total = sum(reason["points"] for reason in reasons)
    if total >= FIT_THRESHOLD:
        label = "fit"
    elif total >= REVIEW_THRESHOLD:
        label = "review"
    else:
        label = "no_fit"
    return {"score": total, "label": label, "reasons": reasons}

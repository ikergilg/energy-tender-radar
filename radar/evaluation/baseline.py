"""
Regla sin IA: tecnologia y alcance a partir del codigo CPV.

Sirve de referencia en la evaluacion. Si esta regla acierta tanto como la IA,
la IA no aporta nada y hay que decirlo. Por eso la regla intenta ser buena:
es la que escribiria una persona con el catalogo CPV delante.

Lo que la regla no puede hacer es leer. Un codigo como 09300000
("electricidad, calefaccion, energia solar y nuclear") no dice cual de las
cuatro cosas se compra; el texto de la licitacion si.
"""

# Prefijo del codigo CPV -> tecnologia. Dentro de un codigo gana el prefijo mas largo.
TECHNOLOGY_RULES = (
    ("0931", "electricity_supply"),   # electricidad
    ("0930", "electricity_supply"),   # electricidad, calefaccion, solar y nuclear: lo mas frecuente
    ("0933", "solar_pv"),             # energia solar, paneles e instalaciones solares
    ("0932", "heat"),                 # vapor, agua caliente, calefaccion urbana
    ("09123", "gas_supply"),          # gas natural
    ("091", "fuels"),                 # combustibles solidos, gaseosos y derivados del petroleo
    ("092", "fuels"),                 # petroleo, carbon y productos derivados
    ("314", "storage"),               # acumuladores, pilas y baterias
    ("3171233", "solar_pv"),          # celulas fotovoltaicas
    ("4526121", "solar_pv"),          # cubiertas con paneles solares
    ("31158", "ev_charging"),         # cargadores
    ("4531", "grid"),                 # instalacion electrica
    ("4523", "grid"),                 # lineas electricas y subestaciones
    ("3117", "grid"),                 # transformadores
    ("312", "grid"),                  # aparatos de distribucion y control de electricidad
    ("3132", "grid"),                 # cables de distribucion electrica
    ("7131", "efficiency"),           # servicios de energia y consultoria de eficiencia
    ("5072", "heat"),                 # mantenimiento de calefaccion central
    ("4533", "heat"),                 # instalacion de calefaccion y climatizacion
    ("4462", "heat"),                 # calderas y radiadores
    ("6531", "electricity_supply"),   # distribucion de electricidad
    ("6521", "gas_supply"),           # distribucion de gas
)

# Divisiones del CPV que son servicios de estudio o ingenieria sin obra
CONSULTING_DIVISIONS = ("71", "72", "73", "79")


def _technology_of(code: str) -> str | None:
    """Tecnologia de un codigo, o None si ninguna regla lo cubre."""
    matches = [(prefix, tech) for prefix, tech in TECHNOLOGY_RULES if code.startswith(prefix)]
    if not matches:
        return None
    return max(matches, key=lambda match: len(match[0]))[1]


def _scope_of(code: str, nature: str) -> str:
    """Alcance segun el codigo que decide y el tipo de contrato de TED."""
    if (code.startswith("09") and not code.startswith("0933")) or code.startswith("65"):
        return "commodity"
    if code.startswith("45") or "works" in nature:
        return "build"
    if code.startswith("50"):
        return "maintenance"
    if code.startswith(CONSULTING_DIVISIONS):
        return "consulting"
    if "supplies" in nature:
        return "equipment"
    return "maintenance"


def baseline_facts(cpv_codes: list[str], contract_nature: str | None) -> dict:
    """
    Tecnologia y alcance sin leer el texto.

    cpv_codes: codigos CPV en el orden de TED (el principal va primero).
    contract_nature: "works", "supplies", "services" o varios separados por comas.
    Decide el primer codigo que tenga regla. Sin regla, la tecnologia es "other".
    """
    nature = contract_nature or ""
    for code in cpv_codes:
        technology = _technology_of(code)
        if technology:
            return {"technology": technology, "scope": _scope_of(code, nature)}
    first = cpv_codes[0] if cpv_codes else ""
    return {"technology": "other", "scope": _scope_of(first, nature)}

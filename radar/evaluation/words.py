"""
Regla sin IA: tecnologia y alcance por las palabras del texto.

Es la segunda referencia de la evaluacion. La regla CPV solo mira un codigo.
Esta regla lee el mismo texto que recibe la IA (el titulo y 500 caracteres de
la descripcion) y busca palabras en espanol, frances, portugues e italiano.
Es lo que se puede hacer sin IA con una tarde de trabajo: si acierta lo mismo,
la IA sobra.

Sin palabras de energia, la tecnologia es "other". No se usa el codigo CPV
para eso: en el examen 1, la regla acierta 56 tecnologias de 60 sin el CPV y
50 con el. Una obra de un colegio lleva codigos secundarios de electricidad
o de calefaccion, y no es de energia. El alcance si usa la regla CPV cuando
ninguna palabra decide: el tipo de contrato casi siempre lo dice.

Como se escribio: mirando solo el examen 1, igual que el prompt. El examen 2
la mide con licitaciones que no ha visto. La historia completa, con sus dos
medidas, esta en evaluation/LEEME.md.

Lo que la regla no puede hacer es pesar. "Suministro electrico del alumbrado"
y "obra del alumbrado" tienen las mismas palabras y son cosas distintas.
"""
import re
import unicodedata

from radar.ai_layer.extractor import DESCRIPTION_MAX_CHARS
from radar.evaluation.baseline import baseline_facts

# Clases de palabras de tecnologia:
# - "installation": algo que se construye o se mantiene.
# - "purchase": energia o combustible que se compra.
# - "electricity": comprar electricidad. Pierde ante cualquier "installation" del
#   mismo texto, porque "generacion de energia electrica con placas solares"
#   habla de una planta, no de una compra.
# - "not_energy": lubricantes y neumaticos. Comparten codigo CPV con los combustibles.
# Un asterisco al final vale por cualquier terminacion: "fotovolt*" cubre "fotovoltaica".
TECHNOLOGY_WORDS = (
    ("installation", "solar_pv", ("fotovolt*", "photovolt*", "solar", "solares", "solaire*", "solare", "solari")),
    ("installation", "wind", ("eolic*", "eolien*", "aerogenerador*")),
    ("installation", "storage", ("bateria*", "batterie*", "almacenamiento", "stockage", "armazenamento",
                                 "accumulo", "acumulador*")),
    ("installation", "ev_charging", ("punto de recarga", "puntos de recarga", "estaciones de recarga",
                                     "infraestructura de recarga", "recarga de vehiculos", "electrolinera*",
                                     "borne de recharge", "bornes de recharge", "recharge de vehicules",
                                     "ricarica", "postos de carregamento", "carregamento de veiculos")),
    ("installation", "grid", ("alumbrado", "eclairage public", "illuminazione pubblica", "iluminacao publica",
                              "subestacion*", "linea electrica", "lineas electricas", "linea de alta tension",
                              "linea alta tension", "instalacion electrica", "instalaciones electricas",
                              "installations electriques", "impianti elettrici", "instalacoes eletricas",
                              "transformador*", "centro de transformacion", "red electrica",
                              "reseau electrique", "onshore power supply")),
    ("installation", "heat", ("calefaccion", "chauffage", "riscaldamento", "teleriscaldamento", "aquecimento",
                              "caldera*", "chaudiere*", "caldaia", "caldaie", "caldeira*", "bomba de calor",
                              "bombas de calor", "pompe a chaleur", "pompes a chaleur", "biomasa", "biomasse",
                              "biomassa", "climatizacion", "climatisation", "climatizzazione",
                              "genie climatique", "installations thermiques", "gestione calore",
                              "red de calor", "reseau de chaleur")),
    ("installation", "efficiency", ("eficiencia energetica", "efficacite energetique", "efficienza energetica",
                                    "rehabilitacion energetica", "renovation energetique",
                                    "riqualificazione energetica", "auditoria energetica",
                                    "auditorias energeticas", "audit energetique", "servicios energeticos",
                                    "gestion energetica", "performance energetique", "ahorro energetico")),
    ("purchase", "gas_supply", ("gas natural", "gaz naturel", "gas naturale", "biometano", "biomethane",
                                "biogas", "biogaz", "gnl", "gas", "gaz")),
    ("purchase", "fuels", ("gasoleo*", "gasoil", "gasolina*", "combustible*", "carburant*", "combustivel",
                           "combustiveis", "diesel", "gazole", "fioul", "fuel", "benzina", "essence",
                           "pellet*", "carbon", "propano", "propane", "butano", "produits petroliers",
                           "productos petroliferos")),
    ("electricity", "electricity_supply", ("energia electrica", "energia eletrica", "energia elettrica",
                                           "enerxia electrica", "energie electrique", "electricidad",
                                           "electricite", "eletricidade", "electricidade", "elettricita",
                                           "suministro electrico", "fornitura elettrica")),
    ("not_energy", "other", ("lubric*", "lubrif*", "aceite*", "grasas", "huile*", "olio", "oli", "oleos",
                             "neumatic*", "pneumati*", "pneus")),
)

# La energia y el combustible que se compran son siempre "commodity"
COMMODITIES = ("electricity_supply", "gas_supply", "fuels")

# Una subasta de ayudas no compra nada. Se mira antes que lo demas, como hace el prompt
SUPPORT_WORDS = ("complement de remuneration", "contrat de remuneration", "tarif d'achat",
                 "regimen de ayudas", "regime d'aide")

# "instalacion" e "installation" en singular son la accion de instalar: una obra.
# En plural son las instalaciones que ya existen, y no dicen nada del alcance.
SCOPE_WORDS = {
    "build": ("obra", "obras", "ejecucion", "construccion", "instalacion", "montaje", "puesta en marcha",
              "llave en mano", "reforma", "rehabilitacion", "renovacion", "sustitucion", "implantacion",
              "travaux", "construction", "realisation", "installation", "pose", "renovation",
              "rehabilitation", "lavori", "realizzazione", "installazione", "costruzione", "empreitada",
              "instalacao", "construcao", "execucao"),
    "maintenance": ("mantenimiento", "conservacion", "explotacion", "maintenance", "entretien",
                    "exploitation", "manutencao", "manutenzione", "gestione", "conduzione"),
    "consulting": ("asistencia tecnica", "assistance a maitrise d'ouvrage", "maitrise d'oeuvre",
                   "redaccion de proyecto", "redaccion del proyecto", "estudio", "estudios", "etude",
                   "etudes", "auditoria*", "audit", "audits", "consultoria", "advisory", "asesoramiento",
                   "direccion de obra", "direccion facultativa", "prestations intellectuelles",
                   "ingenieria", "ingenierie", "progettazione"),
}

# Una palabra de compra solo decide si el texto no habla de obra, mantenimiento ni estudio:
# "suministro e instalacion" es una obra
EQUIPMENT_WORDS = ("suministro*", "fourniture*", "fornitura", "fornecimento", "adquisicion", "acquisition",
                   "achat", "compra", "aquisicao", "acquisto")


def _plain(text: str | None) -> str:
    """Minusculas, sin acentos y con un solo tipo de apostrofo."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return text.replace("’", "'")


def _pattern(words: tuple[str, ...]) -> re.Pattern:
    """Una expresion que encuentra cualquiera de las palabras, enteras."""
    parts = []
    for word in sorted(words, key=len, reverse=True):
        if word.endswith("*"):
            parts.append(re.escape(word[:-1]))
        else:
            parts.append(re.escape(word) + "(?![a-z0-9])")
    return re.compile("(?<![a-z0-9])(?:" + "|".join(parts) + ")")


TECHNOLOGY_PATTERNS = tuple((kind, technology, _pattern(words)) for kind, technology, words in TECHNOLOGY_WORDS)
SUPPORT_PATTERN = _pattern(SUPPORT_WORDS)
SCOPE_PATTERNS = {scope: _pattern(words) for scope, words in SCOPE_WORDS.items()}
EQUIPMENT_PATTERN = _pattern(EQUIPMENT_WORDS)


def _own_title(tender: dict) -> str:
    """
    El titulo sin lo que TED pone delante: "Pais – nombre del codigo CPV – titulo".
    Ese nombre es el codigo CPV escrito en ingles. De el ya se ocupa la regla CPV.
    """
    title = tender.get("title") or ""
    parts = title.split(" – ")
    if len(parts) >= 3 and parts[0].strip() == (tender.get("country") or "").strip():
        return " – ".join(parts[2:])
    return title


def _first(patterns: list[tuple[str, re.Pattern]], text: str) -> str | None:
    """El valor cuya palabra aparece antes en el texto, o None."""
    found = [(match.start(), value) for value, pattern in patterns if (match := pattern.search(text))]
    return min(found)[1] if found else None


def _technology_in(text: str) -> str | None:
    kinds = {kind for kind, _, pattern in TECHNOLOGY_PATTERNS if pattern.search(text)}
    skip = "electricity" if "installation" in kinds else None
    return _first([(technology, pattern) for kind, technology, pattern in TECHNOLOGY_PATTERNS
                   if kind != skip], text)


def _scope_in(title: str, description: str) -> str | None:
    """
    Obra, mantenimiento o estudio: primero el titulo y despues la descripcion.
    Una palabra de compra decide solo si ninguno de los dos habla de otra cosa.
    """
    patterns = list(SCOPE_PATTERNS.items())
    scope = _first(patterns, title) or _first(patterns, description)
    if scope:
        return scope
    return "equipment" if EQUIPMENT_PATTERN.search(title + " " + description) else None


def word_facts(tender: dict) -> dict:
    """
    Tecnologia y alcance por palabras. Primero decide el titulo; si no dice nada,
    la descripcion. Sin palabras, la tecnologia es "other" y el alcance es el de
    la regla CPV.
    """
    title = _plain(_own_title(tender))
    description = _plain((tender.get("description") or "")[:DESCRIPTION_MAX_CHARS])
    fallback = baseline_facts(tender.get("cpv_codes") or [], tender.get("contract_nature"))

    technology = _technology_in(title) or _technology_in(description) or "other"

    if SUPPORT_PATTERN.search(title + " " + description):
        scope = "support"
    elif technology in COMMODITIES:
        scope = "commodity"
    else:
        scope = _scope_in(title, description) or fallback["scope"]
    return {"technology": technology, "scope": scope}

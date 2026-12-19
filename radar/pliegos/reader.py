"""
Lectura del pliego con IA.

La IA recibe los parrafos del pliego que hablan de solvencia, clasificacion,
visita y habilitaciones, y devuelve lo que el pliego exige para presentarse.
Cada dato viene con la frase del pliego de la que sale.

La IA propone y el codigo comprueba. Un dato solo se guarda si:
  1. la frase que cita la IA se encuentra en el pliego (text.locate_quote);
  2. esa frase habla de lo que dice el dato (una frase sobre la visita no
     vale para la solvencia);
  3. la cifra que da la IA esta escrita en esa frase del pliego.
La cita que se guarda es el texto del pliego, no el de la IA. Lo que no pasa
se tira y se cuenta en "dropped". Asi, un dato inventado no llega a la
pagina: como mucho, falta.

La IA no calcula. Si el pliego dice "una vez y media el valor estimado", la
IA devuelve 1,5 y el codigo hace la multiplicacion con el importe oficial.
"""
import json
import re

from groq import RateLimitError
from loguru import logger

from radar.ai_layer.extractor import DailyQuotaExceeded
from radar.pliegos.corrections import correct_facts
from radar.pliegos.text import PASSAGE_BUDGET, locate_quote, normalize, one_line, original_form, select_passages
from radar.settings import GROQ_MODEL, GROQ_PLIEGO_MAX_TOKENS

# Cambia con el prompt o con las reglas de comprobacion. Se guarda con cada lectura.
PLIEGO_PROMPT_VERSION = "p3"
# Versiones anteriores que no se leen otra vez. p3 anade el catalan y las casillas en
# minusculas: ninguna lectura publicada con p2 cambia. Repetirlas gastaria una semana de cuota.
STILL_VALID_VERSIONS = ("p2",)

MAX_TEXT_CHARS = 200
MAX_OTHER = 3
# Un "otro requisito" con una cita mas corta que esto suele ser el titulo de un apartado
MIN_OTHER_WORDS = 8
VISIT_STATUS = ("mandatory", "optional")

SYSTEM_PROMPT = """Eres un lector de pliegos de contratacion publica espanola. Recibes fragmentos de un pliego de clausulas administrativas, cada uno con su numero de pagina. El pliego puede estar en castellano, en catalan o en gallego. Extraes lo que el pliego exige a una empresa para presentarse. No opinas, no resumes y no calculas.

Responde con un unico objeto JSON con exactamente estos campos. Cada campo es un objeto o null:

- annual_turnover: el volumen anual de negocios minimo que se exige (solvencia economica).
  {"eur": numero o null, "times_contract_value": numero o null, "quote": "..."}
  Si el pliego da un importe en euros, ponlo en eur. Si lo da como multiplo del valor estimado del contrato ("una vez y media el valor estimado" y "una vegada i mitja el valor estimat" son 1.5; "el 70 % del valor estimado" es 0.7), ponlo en times_contract_value. Si da las dos cosas, pon las dos. No multipliques: si solo da el multiplo, eur es null.
- similar_work: el importe minimo de obras, servicios o suministros similares que se exige haber hecho (solvencia tecnica).
  {"eur": numero o null, "times_contract_value": numero o null, "years": numero de anos del periodo o null, "quote": "..."}
- no_solvency: solo si el pliego dice de forma expresa que en este contrato no se exige acreditar la solvencia (pasa en el procedimiento abierto simplificado abreviado, tambien llamado supersimplificado).
  {"quote": "..."}
  El quote tiene que incluir la palabra solvencia y las palabras que dicen que no se exige. Si el pliego exige solvencia, o solo copia la regla general de la ley ("se eximira a los licitadores"), no_solvency es null.
- classification: la clasificacion de contratista.
  {"required": true si es obligatoria, false si es voluntaria o sirve como alternativa, "codes": [{"group": "I", "subgroup": "9", "category": "3"}], "quote": "..."}
- site_visit: la visita a las instalaciones antes de ofertar.
  {"status": "mandatory" o "optional", "quote": "..."}
- other: lista de hasta 3 requisitos propios de este contrato que una empresa debe cumplir para presentarse: una habilitacion o autorizacion concreta (por ejemplo, empresa instaladora de baja tension), un certificado concreto (por ejemplo, ISO 9001) o un seguro con su importe.
  [{"text": "el requisito en una frase corta, siempre en castellano aunque el pliego este en otro idioma", "quote": "..."}]
  No incluyas los requisitos generales que la ley pide en cualquier contrato: capacidad de obrar, no estar en prohibicion de contratar, estar al corriente con Hacienda y con la Seguridad Social, la declaracion responsable, la inscripcion en el registro de licitadores, ni una habilitacion "que en su caso sea exigible" sin decir cual. Si no hay requisitos propios, other es [].

Reglas:
- quote es una copia literal de un trozo seguido de los fragmentos, en el idioma del pliego y sin traducir: la frase completa que da el requisito, de 400 caracteres como maximo. No cambies ni una palabra y no unas trozos separados.
- La cifra que pongas tiene que estar escrita dentro de su quote. El quote de annual_turnover y el de similar_work tienen que incluir la cifra o el multiplo.
- Si los fragmentos no dicen algo con claridad, ese campo es null. Un parrafo general que repite la ley sin dar una cifra no es un requisito: null. Una frase que dice que el requisito "no excedera" de un limite es el tope que marca la ley, no el requisito: null.
- Si hay varios lotes con cifras distintas, da las del primer lote.
- No inventes nada. Es mejor null que un dato dudoso."""

_KEYWORDS = {
    "annual_turnover": re.compile(r"volum|negoci|cifra|factura|solv[eè]ncia econ"),
    "similar_work": re.compile(r"obra|obres|servici|servei|suministr|subministr|trabaj|traball|treball|solv[eè]ncia t"),
    "classification": re.compile(r"clas{1,2}ificaci|grup"),
    "site_visit": re.compile(r"visita"),
    "no_solvency": re.compile(r"solv[eè]ncia"),
    # "Otro requisito" tiene que nombrar algo concreto: un seguro, una norma, un carne,
    # una empresa instaladora o un registro de empresas del sector. Sin esto suele ser
    # relleno. "Adscribir medios" no entra: la frase no dice cuales, y a veces son ninguno.
    "other": re.compile(r"\bseguro\b|\basseguran|p[oó]liza|p[oò]lissa|\biso\b|\bune\b"
                        r"|instal(?:·l|\.l|l)?ador|carn[eé]|\brea\b|empres[ae]s acreditad[ae]s"),
}
# Un formulario de casillas ("NO SÍ"): el texto del PDF no trae cual esta marcada.
# Se busca en la cita y justo detras: la IA a veces corta la cita en "...: NO"
# En minusculas solo cuenta con la mayuscula inicial ("Sí No") o con el dibujo de la
# casilla ("☐ Sí ☒ No") o con una barra ("Sí/No"): "y si no se hace" es una frase normal.
_BOX = "[☐☑☒□■]"
_CHECKBOX = re.compile(r"\bNO\s+S[IÍ]\b|\bS[IÍ]\s+NO\b|\bNo\s+Sí\b|\bSí\s+No\b|\b(?i:s[ií]\s*/\s*no)\b"
                       rf"|{_BOX}\s*(?i:s[ií]|no)\b|\b(?i:s[ií]|no)\s*{_BOX}")
# Las instrucciones de un formulario ("Indicar en caso afirmativo") no son su respuesta
_FORM = re.compile(r"\ben caso afirmativo\b|\ben cas afirmatiu\b")
# Un campo sin rellenar: "importe minimo de ______ €", "de ( €)", "de: ---------- euros".
# El organismo no eligio ese requisito: es una opcion del modelo.
_BLANK = re.compile(r"_{3,}|-{4,}|\.{5,}|\(\s*(?:€|euros?)?\s*\)")
BLANK_REACH = 14
# Hasta donde se busca el titulo "SOLVENCIA" delante de una cita que no lo nombra
HEADING_REACH = 120
# Ley 9/2017, art. 159.6 (texto consolidado del BOE): el procedimiento que exime de
# acreditar la solvencia solo vale por debajo de 80.000 euros de valor estimado en
# obras (60.000 en suministros y servicios). Se usa el umbral mas alto.
NO_SOLVENCY_LIMIT_EUR = 80_000
# El pliego lo dice de este contrato y en presente. "Se eximira" es la copia de la ley.
# En catalan no entra "exempts": "estaran exempts d'acreditar la solvencia durant el
# procediment" (visto en un pliego real) quiere decir que se exige y se acredita despues.
_NOT_REQUIRED = re.compile(r"no se exig|no se requier|no procede|no es exigible|no resulta exigible"
                           r"|no es necesari|no s'exigeix|no es requereix|no [eé]s exigible|\bexent[oa]s?\b|\beximid[oa]s?\b")
_NUMBER = re.compile(r"\d[\d.,]*")
# La ley pone un tope a la solvencia que se puede pedir ("no excedera de una vez y
# media el valor estimado"). Esa frase esta en muchos pliegos y no es el requisito.
# En catalan, "la durada no excedeix d'un any" habla de la duracion: no entra.
_CEILING = re.compile(r"no exceder|no podr[aá]n? exceder|no podr[aàá]n? ser superior|no superar[aàá]"
                      r"|no excedir|no podr[aà]n? (?:excedir|superar)|no pot (?:excedir|superar|ser superior)")
# Frases que copian la ley y valen para cualquier contrato. La IA las da a veces
# como "otro requisito". "En su caso" es la marca: el pliego no dice que se exija aqui.
_GENERIC = re.compile(r"\ben su caso\b|\bprohibici[oó]n(?:es)?\b[^.]{0,60}\bcontratar\b|\bcapacidad de obrar\b"
                      r"|\bmedios\b[^.]{0,40}\bsuficientes\b"
                      r"|\bsi (?:s')?escau\b|\bprohibici(?:ó|ons)\b[^.]{0,60}\bcontractar\b|\bcapacitat d'obrar\b"
                      r"|\bmitjans\b[^.]{0,40}\bsuficients\b")
_TIMES_PHRASES = {
    0.5: re.compile(r"la mitad|la meitat"),
    # "Una vegada" suelta es "una vez que": solo vale delante del valor del contrato
    1.0: re.compile(r"\buna vez\b(?! y media)|igual(?: o superior)? al (?:valor|importe|presupuesto|pressupost)"
                    r"|\buna vegada (?:el|l'|del) ?(?:valor|import|pressupost)"),
    1.5: re.compile(r"vez y media|vegada i mitja"),
    2.0: re.compile(r"dos veces|dues vegades|el doble"),
    3.0: re.compile(r"tres veces|tres vegades|el triple"),
}
_YEAR_WORDS = {1: r"un|uno|una", 2: "dos|dues", 3: "tres", 4: "cuatro|quatre", 5: "cinco|cinc",
               6: "seis|sis", 7: "siete|set", 8: "ocho|vuit", 9: "nueve|nou", 10: "diez|deu"}


def _short(text: str) -> str:
    """El texto entero si cabe. Si no, cortado entre dos palabras y con puntos suspensivos."""
    if len(text) <= MAX_TEXT_CHARS:
        return text
    return text[:MAX_TEXT_CHARS - 1].rsplit(" ", 1)[0].rstrip(" ,;:(") + "…"


def build_user_message(tender: dict, passages: list[dict]) -> str:
    """El titulo, el importe oficial y los fragmentos del pliego, cada uno con su pagina."""
    budget = tender.get("budget_eur")
    parts = [
        f"Licitacion: {tender.get('title') or 'N/A'}",
        f"Valor estimado del contrato (dato oficial): {budget:.0f} EUR" if budget else
        "Valor estimado del contrato: no informado",
        "",
        "Fragmentos del pliego:",
    ]
    for passage in passages:
        parts.append(f"\n[Página {passage['page']}]\n{passage['text']}")
    return "\n".join(parts)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _numbers_in(text: str) -> set[float]:
    """Los numeros escritos en un texto, leidos con el formato espanol (1.500,25) y con el ingles (1.5)."""
    found = set()
    for token in _NUMBER.findall(text):
        token = token.rstrip(".,")
        spanish = token.replace(".", "").replace(",", ".")
        for candidate in (spanish, token if "," not in token else ""):
            try:
                found.add(float(candidate))
            except ValueError:
                pass
    return found


def _written(value: float, numbers: set[float], tolerance: float) -> bool:
    return any(abs(value - number) <= tolerance for number in numbers)


def _checked_quote(raw, key: str, pages: list[str]) -> tuple[str, int] | None:
    """
    La frase del pliego que cita la IA, con las palabras del pliego, y su
    pagina. None si no esta en el pliego o no habla del dato.
    """
    if not isinstance(raw, str):
        return None
    located = locate_quote(raw, pages)
    if located is None:
        return None
    page, quote = located
    flat = original_form(pages[page - 1])
    at = flat.find(quote)  # -1 si la cita cruza de una pagina a la siguiente
    after = flat[at + len(quote):at + len(quote) + BLANK_REACH] if at >= 0 else ""
    if (_CHECKBOX.search(quote + after) or _FORM.search(normalize(quote))
            or _BLANK.search(quote) or _BLANK.search(after)):
        return None
    keyword = _KEYWORDS.get(key)
    if keyword and not keyword.search(normalize(quote)):
        if key != "no_solvency" or at < 0:
            return None
        # "SOLVENCIA ... No se exige": si el titulo va justo delante, la cita empieza en el
        before = flat[max(0, at - HEADING_REACH):at]
        headings = list(keyword.finditer(before.lower()))
        if not headings or "." in before[headings[-1].end():]:
            return None
        quote = before[headings[-1].start():] + quote
    return quote, page


def _amount(data: dict, quote: str, tender: dict) -> dict | None:
    """Importe en euros o multiplo del valor del contrato, solo si esta escrito en la cita."""
    numbers = _numbers_in(quote)
    low = normalize(quote)
    if _CEILING.search(low):
        return None

    eur = data.get("eur")
    eur = float(eur) if _is_number(eur) and eur > 0 and _written(eur, numbers, 0.5) else None

    times = data.get("times_contract_value")
    if _is_number(times) and 0 < times <= 20:
        times = float(times)
        phrase = _TIMES_PHRASES.get(times)
        percent = "%" in low or "por cien" in low or "per cent" in low
        if not (_written(times, numbers, 1e-6) or (percent and _written(times * 100, numbers, 1e-6))
                or (phrase is not None and phrase.search(low))):
            times = None
    else:
        times = None

    if eur is None and times is None:
        return None
    fact = {"eur": eur, "times": times}
    budget = tender.get("budget_eur")
    if eur is None and _is_number(budget) and budget > 0:
        # La multiplicacion la hace el codigo, con el importe oficial de la licitacion
        fact["computed_eur"] = round(times * budget, 2)
    return fact


def _years(value, quote: str) -> int | None:
    if not _is_number(value) or int(value) != value or not 1 <= value <= 10:
        return None
    value = int(value)
    low = normalize(quote)
    if _written(value, _numbers_in(quote), 0) or re.search(rf"\b(?:{_YEAR_WORDS[value]})\b", low):
        return value
    return None


def _codes(raw, quote: str) -> list[dict]:
    """Los codigos de clasificacion que estan escritos en la cita, con la letra del grupo en mayuscula."""
    codes = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        group = str(item.get("group") or "").strip()
        subgroup = str(item.get("subgroup") or "").strip()
        category = str(item.get("category") or "").strip()
        if not re.fullmatch(r"[A-V]", group) or not re.fullmatch(r"\d{1,2}", subgroup):
            continue
        short = rf"\b{group}\s*-?\s*{subgroup}\b"
        long_group = rf"(?i:grupo?)\s*:?\s*{group}\b"
        long_subgroup = rf"(?i:subgrupo?)\s*:?\s*{subgroup}\b"

        if not (re.search(short, quote) or (re.search(long_group, quote) and re.search(long_subgroup, quote))):
            continue
        has_category = bool(re.fullmatch(r"[1-6a-fA-F]", category)) and bool(
            re.search(rf"(?i:categor[ií]a)\s*:?\s*{category}\b", quote)
            or re.search(rf"\b{group}\s*-?\s*{subgroup}\s*-\s*{category}\b", quote))
        code = {"group": group, "subgroup": subgroup, "category": category if has_category else None}
        if code not in codes:
            codes.append(code)
    return codes[:6]


def validate_reading(data, pages: list[str], tender: dict) -> dict:
    """
    Comprueba la respuesta de la IA contra el texto del pliego. Devuelve solo
    los datos que pasan, cada uno con su cita y su pagina, y "dropped": cuantos
    datos dio la IA que no pasaron. Lanza ValueError si la respuesta no es un objeto.
    """
    if not isinstance(data, dict):
        raise ValueError("la respuesta no es un objeto JSON")
    facts: dict = {}
    dropped = 0

    for key in ("annual_turnover", "similar_work"):
        raw = data.get(key)
        if raw is None:
            continue
        checked = _checked_quote(raw.get("quote"), key, pages) if isinstance(raw, dict) else None
        amount = _amount(raw, checked[0], tender) if checked else None
        if amount is None:
            dropped += 1
            continue
        if key == "similar_work":
            amount["years"] = _years(raw.get("years"), checked[0])
        facts[key] = {**amount, "quote": checked[0], "page": checked[1]}

    raw = data.get("no_solvency")
    if raw is not None:
        checked = _checked_quote(raw.get("quote"), "no_solvency", pages) if isinstance(raw, dict) else None
        budget = tender.get("budget_eur")
        if (checked and _NOT_REQUIRED.search(normalize(checked[0]))
                and _is_number(budget) and budget < NO_SOLVENCY_LIMIT_EUR
                and "annual_turnover" not in facts and "similar_work" not in facts):
            facts["no_solvency"] = {"quote": checked[0], "page": checked[1]}
        else:
            dropped += 1

    raw = data.get("classification")
    if raw is not None:
        checked = _checked_quote(raw.get("quote"), "classification", pages) if isinstance(raw, dict) else None
        if checked is None:
            dropped += 1
        else:
            quote, page = checked
            required = raw.get("required")
            codes = _codes(raw.get("codes"), quote)
            if not codes and _GENERIC.search(normalize(quote)):
                dropped += 1  # "la clasificacion que corresponda, en su caso" no dice si se exige
            else:
                facts["classification"] = {
                    "required": required if isinstance(required, bool) else None,
                    "codes": codes, "quote": quote, "page": page,
                }

    raw = data.get("site_visit")
    if raw is not None:
        checked = _checked_quote(raw.get("quote"), "site_visit", pages) if isinstance(raw, dict) else None
        if checked is None or raw.get("status") not in VISIT_STATUS:
            dropped += 1
        else:
            facts["site_visit"] = {"status": raw["status"], "quote": checked[0], "page": checked[1]}

    other = []
    raw = data.get("other")
    for item in raw if isinstance(raw, list) else []:
        text = one_line(item.get("text") or "") if isinstance(item, dict) and isinstance(item.get("text"), str) else ""
        checked = _checked_quote(item.get("quote"), "other", pages) if text else None
        if (checked is None or len(checked[0].split()) < MIN_OTHER_WORDS
                or _GENERIC.search(normalize(checked[0]))):
            dropped += 1
        elif len(other) < MAX_OTHER:
            other.append({"text": _short(text), "quote": checked[0], "page": checked[1]})
    if other:
        facts["other"] = other

    facts["dropped"] = dropped
    return correct_facts(facts, tender)


def _ask(client, tender: dict, passages: list[dict]):
    return client.chat.completions.create(
        model=GROQ_MODEL,
        max_tokens=GROQ_PLIEGO_MAX_TOKENS,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_message(tender, passages)},
        ],
    )


def read_pliego(tender: dict, pages: list[str], client) -> dict | None:
    """
    Lee un pliego (el texto de sus paginas). Devuelve {"status", "facts"}:
      - "ok": la IA contesto; facts lleva los datos comprobados (puede ir vacio);
      - "no_passages": el pliego no tiene ningun apartado de los que se buscan,
        y no se llama a la IA.
    Devuelve None si la llamada falla o la respuesta no sirve: se reintenta
    otro dia. Lanza DailyQuotaExceeded si la cuota diaria esta agotada.
    """
    passages = select_passages(pages)
    if not passages:
        return {"status": "no_passages", "facts": {}}
    try:
        try:
            response = _ask(client, tender, passages)
        except Exception as error:
            # 413: la peticion no cabe en el limite por minuto del plan. Un intento mas, con la mitad de texto
            if getattr(error, "status_code", None) != 413:
                raise
            used = sum(len(passage["text"]) for passage in passages)
            passages = select_passages(pages, budget=min(PASSAGE_BUDGET, used) // 2)
            if not passages:
                return None
            logger.warning(f"Pliego demasiado largo para una peticion ({tender.get('id')}): se envia la mitad")
            response = _ask(client, tender, passages)
        return {"status": "ok",
                "facts": validate_reading(json.loads(response.choices[0].message.content), pages, tender)}
    except json.JSONDecodeError as error:
        logger.error(f"La IA no devolvio JSON valido al leer el pliego ({tender.get('id')}): {error}")
    except ValueError as error:
        logger.error(f"Lectura de pliego descartada ({tender.get('id')}): {error}")
    except RateLimitError as error:
        if "per day" in str(error):
            raise DailyQuotaExceeded(str(error)) from error
        logger.error(f"Limite por minuto de Groq al leer un pliego: {error}")
    except Exception as error:
        logger.error(f"Error inesperado al leer el pliego ({tender.get('id')}): {error}")
    return None

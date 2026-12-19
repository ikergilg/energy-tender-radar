"""
Traduccion de los "otros requisitos" del pliego al ingles y al catalan.

El lector (reader.py) escribe cada requisito en castellano. Es el unico
texto libre de la IA en una lectura: el resto son cifras, codigos y la cita
literal del pliego. Sin este paso, la pagina en ingles o en catalan ensena
ese titulo en castellano.

Es un paso aparte del lector y no cambia su prompt: las lecturas guardadas
no se repiten. Cada llamada traduce hasta 10 textos pendientes, y la tanda
de un dia normal (como mucho 5 pliegos) cabe en una o dos.

La IA propone y el codigo comprueba: una traduccion solo se guarda si tiene
las mismas cifras que el texto en castellano (same_figures). Si no, se
guarda vacia y la pagina ensena el castellano. La cita no se traduce nunca:
es la prueba, con las palabras del pliego.
"""
import json
import re
from collections import Counter

from groq import Groq
from loguru import logger

from radar.pliegos.text import one_line
from radar.processing.database import pliego_readings, save_pliego_readings
from radar.settings import GROQ_API_KEY, GROQ_MAX_RETRIES, GROQ_MODEL, GROQ_PLIEGO_MAX_TOKENS

LANGUAGES = ("en", "ca")
# Textos por llamada. Prueba del 19/12/2026 con los 17 publicados: con todos en una
# llamada, la IA devolvio 10 y callo el resto. Con 10 y con 7 los devolvio todos.
MAX_TEXTS = 10
# Llamadas por ejecucion: lo que no cabe espera a la siguiente
MAX_CALLS = 3
# Una traduccion mucho mas larga que el original (200) lleva algo anadido
MAX_TRANSLATION_CHARS = 300

SYSTEM_PROMPT = """Traduces requisitos cortos de pliegos de contratacion publica espanola. Recibes un objeto JSON {"items": [{"n": 1, "es": "..."}]}. Responde con un unico objeto JSON {"items": [{"n": 1, "en": "...", "ca": "..."}]}, con los mismos n.

Reglas:
- en es la traduccion al ingles y ca es la traduccion al catalan. Cada una es una frase corta que dice lo mismo que es: no anadas, no quites y no expliques nada.
- Copia igual las siglas y los nombres de normas y registros (ISO 9001, UNE-EN, RITE, IBTE, Real Decreto 337/2014).
- No cambies ningun digito de una cifra y no escribas un numero con letras. En ingles, un importe lleva la coma de miles y el punto decimal: "62.537,74 €" es "€62,537.74" y "600.000 €" es "€600,000". En catalan, el importe se copia igual."""

_NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def _figures(text: str) -> Counter:
    """Los numeros de un texto, solo con sus digitos: "281.025,07" y "281,025.07" son el mismo."""
    return Counter(re.sub(r"\D", "", token) for token in _NUMBER.findall(text))


def same_figures(spanish: str, translation: str) -> bool:
    """True si la traduccion lleva los mismos numeros que el texto en castellano, ni uno mas ni uno menos."""
    return _figures(spanish) == _figures(translation)


def _others(reading: dict) -> list[dict]:
    other = (reading.get("facts") or {}).get("other")
    return [item for item in other if isinstance(item, dict) and isinstance(item.get("text"), str)
            and item["text"]] if isinstance(other, list) else []


def _pending(item: dict) -> bool:
    return any(not isinstance(item.get(f"text_{lang}"), str) for lang in LANGUAGES)


def untranslated(readings: list[dict] | None = None) -> list[str]:
    """Los requisitos en castellano que aun no tienen traduccion, sin repetir y en orden."""
    readings = pliego_readings() if readings is None else readings
    return list(dict.fromkeys(item["text"] for reading in readings for item in _others(reading) if _pending(item)))


def _checked(spanish: str, raw) -> str:
    """La traduccion en una linea, o "" si no vale: vacia, demasiado larga o con otras cifras."""
    text = one_line(raw) if isinstance(raw, str) else ""
    if not text or len(text) > MAX_TRANSLATION_CHARS or not same_figures(spanish, text):
        return ""
    return text


def _ask(client, texts: list[str]) -> dict[str, dict[str, str]]:
    """Una llamada: {texto en castellano: {"en": ..., "ca": ...}}. Solo los textos que la IA contesta."""
    request = {"items": [{"n": n, "es": text} for n, text in enumerate(texts, start=1)]}
    response = client.chat.completions.create(
        model=GROQ_MODEL,
        max_tokens=GROQ_PLIEGO_MAX_TOKENS,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(request, ensure_ascii=False)},
        ],
    )
    data = json.loads(response.choices[0].message.content)
    items = data.get("items") if isinstance(data, dict) else None
    answers = {}
    for item in items if isinstance(items, list) else []:
        n = item.get("n") if isinstance(item, dict) else None
        if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(texts):
            spanish = texts[n - 1]
            answers[spanish] = {lang: _checked(spanish, item.get(lang)) for lang in LANGUAGES}
    return answers


def translate_others(client=None, *, max_texts: int = MAX_TEXTS, max_calls: int = MAX_CALLS) -> int:
    """
    Traduce los requisitos pendientes de las lecturas guardadas y los guarda
    en cada lectura como text_en y text_ca. Hace como mucho max_calls
    llamadas a la IA, cada una con max_texts textos. Devuelve cuantos textos
    distintos quedan resueltos.

    Un fallo de una llamada (cuota, red, respuesta que no es JSON) no guarda
    nada de esa llamada, corta la tanda y no para la ejecucion: los textos
    esperan a la siguiente.
    """
    readings = pliego_readings()
    texts = untranslated(readings)[:max_texts * max_calls]
    if not texts:
        return 0
    if client is None:
        if not GROQ_API_KEY:
            return 0
        client = Groq(api_key=GROQ_API_KEY, max_retries=GROQ_MAX_RETRIES)
    answers = {}
    for start in range(0, len(texts), max_texts):
        try:
            answers.update(_ask(client, texts[start:start + max_texts]))
        except Exception as error:
            logger.warning(f"Requisitos de pliego sin traducir ({len(texts) - len(answers)}), "
                           f"se intenta en la proxima ejecucion: {error}")
            break
    if not answers:
        return 0

    changed = []
    for reading in readings:
        touched = False
        for item in _others(reading):
            answer = answers.get(item["text"])
            if answer and _pending(item):
                item.update({f"text_{lang}": answer[lang] for lang in LANGUAGES})
                touched = True
        if touched:
            changed.append(reading)
    save_pliego_readings(changed)
    rejected = sum(1 for answer in answers.values() if not all(answer.values()))
    logger.info(f"Requisitos de pliego traducidos: {len(answers)} de {len(texts)}"
                f"{f', {rejected} con una traduccion descartada' if rejected else ''}")
    return len(answers)

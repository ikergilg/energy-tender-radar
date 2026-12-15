"""
El texto de un pliego: sacarlo del PDF, elegir que se envia a la IA y
comprobar despues que una cita esta de verdad en el documento.

Un pliego tiene de 30 a 80 paginas, unas 50.000 palabras-token. La cuota
gratuita de IA admite unas 8.000 por minuto. Por eso el codigo busca primero
los parrafos que hablan de solvencia, clasificacion, visita y habilitaciones,
y solo esos van a la IA. La IA no ve el resto del documento.
"""
import io
import re
import unicodedata
from difflib import SequenceMatcher

from pypdf import PdfReader

# Limites: el PDF viene de fuera
MAX_PAGES = 400
MAX_PAGE_CHARS = 20_000
# Menos texto que esto en todo el documento: es un escaneado, no hay nada que leer
MIN_TEXT_CHARS = 500
# Una cita mas corta no prueba nada: "la visita" esta en cualquier pliego
MIN_QUOTE_TOKENS = 4
# Parte de las palabras de la cita que tienen que estar en el pliego, en el mismo orden
MIN_COVERAGE = 0.85
# Texto del pliego que se guarda como cita, como maximo
MAX_QUOTE_CHARS = 700

# Caracteres que se envian a la IA como maximo (unos 3.500 tokens)
PASSAGE_BUDGET = 12_000
# Texto que se toma antes y despues de cada palabra clave
BEFORE, AFTER = 250, 850

# Palabras que marcan los apartados que interesan, con su peso. En castellano,
# catalan y gallego: son las lenguas de los pliegos que publica PLACSP.
ANCHORS = tuple((re.compile(pattern, re.IGNORECASE), weight) for pattern, weight in (
    (r"volum(?:en|e)? anual", 3),
    (r"cifra anual de negocio", 3),
    (r"solv[eè]ncia econ[oòó]mica", 2),
    (r"solv[eè]ncia t[eèé]cnica", 2),
    (r"relaci[oó]n? (?:de (?:las |los |les |els )?|dels |d['’])(?:principales |principals )?"
     r"(?:obras|obres|servicios|serveis|suministros|subministraments|trabajos|traballos|treballs)", 2),
    (r"\bgrup[o]?\b[^.]{0,40}\bsubgrup[o]?\b", 4),
    (r"clas{1,2}ificaci[oó]n?", 1),
    (r"\bvisit(?:as?|es)\b", 2),
    (r"habilitaci[oó]n?", 1),
    (r"adscripci[oó]n? de (?:los |els )?(?:medios|mitjans)|compromiso de adscripci[oó]n|comprom[ií]s d['’]adscripci[oó]", 1),
))
# Un parrafo con una cifra o un grupo de clasificacion dice algo concreto.
# Uno sin nada de esto suele ser el texto general de la ley.
VALUE = re.compile(
    r"\d{1,3}(?:\.\d{3})+(?:,\d+)?\s*(?:€|euros?\b|eur\b)|\d+(?:,\d+)?\s*(?:€|euros?\b)"
    r"|vez y media|veces y media|veces el (?:valor|importe|presupuesto)"
    r"|vegada i mitja|vegades el (?:valor|import|pressupost)"
    r"|\bgrup[o]?\b[^.]{0,40}\bsubgrup[o]?\b",
    re.IGNORECASE,
)
VALUE_BONUS = 3

_QUOTES = str.maketrans({
    "“": '"', "”": '"', "«": '"', "»": '"', "‘": "'", "’": "'",
    # Todas las rayas y guiones tipograficos pasan al guion simple
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
})
_LINE_HYPHEN = re.compile(r"(\w)-[ \t]*\n\s*(\w)")


def pdf_pages(data: bytes, max_pages: int = MAX_PAGES) -> list[str]:
    """
    Texto de cada pagina de un PDF. Lanza ValueError si los datos no son un
    PDF que se pueda leer, o si tiene mas de max_pages paginas.
    Solo se saca texto: no se ejecuta ni se abre nada de lo que lleve dentro.
    """
    if not data.startswith(b"%PDF"):
        raise ValueError("el documento no es un PDF")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Muchos pliegos firmados van "cifrados" con la clave vacia
            reader.decrypt("")
        count = len(reader.pages)
        if count == 0 or count > max_pages:
            raise ValueError(f"el PDF tiene {count} paginas (maximo {max_pages})")
        return [(page.extract_text() or "")[:MAX_PAGE_CHARS] for page in reader.pages]
    except ValueError:
        raise
    except Exception as error:  # pypdf lanza muchos tipos distintos con un PDF roto
        raise ValueError(f"el PDF no se puede leer: {error}") from error


def has_text(pages: list[str]) -> bool:
    """False si el PDF es un escaneado: paginas sin texto, o con un sello y poco mas."""
    return sum(len(page.strip()) for page in pages) >= MIN_TEXT_CHARS


def one_line(text: str) -> str:
    """El texto en una linea: une las palabras cortadas a final de linea y quita espacios de mas."""
    return " ".join(_LINE_HYPHEN.sub(r"\1\2", text).split())


def normalize(text: str) -> str:
    """
    Forma del texto para comparar una cita con el documento: en una linea, en
    minusculas y con las comillas y las rayas tipograficas pasadas a las simples.
    """
    return one_line(unicodedata.normalize("NFKC", text).translate(_QUOTES)).casefold()


# Una palabra o un numero con sus separadores ("450.000,00"). La puntuacion no cuenta
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
# Marcas con las que la IA dice "aqui me salto un trozo"
_ELLIPSIS = re.compile(r"\.{3,}|…")


def original_form(text: str) -> str:
    """El texto en una linea, con sus mayusculas, y con comillas y guiones simples."""
    return one_line(unicodedata.normalize("NFKC", text).translate(_QUOTES))


def _tokens(text: str) -> list[tuple[str, int, int]]:
    return [(match.group(0).casefold(), match.start(), match.end()) for match in _TOKEN.finditer(text)]


def _locate_in(text: str, wanted: list[str], gaps: bool) -> str | None:
    """El trozo de text que corresponde a las palabras de la cita, o None."""
    tokens = _tokens(text)
    words = [token for token, _, _ in tokens]
    if len(set(wanted) & set(words)) < MIN_COVERAGE * len(set(wanted)):
        return None
    # La cita verdadera contiene el trozo seguido mas largo que comparten las dos listas
    anchor = SequenceMatcher(None, words, wanted, autojunk=False).find_longest_match()
    if anchor.size < 2:
        return None
    # Cuanto puede ocupar la cita en el pliego: casi lo mismo, o mas si la IA aviso de un salto
    limit = int(len(wanted) * (2.5 if gaps else 1.25)) + (10 if gaps else 3)
    low = max(0, anchor.a - limit)
    high = min(len(words), anchor.a + anchor.size + limit)
    blocks = [block for block in
              SequenceMatcher(None, words[low:high], wanted, autojunk=False).get_matching_blocks()
              # Una palabra suelta que coincide ("de", "la") no cuenta: esta en todas partes
              if block.size >= 2]
    if not blocks:
        return None
    covered = sum(block.size for block in blocks)
    # Si la cita empieza o acaba con una palabra cambiada, el trozo del pliego
    # se alarga esas mismas palabras: la cifra del final no se queda fuera
    head = blocks[0].b
    tail = len(wanted) - (blocks[-1].b + blocks[-1].size)
    first = max(0, low + blocks[0].a - head)
    last = min(len(words) - 1, low + blocks[-1].a + blocks[-1].size - 1 + tail)
    if covered < MIN_COVERAGE * len(wanted) or last - first + 1 > limit:
        return None
    found = text[tokens[first][1]:tokens[last][2]]
    return found if len(found) <= MAX_QUOTE_CHARS else None


def locate_quote(quote: str | None, pages: list[str]) -> tuple[int, str] | None:
    """
    Busca en el pliego la frase que cita la IA. Devuelve (pagina, texto), con la
    pagina desde 1 y el texto tal como esta escrito en el pliego. Devuelve None
    si la frase no esta.

    El texto que se devuelve es siempre el del documento, no el de la IA. La
    IA a veces cambia una tilde o se salta una palabra: eso se perdona, porque
    casi todas las palabras tienen que estar, en el mismo orden y juntas. Unas
    palabras repartidas por la pagina no son una cita. Si la IA marca un salto
    con puntos suspensivos, el texto devuelto incluye el trozo saltado.
    """
    form = original_form(quote or "")
    gaps = bool(_ELLIPSIS.search(form))
    wanted = [token for token, _, _ in _tokens(_ELLIPSIS.sub(" ", form))]
    if len(wanted) < MIN_QUOTE_TOKENS:
        return None
    texts = [original_form(page) for page in pages]
    for number, text in enumerate(texts, 1):
        found = _locate_in(text, wanted, gaps)
        if found:
            return number, found
    # Una cita puede empezar en una pagina y acabar en la siguiente
    for number in range(1, len(texts)):
        found = _locate_in(texts[number - 1] + " " + texts[number], wanted, gaps)
        if found:
            return number, found
    return None


def _windows(text: str) -> list[dict]:
    """Trozos de una pagina alrededor de cada palabra clave, ya unidos si se pisan."""
    spans = []
    for pattern, weight in ANCHORS:
        for match in pattern.finditer(text):
            spans.append((max(0, match.start() - BEFORE), min(len(text), match.start() + AFTER), weight))
    spans.sort()
    merged: list[list] = []
    for start, end, weight in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
            merged[-1][2] += weight
        else:
            merged.append([start, end, weight])
    windows = []
    for start, end, weight in merged:
        piece = text[start:end].strip()
        windows.append({"start": start, "text": piece,
                        "score": weight + (VALUE_BONUS if VALUE.search(piece) else 0)})
    return windows


def select_passages(pages: list[str], budget: int = PASSAGE_BUDGET) -> list[dict]:
    """
    Los trozos del pliego que se envian a la IA: [{"page": 12, "text": "..."}],
    en el orden del documento y sin pasar de budget caracteres en total.

    Si no cabe todo, entran primero los trozos con mas palabras clave y los
    que llevan una cifra o un grupo de clasificacion.
    """
    candidates = []
    for number, page in enumerate(pages, 1):
        for window in _windows(one_line(page)):
            candidates.append({"page": number, **window})
    candidates.sort(key=lambda c: (-c["score"], c["page"], c["start"]))

    chosen, used = [], 0
    for candidate in candidates:
        if used + len(candidate["text"]) <= budget:
            chosen.append(candidate)
            used += len(candidate["text"])
    chosen.sort(key=lambda c: (c["page"], c["start"]))
    return [{"page": c["page"], "text": c["text"]} for c in chosen]

"""
Duplicados entre fuentes: la misma licitacion en PLACSP y en TED.

Una licitacion espanola por encima del umbral europeo sale en los dos sitios.
En el radar se queda la fila de TED, que es la fuente comun a todos los paises
y la que el pipeline ya tenia. La fila de PLACSP se oculta.

Regla: una fila de PLACSP es un duplicado solo si la misma licitacion esta de
verdad entre las filas que TED nos ha dado. No basta con que PLACSP diga que
se envio a TED: en una comprobacion con datos reales (2026-12-02), 2 de 5
licitaciones marcadas asi no estaban en nuestra descarga de TED, y ocultarlas
las habria dejado fuera del radar.

TED no publica el pliego. La fila de PLACSP si: antes de ocultarla, sus
condiciones (documentos, criterios, garantias) pasan a la fila de TED. Por eso
ted_twins dice, de cada duplicado, cual es su fila de TED.

Dos formas de reconocer la misma licitacion:
  1. El identificador del procedimiento en TED. PLACSP lo da en la marca
     UUID schemeName="TED" y TED en su campo procedure-identifier. Es exacto.
  2. Sin identificador (las plataformas autonomicas no lo envian): mismo plazo
     y mismo titulo. TED escribe "Pais - categoria CPV - objeto", y el objeto
     es el titulo original.
"""
import unicodedata

# La raya con la que TED separa las partes de un titulo
TED_DASH = " – "

# Letras y cifras minimas para comparar por titulo. Un titulo corto, como
# "Suministro de gasoleo", lo publican muchos organismos el mismo dia: en la
# duda, la fila se ensena. Un duplicado a la vista es mejor que una licitacion oculta.
MIN_TITLE_CHARS = 25


def _normalize(text: str | None) -> str:
    """Solo letras y cifras, en minuscula y sin acentos: lo que no cambia de una fuente a otra."""
    plain = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in plain.casefold() if char.isalnum())


def _ted_object(title: str | None) -> str:
    """El objeto de un titulo de TED: lo que va despues de pais y categoria."""
    parts = (title or "").split(TED_DASH, 2)
    return parts[2] if len(parts) == 3 else (title or "")


def _same_title(a: str, b: str) -> bool:
    """Iguales, o uno es el principio del otro (una fuente puede cortar el titulo)."""
    if len(a) < MIN_TITLE_CHARS or len(b) < MIN_TITLE_CHARS:
        return False
    return a.startswith(b) or b.startswith(a)


def _publication_order(ted_id: str) -> tuple[int, int]:
    """El orden de publicacion de un anuncio de TED: "826861-2026" es el 826861 de 2026."""
    number, _, year = ted_id.partition("-")
    return (int(year), int(number)) if number.isdigit() and year.isdigit() else (0, 0)


def superseded_notices(ted_rows: list[dict]) -> dict[str, str]:
    """
    Anuncios de TED que otro mas nuevo corrige: {id del antiguo: id del vigente}.

    TED publica una correccion como un anuncio nuevo y deja el antiguo en la
    busqueda de abiertos, con su plazo antiguo. Cada fila necesita: id, title,
    procedure_id y corrects (la marca de TED "este anuncio corrige a...").

    Regla prudente: mismo procedimiento, mismo titulo y el mas nuevo lleva la
    marca. Sin marca se ensenan los dos: pueden ser anuncios distintos.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in ted_rows:
        if row.get("procedure_id") and row.get("id"):
            groups.setdefault((row["procedure_id"], _normalize(row.get("title"))), []).append(row)
    replaced = {}
    for rows in groups.values():
        newest = max(rows, key=lambda row: _publication_order(row["id"]))
        if newest.get("corrects"):
            replaced.update({row["id"]: newest["id"] for row in rows if row["id"] != newest["id"]})
    return replaced


def ted_twins(placsp_rows: list[dict], ted_rows: list[dict]) -> dict[str, str]:
    """
    Cada fila de PLACSP que es la misma licitacion que una fila de TED, con el
    id de esa fila de TED: {id de PLACSP: id de TED}.
    Cada fila necesita: id, title, deadline, procedure_id y country.
    Si TED tiene varios anuncios de la misma licitacion, vale el que da el mismo
    plazo que PLACSP; si ninguno lo da, el mas nuevo.
    """
    ted_rows = sorted(ted_rows, key=lambda row: _publication_order(row["id"]))
    procedures: dict[str, list[dict]] = {}
    for row in ted_rows:
        if row.get("procedure_id"):
            procedures.setdefault(row["procedure_id"], []).append(row)
    # Titulos de TED en Espana, agrupados por dia de plazo, con el id de su fila
    titles_by_deadline: dict[str, list[tuple[str, str]]] = {}
    for row in ted_rows:
        deadline = (row.get("deadline") or "")[:10]
        if row.get("country") == "Spain" and deadline:
            titles_by_deadline.setdefault(deadline, []).append(
                (_normalize(_ted_object(row.get("title"))), row["id"]))

    twins = {}
    for row in placsp_rows:
        deadline = (row.get("deadline") or "")[:10]
        notices = procedures.get(row.get("procedure_id") or "")
        if notices:
            same_deadline = [n for n in notices if (n.get("deadline") or "")[:10] == deadline]
            twins[row["id"]] = (same_deadline or notices)[-1]["id"]
            continue
        title = _normalize(row.get("title"))
        candidates = titles_by_deadline.get(deadline, [])
        match = next((ted_id for other, ted_id in reversed(candidates) if _same_title(title, other)), None)
        if match:
            twins[row["id"]] = match
    return twins


def ted_duplicates(placsp_rows: list[dict], ted_rows: list[dict]) -> list[str]:
    """Ids de las filas de PLACSP que son la misma licitacion que una fila de TED, en orden."""
    return sorted(ted_twins(placsp_rows, ted_rows))

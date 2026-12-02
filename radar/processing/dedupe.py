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


def ted_duplicates(placsp_rows: list[dict], ted_rows: list[dict]) -> list[str]:
    """
    Ids de las filas de PLACSP que son la misma licitacion que una fila de TED.
    Cada fila necesita: id, title, deadline, procedure_id y country.
    """
    procedures = {row["procedure_id"] for row in ted_rows if row.get("procedure_id")}
    # Titulos de TED en Espana, agrupados por dia de plazo
    titles_by_deadline: dict[str, list[str]] = {}
    for row in ted_rows:
        deadline = (row.get("deadline") or "")[:10]
        if row.get("country") == "Spain" and deadline:
            titles_by_deadline.setdefault(deadline, []).append(_normalize(_ted_object(row.get("title"))))

    duplicates = []
    for row in placsp_rows:
        if row.get("procedure_id") and row["procedure_id"] in procedures:
            duplicates.append(row["id"])
            continue
        title = _normalize(row.get("title"))
        candidates = titles_by_deadline.get((row.get("deadline") or "")[:10], [])
        if any(_same_title(title, other) for other in candidates):
            duplicates.append(row["id"])
    return sorted(duplicates)

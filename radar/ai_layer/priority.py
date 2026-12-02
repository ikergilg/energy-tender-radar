"""
Orden de prioridad para la extraccion con IA.

La cuota diaria de IA es limitada (unas 120 extracciones) y hay mas de mil
licitaciones abiertas. Estas reglas deciden, sin gastar cuota, cuales se
envian primero, cuales no se envian nunca y como se reparte la cuota entre
las fuentes (TED y PLACSP).
"""
from collections.abc import Collection


def prioritize(
    tenders: list[dict],
    today: str,
    preferred_countries: Collection[str] = (),
) -> list[dict]:
    """
    Devuelve las licitaciones que merecen extraccion, ya ordenadas.

    Nunca se envian:
      - avisos que no son licitaciones (contratos adjudicados, modificaciones,
        o filas antiguas sin tipo de aviso);
      - licitaciones con el plazo vencido. today va en formato AAAA-MM-DD,
        que se compara bien como texto.
    Una licitacion sin plazo informado si se envia: puede seguir abierta.

    Orden: primero los paises preferidos; dentro de cada grupo, las mas
    recientes; a igualdad de fecha, id descendente para que el orden sea estable.
    """
    preferred = set(preferred_countries)
    open_tenders = [
        t for t in tenders
        if t.get("form_type") == "competition"
        and (not t.get("deadline") or t["deadline"] >= today)
    ]
    # Dos ordenaciones estables: la segunda (pais preferido) conserva el orden de la primera
    open_tenders.sort(
        key=lambda t: (t.get("publication_date") or "", t.get("id") or ""), reverse=True
    )
    open_tenders.sort(key=lambda t: t.get("country") not in preferred)
    return open_tenders


def take_turns(tenders: list[dict]) -> list[dict]:
    """
    Reparte la cuota entre las fuentes: una licitacion de cada fuente, por turnos.

    Recibe la lista ya ordenada por prioridad y conserva ese orden dentro de
    cada fuente. Sin esto, una fuente con muchas licitaciones recientes (PLACSP
    al empezar, con unas 300 de golpe) dejaria a la otra sin cuota durante dias.

    El reparto vale para cualquier corte de la lista: la cuota puede acabarse
    antes de lo previsto. Cuando una fuente se queda sin pendientes, la otra
    usa toda la cuota que sobra.
    """
    queues: dict[str | None, list[dict]] = {}
    for tender in tenders:
        queues.setdefault(tender.get("source"), []).append(tender)
    ordered = []
    position = 0
    while len(ordered) < len(tenders):
        for queue in queues.values():
            if position < len(queue):
                ordered.append(queue[position])
        position += 1
    return ordered

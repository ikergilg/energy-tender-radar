"""
Tests del orden de prioridad: que licitaciones merecen gastar cuota de IA
y en que orden. Son reglas puras, sin IA ni base de datos.
"""
from radar.ai_layer.priority import prioritize

TODAY = "2026-11-30"


def tender(id, country="Poland", date="2026-11-20", deadline="2026-12-20", form_type="competition"):
    return {"id": id, "country": country, "publication_date": date,
            "deadline": deadline, "form_type": form_type}


def test_results_and_unknown_notice_types_are_never_sent():
    kept = prioritize([tender("A"), tender("B", form_type="result"), tender("C", form_type=None)], TODAY)
    assert [t["id"] for t in kept] == ["A"]


def test_expired_deadline_is_never_sent():
    kept = prioritize([tender("A", deadline="2026-11-29"), tender("B", deadline="2026-11-30")], TODAY)
    assert [t["id"] for t in kept] == ["B"]


def test_missing_deadline_is_still_sent():
    kept = prioritize([tender("A", deadline=""), tender("B", deadline=None)], TODAY)
    assert {t["id"] for t in kept} == {"A", "B"}


def test_preferred_countries_go_first_then_newest():
    kept = prioritize([
        tender("P-old", country="Poland", date="2026-11-01"),
        tender("P-new", country="Poland", date="2026-11-29"),
        tender("S-old", country="Spain", date="2026-11-02"),
        tender("S-new", country="Spain", date="2026-11-28"),
    ], TODAY, preferred_countries=("Spain",))
    assert [t["id"] for t in kept] == ["S-new", "S-old", "P-new", "P-old"]


def test_same_day_is_ordered_by_id_descending():
    kept = prioritize([tender("100-2026"), tender("200-2026")], TODAY)
    assert [t["id"] for t in kept] == ["200-2026", "100-2026"]

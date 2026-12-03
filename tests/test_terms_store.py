"""
Tests del guardado de las condiciones del pliego y de las lecturas de la IA:
limpieza, base de datos y filas del radar.
"""
import pytest

import radar.processing.database as db
from radar.processing.cleaner import clean_tender
from radar.scoring.profiles import parse_profile
from radar.scoring.radar import build_radar

TODAY = "2026-11-30"
EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"],
    "countries": {"home": ["Spain"]},
})
TERMS = {"award": [{"kind": "price", "text": "Precio", "weight": 100.0}],
         "documents": [{"kind": "pcap", "name": "PCAP.pdf", "url": "https://contrataciondelestado.es/x"}]}


def tender(tender_id, **changes):
    base = {"id": tender_id, "title": f"orig {tender_id}", "country": "Spain", "form_type": "competition",
            "deadline": "2026-12-31", "publication_date": "2026-11-20", "link": f"https://x/{tender_id}",
            "budget": 1000.0, "currency": "EUR", "budget_eur": 1000.0, "source": "PLACSP"}
    return {**base, **changes}


def reading(tender_id, version="p1", **changes):
    base = {"tender_id": tender_id, "prompt_version": version, "model": "m", "status": "ok",
            "doc_name": "PCAP.pdf", "doc_url": "https://contrataciondelestado.es/x", "pages": 70,
            "facts": {"site_visit": {"status": "mandatory", "quote": "La visita es obligatoria", "page": 12}},
            "read_at": "2026-12-03T10:00:00+00:00"}
    return {**base, **changes}


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()


# --- Limpieza ---

def test_cleaning_keeps_the_terms():
    assert clean_tender({"id": "A", "title": "t", "terms": TERMS})["terms"] == TERMS


def test_cleaning_gives_empty_terms_when_they_are_missing_or_are_not_an_object():
    assert clean_tender({"id": "A", "title": "t"})["terms"] == {}
    assert clean_tender({"id": "A", "title": "t", "terms": "texto"})["terms"] == {}


# --- Base de datos ---

def test_terms_are_saved_and_come_back_in_the_radar_row():
    db.insert_tenders([tender("A", terms=TERMS)])
    assert build_radar(EPC, TODAY)[0]["terms"] == TERMS


def test_a_tender_without_terms_has_none_in_the_radar_row():
    db.insert_tenders([tender("A"), tender("B", terms={})])
    assert [row["terms"] for row in build_radar(EPC, TODAY)] == [None, None]


def test_terms_that_arrive_later_fill_a_tender_that_had_none():
    db.insert_tenders([tender("A")])
    db.insert_tenders([tender("A", terms=TERMS)])
    assert build_radar(EPC, TODAY)[0]["terms"] == TERMS


def test_empty_terms_do_not_erase_the_saved_ones():
    db.insert_tenders([tender("A", terms=TERMS)])
    db.insert_tenders([tender("A", terms={})])
    db.insert_tenders([tender("A")])
    assert build_radar(EPC, TODAY)[0]["terms"] == TERMS


def test_newer_terms_replace_the_saved_ones():
    db.insert_tenders([tender("A", terms=TERMS)])
    newer = {"award": [{"kind": "price", "text": "Precio", "weight": 60.0}]}
    db.insert_tenders([tender("A", terms=newer)])
    assert build_radar(EPC, TODAY)[0]["terms"] == newer


def test_a_database_from_an_older_version_gets_the_terms_column():
    # Una base anterior: la misma tabla, sin la columna terms
    conn = db.get_connection()
    conn.execute("ALTER TABLE tenders DROP COLUMN terms")
    conn.execute("INSERT INTO tenders (id, title, form_type) VALUES ('OLD', 't', 'competition')")
    conn.commit()
    conn.close()
    db.init_database()
    db.insert_tenders([tender("OLD", terms=TERMS)])
    row = next(row for row in db.query_tenders() if row["id"] == "OLD")
    assert '"award"' in row["terms"]


def test_broken_terms_in_the_database_do_not_break_the_radar():
    db.insert_tenders([tender("A", terms=TERMS)])
    conn = db.get_connection()
    conn.execute("UPDATE tenders SET terms = '{roto'")
    conn.commit()
    conn.close()
    assert build_radar(EPC, TODAY)[0]["terms"] is None


# --- Lecturas del pliego ---

def test_a_reading_is_saved_and_comes_back_in_the_radar_row():
    db.insert_tenders([tender("A", terms=TERMS)])
    db.save_pliego_readings([reading("A")])
    pliego = build_radar(EPC, TODAY)[0]["pliego"]
    assert pliego["status"] == "ok" and pliego["pages"] == 70 and pliego["model"] == "m"
    assert pliego["doc_name"] == "PCAP.pdf" and pliego["prompt_version"] == "p1"
    assert pliego["facts"]["site_visit"]["quote"] == "La visita es obligatoria"
    assert "tender_id" not in pliego


def test_a_tender_without_a_reading_has_none():
    db.insert_tenders([tender("A")])
    assert build_radar(EPC, TODAY)[0]["pliego"] is None


def test_saving_the_same_reading_twice_keeps_one_and_the_newest_version_wins():
    db.insert_tenders([tender("A")])
    db.save_pliego_readings([reading("A"), reading("A")])
    db.save_pliego_readings([reading("A", version="p2", read_at="2026-12-04T10:00:00+00:00", pages=71)])
    assert len(db.pliego_readings()) == 2
    assert db.latest_pliego_readings()["A"]["pages"] == 71
    assert build_radar(EPC, TODAY)[0]["pliego"]["prompt_version"] == "p2"


def test_ids_already_read_with_a_version():
    db.save_pliego_readings([reading("A"), reading("B", version="p0")])
    assert db.tenders_with_pliego_reading("p1") == {"A"}


def test_a_reading_without_text_is_saved_with_empty_facts():
    db.insert_tenders([tender("A")])
    db.save_pliego_readings([reading("A", status="no_text", facts={})])
    pliego = build_radar(EPC, TODAY)[0]["pliego"]
    assert (pliego["status"], pliego["facts"]) == ("no_text", {})

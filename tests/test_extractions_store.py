"""
Tests de la tabla extractions: lo que la IA extrae de cada licitacion,
guardado con el modelo y la version del prompt.
"""
import pytest

import radar.processing.database as db


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()
    db.insert_tenders([{"id": "T1", "title": "a"}, {"id": "T2", "title": "b"}])


def extraction(tender_id, version="v1", technology="solar_pv"):
    return {"tender_id": tender_id, "prompt_version": version, "model": "m", "technology": technology,
            "scope": "build", "capacity_kw": 500.0, "title_es": "t", "title_en": "t", "title_ca": "t",
            "summary_es": "s", "summary_en": "s", "summary_ca": "s",
            "extracted_at": "2026-11-30T10:00:00+00:00"}


def test_every_tender_is_pending_at_first():
    assert {t["id"] for t in db.tenders_without_extraction("v1")} == {"T1", "T2"}


def test_saved_extraction_is_no_longer_pending():
    assert db.save_extractions([extraction("T1")]) == 1
    assert {t["id"] for t in db.tenders_without_extraction("v1")} == {"T2"}


def test_another_prompt_version_is_still_pending():
    db.save_extractions([extraction("T1", version="v1")])
    assert {t["id"] for t in db.tenders_without_extraction("v2")} == {"T1", "T2"}


def test_saving_the_same_key_twice_replaces_the_row():
    db.save_extractions([extraction("T1", technology="wind")])
    db.save_extractions([extraction("T1", technology="solar_pv")])
    conn = db.get_connection()
    rows = conn.execute("SELECT technology FROM extractions WHERE tender_id = 'T1'").fetchall()
    conn.close()
    assert [r["technology"] for r in rows] == ["solar_pv"]


def test_init_adds_the_table_to_an_existing_database_and_keeps_tenders():
    conn = db.get_connection()
    conn.execute("DROP TABLE extractions")
    conn.commit()
    conn.close()
    db.init_database()
    assert db.count_tenders() == 2 and len(db.tenders_without_extraction("v1")) == 2


# --- Varias versiones del prompt a la vez ---
# Al cambiar el prompt, las extracciones antiguas siguen valiendo hasta que llega la nueva.

TODAY = "2026-12-01"


def open_tender(tender_id):
    return {"id": tender_id, "title": tender_id, "form_type": "competition", "deadline": "2026-12-31"}


def at(row, when):
    return {**row, "extracted_at": when}


def facts_by_id(rows):
    return {row["id"]: row["technology"] for row in rows}


def test_an_older_extraction_is_used_while_the_current_one_is_missing():
    db.insert_tenders([open_tender("A"), open_tender("B")])
    db.save_extractions([extraction("A", version="v1", technology="wind")])
    assert facts_by_id(db.open_tenders_with_extraction("v2", TODAY)) == {"A": "wind", "B": None}


def test_the_asked_version_wins_and_among_the_others_the_latest():
    db.insert_tenders([open_tender("A"), open_tender("B")])
    db.save_extractions([
        at(extraction("A", version="v1", technology="wind"), "2026-11-30T10:00:00+00:00"),
        at(extraction("A", version="v2", technology="solar_pv"), "2026-11-01T10:00:00+00:00"),
        at(extraction("B", version="v0", technology="grid"), "2026-10-01T10:00:00+00:00"),
        at(extraction("B", version="v1", technology="heat"), "2026-11-30T10:00:00+00:00"),
    ])
    assert facts_by_id(db.open_tenders_with_extraction("v2", TODAY)) == {"A": "solar_pv", "B": "heat"}


def test_without_fallback_only_the_asked_version_counts():
    # La muestra de un examen mide una version del prompt: no puede mezclar respuestas de otra
    db.insert_tenders([open_tender("A")])
    db.save_extractions([extraction("A", version="v1")])
    assert facts_by_id(db.open_tenders_with_extraction("v2", TODAY, fallback=False)) == {"A": None}


def test_best_extractions_returns_one_row_per_tender():
    db.save_extractions([
        extraction("T1", version="v1", technology="wind"), extraction("T1", version="v2", technology="solar_pv"),
        extraction("T2", version="v1", technology="heat"),
    ])
    best = {row["tender_id"]: (row["prompt_version"], row["technology"]) for row in db.best_extractions("v2")}
    assert best == {"T1": ("v2", "solar_pv"), "T2": ("v1", "heat")}

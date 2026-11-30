"""
Tests de la exportacion a CSV para Power BI: una fila por licitacion abierta,
con sus hechos y su score para el perfil elegido.
"""
import csv

import pytest

import radar.export_powerbi as ep
import radar.processing.database as db
from radar.scoring.profiles import parse_profile

TODAY = "2026-11-30"
EPC = parse_profile("epc", {"name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"],
                            "exclude_scopes": ["commodity"], "countries": {"home": ["Spain"]}})


def tender(tender_id, **changes):
    base = {"id": tender_id, "title": f"Original {tender_id}", "country": "Spain",
            "authority": "Ayuntamiento de Cádiz", "form_type": "competition",
            "publication_date": "2026-11-20+01:00", "deadline": "2026-12-31",
            "budget": 518905.97, "currency": "PLN", "budget_eur": 116143.6,
            "link": f"https://ted.europa.eu/{tender_id}"}
    return {**base, **changes}


def extraction(tender_id, technology="solar_pv", scope="build"):
    return {"tender_id": tender_id, "prompt_version": "v1", "model": "m", "technology": technology,
            "scope": scope, "capacity_kw": 499.6, "title_es": f"Planta {tender_id}", "title_en": "",
            "title_ca": "", "summary_es": "s", "summary_en": "", "summary_ca": "", "extracted_at": "x"}


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_export_has_one_row_per_open_tender_with_score_for_the_profile(tmp_path):
    db.insert_tenders([tender("A"), tender("B"), tender("EXPIRED", deadline="2026-11-01"),
                       tender("AWARDED", form_type="result")])
    db.save_extractions([extraction("A"), extraction("B", technology="fuels", scope="commodity")])
    out = tmp_path / "radar.csv"
    assert ep.export_powerbi(out, EPC, TODAY) == 2
    rows = read(out)
    assert [(r["id"], r["score"], r["etiqueta"]) for r in rows] == [
        ("A", "100", "fit"), ("B", "0", "discarded")]


def test_export_columns_and_values(tmp_path):
    db.insert_tenders([tender("A")])
    db.save_extractions([extraction("A")])
    out = tmp_path / "radar.csv"
    ep.export_powerbi(out, EPC, TODAY)
    assert read(out)[0] == {
        "id": "A", "titulo": "Planta A", "pais": "Spain", "organismo": "Ayuntamiento de Cádiz",
        "tecnologia": "solar_pv", "alcance": "build", "potencia_kw": "500",
        "fecha_publicacion": "2026-11-20", "fecha_limite": "2026-12-31",
        "presupuesto": "518906", "moneda": "PLN", "presupuesto_eur": "116144",
        "score": "100", "etiqueta": "fit", "enlace": "https://ted.europa.eu/A",
    }


def test_export_uses_the_original_title_and_leaves_gaps_empty_without_extraction(tmp_path):
    db.insert_tenders([tender("A", budget=None, currency="", budget_eur=None, deadline="")])
    out = tmp_path / "radar.csv"
    ep.export_powerbi(out, EPC, TODAY)
    row = read(out)[0]
    assert row["titulo"] == "Original A" and row["etiqueta"] == "pending"
    assert (row["score"], row["tecnologia"], row["presupuesto"], row["fecha_limite"]) == ("", "", "", "")


def test_export_of_empty_database_writes_only_the_header(tmp_path):
    out = tmp_path / "radar.csv"
    assert ep.export_powerbi(out, EPC, TODAY) == 0
    assert out.read_text(encoding="utf-8-sig").strip().split(",")[0] == "id"
    assert read(out) == []


def test_export_creates_the_folder_and_starts_with_utf8_bom(tmp_path):
    out = tmp_path / "nueva" / "radar.csv"
    ep.export_powerbi(out, EPC, TODAY)
    assert out.read_bytes()[:3] == b"\xef\xbb\xbf"


def test_default_export_path():
    assert ep.EXPORT_PATH.name == "licitaciones_powerbi.csv"
    assert ep.EXPORT_PATH.parent.name == "export"

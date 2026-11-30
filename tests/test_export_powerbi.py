"""
Tests de la exportacion a CSV para Power BI. Usan una base de datos temporal.
"""
import csv
import pytest

import radar.export_powerbi as ep
import radar.processing.database as db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    db.init_database()


def _tender(tid, **extra):
    t = {
        "id": tid, "title": f"Tender {tid}", "category": "Electricity",
        "cpv_codes": [], "country": "Spain", "country_code": "ESP",
        "authority": "Ayuntamiento", "publication_date": "2026-11-01",
        "is_energy_relevant": True, "source": "TED", "fetched_at": "",
        "processed_at": "", "ai_analyzed": False, "ai_analysis": None,
    }
    t.update(extra)
    return t


def _read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_export_writes_one_row_per_tender(tmp_path):
    db.insert_tenders([_tender("A"), _tender("B"), _tender("C")])
    output = tmp_path / "out.csv"

    count = ep.export_powerbi(output)

    assert count == 3
    assert {row["id"] for row in _read(output)} == {"A", "B", "C"}


def test_export_creates_the_folder_if_missing(tmp_path):
    output = tmp_path / "data" / "export" / "licitaciones_powerbi.csv"
    ep.export_powerbi(output)
    assert output.exists()


def test_export_includes_analysis_budget_and_currency(tmp_path):
    db.insert_tenders([_tender(
        "A", deadline="2026-12-01", budget=518905.97, currency="EUR",
        link="https://ted.europa.eu/en/notice/-/detail/A", ai_analyzed=True,
        ai_analysis={"technology": "Solar PV", "strategic_score": 5,
                     "target_company": "EPC Contractor", "market_signal": "Señal",
                     "title_es": "Planta solar"},
    )])
    output = tmp_path / "out.csv"

    ep.export_powerbi(output)

    row = _read(output)[0]
    assert row["titulo"] == "Planta solar"
    assert row["titulo_original"] == "Tender A"
    assert row["pais"] == "Spain"
    assert row["tecnologia"] == "Solar PV"
    assert row["score_estrategico"] == "5"
    assert row["fecha_limite"] == "2026-12-01"
    assert row["moneda"] == "EUR"
    assert row["analizada_ia"] == "1"
    assert row["senal_mercado"] == "Señal"


def test_export_budget_has_no_decimal_separator(tmp_path):
    """Sin punto ni coma decimal el CSV se lee igual con Power BI en espanol o en ingles."""
    db.insert_tenders([_tender("A", budget=518905.97, currency="EUR")])
    output = tmp_path / "out.csv"

    ep.export_powerbi(output)

    assert _read(output)[0]["presupuesto"] == "518906"


def test_export_leaves_missing_values_empty(tmp_path):
    db.insert_tenders([_tender("A")])
    output = tmp_path / "out.csv"

    ep.export_powerbi(output)

    row = _read(output)[0]
    assert row["titulo"] == "Tender A"
    assert row["presupuesto"] == ""
    assert row["moneda"] == ""
    assert row["fecha_limite"] == ""
    assert row["score_estrategico"] == ""


def test_export_of_empty_database_writes_only_the_header(tmp_path):
    output = tmp_path / "out.csv"

    assert ep.export_powerbi(output) == 0

    lines = output.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("id,titulo,")


def test_export_file_starts_with_utf8_bom(tmp_path):
    """El BOM hace que Power BI y Excel lean bien los acentos sin configurar nada."""
    output = tmp_path / "out.csv"
    ep.export_powerbi(output)
    assert output.read_bytes()[:3] == b"\xef\xbb\xbf"


def test_default_export_path():
    assert ep.EXPORT_PATH.parts[-3:] == ("data", "export", "licitaciones_powerbi.csv")

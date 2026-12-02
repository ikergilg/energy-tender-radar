"""
Tests para el modulo de limpieza de datos.
"""
import pytest
from radar.processing.cleaner import (
    normalize_date,
    normalize_country,
    decode_cpv,
    extract_authority_name,
    is_energy_relevant,
    clean_tender,
    deduplicate,
    normalize_budget,
)


def test_normalize_date_with_timezone():
    assert normalize_date("2016-04-12+02:00") == "2016-04-12"

def test_normalize_date_with_z():
    assert normalize_date("2025-01-15T10:00:00Z") == "2025-01-15"

def test_normalize_date_empty():
    assert normalize_date("") == ""

def test_normalize_country_known():
    assert normalize_country("DEU") == "Germany"
    assert normalize_country("ESP") == "Spain"
    assert normalize_country("FRA") == "France"

def test_normalize_country_outside_the_eu():
    # TED tambien publica licitaciones de paises vecinos. El perfil propio de la pagina
    # lista los paises por su nombre: un codigo suelto como "NOR" no se entiende.
    assert normalize_country("NOR") == "Norway"
    assert normalize_country("CHE") == "Switzerland"
    assert normalize_country("MKD") == "North Macedonia"
    assert normalize_country("MDA") == "Moldova"
    assert normalize_country("ALB") == "Albania"

def test_normalize_country_unknown():
    assert normalize_country("XYZ") == "XYZ"
    assert normalize_country("") == "Unknown"

def test_decode_cpv_electricity():
    assert decode_cpv(["09310000"]) == "Electricity"

def test_decode_cpv_energy():
    assert decode_cpv(["09100000"]) == "Fuels"

def test_decode_cpv_empty():
    assert decode_cpv([]) == "Uncategorized"

def test_extract_authority_dict():
    auth = {"deu": ["Stadtwerke Munchen GmbH"]}
    assert extract_authority_name(auth) == "Stadtwerke Munchen GmbH"

def test_extract_authority_string():
    assert extract_authority_name("Ministry of Energy") == "Ministry of Energy"

def test_extract_authority_empty():
    assert extract_authority_name({}) == "Unknown Authority"

def test_is_energy_relevant_true():
    tender = {"cpv_codes": ["09310000"]}
    assert is_energy_relevant(tender) is True

def test_is_energy_relevant_false():
    tender = {"cpv_codes": ["30000000"]}
    assert is_energy_relevant(tender) is False

def test_clean_tender_structure():
    raw = {
        "id": "123-2025",
        "title": "Solar Panel Installation",
        "cpv_codes": ["09330000"],
        "country": "ESP",
        "authority": {"spa": ["Ministerio de Energia"]},
        "publication_date": "2025-01-15+01:00",
        "source": "TED-Europa",
        "fetched_at": "2025-01-15T10:00:00",
    }
    result = clean_tender(raw)
    assert result["country"] == "Spain"
    assert result["category"] == "Solar Energy"
    assert result["publication_date"] == "2025-01-15"
    assert result["authority"] == "Ministerio de Energia"
    assert result["is_energy_relevant"] is True
    assert "processed_at" in result

def test_deduplicate_removes_duplicates():
    tenders = [
        {"id": "001", "title": "A"},
        {"id": "002", "title": "B"},
        {"id": "001", "title": "A duplicado"},
    ]
    result = deduplicate(tenders)
    assert len(result) == 2
    assert result[0]["title"] == "A"


def test_normalize_budget_number_with_currency():
    assert normalize_budget(12900000.0, "czk") == (12900000.0, "CZK")

def test_normalize_budget_missing_is_none():
    assert normalize_budget(None, "EUR") == (None, "")
    assert normalize_budget("", "") == (None, "")

def test_normalize_budget_zero_means_not_informed():
    assert normalize_budget(0.0, "CZK") == (None, "")

def test_normalize_budget_accepts_old_text_format():
    """Los JSON y las filas antiguas guardaban "importe moneda" en un solo texto."""
    assert normalize_budget("134056.00 EUR") == (134056.0, "EUR")
    assert normalize_budget("700000") == (700000.0, "")

def test_normalize_budget_garbage_is_none():
    assert normalize_budget("a consultar", "EUR") == (None, "")

def test_clean_tender_budget_is_numeric_with_currency():
    result = clean_tender({"id": "1-2026", "budget": 518905.97, "currency": "EUR"})
    assert result["budget"] == 518905.97
    assert result["currency"] == "EUR"

def test_clean_tender_without_budget():
    result = clean_tender({"id": "1-2026"})
    assert result["budget"] is None
    assert result["currency"] == ""


# --- Control de calidad de la descarga ---

from radar.processing.cleaner import check_quality, DataQualityError


def tenders(good, without_title=0, without_id=0):
    rows = [{"id": f"T{i}", "title": "Solar plant"} for i in range(good)]
    rows += [{"id": f"N{i}", "title": "Sin titulo"} for i in range(without_title)]
    rows += [{"id": "", "title": "Solar plant"} for _ in range(without_id)]
    return rows


def test_quality_fails_when_most_titles_are_missing():
    with pytest.raises(DataQualityError, match="title"):
        check_quality(tenders(good=4, without_title=6))


def test_quality_fails_when_most_ids_are_missing():
    with pytest.raises(DataQualityError, match="id"):
        check_quality(tenders(good=4, without_id=6))


def test_quality_accepts_exactly_half_missing():
    check_quality(tenders(good=5, without_title=5))


def test_quality_accepts_an_empty_list():
    check_quality([])


def test_clean_tender_keeps_notice_type():
    clean = clean_tender({"id": "T1", "title": "x", "form_type": "competition",
                          "notice_type": "cn-standard", "contract_nature": "works"})
    assert (clean["form_type"], clean["notice_type"], clean["contract_nature"]) == \
        ("competition", "cn-standard", "works")


def test_clean_tender_adds_budget_in_euros():
    clean = clean_tender({"id": "T1", "title": "x", "budget": 24435.0, "currency": "CZK"},
                         rates={"CZK": 24.435})
    assert clean["budget_eur"] == 1000.0


def test_clean_tender_without_rates_leaves_euros_empty():
    assert clean_tender({"id": "T1", "title": "x", "budget": 5.0, "currency": "CZK"})["budget_eur"] is None


def test_clean_file_name_says_the_source_when_it_is_not_ted(tmp_path):
    import json
    from radar.processing.cleaner import process_raw_file
    rows = [{"id": "X1", "title": "Obra", "cpv_codes": ["09310000"], "country": "ESP"}]
    for name in ("tenders_ted_20261202_051700.json", "tenders_placsp_20261202_051700.json"):
        (tmp_path / name).write_text(json.dumps(rows), encoding="utf-8")
    ted = process_raw_file(tmp_path / "tenders_ted_20261202_051700.json", tmp_path / "out")
    placsp = process_raw_file(tmp_path / "tenders_placsp_20261202_051700.json", tmp_path / "out")
    assert ted.name == "tenders_clean_20261202_051700.json"
    assert placsp.name == "tenders_clean_placsp_20261202_051700.json"


def test_clean_tender_keeps_the_ted_procedure_id():
    from radar.processing.cleaner import clean_tender
    assert clean_tender({"id": "A", "title": "x", "procedure_id": "uuid-a"})["procedure_id"] == "uuid-a"
    assert clean_tender({"id": "A", "title": "x"})["procedure_id"] == ""

"""
Tests para el modulo de limpieza de datos.
"""
import pytest
from src.processing.cleaner import (
    normalize_date,
    normalize_country,
    decode_cpv,
    extract_authority_name,
    is_energy_relevant,
    clean_tender,
    deduplicate,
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

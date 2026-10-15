"""
Tests para el conector TED API.
"""
import pytest
from src.ingestion.ted_fetcher import TedFetcher


def test_ted_fetcher_instantiation():
    """Verifica que TedFetcher se instancia correctamente."""
    fetcher = TedFetcher()
    assert fetcher.source_name == "TED-Europa-API"
    assert fetcher.max_pages == 3
    assert fetcher.timeout == 30


def test_ted_fetcher_custom_pages():
    """Verifica que max_pages se puede personalizar."""
    fetcher = TedFetcher(max_pages=1)
    assert fetcher.max_pages == 1


def test_extract_notice_standard():
    """Verifica extraccion de un notice con formato estandar."""
    fetcher = TedFetcher()
    mock_notice = {
        "ND": "123456-2025",
        "TI": {"ENG": "Solar Energy Installation Project"},
        "PC": ["09331200", "45315100"],
        "PD": "2025-01-15",
        "AU": "Ministry of Energy Spain",
        "CY": "ES",
    }
    result = fetcher._extract_notice(mock_notice)
    assert result is not None
    assert result["id"] == "123456-2025"
    assert result["title"] == "Solar Energy Installation Project"
    assert result["country"] == "ES"
    assert result["source"] == "TED-Europa"
    assert "fetched_at" in result


def test_extract_notice_missing_fields():
    """Verifica que un notice con campos vacios no rompe el programa."""
    fetcher = TedFetcher()
    result = fetcher._extract_notice({})
    assert result is not None
    assert result["id"] == ""
    assert result["title"] == "Sin titulo"


def test_search_body_sorts_newest_first():
    """La busqueda debe traer primero las licitaciones mas recientes."""
    body = TedFetcher._build_search_body(days_back=90)
    assert body["query"].endswith("SORT BY publication-date DESC")


def test_search_body_requests_100_per_page():
    """Sin limit la API devuelve solo 10 avisos por pagina."""
    body = TedFetcher._build_search_body(days_back=90)
    assert body["limit"] == 100


def test_search_body_requests_deadline_budget_description():
    body = TedFetcher._build_search_body(days_back=90)
    for field in ("deadline-receipt-tender-date-lot", "estimated-value-proc",
                  "estimated-value-cur-proc", "description-proc"):
        assert field in body["fields"]


def test_extract_notice_deadline_takes_earliest_lot():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "deadline-receipt-tender-date-lot": [
        "2026-11-19+01:00", "2026-11-16+02:00"]}
    assert fetcher._extract_notice(notice)["deadline"] == "2026-11-16+02:00"


def test_extract_notice_budget_includes_currency():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "estimated-value-proc": "12900000",
              "estimated-value-cur-proc": "CZK"}
    assert fetcher._extract_notice(notice)["budget"] == "12900000 CZK"


def test_extract_notice_description_prefers_english():
    fetcher = TedFetcher()
    notice = {"ND": "1-2026", "description-proc": {
        "ces": "Predmetem zakazky...", "eng": "Supply of electricity"}}
    assert fetcher._extract_notice(notice)["description"] == "Supply of electricity"


def test_extract_notice_without_new_fields_leaves_them_empty():
    fetcher = TedFetcher()
    result = fetcher._extract_notice({"ND": "1-2026"})
    assert result["deadline"] == ""
    assert result["budget"] == ""
    assert result["description"] == ""

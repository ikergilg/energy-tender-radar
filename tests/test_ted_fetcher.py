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

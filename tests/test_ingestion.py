"""
Tests para el módulo de ingesta.
"""
import pytest
from src.ingestion.base_fetcher import BaseFetcher
from src.ingestion.atom_fetcher import AtomFetcher


def test_base_fetcher_is_abstract():
    """Verifica que BaseFetcher no se puede instanciar directamente."""
    with pytest.raises(TypeError):
        BaseFetcher("test")


def test_atom_fetcher_instantiation():
    """Verifica que AtomFetcher se puede crear correctamente."""
    fetcher = AtomFetcher()
    assert fetcher.source_name == "TED-Europa-Energia"
    assert fetcher.max_retries == 3
    assert fetcher.timeout == 30


def test_atom_fetcher_parse_minimal_feed():
    """Verifica el parser con un XML mínimo simulado."""
    fetcher = AtomFetcher()
    minimal_xml = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
        <title>Test Feed</title>
        <entry>
            <id>test-id-001</id>
            <title>Licitación Solar Test</title>
            <summary>Proyecto de energía solar</summary>
            <updated>2025-01-15T10:00:00Z</updated>
            <link href="https://example.com/licitacion/001"/>
        </entry>
    </feed>"""

    results = fetcher._parse_feed(minimal_xml)
    assert len(results) == 1
    assert results[0]["title"] == "Licitación Solar Test"
    assert results[0]["source"] == "TED-Europa"
    assert results[0]["id"] == "test-id-001"

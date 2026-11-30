"""
Tests para el módulo de ingesta.
"""
import pytest
from radar.ingestion.base_fetcher import BaseFetcher


def test_base_fetcher_is_abstract():
    """Verifica que BaseFetcher no se puede instanciar directamente."""
    with pytest.raises(TypeError):
        BaseFetcher("test")

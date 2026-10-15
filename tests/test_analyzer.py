"""
Tests para el modulo de analisis IA.
No llaman a la API real — usan datos simulados.
"""
import pytest
from src.ai_layer.analyzer import build_user_message, SYSTEM_PROMPT


def test_system_prompt_contains_required_fields():
    """Verifica que el system prompt menciona todos los campos JSON esperados."""
    required = ["technology", "strategic_score", "strategic_reason",
                "target_company", "market_signal", "language_detected"]
    for field in required:
        assert field in SYSTEM_PROMPT, f"Campo '{field}' no encontrado en system prompt"


def test_build_user_message_contains_tender_data():
    """Verifica que el mensaje de usuario incluye los datos del tender."""
    tender = {
        "id": "999-2025",
        "title": "Solar Panel Installation Test",
        "category": "Solar Energy",
        "cpv_codes": ["09330000"],
        "country": "Spain",
        "authority": "Ministry of Energy",
        "publication_date": "2025-01-15",
    }
    message = build_user_message(tender)
    assert "999-2025" in message
    assert "Solar Panel Installation Test" in message
    assert "Spain" in message
    assert "Ministry of Energy" in message


def test_build_user_message_handles_missing_fields():
    """Verifica que el mensaje funciona aunque falten campos."""
    message = build_user_message({})
    assert "N/A" in message
    assert len(message) > 50


def _fake_tenders(n):
    return [{"id": f"T{i}", "title": f"Tender {i}"} for i in range(n)]


def test_analyze_batch_returns_all_tenders(monkeypatch):
    """Solo se analizan las primeras max_items, pero se devuelven todas para guardarlas."""
    import src.ai_layer.analyzer as analyzer
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "Groq", lambda **kwargs: object())
    monkeypatch.setattr(analyzer, "analyze_tender",
                        lambda tender, client: {"strategic_score": 3})

    results = analyzer.analyze_batch(_fake_tenders(5), max_items=2, delay_seconds=0)

    assert [r["id"] for r in results] == ["T0", "T1", "T2", "T3", "T4"]
    assert [r["ai_analyzed"] for r in results] == [True, True, False, False, False]
    assert results[4]["ai_analysis"] is None


def test_analyze_batch_without_key_returns_tenders_unanalyzed(monkeypatch):
    import src.ai_layer.analyzer as analyzer
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "")

    results = analyzer.analyze_batch(_fake_tenders(3), max_items=2)

    assert len(results) == 3
    assert not any(r["ai_analyzed"] for r in results)


def test_groq_model_configurable_from_env(monkeypatch):
    import importlib
    import config.settings as settings
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    try:
        assert importlib.reload(settings).GROQ_MODEL == "openai/gpt-oss-20b"
    finally:
        monkeypatch.undo()
        importlib.reload(settings)

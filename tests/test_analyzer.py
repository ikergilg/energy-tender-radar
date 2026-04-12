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

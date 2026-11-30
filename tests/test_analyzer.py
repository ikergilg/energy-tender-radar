"""
Tests para el modulo de analisis IA.
No llaman a la API real — usan datos simulados.
"""
import pytest
from radar.ai_layer.analyzer import build_user_message, SYSTEM_PROMPT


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
    import radar.ai_layer.analyzer as analyzer
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "Groq", lambda **kwargs: object())
    monkeypatch.setattr(analyzer, "analyze_tender",
                        lambda tender, client: {"strategic_score": 3})

    results = analyzer.analyze_batch(_fake_tenders(5), max_items=2, delay_seconds=0)

    assert [r["id"] for r in results] == ["T0", "T1", "T2", "T3", "T4"]
    assert [r["ai_analyzed"] for r in results] == [True, True, False, False, False]
    assert results[4]["ai_analysis"] is None


def test_analyze_batch_without_key_returns_tenders_unanalyzed(monkeypatch):
    import radar.ai_layer.analyzer as analyzer
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "")

    results = analyzer.analyze_batch(_fake_tenders(3), max_items=2)

    assert len(results) == 3
    assert not any(r["ai_analyzed"] for r in results)


def test_groq_model_configurable_from_env(monkeypatch):
    import importlib
    import radar.settings as settings
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    try:
        assert importlib.reload(settings).GROQ_MODEL == "openai/gpt-oss-20b"
    finally:
        monkeypatch.undo()
        importlib.reload(settings)


def _use_fake_groq(monkeypatch, analyze):
    """Sustituye el cliente y la llamada a Groq; devuelve los kwargs del cliente."""
    import radar.ai_layer.analyzer as analyzer
    client_kwargs = {}
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "Groq",
                        lambda **kwargs: client_kwargs.update(kwargs) or object())
    monkeypatch.setattr(analyzer, "analyze_tender", analyze)
    return client_kwargs


def test_groq_client_retries_per_minute_rate_limits(monkeypatch):
    """El SDK reintenta los 429 respetando retry-after; 2 reintentos no bastan a 8000 TPM."""
    import radar.ai_layer.analyzer as analyzer
    client_kwargs = _use_fake_groq(monkeypatch, lambda t, c: {"strategic_score": 3})

    analyzer.analyze_batch(_fake_tenders(1), max_items=1, delay_seconds=0)

    assert client_kwargs["max_retries"] == analyzer.GROQ_MAX_RETRIES
    assert analyzer.GROQ_MAX_RETRIES >= 5


def test_analyze_batch_skips_already_analyzed_ids(monkeypatch):
    import radar.ai_layer.analyzer as analyzer
    calls = []
    _use_fake_groq(monkeypatch,
                   lambda t, c: calls.append(t["id"]) or {"strategic_score": 3})

    results = analyzer.analyze_batch(_fake_tenders(4), max_items=2,
                                     delay_seconds=0, skip_ids={"T0"})

    assert calls == ["T1", "T2"]
    assert [r["id"] for r in results] == ["T0", "T1", "T2", "T3"]
    assert results[0]["ai_analyzed"] is False
    assert not results[0].get("ai_failed")


def test_analyze_batch_marks_failed_analyses(monkeypatch):
    """Las que se intentaron y fallaron se marcan; las que quedan fuera de max_items no."""
    import radar.ai_layer.analyzer as analyzer
    _use_fake_groq(monkeypatch,
                   lambda t, c: None if t["id"] == "T1" else {"strategic_score": 3})

    results = analyzer.analyze_batch(_fake_tenders(3), max_items=2, delay_seconds=0)

    assert [r.get("ai_failed", False) for r in results] == [False, True, False]


def test_analyze_batch_stops_when_daily_quota_exhausted(monkeypatch):
    """Con la cuota diaria agotada no tiene sentido seguir llamando ni reintentando."""
    import radar.ai_layer.analyzer as analyzer
    calls = []

    def quota_exhausted(tender, client):
        calls.append(tender["id"])
        raise analyzer.DailyQuotaExceeded("tokens per day (TPD)")

    _use_fake_groq(monkeypatch, quota_exhausted)

    results = analyzer.analyze_batch(_fake_tenders(4), max_items=3, delay_seconds=0)

    assert calls == ["T0"]
    assert [r.get("ai_failed", False) for r in results] == [True, True, True, False]


def test_analyze_batch_without_key_marks_pending_as_failed(monkeypatch):
    import radar.ai_layer.analyzer as analyzer
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "")

    results = analyzer.analyze_batch(_fake_tenders(3), max_items=2)

    assert [r.get("ai_failed", False) for r in results] == [True, True, False]


def _client_raising(error):
    class Completions:
        @staticmethod
        def create(**kwargs):
            raise error

    class Chat:
        completions = Completions

    class Client:
        chat = Chat

    return Client


def _rate_limit_error(message):
    import httpx
    import groq
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return groq.RateLimitError(message, response=httpx.Response(429, request=request),
                               body=None)


def test_analyze_tender_raises_when_daily_quota_exhausted():
    import radar.ai_layer.analyzer as analyzer
    error = _rate_limit_error("Rate limit reached on tokens per day (TPD): Limit 100000")

    with pytest.raises(analyzer.DailyQuotaExceeded):
        analyzer.analyze_tender({"id": "T0"}, _client_raising(error))


def test_analyze_tender_returns_none_when_minute_limit_persists():
    import radar.ai_layer.analyzer as analyzer
    error = _rate_limit_error("Rate limit reached on tokens per minute (TPM): Limit 8000")

    assert analyzer.analyze_tender({"id": "T0"}, _client_raising(error)) is None


# --- Validacion de la respuesta de la IA ---

VALID_ANALYSIS = {
    "technology": "Solar PV",
    "strategic_score": 4,
    "target_company": "EPC Contractor",
    "market_signal": "Crece la demanda solar",
    "title_es": "Planta solar",
}


def test_validate_analysis_accepts_complete_answer():
    from radar.ai_layer.analyzer import validate_analysis
    assert validate_analysis(dict(VALID_ANALYSIS)) == VALID_ANALYSIS


@pytest.mark.parametrize("field", ["technology", "strategic_score", "target_company",
                                   "market_signal", "title_es"])
def test_validate_analysis_rejects_missing_field(field):
    from radar.ai_layer.analyzer import validate_analysis
    incomplete = {k: v for k, v in VALID_ANALYSIS.items() if k != field}
    with pytest.raises(ValueError, match=field):
        validate_analysis(incomplete)


@pytest.mark.parametrize("empty", ["", "   ", None])
def test_validate_analysis_rejects_empty_field(empty):
    from radar.ai_layer.analyzer import validate_analysis
    with pytest.raises(ValueError, match="title_es"):
        validate_analysis({**VALID_ANALYSIS, "title_es": empty})


@pytest.mark.parametrize("score", [0, 6, -1, 4.5, "alto", True, [4]])
def test_validate_analysis_rejects_score_that_is_not_an_integer_from_1_to_5(score):
    from radar.ai_layer.analyzer import validate_analysis
    with pytest.raises(ValueError, match="strategic_score"):
        validate_analysis({**VALID_ANALYSIS, "strategic_score": score})


@pytest.mark.parametrize("score", ["4", 4.0])
def test_validate_analysis_stores_score_as_integer(score):
    """La IA a veces devuelve "4" o 4.0: es un 4 valido y se guarda como entero."""
    from radar.ai_layer.analyzer import validate_analysis
    result = validate_analysis({**VALID_ANALYSIS, "strategic_score": score})
    assert result["strategic_score"] == 4
    assert type(result["strategic_score"]) is int


@pytest.mark.parametrize("answer", [[], "texto", None, 5])
def test_validate_analysis_rejects_answer_that_is_not_an_object(answer):
    from radar.ai_layer.analyzer import validate_analysis
    with pytest.raises(ValueError):
        validate_analysis(answer)


def _client_returning(content, calls=None):
    """Cliente Groq simulado: devuelve content y anota los argumentos de la llamada."""
    class Message:
        pass

    class Choice:
        message = Message

    class Response:
        choices = [Choice]

    Message.content = content

    class Completions:
        @staticmethod
        def create(**kwargs):
            if calls is not None:
                calls.append(kwargs)
            return Response

    class Chat:
        completions = Completions

    class Client:
        chat = Chat

    return Client


def test_analyze_tender_asks_groq_for_a_json_object():
    """Con response_format la API garantiza JSON valido, sin texto alrededor."""
    import json
    import radar.ai_layer.analyzer as analyzer
    calls = []
    client = _client_returning(json.dumps(VALID_ANALYSIS), calls)

    analyzer.analyze_tender({"id": "T0"}, client)

    assert calls[0]["response_format"] == {"type": "json_object"}


def test_analyze_tender_returns_validated_analysis():
    import json
    import radar.ai_layer.analyzer as analyzer
    client = _client_returning(json.dumps({**VALID_ANALYSIS, "strategic_score": "5"}))

    result = analyzer.analyze_tender({"id": "T0"}, client)

    assert result["strategic_score"] == 5
    assert result["technology"] == "Solar PV"


def test_analyze_tender_discards_incomplete_analysis():
    """JSON valido pero sin los campos necesarios: cuenta como analisis fallido."""
    import json
    import radar.ai_layer.analyzer as analyzer
    client = _client_returning(json.dumps({"technology": "Solar PV"}))

    assert analyzer.analyze_tender({"id": "T0"}, client) is None


def test_analyze_tender_discards_score_out_of_range():
    import json
    import radar.ai_layer.analyzer as analyzer
    client = _client_returning(json.dumps({**VALID_ANALYSIS, "strategic_score": 9}))

    assert analyzer.analyze_tender({"id": "T0"}, client) is None


def test_user_message_includes_up_to_500_characters_of_description():
    message = build_user_message({"description": "Ñ" * 600})
    assert message.count("Ñ") == 500


def test_user_message_shows_budget_with_currency():
    message = build_user_message({"budget": 12900000.0, "currency": "CZK"})
    assert "Presupuesto estimado: 12,900,000 CZK" in message


def test_user_message_without_budget_deadline_or_description():
    message = build_user_message({"budget": None, "deadline": "", "description": None})
    assert "Presupuesto estimado: No disponible" in message
    assert "Fecha limite presentacion: No disponible" in message
    assert "Descripcion: No disponible" in message

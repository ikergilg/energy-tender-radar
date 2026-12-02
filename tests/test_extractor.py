"""
Tests de la extraccion de hechos con IA: validacion contra listas cerradas
y comportamiento del lote. No llaman a Groq.
"""
import json

import pytest

import radar.ai_layer.extractor as ex

GOOD = {"technology": "solar_pv", "scope": "build", "capacity_kw": 500,
        "title_es": "Planta", "title_en": "Plant", "title_ca": "Planta",
        "summary_es": "Se construye una planta.", "summary_en": "A plant.", "summary_ca": "Una planta."}


# --- Validacion ---

def test_valid_extraction_passes_and_capacity_is_a_float():
    assert ex.validate_extraction(dict(GOOD))["capacity_kw"] == 500.0


@pytest.mark.parametrize("field, value", [
    ("technology", "Solar PV"), ("technology", ""), ("scope", "obra"),
    ("title_es", ""), ("summary_es", None),
])
def test_value_outside_the_closed_lists_is_rejected(field, value):
    with pytest.raises(ValueError):
        ex.validate_extraction({**GOOD, field: value})


def test_not_a_dict_is_rejected():
    with pytest.raises(ValueError):
        ex.validate_extraction(["solar_pv"])


@pytest.mark.parametrize("raw, expected", [
    (None, None), ("500", 500.0), ("12.5", 12.5), (2000.0, 2000.0),
    ("2 MW", None), (0, None), (-5, None), (True, None), ("", None),
])
def test_capacity_never_breaks_the_extraction(raw, expected):
    assert ex.validate_extraction({**GOOD, "capacity_kw": raw})["capacity_kw"] == expected


def test_missing_optional_translations_become_empty_text():
    data = {k: v for k, v in GOOD.items() if k not in ("title_ca", "summary_en")}
    result = ex.validate_extraction(data)
    assert result["title_ca"] == "" and result["summary_en"] == ""


def test_extra_fields_are_dropped():
    assert "strategic_score" not in ex.validate_extraction({**GOOD, "strategic_score": 5})


# --- Prompt y mensaje ---

def test_prompt_lists_every_allowed_value():
    for value in ex.TECHNOLOGIES + ex.SCOPES:
        assert value in ex.SYSTEM_PROMPT


def test_user_message_has_the_facts_and_cuts_the_description():
    message = ex.build_user_message({
        "title": "Solar plant", "cpv_codes": ["09330000"], "contract_nature": "works",
        "country": "Spain", "authority": "Ayto", "description": "d" * 900})
    assert "Solar plant" in message and "works" in message and "Spain" in message
    assert "d" * 500 in message and "d" * 501 not in message


# --- Lote ---

def tenders(n):
    return [{"id": f"T{i}", "title": f"t{i}"} for i in range(n)]


def no_client(**kwargs):
    pytest.fail("no debe crear el cliente de Groq")


def test_batch_without_key_makes_no_call(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "")
    monkeypatch.setattr(ex, "Groq", no_client)
    assert ex.extract_batch(tenders(3), max_items=5) == \
        ([], ["GROQ_API_KEY no configurada: 3 licitaciones sin extraer"])


def test_empty_batch_returns_nothing(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "k")
    monkeypatch.setattr(ex, "Groq", no_client)
    assert ex.extract_batch([], max_items=5) == ([], [])


def test_batch_tags_each_extraction_and_respects_max_items(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "k")
    monkeypatch.setattr(ex, "Groq", lambda **kw: object())
    monkeypatch.setattr(ex, "extract_tender", lambda tender, client: dict(GOOD))
    rows, errors = ex.extract_batch(tenders(5), max_items=2, delay_seconds=0)
    assert [r["tender_id"] for r in rows] == ["T0", "T1"] and errors == []
    assert rows[0]["prompt_version"] == ex.PROMPT_VERSION and rows[0]["model"] == ex.GROQ_MODEL
    assert rows[0]["extracted_at"].endswith("+00:00")


def test_batch_counts_failed_extractions(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "k")
    monkeypatch.setattr(ex, "Groq", lambda **kw: object())
    monkeypatch.setattr(ex, "extract_tender",
                        lambda tender, client: None if tender["id"] == "T1" else dict(GOOD))
    rows, errors = ex.extract_batch(tenders(3), max_items=3, delay_seconds=0)
    assert [r["tender_id"] for r in rows] == ["T0", "T2"]
    assert errors == ["1 extracciones fallidas (ver log)"]


def test_daily_quota_stops_the_batch(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "k")
    monkeypatch.setattr(ex, "Groq", lambda **kw: object())
    calls = []

    def extract(tender, client):
        calls.append(tender["id"])
        if tender["id"] == "T1":
            raise ex.DailyQuotaExceeded("per day")
        return dict(GOOD)

    monkeypatch.setattr(ex, "extract_tender", extract)
    rows, errors = ex.extract_batch(tenders(4), max_items=4, delay_seconds=0)
    assert calls == ["T0", "T1"] and [r["tender_id"] for r in rows] == ["T0"]
    assert errors == ["Cuota diaria de Groq agotada: quedan 3 sin extraer"]


# --- Una llamada ---

class FakeClient:
    """Imita client.chat.completions.create: devuelve content o lanza error."""
    def __init__(self, content=None, error=None):
        self.chat = self
        self.completions = self
        self._content, self._error = content, error

    def create(self, **kwargs):
        self.asked = kwargs
        if self._error:
            raise self._error
        message = type("M", (), {"content": self._content})
        return type("R", (), {"choices": [type("C", (), {"message": message})]})


def test_extract_tender_returns_the_validated_facts():
    assert ex.extract_tender({"id": "T1"}, FakeClient(json.dumps(GOOD)))["technology"] == "solar_pv"


def test_extraction_asks_for_the_most_repeatable_answer():
    # Temperatura 0: la misma licitacion debe dar la misma respuesta cada vez
    client = FakeClient(json.dumps(GOOD))
    ex.extract_tender({"id": "T1"}, client)
    assert client.asked["temperature"] == 0


@pytest.mark.parametrize("content", ["no es json", '{"technology": "Solar PV"}'])
def test_extract_tender_discards_a_bad_answer(content):
    assert ex.extract_tender({"id": "T1"}, FakeClient(content)) is None


def test_extract_tender_survives_an_unexpected_error():
    assert ex.extract_tender({"id": "T1"}, FakeClient(error=RuntimeError("sin red"))) is None


def test_batch_reports_each_extraction_as_soon_as_it_is_done(monkeypatch):
    monkeypatch.setattr(ex, "GROQ_API_KEY", "k")
    monkeypatch.setattr(ex, "Groq", lambda **kw: object())

    def extract(tender, client):
        if tender["id"] == "T2":
            raise ex.DailyQuotaExceeded("per day")
        return dict(GOOD)

    monkeypatch.setattr(ex, "extract_tender", extract)
    reported = []
    rows, errors = ex.extract_batch(tenders(3), max_items=3, delay_seconds=0,
                                    on_extraction=reported.append)
    assert [r["tender_id"] for r in reported] == ["T0", "T1"]
    assert reported == rows and len(errors) == 1


def test_a_support_scheme_is_a_valid_scope():
    data = {"technology": "solar_pv", "scope": "support", "title_es": "t", "summary_es": "r"}
    assert ex.validate_extraction(data)["scope"] == "support"

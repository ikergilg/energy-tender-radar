"""
Tests de la traduccion de los "otros requisitos" del pliego. No hay red ni
IA: el cliente es falso y contesta lo que el test le da.
"""
import json
from types import SimpleNamespace

import pytest

import radar.processing.database as db
from radar.pliegos.translate import same_figures, translate_others, untranslated

ISO = "Estar en posesion del certificado ISO 9001."
SEGURO = "Seguro de responsabilidad civil de 600.000 € por siniestro."


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "traduccion.db")
    db.init_database()


def add_reading(tender_id, others, version="p3"):
    db.save_pliego_readings([{
        "tender_id": tender_id, "prompt_version": version, "model": "m", "status": "ok",
        "doc_name": "PCAP.pdf", "doc_url": "https://contrataciondelestado.es/x", "pages": 10,
        "facts": {"site_visit": {"status": "mandatory", "quote": "La visita es obligatoria", "page": 3},
                  "other": others, "dropped": 0},
        "read_at": "2026-12-18T10:00:00+00:00",
    }])


def other(text, **more):
    return {"text": text, "quote": "una frase del pliego que da el requisito entero", "page": 8, **more}


class FakeClient:
    """Contesta con las traducciones que recibe, por texto en castellano. Cuenta las llamadas."""

    def __init__(self, answers=None, raw=None, error=None):
        self.answers, self.raw, self.error = answers or {}, raw, error
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        if self.error:
            raise self.error
        if self.raw is not None:
            content = self.raw
        else:
            asked = json.loads(kwargs["messages"][-1]["content"])["items"]
            content = json.dumps({"items": [{"n": item["n"], **self.answers[item["es"]]}
                                            for item in asked if item["es"] in self.answers]})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def others_of(tender_id):
    return db.latest_pliego_readings()[tender_id]["facts"]["other"]


GOOD = {
    ISO: {"en": "Hold the ISO 9001 certificate.", "ca": "Disposar del certificat ISO 9001."},
    SEGURO: {"en": "Liability insurance of €600,000 per claim.",
             "ca": "Assegurança de responsabilitat civil de 600.000 € per sinistre."},
}


def test_one_call_translates_every_requirement_and_keeps_the_rest_of_the_reading():
    add_reading("A", [other(ISO), other(SEGURO)])
    add_reading("B", [other(ISO)])  # la gemela de TED lleva el mismo texto: se pregunta una vez
    client = FakeClient(GOOD)

    assert translate_others(client) == 2
    assert len(client.requests) == 1
    assert [item["es"] for item in json.loads(client.requests[0]["messages"][-1]["content"])["items"]] == [ISO, SEGURO]
    first, second = others_of("A")
    assert (first["text"], first["text_en"], first["text_ca"]) == (ISO, GOOD[ISO]["en"], GOOD[ISO]["ca"])
    assert second["text_en"] == GOOD[SEGURO]["en"] and second["quote"] and second["page"] == 8
    assert others_of("B")[0]["text_ca"] == GOOD[ISO]["ca"]
    facts = db.latest_pliego_readings()["A"]["facts"]
    assert facts["site_visit"]["status"] == "mandatory" and facts["dropped"] == 0
    assert db.latest_pliego_readings()["A"]["prompt_version"] == "p3"


def test_a_translated_requirement_is_not_asked_again():
    add_reading("A", [other(ISO)])
    translate_others(FakeClient(GOOD))
    client = FakeClient(GOOD)

    assert untranslated() == []
    assert translate_others(client) == 0
    assert client.requests == []


def test_a_translation_that_changes_a_figure_is_not_shown():
    add_reading("A", [other(SEGURO)])
    wrong = {SEGURO: {"en": "Liability insurance of €60,000 per claim.", "ca": GOOD[SEGURO]["ca"]}}

    translate_others(FakeClient(wrong))

    item = others_of("A")[0]
    # Vacio: la pagina ensena el castellano. Y no se pregunta otra vez: la IA contestaria lo mismo
    assert item["text_en"] == "" and item["text_ca"] == GOOD[SEGURO]["ca"]
    assert untranslated() == []


def test_figures_are_compared_by_their_digits_in_any_number_format():
    assert same_figures("Seguro de 281.025,07 € (Real Decreto 337/2014)", "Insurance of €281,025.07 (Royal Decree 337/2014)")
    assert same_figures("Certificado ISO 9001", "ISO 9001 certificate")
    assert not same_figures("Seguro de 600.000 €", "Insurance of €600 thousand")
    assert not same_figures("Categoria E9", "Category E")
    assert not same_figures("Carne de instalador", "Installer card, 3 years")


@pytest.mark.parametrize("answer", [
    {"en": "", "ca": "Disposar del certificat ISO 9001."},
    {"en": 9001, "ca": "Disposar del certificat ISO 9001."},
    {"en": "Hold the ISO 9001 certificate. " * 20, "ca": "Disposar del certificat ISO 9001."},
])
def test_an_empty_or_far_too_long_translation_is_not_shown(answer):
    add_reading("A", [other(ISO)])

    translate_others(FakeClient({ISO: answer}))

    assert others_of("A")[0]["text_en"] == ""
    assert others_of("A")[0]["text_ca"] == "Disposar del certificat ISO 9001."


@pytest.mark.parametrize("client", [
    FakeClient(raw="no es JSON"),
    FakeClient(raw='["una lista"]'),
    FakeClient(error=RuntimeError("sin cuota")),
])
def test_a_failed_call_saves_nothing_and_the_requirement_waits_for_the_next_run(client):
    add_reading("A", [other(ISO)])

    assert translate_others(client) == 0
    assert "text_en" not in others_of("A")[0]
    assert untranslated() == [ISO]


def test_a_requirement_the_ai_leaves_out_waits_for_the_next_run():
    add_reading("A", [other(ISO), other(SEGURO)])

    assert translate_others(FakeClient({ISO: GOOD[ISO]})) == 1
    assert untranslated() == [SEGURO]


def test_without_requirements_there_is_no_call():
    add_reading("A", [])
    client = FakeClient(GOOD)

    assert translate_others(client) == 0
    assert client.requests == []


def asked(client):
    return [[item["es"] for item in json.loads(request["messages"][-1]["content"])["items"]]
            for request in client.requests]


def test_a_long_list_goes_in_short_calls_and_what_does_not_fit_waits():
    # 19/12/2026: con 17 textos en una llamada la IA devolvio 10 y callo el resto
    texts = [f"Requisito de la letra {chr(97 + n)}" for n in range(26)]
    add_reading("A", [other(text) for text in texts])
    client = FakeClient({text: {"en": "Requirement", "ca": "Requisit"} for text in texts})

    assert translate_others(client, max_texts=10, max_calls=2) == 20
    assert asked(client) == [texts[:10], texts[10:20]]
    assert untranslated() == texts[20:]


def test_a_failed_call_keeps_what_the_calls_before_it_translated():
    texts = [f"Requisito de la letra {chr(97 + n)}" for n in range(4)]
    add_reading("A", [other(text) for text in texts])

    class FailsAtSecond(FakeClient):
        def _create(self, **kwargs):
            if self.requests:
                self.error = RuntimeError("sin cuota")
            return super()._create(**kwargs)

    client = FailsAtSecond({text: {"en": "Requirement", "ca": "Requisit"} for text in texts})

    assert translate_others(client, max_texts=2, max_calls=3) == 2
    assert len(client.requests) == 2  # la tercera no se intenta
    assert untranslated() == texts[2:]

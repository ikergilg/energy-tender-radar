"""
Tests del lector de pliegos: lo que se envia a la IA y la comprobacion de su
respuesta. Un dato solo vale si su cita esta en el pliego, palabra por
palabra, y si la cifra que da la IA esta escrita en esa cita. No llaman a Groq.
"""
import json
from types import SimpleNamespace

import pytest

import radar.pliegos.reader as reader
from radar.ai_layer.extractor import DailyQuotaExceeded

PAGE_1 = "Objeto del contrato: instalación fotovoltaica en la cubierta del polideportivo municipal."
PAGE_2 = ("Solvencia económica y financiera. Volumen anual de negocios del licitador, que referido al año "
          "de mayor volumen de negocio de los tres últimos concluidos deberá ser al menos de 450.000,00 euros. "
          "Solvencia técnica. Relación de las principales obras ejecutadas en los últimos cinco años, "
          "por importe anual acumulado igual o superior a 210.000 euros.")
PAGE_3 = ("Clasificación. No es exigible. Los licitadores podrán acreditar su solvencia con la clasificación "
          "en el Grupo I, Subgrupo 9, Categoría 2. "
          "Será obligatoria la visita a las instalaciones antes de presentar la oferta. "
          "La empresa deberá estar habilitada como empresa instaladora de baja tensión.")
PAGES = [PAGE_1, PAGE_2, PAGE_3]
TENDER = {"id": "PLACSP-1", "title": "Instalación fotovoltaica", "budget_eur": 300000.0}

TURNOVER = {"eur": 450000, "times_contract_value": None,
            "quote": "Volumen anual de negocios del licitador, que referido al año de mayor volumen de negocio "
                     "de los tres últimos concluidos deberá ser al menos de 450.000,00 euros"}
SIMILAR = {"eur": 210000, "times_contract_value": None, "years": 5,
           "quote": "Relación de las principales obras ejecutadas en los últimos cinco años, por importe anual "
                    "acumulado igual o superior a 210.000 euros"}
CLASSIFICATION = {"required": False, "codes": [{"group": "I", "subgroup": "9", "category": "2"}],
                  "quote": "podrán acreditar su solvencia con la clasificación en el Grupo I, Subgrupo 9, Categoría 2"}
VISIT = {"status": "mandatory", "quote": "Será obligatoria la visita a las instalaciones antes de presentar la oferta"}
OTHER = [{"text": "Empresa instaladora de baja tensión",
          "quote": "La empresa deberá estar habilitada como empresa instaladora de baja tensión"}]
GOOD = {"annual_turnover": TURNOVER, "similar_work": SIMILAR, "classification": CLASSIFICATION,
        "site_visit": VISIT, "other": OTHER}


def check(data, tender=TENDER, pages=PAGES):
    return reader.validate_reading(data, pages, tender)


# --- Datos con cita comprobada ---

def test_a_good_answer_keeps_every_fact_with_its_page():
    facts = check(GOOD)
    assert facts["annual_turnover"] == {"eur": 450000.0, "times": None, "quote": TURNOVER["quote"], "page": 2}
    assert facts["similar_work"]["eur"] == 210000.0 and facts["similar_work"]["years"] == 5
    assert facts["classification"]["codes"] == [{"group": "I", "subgroup": "9", "category": "2"}]
    assert facts["classification"]["required"] is False and facts["classification"]["page"] == 3
    assert facts["site_visit"] == {"status": "mandatory", "quote": VISIT["quote"], "page": 3}
    assert facts["other"] == [{**OTHER[0], "page": 3}]
    assert facts["dropped"] == 0


def test_null_facts_are_left_out_and_are_not_counted_as_dropped():
    facts = check({"annual_turnover": TURNOVER, "similar_work": None, "classification": None,
                   "site_visit": None, "other": []})
    assert set(facts) == {"annual_turnover", "dropped"}
    assert facts["dropped"] == 0


# --- La cita manda ---

def test_a_fact_whose_quote_is_not_in_the_pliego_is_dropped():
    invented = {**VISIT, "quote": "La visita a las instalaciones será obligatoria el día 12 de enero"}
    facts = check({**GOOD, "site_visit": invented})
    assert "site_visit" not in facts
    assert facts["dropped"] == 1


def test_a_quote_stitched_from_two_separate_sentences_is_dropped():
    stitched = {**TURNOVER, "quote": "Volumen anual de negocios del licitador deberá ser al menos de 450.000,00 euros"}
    assert "annual_turnover" not in check({**GOOD, "annual_turnover": stitched})


def test_a_real_quote_about_something_else_is_dropped():
    wrong = {**VISIT, "quote": "La empresa deberá estar habilitada como empresa instaladora de baja tensión"}
    facts = check({**GOOD, "site_visit": wrong})
    assert "site_visit" not in facts and facts["dropped"] == 1


def test_a_quote_with_a_marked_gap_is_kept_and_shows_the_whole_sentence_of_the_pliego():
    marked = {**TURNOVER, "quote": "Volumen anual de negocios del licitador, ... deberá ser al menos de 450.000,00 euros"}
    fact = check({**GOOD, "annual_turnover": marked})["annual_turnover"]
    assert fact["quote"] == TURNOVER["quote"] and fact["eur"] == 450000.0


def test_the_figure_is_checked_against_the_pliego_and_not_against_the_words_of_the_ai():
    # La IA cambia la cifra dentro de su cita: la cita se encuentra, pero el pliego dice otra cifra
    altered = {"eur": 500000, "times_contract_value": None,
               "quote": TURNOVER["quote"].replace("450.000,00", "500.000,00")}
    facts = check({**GOOD, "annual_turnover": altered})
    assert "annual_turnover" not in facts and facts["dropped"] == 1


def test_a_quote_that_only_says_solvencia_economica_is_about_the_turnover():
    page = "Importe mínimo de solvencia económica: 297.520,67 euros, equivalente a 1,5 veces el valor estimado."
    fact = {"eur": 297520.67, "times_contract_value": 1.5, "quote": page}
    result = check({"annual_turnover": fact}, pages=[page])["annual_turnover"]
    assert result["eur"] == 297520.67 and result["times"] == 1.5 and "computed_eur" not in result


# --- La cifra tiene que estar escrita en la cita ---

def test_a_figure_that_is_not_written_in_the_quote_is_dropped_with_its_fact():
    facts = check({**GOOD, "annual_turnover": {**TURNOVER, "eur": 500000}})
    assert "annual_turnover" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("written, value", [
    ("297.520,67 euros", 297520.67), ("297520,67 €", 297520.67), ("450.000 euros", 450000),
    ("1.500.000 EUR", 1500000), ("80000 euros", 80000),
])
def test_figures_are_read_in_the_spanish_format(written, value):
    page = f"El volumen anual de negocios será como mínimo de {written} en el mejor ejercicio."
    fact = {"eur": value, "times_contract_value": None, "quote": page}
    assert check({"annual_turnover": fact}, pages=[page])["annual_turnover"]["eur"] == pytest.approx(value)


def test_a_requirement_given_as_a_multiple_of_the_contract_value_is_computed_by_the_code():
    page = ("Volumen anual de negocios, que referido al año de mayor volumen deberá ser al menos una vez y "
            "media el valor estimado del contrato.")
    fact = {"eur": None, "times_contract_value": 1.5, "quote": page}
    result = check({"annual_turnover": fact}, pages=[page])["annual_turnover"]
    assert result["times"] == 1.5 and result["eur"] is None
    assert result["computed_eur"] == 450000.0


def test_without_the_amount_of_the_tender_nothing_is_computed():
    page = "Volumen anual de negocios de al menos una vez y media el valor estimado del contrato."
    fact = {"eur": None, "times_contract_value": 1.5, "quote": page}
    result = check({"annual_turnover": fact}, tender={"id": "X"}, pages=[page])["annual_turnover"]
    assert "computed_eur" not in result


@pytest.mark.parametrize("phrase, times, ok", [
    ("1,5 veces el valor estimado", 1.5, True),
    ("el 70 % del valor estimado", 0.7, True),
    ("una vez el valor estimado", 1, True),
    ("una vez y media el valor estimado", 2, False),
    ("el valor estimado del contrato", 3, False),
])
def test_a_multiple_must_also_be_written_in_the_quote(phrase, times, ok):
    page = f"Volumen anual de negocios igual o superior a {phrase} del contrato en el mejor ejercicio."
    fact = {"eur": None, "times_contract_value": times, "quote": page}
    facts = check({"annual_turnover": fact}, pages=[page])
    assert ("annual_turnover" in facts) is ok


def test_years_that_are_not_in_the_quote_are_emptied_but_the_fact_stays():
    facts = check({**GOOD, "similar_work": {**SIMILAR, "years": 3}})
    assert facts["similar_work"]["years"] is None and facts["similar_work"]["eur"] == 210000.0


def test_the_legal_ceiling_is_not_the_requirement_of_this_contract():
    # Caso real: la IA tomo el tope que marca la ley por el requisito del contrato
    page = "El volumen de negocios mínimo anual exigido no excederá de una vez y media el valor estimado del contrato."
    fact = {"eur": None, "times_contract_value": 1.5, "quote": page}
    facts = check({"annual_turnover": fact}, pages=[page])
    assert "annual_turnover" not in facts and facts["dropped"] == 1


def test_a_heading_is_too_short_to_be_another_requirement():
    page = "8.1 Habilitación empresarial o profesional exigible. Ver el anexo."
    item = {"text": "Habilitación exigible", "quote": "8.1 Habilitación empresarial o profesional exigible"}
    facts = check({"other": [item]}, pages=[page])
    assert "other" not in facts and facts["dropped"] == 1


# --- Clasificacion ---

def test_a_classification_code_that_is_not_in_the_quote_is_removed():
    codes = [{"group": "I", "subgroup": "9", "category": "2"}, {"group": "C", "subgroup": "4", "category": "3"}]
    facts = check({**GOOD, "classification": {**CLASSIFICATION, "codes": codes}})
    assert facts["classification"]["codes"] == [{"group": "I", "subgroup": "9", "category": "2"}]


def test_a_category_that_is_not_in_the_quote_is_emptied():
    codes = [{"group": "I", "subgroup": "9", "category": "4"}]
    facts = check({**GOOD, "classification": {**CLASSIFICATION, "codes": codes}})
    assert facts["classification"]["codes"] == [{"group": "I", "subgroup": "9", "category": None}]


def test_the_short_way_of_writing_a_classification_is_understood():
    page = "Clasificación exigida al contratista: I-9-3, o bien I6-2."
    fact = {"required": True, "quote": page,
            "codes": [{"group": "I", "subgroup": "9", "category": "3"}, {"group": "I", "subgroup": "6", "category": "2"}]}
    assert len(check({"classification": fact}, pages=[page])["classification"]["codes"]) == 2


def test_the_catalan_word_i_is_not_the_group_i():
    page = "Classificació: grup C, subgrup 4 i categoria 2 per a les obres."
    fact = {"required": True, "quote": page, "codes": [{"group": "I", "subgroup": "4", "category": "2"}]}
    assert check({"classification": fact}, pages=[page])["classification"]["codes"] == []


# --- Forma de la respuesta ---

@pytest.mark.parametrize("data", [None, [], "texto", 5])
def test_an_answer_that_is_not_an_object_is_rejected(data):
    with pytest.raises(ValueError):
        check(data)


def test_values_of_the_wrong_type_are_dropped_and_do_not_break():
    facts = check({"annual_turnover": "450.000", "similar_work": {"eur": "mucho", "quote": 7},
                   "classification": {"codes": "I-9", "quote": None}, "site_visit": {"status": "quizá", "quote": VISIT["quote"]},
                   "other": "nada"})
    assert set(facts) == {"dropped"}
    assert facts["dropped"] == 4


def test_other_requirements_have_a_limit_and_long_texts_are_cut():
    many = [{"text": "Requisito " + "largo " * 80, "quote": OTHER[0]["quote"]}] * 6
    facts = check({"other": many})
    assert len(facts["other"]) == 3
    assert len(facts["other"][0]["text"]) <= 200


def test_a_long_requirement_is_cut_between_words_and_says_it_is_cut():
    # 19/12/2026: un requisito publicado acababa en "(IBTE), para instala"
    long = "Habilitacion como empresa instaladora en baja tension, " * 5
    text = check({"other": [{"text": long, "quote": OTHER[0]["quote"]}]})["other"][0]["text"]
    assert len(text) <= 200 and text.endswith("…")
    assert text[:-1].split()[-1] in long.split() and not text[:-1].endswith((",", " "))
    short = check({"other": [{"text": "Certificado ISO 9001.", "quote": OTHER[0]["quote"]}]})["other"][0]["text"]
    assert short == "Certificado ISO 9001."


def test_a_booleans_is_not_a_figure():
    assert "annual_turnover" not in check({"annual_turnover": {**TURNOVER, "eur": True}})


# --- Lo que se envia ---

def test_the_message_carries_the_title_the_amount_and_the_passages_with_their_page():
    message = reader.build_user_message(TENDER, [{"page": 2, "text": "Solvencia económica"}])
    assert "Instalación fotovoltaica" in message and "300000" in message
    assert "[Página 2]" in message and "Solvencia económica" in message


def test_the_prompt_asks_for_literal_quotes_and_forbids_computing():
    assert "literal" in reader.SYSTEM_PROMPT and "null" in reader.SYSTEM_PROMPT


# --- La llamada ---

class FakeClient:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_read_pliego_returns_the_checked_facts():
    client = FakeClient(GOOD)
    result = reader.read_pliego(TENDER, PAGES, client)
    assert result["status"] == "ok"
    assert result["facts"]["site_visit"]["page"] == 3
    assert client.calls[0]["temperature"] == 0
    assert client.calls[0]["response_format"] == {"type": "json_object"}


def test_a_pliego_without_any_passage_is_not_sent_to_the_ai():
    client = FakeClient(GOOD)
    result = reader.read_pliego(TENDER, ["Índice", "Cláusulas generales del contrato"], client)
    assert result == {"status": "no_passages", "facts": {}}
    assert client.calls == []


def test_an_answer_that_is_not_json_gives_none():
    assert reader.read_pliego(TENDER, PAGES, FakeClient("no es json")) is None


def test_an_unexpected_error_gives_none():
    assert reader.read_pliego(TENDER, PAGES, FakeClient(error=RuntimeError("red caída"))) is None


def test_the_daily_quota_error_is_raised_to_stop_the_batch(monkeypatch):
    class FakeRateLimit(Exception):
        pass
    monkeypatch.setattr(reader, "RateLimitError", FakeRateLimit)
    client = FakeClient(error=FakeRateLimit("Rate limit reached: tokens per day (TPD)"))
    with pytest.raises(DailyQuotaExceeded):
        reader.read_pliego(TENDER, PAGES, client)


def test_a_request_too_large_for_the_plan_is_retried_once_with_half_the_text(monkeypatch):
    class FakeTooLarge(Exception):
        status_code = 413

    class Client(FakeClient):
        def _create(self, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                raise FakeTooLarge("Request too large")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(GOOD)))])

    client = Client()
    result = reader.read_pliego(TENDER, PAGES * 3, client)
    assert result["status"] == "ok" and len(client.calls) == 2
    first, second = (call["messages"][1]["content"] for call in client.calls)
    assert len(second) < len(first)


# --- Frases generales de la ley: no son un requisito de este contrato ---

@pytest.mark.parametrize("sentence", [
    # Vistas en la primera prueba con pliegos reales
    "Asimismo, los empresarios deberán contar con la habilitación empresarial o profesional que, en su caso, "
    "sea exigible para la realización de la actividad o prestación que constituya el objeto del contrato.",
    "Podrán contratar las personas que no se encuentren incursas en las prohibiciones e incompatibilidades para "
    "contratar con la Administración establecidas en el artículo 71 de la LCSP.",
    "Solo podrán contratar con el sector público las personas naturales o jurídicas que tengan plena capacidad "
    "de obrar y acrediten su solvencia económica y financiera.",
])
def test_a_general_sentence_of_the_law_is_not_another_requirement(sentence):
    item = {"text": "Requisito general", "quote": sentence}
    facts = check({"other": [item]}, pages=[sentence])
    assert "other" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("sentence", [
    "El adjudicatario deberá disponer de un seguro de responsabilidad civil por importe mínimo de 600.000 euros "
    "durante toda la ejecución del contrato.",
    "Las empresas licitadoras deberán estar inscritas en el Registro de Empresas Acreditadas (REA) del sector "
    "de la construcción.",
])
def test_a_requirement_of_this_contract_is_kept(sentence):
    item = {"text": "Requisito propio", "quote": sentence}
    facts = check({"other": [item]}, pages=[sentence])
    # La cita guardada va de la primera palabra a la ultima: el punto final no entra
    assert facts["other"][0]["quote"] == sentence.rstrip(".") and facts["dropped"] == 0


# --- Un formulario de casillas no dice que casilla esta marcada ---

def test_a_yes_no_form_is_not_read_as_an_answer():
    """Visto en un pliego real: "La asistencia a la visita es obligatoria: NO SÍ". El texto no trae la marca."""
    page = ("VISITA AL LUGAR DE EJECUCIÓN DEL CONTRATO. La asistencia a la visita es obligatoria: NO SÍ "
            "Los licitadores podrán visitar el lugar de ejecución del contrato.")
    visit = {"status": "mandatory", "quote": "La asistencia a la visita es obligatoria: NO SÍ"}
    facts = check({"site_visit": visit}, pages=[page])
    assert "site_visit" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("quote", [
    # Visto en la demo del 04/12/2026: la IA corto la cita justo antes de "SÍ" y dio "opcional"
    "La asistencia a la visita es obligatoria: NO",
    "La asistencia a la visita es obligatoria",
])
def test_a_quote_cut_just_before_or_inside_the_boxes_is_not_an_answer_either(quote):
    page = ("VISITA AL LUGAR DE EJECUCIÓN DEL CONTRATO. La asistencia a la visita es obligatoria: NO SÍ "
            "Los licitadores podrán visitar el lugar de ejecución del contrato.")
    facts = check({"site_visit": {"status": "optional", "quote": quote}}, pages=[page])
    assert "site_visit" not in facts and facts["dropped"] == 1


def test_a_sentence_followed_by_si_no_in_running_text_is_kept():
    page = "Será obligatoria la visita a las instalaciones, y si no se hace la oferta queda excluida."
    visit = {"status": "mandatory", "quote": "Será obligatoria la visita a las instalaciones"}
    facts = check({"site_visit": visit}, pages=[page])
    assert facts["site_visit"]["status"] == "mandatory" and facts["dropped"] == 0


def test_a_sentence_with_si_no_in_running_text_is_kept():
    page = "Será obligatoria la visita a las instalaciones, y si no se hace la oferta queda excluida."
    visit = {"status": "mandatory", "quote": "Será obligatoria la visita a las instalaciones, y si no se hace la oferta"}
    facts = check({"site_visit": visit}, pages=[page])
    assert facts["site_visit"]["status"] == "mandatory" and facts["dropped"] == 0


# --- "Otro requisito" tiene que nombrar algo concreto ---

@pytest.mark.parametrize("sentence", [
    # Vistas en la prueba con cinco pliegos de energia
    "Es obligatoria la inscripción de las empresas licitadoras en el Registro Oficial de Empresas Licitadoras "
    "y Empresas Clasificadas del Sector Público o registro autonómico equivalente.",
    "La empresa licitadora deberá acreditar estar legalmente habilitado para realizar la correspondiente "
    "actividad, por disponer de las correspondientes autorizaciones o habilitaciones empresariales.",
    "HABILITACIÓN EMPRESARIAL No procede, sin perjuicio de que cuenten con las autorizaciones administrativas "
    "habilitantes que resulten preceptivas para el ejercicio profesional.",
    "Para ello, con carácter previo a la presentación de una oferta, deberán estar dados de alta en la "
    "Plataforma de licitación electrónica.",
    # En el pliego real, detras de esta frase venia "MEDIOS MATERIALES No se establecen"
    "La empresa licitadora deberá comprometerse a adscribir a la ejecución del contrato los medios materiales "
    "siguientes y los medios personales que se señalan.",
])
def test_a_requirement_that_names_nothing_concrete_is_dropped(sentence):
    item = {"text": "Requisito vago", "quote": sentence}
    facts = check({"other": [item]}, pages=[sentence])
    assert "other" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("sentence", [
    "Disponer de la Norma Internacional EN ISO 14001, u otra norma equivalente, para la gestión ambiental.",
    "Póliza de responsabilidad civil por riesgos profesionales de cuantía igual o superior a 251.000 euros.",
    "El personal deberá tener el carné de instalador de baja tensión en vigor durante el contrato.",
])
def test_a_requirement_that_names_an_insurance_a_norm_or_a_licence_is_kept(sentence):
    item = {"text": "Requisito concreto", "quote": sentence}
    facts = check({"other": [item]}, pages=[sentence])
    assert len(facts["other"]) == 1 and facts["dropped"] == 0


# --- El pliego dice que no se exige solvencia ---

SMALL = {"id": "PLACSP-2", "title": "Instalación fotovoltaica", "budget_eur": 78223.7}
NO_SOLVENCY_PAGE = ("10. SOLVENCIA ECONÓMICA, FINANCIERA Y TÉCNICA No se exige, al utilizarse el procedimiento "
                    "abierto supersimplificado (artículo 159.6 b LCSP). 11. HABILITACIÓN EMPRESARIAL No procede.")
NO_SOLVENCY = {"quote": "SOLVENCIA ECONÓMICA, FINANCIERA Y TÉCNICA No se exige, al utilizarse el procedimiento "
                        "abierto supersimplificado"}


def test_a_pliego_that_says_solvency_is_not_required_is_noted_with_its_quote():
    facts = check({"no_solvency": NO_SOLVENCY}, tender=SMALL, pages=[NO_SOLVENCY_PAGE])
    assert facts["no_solvency"] == {"quote": NO_SOLVENCY["quote"], "page": 1} and facts["dropped"] == 0


def test_the_general_rule_of_the_law_is_not_this_contract():
    """El articulo 159.6 b copiado en un pliego modelo: "Se eximirá". No dice que este contrato vaya por ahi."""
    page = "b) Se eximirá a los licitadores de la acreditación de la solvencia económica y financiera y técnica."
    facts = check({"no_solvency": {"quote": page.rstrip(".")}}, tender=SMALL, pages=[page])
    assert "no_solvency" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("budget", [285889.16, 80000.0, None])
def test_no_solvency_needs_a_contract_under_the_limit_of_the_law(budget):
    """Ley 9/2017, art. 159.6: solo por debajo de 80.000 euros de valor estimado. Con mas, la frase es del modelo."""
    tender = {**SMALL, "budget_eur": budget}
    facts = check({"no_solvency": NO_SOLVENCY}, tender=tender, pages=[NO_SOLVENCY_PAGE])
    assert "no_solvency" not in facts and facts["dropped"] == 1


def test_no_solvency_and_a_required_turnover_cannot_both_be_true():
    pages = [NO_SOLVENCY_PAGE, PAGE_2]
    facts = check({"no_solvency": NO_SOLVENCY, "annual_turnover": TURNOVER}, tender=SMALL, pages=pages)
    assert "no_solvency" not in facts and facts["annual_turnover"]["eur"] == 450000.0
    assert facts["dropped"] == 1


def test_no_solvency_needs_a_quote_about_solvency_that_says_no():
    page = "La solvencia económica se acreditará con el volumen anual de negocios del licitador."
    facts = check({"no_solvency": {"quote": page.rstrip(".")}}, tender=SMALL, pages=[page])
    assert "no_solvency" not in facts and facts["dropped"] == 1


def test_the_prompt_asks_for_the_no_solvency_case():
    assert "no_solvency" in reader.SYSTEM_PROMPT


def test_a_quote_right_after_the_solvency_heading_starts_at_the_heading():
    """Visto en un pliego real: la IA cita "No se exige..." sin el titulo que va justo delante."""
    short = {"quote": "No se exige, al utilizarse el procedimiento abierto supersimplificado"}
    facts = check({"no_solvency": short}, tender=SMALL, pages=[NO_SOLVENCY_PAGE])
    assert facts["no_solvency"] == {"quote": NO_SOLVENCY["quote"], "page": 1} and facts["dropped"] == 0


def test_a_no_from_the_next_section_is_not_about_solvency():
    page = ("10. SOLVENCIA ECONÓMICA, FINANCIERA Y TÉCNICA Se acredita con el volumen anual de negocios. "
            "11. HABILITACIÓN EMPRESARIAL No procede en este contrato de obras de reforma.")
    wrong = {"quote": "HABILITACIÓN EMPRESARIAL No procede en este contrato de obras de reforma"}
    facts = check({"no_solvency": wrong}, tender=SMALL, pages=[page])
    assert "no_solvency" not in facts and facts["dropped"] == 1


# --- Un campo de formulario sin rellenar no es un requisito ---

@pytest.mark.parametrize("page, quote", [
    ("b) Seguro de responsabilidad civil por riesgos profesionales por importe mínimo de __________ €. "
     "c1) Patrimonio Neto al cierre del último ejercicio.",
     "Seguro de responsabilidad civil por riesgos profesionales por importe mínimo de"),
    ("Disposición de un seguro de indemnización por riesgos profesionales con un capital mínimo asegurado "
     "de ( €). La acreditación de este requisito se efectuará por medio de certificado.",
     "Disposición de un seguro de indemnización por riesgos profesionales con un capital mínimo asegurado de"),
    ("Deberá acreditarse un seguro de responsabilidad civil con valor mínimo por importe de: -------------- "
     "euros. Ratio mínimo entre activos y pasivos.",
     "Deberá acreditarse un seguro de responsabilidad civil con valor mínimo por importe de"),
])
def test_a_blank_field_of_a_form_is_not_a_requirement(page, quote):
    facts = check({"other": [{"text": "Seguro de responsabilidad civil", "quote": quote}]}, pages=[page])
    assert "other" not in facts and facts["dropped"] == 1


def test_the_instructions_of_a_form_are_not_an_answer():
    page = ("4.- Clasificación (art. 77 LCSP) Indicar en caso afirmativo o en el caso de no ser exigible se "
            "permita para acreditar la solvencia con la clasificación : P- HABILITACIÓN PROFESIONAL")
    item = {"required": False, "codes": [],
            "quote": "Indicar en caso afirmativo o en el caso de no ser exigible se permita para acreditar "
                     "la solvencia con la clasificación"}
    facts = check({"classification": item}, pages=[page])
    assert "classification" not in facts and facts["dropped"] == 1


def test_enough_means_without_saying_which_is_the_general_rule():
    sentence = ("Deberá incluirse compromiso de la licitadora de dedicar o adscribir a la ejecución del contrato "
                "los medios personales o materiales suficientes.")
    facts = check({"other": [{"text": "Adscripción de medios", "quote": sentence}]}, pages=[sentence])
    assert "other" not in facts and facts["dropped"] == 1


def test_equal_or_above_the_base_budget_is_once_the_contract_value():
    """Visto en un pliego real: "igual o superior al presupuesto base de licitación"."""
    page = ("Volumen anual de negocios. El año de mayor volumen de estos tres años deberá ser igual o superior "
            "al presupuesto base de licitación, IVA excluido, del lote al que licite.")
    fact = {"eur": None, "times_contract_value": 1.0, "quote": page}
    facts = check({"annual_turnover": fact}, pages=[page])
    assert facts["annual_turnover"]["times"] == 1.0 and facts["annual_turnover"]["computed_eur"] == 300000.0


# --- Pliegos en catalan (frases reales de contractaciopublica.cat, 15/12/2026) ---

TURNOVER_CA = ("el volum anual de negocis referit al millor exercici dels tres últims conclosos ha de ser igual o "
               "superior a una vegada i mitja el valor estimat del contracte, atès que la durada del contracte no "
               "excedeix d’un any")


def turnover(page, times=None, eur=None, **extra):
    fact = {"eur": eur, "times_contract_value": times, "quote": page}
    return check({"annual_turnover": fact}, pages=[page], **extra)


def test_once_and_a_half_is_understood_in_catalan():
    # "la durada no excedeix d'un any" habla de la duracion: no es el tope de la ley
    fact = turnover(TURNOVER_CA, times=1.5)["annual_turnover"]
    assert fact["times"] == 1.5 and fact["computed_eur"] == 450000.0


@pytest.mark.parametrize("phrase, times, ok", [
    ("una vegada el valor estimat", 1, True),
    ("igual o superior a l'import del contracte, una vegada el valor estimat", 1, True),
    ("dues vegades el valor estimat", 2, True),
    ("la meitat del valor estimat", 0.5, True),
    ("el 70 per cent del valor estimat", 0.7, True),
    ("una vegada i mitja el valor estimat", 1, False),
    ("una vegada esmenats els defectes, el valor estimat", 1, False),
])
def test_a_multiple_in_catalan_must_also_be_written_in_the_quote(phrase, times, ok):
    facts = turnover(f"Volum anual de negocis de com a mínim {phrase} del contracte en el millor exercici.", times=times)
    assert ("annual_turnover" in facts) is ok


@pytest.mark.parametrize("ceiling", ["no excedirà d'", "no podrà excedir d'", "no podrà superar ", "no pot ser superior a "])
def test_the_legal_ceiling_is_not_the_requirement_in_catalan(ceiling):
    facts = turnover(f"El volum de negocis mínim anual exigit {ceiling}una vegada i mitja el valor estimat del contracte.", times=1.5)
    assert "annual_turnover" not in facts and facts["dropped"] == 1


def test_years_written_in_catalan_are_read():
    page = "Relació de les obres executades en els darrers cinc anys per un import mínim de 210.000 euros."
    fact = {"eur": 210000, "times_contract_value": None, "years": 5, "quote": page}
    assert check({"similar_work": fact}, pages=[page])["similar_work"]["years"] == 5


def test_being_exempt_from_proving_it_during_the_procedure_is_not_having_no_requirement():
    """Caso real (PLACSP-AG-21048293): la solvencia se exige, y solo se acredita mas tarde."""
    page = ("Els licitadors estaran exempts d’acreditar la seva solvència econòmica durant el procediment "
            "de contractació, d’acord amb el que preveu l’article 169.6.b)")
    facts = check({"no_solvency": {"quote": page}}, tender=SMALL, pages=[page])
    assert "no_solvency" not in facts and facts["dropped"] == 1


@pytest.mark.parametrize("phrase", ["no s'exigeix", "no es requereix", "no és exigible"])
def test_no_solvency_is_understood_in_catalan(phrase):
    page = f"En aquest contracte {phrase} l'acreditació de la solvència econòmica i financera ni tècnica."
    facts = check({"no_solvency": {"quote": page.rstrip(".")}}, tender=SMALL, pages=[page])
    assert facts["no_solvency"]["page"] == 1 and facts["dropped"] == 0


@pytest.mark.parametrize("sentence", [
    "Disposar de l'habilitació d'empresa instal·ladora que, si s'escau, sigui exigible per fer les obres",
    "No estar sotmès a cap prohibició de contractar i disposar d'una pòlissa d'assegurança vigent",
    "Tenir capacitat d'obrar i disposar d'una pòlissa d'assegurança de responsabilitat civil",
])
def test_a_general_sentence_of_the_law_in_catalan_is_not_another_requirement(sentence):
    facts = check({"other": [{"text": "x", "quote": sentence}]}, pages=[sentence + "."])
    assert "other" not in facts and facts["dropped"] == 1


def test_an_insurance_asked_in_catalan_is_kept():
    page = "L'empresa ha de disposar d'una pòlissa d'assegurança de responsabilitat civil de 300.000 euros."
    facts = check({"other": [{"text": "Seguro de 300.000 €", "quote": page.rstrip(".")}]}, pages=[page])
    assert facts["other"][0]["page"] == 1


@pytest.mark.parametrize("boxes", ["☐ Sí ☒ No", "☒ Sí ☐ No", "Sí No", "□ SÍ ■ NO", "Sí/No", "SI / NO"])
@pytest.mark.parametrize("cut", ["Visita obligatòria a les obres", "Visita obligatòria a les obres: {}"])
def test_boxes_with_small_letters_or_with_a_drawing_are_not_an_answer(boxes, cut):
    """Visto en PLACSP-AG-21038395: "Visita obligatòria: ☐ Sí ☒ No". La IA puede leer la casilla que no es."""
    page = f"U. Visita d'obra, consultes i aclariments. Visita obligatòria a les obres: {boxes} Les consultes es fan per escrit."
    facts = check({"site_visit": {"status": "mandatory", "quote": cut.format(boxes)}}, pages=[page])
    assert "site_visit" not in facts and facts["dropped"] == 1


def test_the_prompt_says_that_the_pliego_can_be_in_catalan():
    assert "catalan" in reader.SYSTEM_PROMPT and "una vegada i mitja" in reader.SYSTEM_PROMPT
    # Visto en PLACSP-AG-21030487: el resumen del seguro salio en catalan en la web en castellano
    assert "siempre en castellano" in reader.SYSTEM_PROMPT


# --- "Valor anual medio": no es el importe de la licitacion ---

@pytest.mark.parametrize("base", [
    "una vez y media el valor anual medio del contrato",
    "una vez y media el valor estimado medio anual del contrato",
    "una vez y media la anualidad media del contrato",
    "una vegada i mitja el valor anual mig del contracte",
    "una vegada i mitja l’anualitat mitjana del contracte",
    "una vegada i mitja l’anualitat mitja del contracte",
    "una vez y media el valor anual estimado del contrato",
    "una vegada i mitja el valor anual estimat del present contracte",
])
def test_a_multiple_of_the_yearly_average_is_not_computed_with_the_whole_amount(base):
    """
    El importe oficial es el de todos los anos y puede incluir prorrogas. En PLACSP-21061582
    el 70 % de la anualidad media son 11.550 euros; con el importe entero salian 23.100.
    """
    fact = turnover(f"Volumen anual de negocios, en el mejor ejercicio, de al menos {base}.", times=1.5)["annual_turnover"]
    assert fact["times"] == 1.5 and fact["base"] == "annual" and "computed_eur" not in fact


def test_a_yearly_figure_written_in_euros_is_kept():
    page = "Volumen anual de negocios de una vez y media el valor anual medio del contrato: 145.637,69 euros."
    fact = turnover(page, times=1.5, eur=145637.69)["annual_turnover"]
    assert fact["eur"] == 145637.69 and "base" not in fact


def test_the_yearly_turnover_of_the_company_is_not_the_yearly_average_of_the_contract():
    page = "El volumen medio anual de negocios será al menos una vez y media el valor estimado del contrato."
    fact = turnover(page, times=1.5)["annual_turnover"]
    assert fact["computed_eur"] == 450000.0 and "base" not in fact


# --- La clasificacion solo es obligatoria en obras desde 500.000 euros ---

CLASS_PAGE = "Clasificación empresarial del contratista para este contrato: Grupo I, Subgrupo 5, Categoría 1."


@pytest.mark.parametrize("nature, budget, required", [
    ("works", 500000.0, True),
    ("works", 499999.99, False),
    ("works", 57840.08, False),      # PLACSP-AG-20997755: la IA dijo que era obligatoria
    ("services", 900000.0, False),
    ("supplies", 900000.0, False),
    (None, 900000.0, True),
    (None, 57840.08, False),
    ("works", None, True),
    ("works,supplies", 900000.0, True),
])
def test_a_classification_is_only_mandatory_when_the_law_allows_it(nature, budget, required):
    """
    Ley 9/2017, art. 77.1 (BOE-A-2017-12902, texto consolidado consultado el 15/12/2026): es requisito
    indispensable en obras de 500.000 euros o mas. En obras mas pequenas acredita la solvencia,
    pero no es la unica via. En servicios, suministros y demas contratos no es exigible.
    """
    fact = {"required": True, "codes": [{"group": "I", "subgroup": "5", "category": "1"}], "quote": CLASS_PAGE.rstrip(".")}
    tender = {"id": "X", "budget_eur": budget, "contract_nature": nature}
    got = check({"classification": fact}, tender=tender, pages=[CLASS_PAGE])["classification"]
    assert got["required"] is required
    assert got["codes"] == [{"group": "I", "subgroup": "5", "category": "1"}]


@pytest.mark.parametrize("page, kept", [
    # Visto en PLACSP-AG-21030487: la IA contesto "no se exige" con esta frase general
    ("Que disposa de la classificació corresponent, si s'escau.", False),
    ("Que dispone de la clasificación correspondiente, en su caso.", False),
    ("La classificació no és exigible, perquè el valor estimat és inferior a 500.000 euros.", True),
    ("Clasificación, en su caso: Grupo I, Subgrupo 5, Categoría 1.", True),
])
def test_a_general_sentence_without_a_code_says_nothing_about_the_classification(page, kept):
    codes = [{"group": "I", "subgroup": "5", "category": "1"}]
    facts = check({"classification": {"required": False, "codes": codes, "quote": page.rstrip(".")}}, pages=[page])
    assert ("classification" in facts) is kept and facts["dropped"] == (0 if kept else 1)

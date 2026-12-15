"""
Tests del texto del pliego: sacar el texto del PDF, normalizarlo para buscar
citas y elegir los pasajes que se envian a la IA.
"""
import pytest

from pdf_helper import make_pdf
from radar.pliegos.text import has_text, locate_quote, normalize, pdf_pages, select_passages

SOLVENCY = ("Solvencia económica y financiera. Volumen anual de negocios del licitador, que referido "
            "al año de mayor volumen de los tres últimos concluidos deberá ser al menos de 450.000,00 euros.")
FILLER = "El contratista cumplirá las obligaciones generales previstas en la ley. " * 30


# --- Texto del PDF ---

def test_pdf_pages_returns_the_text_of_each_page():
    pages = pdf_pages(make_pdf(["Página uno: solvencia técnica", "Página dos\ncon dos líneas"]))
    assert len(pages) == 2
    assert "solvencia técnica" in pages[0]
    assert "con dos líneas" in pages[1]


def test_something_that_is_not_a_pdf_raises_value_error():
    with pytest.raises(ValueError):
        pdf_pages(b"<html>No encontrado</html>")
    with pytest.raises(ValueError):
        pdf_pages(b"%PDF-1.4\nbasura sin estructura")


def test_a_pdf_with_too_many_pages_raises_value_error():
    with pytest.raises(ValueError):
        pdf_pages(make_pdf(["a", "b", "c"]), max_pages=2)


def test_has_text_tells_a_scanned_pdf_from_a_written_one():
    assert has_text(["x" * 600]) is True
    assert has_text(["", "  \n ", "sello"]) is False


# --- Normalizar y buscar citas ---

def test_normalize_ignores_spaces_line_breaks_case_and_typographic_quotes():
    assert normalize("  Volumen   ANUAL\nde “negocios”  ") == 'volumen anual de "negocios"'


def test_normalize_joins_a_word_cut_at_the_end_of_a_line():
    assert normalize("solven-\ncia económica") == "solvencia económica"


DOC = ["Objeto del contrato",
       "Cláusula 12.\nLa visita a las instalaciones\nserá obligatoria. Volumen anual de negocios del licitador, "
       "que referido al año de mayor volumen de negocio de los tres últimos concluidos deberá ser al menos de "
       "450.000,00 euros. La solvencia económico-financiera se acreditará con las cuentas anuales."]


def test_locate_quote_returns_the_page_and_the_words_of_the_document():
    page, text = locate_quote("la visita a las instalaciones será OBLIGATORIA", DOC)
    assert page == 2
    assert text == "La visita a las instalaciones será obligatoria"


def test_a_quote_that_is_not_in_the_document_is_not_located():
    assert locate_quote("La visita a las instalaciones será voluntaria para todos los licitadores", DOC) is None


def test_a_quote_that_is_too_short_proves_nothing():
    assert locate_quote("la visita", DOC) is None
    assert locate_quote("", DOC) is None
    assert locate_quote(None, DOC) is None


def test_a_small_slip_of_the_ai_is_forgiven_and_the_text_shown_is_the_one_in_the_document():
    slip = ("Volumen anual de negocios del licitador, que referido al año de mayor volumen de negocio de los "
            "tres últimos concluidos debera ser al menos de 500.000,00 euros")
    page, text = locate_quote(slip, DOC)
    assert page == 2
    assert "deberá ser al menos de 450.000,00 euros" in text
    assert "500.000" not in text


def test_a_quote_that_skips_the_middle_without_saying_so_is_not_located():
    stitched = "Volumen anual de negocios del licitador deberá ser al menos de 450.000,00 euros"
    assert locate_quote(stitched, DOC) is None


def test_a_quote_that_marks_the_gap_is_located_and_the_text_shown_has_no_gap():
    marked = "Volumen anual de negocios del licitador, ... deberá ser al menos de 450.000,00 euros"
    page, text = locate_quote(marked, DOC)
    assert page == 2
    assert text.startswith("Volumen anual de negocios del licitador, que referido al año")
    assert text.endswith("450.000,00 euros")


def test_words_scattered_over_the_page_are_not_a_quote():
    scattered = "Cláusula visita obligatoria volumen licitador concluidos euros solvencia cuentas"
    assert locate_quote(scattered, DOC) is None


def test_any_kind_of_hyphen_and_quote_mark_matches():
    page, text = locate_quote("La solvencia económico‑financiera se acreditará con las cuentas anuales…", DOC)
    assert page == 2
    assert text == "La solvencia económico-financiera se acreditará con las cuentas anuales"


def test_a_quote_that_starts_on_one_page_and_ends_on_the_next_is_located_on_the_first():
    pages = ["Será obligatoria la visita a las", "instalaciones antes de presentar la oferta."]
    page, text = locate_quote("Será obligatoria la visita a las instalaciones antes de presentar la oferta", pages)
    assert page == 1
    assert text == "Será obligatoria la visita a las instalaciones antes de presentar la oferta"


def test_a_located_text_longer_than_the_limit_is_rejected():
    long_page = ["Inicio del requisito de solvencia " + "palabra " * 200 + "final del requisito de solvencia"]
    quote = "Inicio del requisito de solvencia ... final del requisito de solvencia"
    assert locate_quote(quote, long_page) is None


# --- Pasajes ---

def test_passages_keep_the_part_about_solvency_and_drop_the_filler():
    passages = select_passages([FILLER, FILLER + SOLVENCY + FILLER, FILLER])
    assert [p["page"] for p in passages] == [2]
    assert "450.000,00 euros" in passages[0]["text"]
    assert len(passages[0]["text"]) < 1500


def test_a_passage_with_a_figure_wins_over_one_without_when_there_is_no_room_for_both():
    boilerplate = "La solvencia económica se acreditará por los medios que prevé la ley. " + "x " * 200
    assert len(boilerplate) < 600
    passages = select_passages([boilerplate, SOLVENCY], budget=600)
    assert [p["page"] for p in passages] == [2]


def test_passages_come_in_page_order_and_respect_the_budget():
    visit = "Será obligatoria la visita a las instalaciones antes de presentar la oferta."
    group = "Clasificación exigida: Grupo I, Subgrupo 9, Categoría 3."
    pages = [visit + FILLER, FILLER, group + FILLER, SOLVENCY + FILLER]
    passages = select_passages(pages, budget=4000)
    assert [p["page"] for p in passages] == [1, 3, 4]
    assert sum(len(p["text"]) for p in passages) <= 4000


def test_two_anchors_close_together_give_one_passage_not_two():
    text = "Solvencia económica: volumen anual de negocios de 100.000 euros. Solvencia técnica: relación de obras."
    passages = select_passages([text])
    assert len(passages) == 1


def test_a_text_without_any_anchor_gives_no_passages():
    assert select_passages([FILLER, "Índice del documento"]) == []


def test_visitors_are_not_a_visit():
    assert select_passages(["Atención a los visitantes del centro y a sus visitadores."]) == []


def test_catalan_and_galician_pliegos_also_match():
    catalan = "Solvència econòmica: volum anual de negocis igual o superior a 200.000 euros."
    galician = "Solvencia económica: volume anual de negocios de 150.000 euros."
    assert len(select_passages([catalan])) == 1
    assert len(select_passages([galician])) == 1


def test_passage_text_is_on_one_line():
    passages = select_passages(["Solvencia técnica:\n\nrelación de   obras\nde 80.000 euros"])
    assert passages[0]["text"] == "Solvencia técnica: relación de obras de 80.000 euros"


@pytest.mark.parametrize("sentence", [
    "Es recomana fer les visites a les instal·lacions abans de presentar l'oferta.",
    "Relació dels principals serveis executats en els tres darrers anys.",
    "Relació d'obres executades en els cinc darrers anys, avalada per certificats.",
    "Compromís d'adscripció de mitjans personals i materials a l'execució del contracte.",
])
def test_the_sections_of_a_pliego_in_catalan_are_found(sentence):
    passages = select_passages(["Text general del plec. " * 5, sentence])
    assert [passage["page"] for passage in passages] == [2]

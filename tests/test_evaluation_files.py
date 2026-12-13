"""
La tabla publicada sale de los archivos del repositorio.

Si cambia el score, un perfil o la regla CPV, los numeros cambian. Este test
falla entonces, y obliga a ejecutar `radar evaluate` y a revisar el README.

Hay tres examenes. Dos con las mismas 60 licitaciones: el del prompt v2 en
evaluation/ y el del prompt v1, archivado en evaluation/v1/. Y el examen 2, en
evaluation/examen2/, con otras 60 licitaciones que el prompt no ha visto.
"""
import json
from pathlib import Path

import pytest

from radar.evaluation.evaluate import evaluate, read_labels, render_markdown
from radar.scoring.profiles import load_profiles

FOLDER = Path(__file__).resolve().parent.parent / "evaluation"


OLD_FOLDER = FOLDER / "v1"
EXAM2_FOLDER = FOLDER / "examen2"


def exam_results(folder: Path) -> dict:
    labels = read_labels(folder / "etiquetas.csv")
    sample = json.loads((folder / "muestra.json").read_text(encoding="utf-8"))
    return evaluate(sample, labels, load_profiles())


@pytest.fixture(scope="module")
def results():
    return exam_results(FOLDER)


@pytest.fixture(scope="module")
def old_results():
    return exam_results(OLD_FOLDER)


@pytest.fixture(scope="module")
def exam2():
    return exam_results(EXAM2_FOLDER)


@pytest.mark.parametrize("folder", [FOLDER, OLD_FOLDER, EXAM2_FOLDER], ids=["v2", "v1", "examen2"])
def test_published_report_matches_the_files(folder):
    published = (folder / "resultados.md").read_text(encoding="utf-8")
    assert published == render_markdown(exam_results(folder))


def test_both_exams_ask_the_same_questions():
    # Mismas licitaciones y mismos pesos: solo cambian las respuestas de la IA
    new, old = (json.loads((folder / "muestra.json").read_text(encoding="utf-8")) for folder in (FOLDER, OLD_FOLDER))
    assert (new["prompt_version"], old["prompt_version"]) == ("v2", "v1")
    strip = lambda sample: [{k: v for k, v in tender.items() if k != "ai"} for tender in sample["tenders"]]
    assert strip(new) == strip(old)


def test_the_two_references_differ_only_in_the_new_scope_value():
    new, old = read_labels(FOLDER / "etiquetas.csv"), read_labels(OLD_FOLDER / "etiquetas.csv")
    changed = {tender_id for tender_id in old if new[tender_id] != old[tender_id]}
    assert set(new) == set(old) and len(changed) == 2
    assert all(new[i]["scope"] == "support" and old[i]["scope"] == "build" for i in changed)


# Archivo, formato de la celda y nombre de cada fila, por idioma.
# Cada fila ensena tres columnas: IA con el prompt v2, IA con el prompt v1 y regla CPV.
READMES = [
    ("README.md", "{percent}% ({correct} of {n})", ("Technology correct", "Scope correct")),
    ("README.es.md", "{percent} % ({correct} de {n})", ("Tecnología correcta", "Alcance correcto")),
]


@pytest.mark.parametrize("name, cell_format, rows", READMES)
def test_readme_shows_the_same_numbers(results, old_results, name, cell_format, rows):
    readme = (FOLDER.parent / name).read_text(encoding="utf-8")
    fields, old_fields = results["fields"], old_results["fields"]

    def cell(result):
        return cell_format.format(percent=f"{result['accuracy'] * 100:.0f}",
                                  correct=result["correct"], n=result["n"])

    for field, row_name in zip(("technology", "scope"), rows):
        row = (f"| {row_name} | {cell(fields[field]['ai'])} | {cell(old_fields[field]['ai'])} "
               f"| {cell(fields[field]['cpv'])} |")
        assert row in readme, row


def test_both_readmes_link_to_each_other():
    english = (FOLDER.parent / "README.md").read_text(encoding="utf-8")
    spanish = (FOLDER.parent / "README.es.md").read_text(encoding="utf-8")
    assert "(README.es.md)" in english and "(README.md)" in spanish


def test_readmes_do_not_point_to_private_notes():
    for name in ("README.md", "README.es.md"):
        assert "superpowers" not in (FOLDER.parent / name).read_text(encoding="utf-8")


def test_every_tender_of_the_sample_has_a_reference(results, exam2):
    assert results["sample"]["labelled"] == results["sample"]["size"] == 60
    assert exam2["sample"]["labelled"] == exam2["sample"]["size"] == 60


# --- Examen 2: licitaciones que el prompt no ha visto ---

def test_exam_2_shares_no_tender_with_exam_1():
    first, second = (json.loads((folder / "muestra.json").read_text(encoding="utf-8")) for folder in (FOLDER, EXAM2_FOLDER))
    assert not {t["id"] for t in first["tenders"]} & {t["id"] for t in second["tenders"]}
    assert second["prompt_version"] == "v2" and second["excluded"] > 0


def test_exam_2_mixes_the_two_data_sources(exam2):
    assert set(exam2["by_source"]) == {"TED-Europa", "PLACSP"}


@pytest.mark.parametrize("name, cell_format, rows", READMES)
def test_readme_shows_the_numbers_of_exam_2(exam2, name, cell_format, rows):
    readme = (FOLDER.parent / name).read_text(encoding="utf-8")

    def cell(result):
        return cell_format.format(percent=f"{result['accuracy'] * 100:.0f}",
                                  correct=result["correct"], n=result["n"])

    fields = exam2["fields"]
    for field, row_name in zip(("technology", "scope"), rows):
        row = (f"| {row_name} | {cell(fields[field]['ai'])} | {cell(fields[field]['cpv'])} "
               f"| {cell(fields[field]['words'])} |")
        assert row in readme, row
    for origin, shown_as in (("TED-Europa", "TED"), ("PLACSP", "PLACSP")):
        by_field = exam2["by_source"][origin]
        row = f"| {shown_as} | {cell(by_field['technology']['ai'])} | {cell(by_field['scope']['ai'])} |"
        assert row in readme, row


def test_page_shows_the_same_numbers(exam2):
    # La pagina ensena el examen 2: es el que usa licitaciones que el prompt no ha visto
    import re
    results = exam2
    html = (FOLDER.parent / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
    shown = json.loads(re.search(r'<script type="application/json" id="facts">(.*?)</script>', html, flags=re.S).group(1))
    fields = results["fields"]
    assert shown["evaluation"] == {
        field: {source: round(fields[field][source]["accuracy"] * 100) for source in ("ai", "cpv", "words")}
        for field in ("technology", "scope")
    } | {"sample": results["sample"]["size"]}


def test_exam_2_says_the_ai_beats_both_rules(exam2):
    # Si una regla sin IA alcanza a la IA, este test falla y hay que decirlo en el README (decision 104)
    for field in ("technology", "scope"):
        by_source = exam2["fields"][field]
        assert by_source["ai"]["correct"] > by_source["words"]["correct"] > by_source["cpv"]["correct"]


def test_the_guide_shows_the_word_rule_in_both_exams(results, exam2):
    guide = (FOLDER / "LEEME.md").read_text(encoding="utf-8")
    for name, exam in (("Examen 1", results), ("Examen 2", exam2)):
        cells = " | ".join(f"{exam['fields'][field]['words']['correct']} de 60" for field in ("technology", "scope"))
        assert f"| {name} | {cells} |" in guide, name


def test_documents_name_every_value_of_the_closed_lists():
    from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
    guide = (FOLDER / "LEEME.md").read_text(encoding="utf-8")
    for value in TECHNOLOGIES + SCOPES:
        assert f"`{value}`" in guide, value
    # Sin saltos de linea: el README parte las frases donde le conviene
    english = " ".join((FOLDER.parent / "README.md").read_text(encoding="utf-8").split())
    spanish = " ".join((FOLDER.parent / "README.es.md").read_text(encoding="utf-8").split())
    assert f"({len(TECHNOLOGIES)} values)" in english and f"({len(SCOPES)} values)" in english
    assert f"({len(TECHNOLOGIES)} valores)" in spanish and f"({len(SCOPES)} valores)" in spanish

"""
La tabla publicada sale de los archivos del repositorio.

Si cambia el score, un perfil o la regla CPV, los numeros cambian. Este test
falla entonces, y obliga a ejecutar `radar evaluate` y a revisar el README.
"""
import json
from pathlib import Path

import pytest

from radar.evaluation.evaluate import evaluate, read_labels, render_markdown
from radar.scoring.profiles import load_profiles

FOLDER = Path(__file__).resolve().parent.parent / "evaluation"


@pytest.fixture(scope="module")
def results():
    labels = read_labels(FOLDER / "etiquetas.csv")
    if not labels:
        pytest.skip("la hoja de etiquetas esta vacia: aun no hay resultados que comprobar")
    sample = json.loads((FOLDER / "muestra.json").read_text(encoding="utf-8"))
    return evaluate(sample, labels, load_profiles())


def test_published_report_matches_the_files(results):
    published = (FOLDER / "resultados.md").read_text(encoding="utf-8")
    assert published == render_markdown(results)


def test_readme_shows_the_same_numbers(results):
    readme = (FOLDER.parent / "README.md").read_text(encoding="utf-8")
    fields = results["fields"]

    def cell(result):
        return f"{result['accuracy'] * 100:.0f} % ({result['correct']} de {result['n']})"

    for field, name in (("technology", "Tecnología correcta"), ("scope", "Alcance correcto")):
        row = f"| {name} | {cell(fields[field]['ai'])} | {cell(fields[field]['cpv'])} |"
        assert row in readme, row


def test_every_tender_of_the_sample_has_a_reference(results):
    assert results["sample"]["labelled"] == results["sample"]["size"] == 60

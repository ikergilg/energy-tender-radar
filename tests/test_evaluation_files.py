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


# Archivo, formato de la celda y nombre de cada fila, por idioma
READMES = [
    ("README.md", "{percent}% ({correct} of {n})", ("Technology correct", "Scope correct")),
    ("README.es.md", "{percent} % ({correct} de {n})", ("Tecnología correcta", "Alcance correcto")),
]


@pytest.mark.parametrize("name, cell_format, rows", READMES)
def test_readme_shows_the_same_numbers(results, name, cell_format, rows):
    readme = (FOLDER.parent / name).read_text(encoding="utf-8")
    fields = results["fields"]

    def cell(result):
        return cell_format.format(percent=f"{result['accuracy'] * 100:.0f}",
                                  correct=result["correct"], n=result["n"])

    for field, row_name in zip(("technology", "scope"), rows):
        row = f"| {row_name} | {cell(fields[field]['ai'])} | {cell(fields[field]['cpv'])} |"
        assert row in readme, row


def test_both_readmes_link_to_each_other():
    english = (FOLDER.parent / "README.md").read_text(encoding="utf-8")
    spanish = (FOLDER.parent / "README.es.md").read_text(encoding="utf-8")
    assert "(README.es.md)" in english and "(README.md)" in spanish


def test_readmes_do_not_point_to_private_notes():
    for name in ("README.md", "README.es.md"):
        assert "superpowers" not in (FOLDER.parent / name).read_text(encoding="utf-8")


def test_every_tender_of_the_sample_has_a_reference(results):
    assert results["sample"]["labelled"] == results["sample"]["size"] == 60


def test_page_shows_the_same_numbers(results):
    import re
    html = (FOLDER.parent / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
    shown = json.loads(re.search(r'<script type="application/json" id="facts">(.*?)</script>', html, flags=re.S).group(1))
    fields = results["fields"]
    assert shown["evaluation"] == {
        "sample": results["sample"]["size"],
        "technology": {"ai": round(fields["technology"]["ai"]["accuracy"] * 100),
                       "cpv": round(fields["technology"]["cpv"]["accuracy"] * 100)},
        "scope": {"ai": round(fields["scope"]["ai"]["accuracy"] * 100),
                  "cpv": round(fields["scope"]["cpv"]["accuracy"] * 100)},
    }

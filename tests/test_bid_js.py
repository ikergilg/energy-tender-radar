"""
Tests de "¿Puedes presentarte?": la pagina compara dos datos de la empresa del visitante
(facturacion anual y clasificaciones) con lo que la IA leyo en el pliego.

Ese codigo vive en el bloque <bid-core> de index.html y no toca la pagina:
aqui se ejecuta con Node, igual que test_desk_js.py hace con las marcas.

La regla de la clasificacion sale del articulo 77.1 de la Ley 9/2017 (BOE-A-2017-12902,
texto consolidado consultado el 13/12/2026): la clasificacion en el grupo o subgrupo del
contrato, con categoria igual o superior, acredita la solvencia; en obras de 500.000 euros
o mas es requisito indispensable.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")

if NODE is None and os.environ.get("CI"):
    raise RuntimeError("Falta Node: sin el, nadie prueba la regla de '¿Puedes presentarte?'")
pytestmark = pytest.mark.skipif(NODE is None, reason="hace falta Node para ejecutar el JavaScript de la pagina")

HARNESS = """
const API = { parseClasses, cleanCompany, canBid };
const calls = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(calls.map(([name, args]) => {
  const out = API[name](...args);
  return out === undefined ? null : out;
})));
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory) -> Path:
    core = re.search(r"/\* <bid-core> \*/(.*?)/\* </bid-core> \*/", HTML, flags=re.S)
    assert core, "falta el bloque bid-core en la pagina"
    path = tmp_path_factory.mktemp("js") / "bid.js"
    path.write_text(f'"use strict";\n{core.group(1)}\n{HARNESS}', encoding="utf-8")
    return path


def call(script: Path, name: str, *args):
    done = subprocess.run([NODE, str(script)], input=json.dumps([[name, list(args)]]), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)[0]


def code(group, subgroup, category=None):
    return {"group": group, "subgroup": subgroup, "category": category}


def company(turnover=None, *classes):
    return {"turnover": turnover, "classes": [{"group": g, "subgroup": s, "category": c} for g, s, c in classes]}


def check(result, key):
    return next(item for item in result["checks"] if item["key"] == key)


# --- Lo que escribe el visitante ---

def test_the_visitor_types_classifications_as_group_subgroup_category(script):
    got = call(script, "parseClasses", "I-5-2, c-04-3; K9 , i 6 1")
    assert got == {"classes": [{"group": "I", "subgroup": "5", "category": 2}, {"group": "C", "subgroup": "4", "category": 3},
                               {"group": "K", "subgroup": "9", "category": None}, {"group": "I", "subgroup": "6", "category": 1}],
                   "bad": []}


def test_text_that_is_not_a_classification_is_reported_and_not_guessed(script):
    got = call(script, "parseClasses", "I-5-2, electricidad, 55, I-5-9")
    assert got["classes"] == [{"group": "I", "subgroup": "5", "category": 2}]
    # La categoria va de 1 a 6
    assert got["bad"] == ["electricidad", "55", "I-5-9"]
    assert call(script, "parseClasses", "   ") == {"classes": [], "bad": []}


@pytest.mark.parametrize("raw, cleaned", [
    ({"turnover": 300000, "classes": [{"group": "i", "subgroup": "05", "category": 2}]},
     {"turnover": 300000, "classes": [{"group": "I", "subgroup": "5", "category": 2}]}),
    ({"turnover": 300000}, {"turnover": 300000, "classes": []}),
    ({"turnover": None, "classes": [{"group": "C", "subgroup": "4", "category": None}]},
     {"turnover": None, "classes": [{"group": "C", "subgroup": "4", "category": None}]}),
    # Un dato que no vale se quita; sin ningun dato valido no hay empresa
    ({"turnover": -5, "classes": [{"group": "??", "subgroup": "4"}]}, None),
    ({"turnover": "mucho", "classes": "I-5-2"}, None),
    ({}, None), (None, None), ("texto", None), ([], None),
])
def test_what_the_browser_kept_is_cleaned_before_use(script, raw, cleaned):
    assert call(script, "cleanCompany", raw) == cleaned


# --- Facturacion ---

def test_a_turnover_below_what_the_tender_asks_is_a_no(script):
    facts = {"annual_turnover": {"eur": 462647.64, "times": 1.5}, "classification": {"required": False, "codes": []}}
    got = call(script, "canBid", company(300000), facts, 308431.76)
    assert got["verdict"] == "no"
    assert check(got, "turnover") == {"key": "turnover", "result": "fail", "need": 462647.64, "have": 300000}
    assert check(got, "classification")["result"] == "skip"


def test_a_turnover_that_reaches_the_figure_is_a_yes(script):
    facts = {"annual_turnover": {"eur": 132225.26, "times": None}}
    assert call(script, "canBid", company(132225.26), facts, 311604.57)["verdict"] == "yes"


def test_a_multiple_is_worked_out_from_the_budget(script):
    facts = {"annual_turnover": {"eur": None, "times": 1.5}}
    got = call(script, "canBid", company(300000), facts, 100000)
    assert check(got, "turnover")["need"] == 150000 and got["verdict"] == "yes"
    assert call(script, "canBid", company(120000), facts, 100000)["verdict"] == "no"
    # Sin presupuesto no hay cifra: no se inventa
    assert call(script, "canBid", company(300000), facts, None) == {"verdict": "unknown", "checks": [], "manual": []}


def test_a_multiple_of_the_yearly_average_is_not_compared(script):
    """El importe oficial es el de todos los anos. Compararlo daba un "No llegas" falso."""
    facts = {"annual_turnover": {"eur": None, "times": 1.5, "base": "annual"}}
    result = call(script, "canBid", company(200000), facts, 194183.58)
    assert result["verdict"] == "unknown"
    turnover = check(result, "turnover")
    assert turnover["result"] == "unknown" and turnover["need"] is None and turnover["times"] == 1.5


def test_the_yearly_average_leaves_the_answer_open_even_if_the_rest_is_fine(script):
    facts = {"annual_turnover": {"eur": None, "times": 1.5, "base": "annual"}, "no_solvency": {"quote": "x"}}
    assert call(script, "canBid", company(200000), facts, 194183.58)["verdict"] == "unknown"


def test_a_classification_that_proves_solvency_also_covers_the_yearly_average(script):
    facts = {"annual_turnover": {"eur": None, "times": 1.5, "base": "annual"},
             "classification": {"required": False, "codes": [code("I", "9", "2")]}}
    result = call(script, "canBid", company(None, ("I", "9", 2)), facts, 194183.58)
    assert result["verdict"] == "yes" and check(result, "turnover")["via"] == "classification"


def test_similar_work_measured_by_the_yearly_average_is_still_listed(script):
    facts = {"similar_work": {"eur": None, "times": 0.7, "base": "annual"}}
    assert call(script, "canBid", company(200000), facts, 194183.58)["manual"] == ["similar"]


def test_without_the_visitor_figure_nothing_is_decided(script):
    facts = {"annual_turnover": {"eur": 251000.0}}
    for who in (None, company(None, ("I", "5", 2))):
        got = call(script, "canBid", who, facts, 167606.38)
        assert got["verdict"] == "unknown"
        assert check(got, "turnover") == {"key": "turnover", "result": "unknown", "need": 251000.0, "have": None}


# --- Clasificacion ---

def test_a_required_classification_the_company_holds_is_a_yes(script):
    facts = {"classification": {"required": True, "codes": [code("D", "4")]}}
    got = call(script, "canBid", company(None, ("D", "4", 3)), facts, 1673072.25)
    assert got["verdict"] == "yes"
    assert check(got, "classification") == {"key": "classification", "result": "ok", "state": "held", "codes": ["D-4"]}


def test_a_required_classification_the_company_lacks_is_a_no(script):
    facts = {"classification": {"required": True, "codes": [code("D", "4")]}}
    got = call(script, "canBid", company(5000000), facts, 1673072.25)
    assert got["verdict"] == "no"
    assert check(got, "classification")["state"] == "missing"
    # Sin datos de la empresa no se sabe
    assert call(script, "canBid", None, facts, 1673072.25)["verdict"] == "unknown"


def test_the_category_must_be_equal_or_higher(script):
    facts = {"classification": {"required": True, "codes": [code("E", "7", "6")]},
             "annual_turnover": {"eur": 3500000.0}, "similar_work": {"eur": 3750000.0}}
    assert call(script, "canBid", company(9000000, ("E", "7", 5)), facts, 5360016.35)["verdict"] == "no"
    got = call(script, "canBid", company(1000000, ("E", "7", 6)), facts, 5360016.35)
    assert got["verdict"] == "yes"
    # La clasificacion acredita la solvencia: la facturacion y la obra similar quedan cubiertas
    assert check(got, "turnover") == {"key": "turnover", "result": "ok", "need": 3500000.0, "have": 1000000, "via": "classification"}
    assert got["manual"] == []


def test_a_classification_that_is_not_required_still_proves_solvency(script):
    facts = {"classification": {"required": False, "codes": [code("I", "5", "1")]}, "annual_turnover": {"eur": 174771.39}}
    assert call(script, "canBid", company(50000, ("I", "5", 2)), facts, 116514.26)["verdict"] == "yes"
    got = call(script, "canBid", company(50000), facts, 116514.26)
    assert got["verdict"] == "no"
    assert check(got, "classification") == {"key": "classification", "result": "skip", "state": "free", "codes": ["I-5-1"]}


def test_a_requirement_the_page_cannot_compare_is_left_unchecked(script):
    # El pliego exige clasificacion y la lectura no trae el codigo
    assert call(script, "canBid", company(1, ("I", "5", 2)), {"classification": {"required": True, "codes": []}}, 1)["verdict"] == "unknown"
    # Dos codigos y la empresa tiene uno: puede ser "los dos" o "uno de los dos"
    two = {"classification": {"required": True, "codes": [code("I", "5", "2"), code("C", "4", "2")]}}
    got = call(script, "canBid", company(1, ("I", "5", 2)), two, 1)
    assert got["verdict"] == "unknown" and check(got, "classification")["state"] == "part"
    # El visitante no escribio su categoria y el pliego pide una
    one = {"classification": {"required": True, "codes": [code("I", "5", "2")]}}
    assert call(script, "canBid", company(1, ("I", "5", None)), one, 1)["verdict"] == "unknown"


# --- Lo demas ---

def test_a_tender_without_solvency_requirements_is_a_yes_for_anyone(script):
    got = call(script, "canBid", None, {"no_solvency": {"quote": "No se exige"}}, 35292.38)
    assert got == {"verdict": "yes", "checks": [{"key": "solvency", "result": "ok"}], "manual": []}


def test_what_the_page_does_not_compare_is_listed_for_the_visitor(script):
    facts = {"annual_turnover": {"eur": 100000}, "similar_work": {"eur": None, "times": 0.7, "computed_eur": 346805.64},
             "site_visit": {"status": "mandatory"}, "other": [{"text": "Registro de instaladoras"}, {"text": "ISO 9001"}]}
    got = call(script, "canBid", company(200000), facts, 495436.63)
    assert got["verdict"] == "yes"
    assert got["manual"] == ["similar", "visit", "other"]
    # Una visita opcional no es un requisito
    facts["site_visit"] = {"status": "optional"}
    assert call(script, "canBid", company(200000), facts, 495436.63)["manual"] == ["similar", "other"]


def test_odd_data_from_the_reading_does_not_break_the_page(script):
    facts = {"annual_turnover": "mucho", "classification": {"required": "si", "codes": "I-5"}, "other": "nada", "similar_work": 7}
    assert call(script, "canBid", company(1), facts, "x") == {"verdict": "unknown", "checks": [], "manual": []}

"""
Tests de la nota calculada en el navegador.

La pagina repite en JavaScript el calculo de radar/scoring/score.py. Asi un
visitante escribe su propio perfil y ve su ranking sin servidor y sin IA.
Dos implementaciones pueden separarse: estos tests sacan el bloque de la
pagina, lo ejecutan con Node y lo comparan con Python caso por caso.
"""
import csv
import io
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import tomllib
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.dashboard.payloads import LABELS
from radar.scoring.profiles import Profile, load_profiles, parse_profile
from radar.scoring.radar import _sort_key
from radar.scoring.score import score_tender

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
TODAY = "2026-12-02"
LISTS = {"technologies": list(TECHNOLOGIES), "scopes": list(SCOPES)}

# En un ordenador sin Node estos tests se saltan. En la integracion continua no:
# alli Node viene instalado, y saltarlos esconderia una diferencia entre las dos notas.
if NODE is None and os.environ.get("CI"):
    raise RuntimeError("Falta Node: sin el, nadie compara la nota del navegador con la de Python")
pytestmark = pytest.mark.skipif(NODE is None, reason="hace falta Node para ejecutar el JavaScript de la pagina")

# Lo que el arnes anade al bloque de la pagina: lee llamadas por la entrada y escribe los resultados
HARNESS = """
const API = { scoreTender, rescore, cleanProfile, profileToToml, csvText,
              scoreAll: (tenders, profile, today) => tenders.map((x) => scoreTender(x, profile, today)) };
const calls = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(calls.map(([name, args]) => API[name](...args))));
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory) -> Path:
    core = re.search(r"/\* <score-core> \*/(.*?)/\* </score-core> \*/", HTML, flags=re.S)
    assert core, "falta el bloque score-core en la pagina"
    facts = re.search(r'<script type="application/json" id="facts">(.*?)</script>', HTML, flags=re.S).group(1)
    path = tmp_path_factory.mktemp("js") / "core.js"
    path.write_text(f'"use strict";\nconst FACTS = {facts};\n{core.group(1)}\n{HARNESS}', encoding="utf-8")
    return path


def run_js(script: Path, calls: list) -> list:
    done = subprocess.run([NODE, str(script)], input=json.dumps(calls), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def as_js(profile: Profile) -> dict:
    """El perfil con la forma que recibe la pagina (api/profiles.json)."""
    return asdict(profile)


def profiles() -> list[Profile]:
    bundled = list(load_profiles(extra_dir=ROOT / "no-existe").values())
    epc = next(p for p in bundled if "solar_pv" in p.technologies)
    return bundled + [
        replace(epc, slug="sin-rango", min_value_eur=None, max_value_eur=None, min_days_to_deadline=0),
        replace(epc, slug="solo-minimo", max_value_eur=None),
        replace(epc, slug="solo-maximo", min_value_eur=None, secondary_countries=()),
        replace(epc, slug="vacio", technologies=(), scopes=(), exclude_scopes=()),
    ]


def tenders() -> list[dict]:
    """Una rejilla con todos los cruces que cambian la nota, mas filas a las que les faltan campos."""
    grid = itertools.product(
        ["Spain", "France", "Poland", None],
        [None, "2026-12-01", "2026-12-02", "2026-12-11T23:59:00+01:00", "2026-12-12", "2027-01-31T12:00:00Z"],
        # 150.000 y 40.000.000 son los bordes de "muy fuera del rango" del perfil EPC
        [None, 0, 149_999.99, 150_000, 299999.99, 300000, 5_000_000, 20_000_000, 20_000_000.01,
         40_000_000, 40_000_000.01],
        [None, "", "solar_pv", "heat", "electricity_supply"],
        [None, "build", "commodity", "consulting", "support"],
    )
    rows = [{"id": f"T{i:05d}", "country": c, "deadline": d, "budget_eur": b, "technology": t, "scope": s}
            for i, (c, d, b, t, s) in enumerate(grid)]
    rows += [{"id": "sin-campos"}, {"id": "solo-pais", "country": "Spain"},
             {"id": "sin-plazo", "country": "Spain", "technology": "solar_pv", "scope": "build"}]
    return rows


# --- La nota ---

def test_grid_covers_every_reason_code():
    source = (ROOT / "radar" / "scoring" / "score.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'_(?:reason|discarded)\("(\w+)"', source))
    seen = {reason["code"] for p in profiles() for x in tenders() for reason in score_tender(x, p, TODAY)["reasons"]}
    assert seen == codes


def test_browser_score_is_the_python_score(script):
    rows = tenders()
    all_profiles = profiles()
    results = run_js(script, [["scoreAll", [rows, as_js(p), TODAY]] for p in all_profiles])
    for profile, from_js in zip(all_profiles, results):
        expected = [score_tender(x, profile, TODAY) for x in rows]
        different = [(x["id"], ours, theirs) for x, ours, theirs in zip(rows, expected, from_js) if ours != theirs]
        assert different == [], f"{profile.slug}: {different[:3]}"


def test_browser_order_and_counts_are_the_python_ones(script):
    rows = tenders()
    random.Random(7).shuffle(rows)
    for profile in profiles()[:4]:
        expected = [dict(x, **score_tender(x, profile, TODAY)) for x in rows]
        for row in expected:
            row.setdefault("deadline", None)
        expected.sort(key=_sort_key)
        counts = {"open": len(expected), **{label: 0 for label in LABELS}}
        for row in expected:
            counts[row["label"]] += 1

        base = {"profile": "otro", "today": TODAY, "counts": {}, "tenders": rows}
        [radar] = run_js(script, [["rescore", [base, as_js(profile)]]])
        assert radar["today"] == TODAY and radar["profile"] == profile.slug
        assert radar["counts"] == counts
        assert [x["id"] for x in radar["tenders"]] == [x["id"] for x in expected]
        assert [x["score"] for x in radar["tenders"]] == [x["score"] for x in expected]


def test_rescore_does_not_change_the_base_data(script):
    base = {"today": TODAY, "tenders": [{"id": "A", "country": "Spain", "technology": "wind", "scope": "build",
                                         "score": 1, "label": "fit", "reasons": [], "title": "Parque"}]}
    [radar] = run_js(script, [["rescore", [base, as_js(profiles()[0])]]])
    assert radar["tenders"][0]["title"] == "Parque"          # los demas campos viajan tal cual


# --- El perfil que escribe el visitante ---

RAW = {
    "name": "  Instaladora Sol  ", "home_countries": ["Spain", "Spain", " Portugal "], "secondary_countries": ["France", "Spain"],
    "technologies": ["solar_pv", "inventada", "storage"], "scopes": ["build", "maintenance"], "exclude_scopes": ["commodity", "build"],
    "min_value_eur": 50000, "max_value_eur": 2000000, "min_days_to_deadline": 12,
}


def clean(script, raw, fallback="Mi perfil"):
    return run_js(script, [["cleanProfile", [raw, LISTS, fallback]]])[0]


def test_clean_profile_has_the_shape_of_a_python_profile(script):
    profile = clean(script, RAW)
    assert set(profile) == set(asdict(profiles()[0]))
    assert profile == {
        "slug": "@mine", "name": "Instaladora Sol",
        "home_countries": ["Spain", "Portugal"], "secondary_countries": ["France"],      # sin repetidos ni paises en las dos listas
        "technologies": ["solar_pv", "storage"],                                           # fuera lo que no esta en la lista cerrada
        "scopes": ["maintenance"], "exclude_scopes": ["commodity", "build"],              # si se excluye, no puntua: gana la exclusion
        "min_value_eur": 50000, "max_value_eur": 2000000, "min_days_to_deadline": 12,
    }


def test_clean_profile_rejects_what_is_not_a_profile(script):
    for raw in (None, "texto", 7, [], {}, {"home_countries": []}, {"home_countries": "Spain"}, {"home_countries": [3, None, ""]}):
        assert clean(script, raw) is None, raw


def test_clean_profile_repairs_odd_values(script):
    odd = {
        "name": "\u0007\n", "home_countries": ["Spain", "x" * 200], "technologies": "solar_pv", "scopes": None,
        "exclude_scopes": [{"a": 1}], "min_value_eur": "300000", "max_value_eur": -5, "min_days_to_deadline": 9999,
        "slug": "epc_fotovoltaico", "__proto__": {"polluted": True}, "extra": "no viaja",
    }
    assert clean(script, odd, "Mi perfil") == {
        "slug": "@mine", "name": "Mi perfil", "home_countries": ["Spain"], "secondary_countries": [],
        "technologies": [], "scopes": [], "exclude_scopes": [],
        "min_value_eur": None, "max_value_eur": None, "min_days_to_deadline": 365,
    }


def test_clean_profile_swaps_a_range_written_backwards(script):
    profile = clean(script, dict(RAW, min_value_eur=900, max_value_eur=100))
    assert (profile["min_value_eur"], profile["max_value_eur"]) == (100, 900)


def test_clean_profile_cuts_a_long_name(script):
    assert len(clean(script, dict(RAW, name="n" * 500))["name"]) == 80


# --- El perfil como archivo .toml, para usarlo en una instalacion propia ---

@pytest.mark.parametrize("name", ["EPC fotovoltaico", 'Instal·lacions "Sol" \\ S.L. ñ', "a = [1] # no es un comentario"])
def test_toml_from_the_browser_loads_as_the_same_profile(script, name):
    for profile in profiles():
        profile = replace(profile, name=name)
        [text] = run_js(script, [["profileToToml", [as_js(profile)]]])
        assert parse_profile(profile.slug, tomllib.loads(text)) == profile, text


# --- La lista como CSV ---

def test_csv_text_survives_commas_quotes_and_new_lines(script):
    table = [["score", "titulo", "importe"], [85, 'Planta "Sol", fase 2', 1500000], [None, "Dos\nlineas", None], [40, "ñ; punto y coma", 0]]
    [text] = run_js(script, [["csvText", [table]]])
    assert list(csv.reader(io.StringIO(text, newline=""))) == [
        ["score", "titulo", "importe"], ["85", 'Planta "Sol", fase 2', "1500000"], ["", "Dos\nlineas", ""], ["40", "ñ; punto y coma", "0"]]


def test_csv_text_does_not_let_a_title_become_a_formula(script):
    # Excel ejecuta como formula una celda que empieza por = + - o @. El titulo viene de fuera.
    [text] = run_js(script, [["csvText", [[["=HYPERLINK(\"http://x\")"], ["+1"], ["-2"], ["@a"], [-3]]]]])
    cells = [row[0] for row in csv.reader(io.StringIO(text, newline=""))]
    assert cells == ["'=HYPERLINK(\"http://x\")", "'+1", "'-2", "'@a", "-3"]

"""
Tests de la mesa de trabajo de la pagina: los nombres de los paises, las marcas
del visitante (vista, guardada, descartada) y las cuentas que salen de ellas.

Ese codigo vive en el bloque <desk-core> de index.html y no toca la pagina:
aqui se ejecuta con Node, igual que test_score_js.py hace con la nota.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from radar.processing.cleaner import COUNTRY_CODES

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
TODAY = "2026-12-13"

if NODE is None and os.environ.get("CI"):
    raise RuntimeError("Falta Node: sin el, nadie prueba las marcas ni los nombres de pais de la pagina")
pytestmark = pytest.mark.skipif(NODE is None, reason="hace falta Node para ejecutar el JavaScript de la pagina")

HARNESS = """
const API = { countryCode, countryText, sortCountries, matchCountry, cleanMarks, markState, setMark, markSeen,
              pruneMarks, inDesk, deskCounts, nextTodo, closedSaved, readShare, dataDate,
              headline, savedCount, scrollAfter, inLabel, sourceDates };
const calls = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(calls.map(([name, args]) => {
  const out = API[name](...args);
  return out === undefined ? null : out;
})));
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory) -> Path:
    core = re.search(r"/\* <desk-core> \*/(.*?)/\* </desk-core> \*/", HTML, flags=re.S)
    assert core, "falta el bloque desk-core en la pagina"
    path = tmp_path_factory.mktemp("js") / "desk.js"
    path.write_text(f'"use strict";\n{core.group(1)}\n{HARNESS}', encoding="utf-8")
    return path


def run_js(script: Path, calls: list) -> list:
    done = subprocess.run([NODE, str(script)], input=json.dumps(calls), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def call(script: Path, name: str, *args):
    return run_js(script, [[name, list(args)]])[0]


def tender(tender_id, label="fit", **changes):
    base = {"id": tender_id, "label": label, "title": f"Titulo {tender_id}", "deadline": "2026-12-31",
            "link": f"https://ted.europa.eu/{tender_id}", "source": "TED-Europa", "technology": "solar_pv"}
    return {**base, **changes}


# --- Paises ---

def test_every_country_the_pipeline_can_write_has_a_code_on_the_page(script):
    names = sorted(set(COUNTRY_CODES.values()))
    codes = run_js(script, [["countryCode", [name]] for name in names])
    missing = [name for name, code in zip(names, codes) if not (isinstance(code, str) and len(code) == 2)]
    assert missing == []


@pytest.mark.parametrize("name, lang, text", [
    ("Spain", "es", "España"),
    ("Germany", "es", "Alemania"),
    ("Germany", "en", "Germany"),
    ("Czech Republic", "es", "Chequia"),
    ("Netherlands", "ca", "Països Baixos"),
    ("Atlantis", "es", "Atlantis"),       # un pais que la pagina no conoce se ensena tal cual
])
def test_a_country_is_shown_in_the_language_of_the_page(script, name, lang, text):
    assert call(script, "countryText", name, lang) == text


def test_countries_are_sorted_by_the_name_the_visitor_reads(script):
    # En ingles Germany va despues de Austria; en castellano Alemania va antes
    names = ["Sweden", "Spain", "Austria", "Germany"]
    assert call(script, "sortCountries", names, "es") == ["Germany", "Austria", "Spain", "Sweden"]
    assert call(script, "sortCountries", names, "en") == ["Austria", "Germany", "Spain", "Sweden"]
    assert names == ["Sweden", "Spain", "Austria", "Germany"]


@pytest.mark.parametrize("typed, name, found", [
    ("espa", "Spain", True),
    ("ESPAÑA", "Spain", True),
    ("espana", "Spain", True),          # sin la virgulilla tambien vale
    ("belgica", "Belgium", True),       # sin acento
    ("spain", "Spain", True),           # el nombre en ingles, que es el de los datos
    ("es", "Spain", True),              # el codigo de dos letras
    ("", "Spain", True),                # sin texto salen todos
    ("fran", "Spain", False),
])
def test_the_country_search_forgives_accents_and_language(script, typed, name, found):
    assert call(script, "matchCountry", typed, name, "es") is found


# --- Marcas ---

def test_a_tender_with_no_mark_is_new(script):
    assert call(script, "markState", {}, "A") == "new"


def test_opening_a_tender_marks_it_as_seen(script):
    marks = call(script, "markSeen", {}, "A", TODAY)
    assert marks == {"A": {"state": "seen", "at": TODAY}}
    assert call(script, "markState", marks, "A") == "seen"


def test_opening_a_tender_again_does_not_undo_a_decision(script):
    saved = call(script, "setMark", {}, tender("A"), "saved", TODAY)
    assert call(script, "markSeen", saved, "A", "2026-12-20") == saved


def test_saving_keeps_what_is_needed_to_find_the_tender_after_it_closes(script):
    marks = call(script, "setMark", {}, tender("A"), "saved", TODAY)
    assert marks["A"] == {"state": "saved", "at": TODAY, "title": "Titulo A", "deadline": "2026-12-31",
                          "link": "https://ted.europa.eu/A", "source": "TED-Europa"}


def test_saving_prefers_the_title_the_visitor_was_reading(script):
    marks = call(script, "setMark", {}, tender("A"), "saved", TODAY, "Planta solar en Soria")
    assert marks["A"]["title"] == "Planta solar en Soria"


def test_dismissing_keeps_only_the_decision(script):
    marks = call(script, "setMark", {}, tender("A"), "dismissed", TODAY)
    assert marks == {"A": {"state": "dismissed", "at": TODAY}}


def test_undoing_a_decision_leaves_the_tender_as_seen(script):
    saved = call(script, "setMark", {}, tender("A"), "saved", TODAY)
    assert call(script, "setMark", saved, tender("A"), None, TODAY) == {"A": {"state": "seen", "at": TODAY}}


def test_set_mark_does_not_change_the_marks_it_receives(script):
    before = {"B": {"state": "seen", "at": TODAY}}
    after, same = run_js(script, [["setMark", [before, tender("A"), "saved", TODAY]],
                                  ["markState", [before, "A"]]])
    assert set(after) == {"A", "B"} and same == "new"


@pytest.mark.parametrize("raw", [None, "texto", 7, [], [{"state": "saved"}]])
def test_marks_that_are_not_an_object_become_empty(script, raw):
    assert call(script, "cleanMarks", raw) == {}


def test_clean_marks_keeps_only_known_states_and_fields(script):
    raw = {
        "A": {"state": "saved", "at": TODAY, "title": "T", "deadline": "2026-12-31", "link": "https://x.eu/a",
              "source": "PLACSP", "extra": "fuera"},
        "B": {"state": "borrada", "at": TODAY},
        "C": "saved",
        "D": {"state": "seen", "at": "<script>"},
        "E": {"state": "saved", "at": TODAY, "title": 5, "link": "javascript:alert(1)"},
    }
    assert call(script, "cleanMarks", raw) == {
        "A": {"state": "saved", "at": TODAY, "title": "T", "deadline": "2026-12-31", "link": "https://x.eu/a",
              "source": "PLACSP"},
        "D": {"state": "seen", "at": ""},
        "E": {"state": "saved", "at": TODAY, "title": "", "deadline": "", "link": "", "source": ""},
    }


def test_pruning_forgets_closed_tenders_but_never_a_saved_one(script):
    marks = {"OPEN": {"state": "seen", "at": TODAY}, "GONE": {"state": "seen", "at": TODAY},
             "GONE2": {"state": "dismissed", "at": TODAY},
             "KEPT": {"state": "saved", "at": TODAY, "title": "T", "deadline": "", "link": "", "source": ""}}
    assert set(call(script, "pruneMarks", marks, ["OPEN"])) == {"OPEN", "KEPT"}


# --- La mesa: por decidir, guardadas, descartadas ---

MARKS = {"S": {"state": "saved", "at": TODAY, "title": "T", "deadline": "", "link": "", "source": ""},
         "D": {"state": "dismissed", "at": TODAY},
         "V": {"state": "seen", "at": TODAY}}
TENDERS = [tender("S"), tender("D"), tender("V", "review"), tender("N", "review"), tender("X", "no_fit"),
           tender("Z", "discarded")]


@pytest.mark.parametrize("desk, expected", [
    ("todo", ["V", "N", "X", "Z"]),      # vista o nueva: todavia sin decision
    ("saved", ["S"]),
    ("dismissed", ["D"]),
    ("all", ["S", "D", "V", "N", "X", "Z"]),
])
def test_each_desk_tab_shows_its_tenders(script, desk, expected):
    shown = run_js(script, [["inDesk", [x, MARKS, desk]] for x in TENDERS])
    assert [x["id"] for x, keep in zip(TENDERS, shown) if keep] == expected


def test_desk_counts_add_up(script):
    assert call(script, "deskCounts", TENDERS, MARKS) == {"todo": 4, "saved": 1, "dismissed": 1, "all": 6}


def test_the_queue_is_only_what_fits_or_needs_review_and_has_no_decision(script):
    # Desde S (guardada) la siguiente es V; desde N no queda otra detras y vuelve a V
    assert call(script, "nextTodo", TENDERS, MARKS, "S")["id"] == "V"
    assert call(script, "nextTodo", TENDERS, MARKS, "V")["id"] == "N"
    assert call(script, "nextTodo", TENDERS, MARKS, "N")["id"] == "V"
    assert call(script, "nextTodo", TENDERS, MARKS, None)["id"] == "V"


def test_the_queue_ends_when_everything_is_decided(script):
    done = {"V": {"state": "dismissed", "at": TODAY}, "N": {"state": "dismissed", "at": TODAY}, **{
        key: MARKS[key] for key in ("S", "D")}}
    assert call(script, "nextTodo", TENDERS, done, "S") is None
    # La unica que queda es la que se esta viendo: no hay "siguiente"
    assert call(script, "nextTodo", TENDERS, {**done, "N": {"state": "seen", "at": TODAY}}, "N") is None


def test_a_saved_tender_that_is_no_longer_open_is_still_listed(script):
    marks = {**MARKS, "OLD": {"state": "saved", "at": "2026-11-02", "title": "Vieja", "deadline": "2026-11-30",
                              "link": "https://x.eu/old", "source": "PLACSP"}}
    assert call(script, "closedSaved", marks, TENDERS) == [
        {"id": "OLD", "title": "Vieja", "deadline": "2026-11-30", "link": "https://x.eu/old", "source": "PLACSP",
         "at": "2026-11-02"}]


# --- Cuantas ha leido la IA, y de cuando son los datos ---

@pytest.mark.parametrize("read, total, percent", [
    (912, 973, 93), (119, 533, 22), (973, 973, 100), (999, 1000, 99), (0, 10, 0), (0, 0, 0),
])
def test_read_share_never_rounds_up_to_everything(script, read, total, percent):
    tenders = [tender(str(i), technology="solar_pv" if i < read else None) for i in range(total)]
    assert call(script, "readShare", tenders) == {"read": read, "total": total, "percent": percent}


@pytest.mark.parametrize("status, today, expected", [
    # El servidor local pone "hoy" aunque la ultima descarga sea de hace dias: manda la descarga
    ({"last_run": {"started_at": "2026-11-30T20:40:21.298962+00:00"}}, "2026-12-13", "2026-11-30"),
    # La web publica: el dia de la descarga y el dia de los datos coinciden
    ({"last_run": {"started_at": "2026-12-12T20:46:44+00:00"}}, "2026-12-12", "2026-12-12"),
    # Datos de demostracion: su "hoy" es anterior a la ultima descarga y manda el
    ({"last_run": {"started_at": "2026-12-12T20:46:44+00:00"}}, "2026-12-02", "2026-12-02"),
    ({"last_run": None}, "2026-12-13", "2026-12-13"),
    (None, "2026-12-13", "2026-12-13"),
    ({"last_run": {"started_at": "ayer"}}, "2026-12-13", "2026-12-13"),
])
def test_the_date_of_the_data_is_the_date_of_the_last_download(script, status, today, expected):
    assert call(script, "dataDate", status, today) == expected


@pytest.mark.parametrize("status, today, expected", [
    # PLACSP no respondio en la ultima descarga: sus datos son mas antiguos que los de TED
    ({"last_run": {"started_at": "2026-12-16T16:00:17+00:00"}, "placsp_updated": "2026-12-14"}, "2026-12-16",
     {"ted": "2026-12-16", "placsp": "2026-12-14"}),
    # Las dos fuentes del mismo dia: una sola fecha
    ({"last_run": {"started_at": "2026-12-16T16:00:17+00:00"}, "placsp_updated": "2026-12-16"}, "2026-12-16",
     {"ted": "2026-12-16", "placsp": None}),
    # Sin fecha de PLACSP, o con una que no es una fecha: una sola fecha
    ({"last_run": None}, "2026-12-16", {"ted": "2026-12-16", "placsp": None}),
    ({"placsp_updated": "ayer"}, "2026-12-16", {"ted": "2026-12-16", "placsp": None}),
    (None, "2026-12-16", {"ted": "2026-12-16", "placsp": None}),
])
def test_the_page_says_when_placsp_data_is_older_than_ted_data(script, status, today, expected):
    assert call(script, "sourceDates", status, today) == expected


@pytest.mark.parametrize("filter_label, shown", [
    # "Encaja o a revisar": lo que el inicio cuenta y lo que abre su boton
    ("candidates", ["fit", "review"]),
    ("relevant", ["fit", "review", "no_fit"]),
    ("all", ["fit", "review", "no_fit", "discarded", "pending"]),
    ("review", ["review"]),
])
def test_the_label_filter_keeps_the_right_tenders(script, filter_label, shown):
    labels = ["fit", "review", "no_fit", "discarded", "pending"]
    kept = run_js(script, [["inLabel", [tender(label, label), filter_label]] for label in labels])
    assert [label for label, keep in zip(labels, kept) if keep] == shown


def test_a_row_headline_is_the_ai_summary_without_its_opening_words(script):
    cases = [
        ("Se compra la ampliación de la instalación fotovoltaica en Cebreros.", "es",
         "Ampliación de la instalación fotovoltaica en Cebreros"),
        ("Se adjudica el suministro de gas natural.", "es", "Suministro de gas natural"),
        ("Se compran combustibles para vehículos", "es", "Combustibles para vehículos"),
        ("Es contracta l'obra d'una planta solar.", "ca", "Obra d'una planta solar"),
        ("Es compren serveis de manteniment.", "ca", "Serveis de manteniment"),
        # Sin las primeras palabras de siempre, el resumen se queda como esta
        ("La obra de una planta solar.", "es", "La obra de una planta solar"),
        # En ingles los resumenes no empiezan siempre igual: solo se quita el punto final
        ("The contract purchases diesel fuel.", "en", "The contract purchases diesel fuel"),
        ("", "es", ""),
        (None, "es", ""),
    ]
    got = run_js(script, [["headline", [summary, lang]] for summary, lang, _ in cases])
    assert got == [expected for _, _, expected in cases]


def test_the_header_counts_the_saved_tenders_open_or_closed(script):
    marks = {"a": {"state": "saved", "at": TODAY}, "b": {"state": "dismissed", "at": TODAY},
             "c": {"state": "seen", "at": TODAY}, "d": {"state": "saved", "at": TODAY}}
    assert call(script, "savedCount", marks) == 2
    assert call(script, "savedCount", {}) == 0


def test_coming_back_from_a_sheet_puts_the_list_where_the_visitor_left_it(script):
    left = {"list": 1840, "home": 620}
    assert call(script, "scrollAfter", "tender", "list", left) == 1840
    assert call(script, "scrollAfter", "tender", "home", left) == 620
    # Entrar desde el menu, o ir a cualquier otra vista, empieza arriba
    assert call(script, "scrollAfter", "home", "list", left) == 0
    assert call(script, "scrollAfter", "tender", "market", left) == 0
    assert call(script, "scrollAfter", "list", "tender", left) == 0
    assert call(script, "scrollAfter", "tender", "list", {}) == 0
    assert call(script, "scrollAfter", None, "list", left) == 0

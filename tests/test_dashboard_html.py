"""
Tests de la pagina del dashboard. Leen el HTML como texto: comprueban que los
textos de la interfaz estan completos en los tres idiomas, que la pagina no
puede ejecutar texto que venga de fuera y que no carga nada de internet.
"""
import json
import re
import shutil
import subprocess
from importlib import resources
from pathlib import Path

import pytest

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.dashboard.payloads import LABELS

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
SCORE_SOURCE = (ROOT / "radar" / "scoring" / "score.py").read_text(encoding="utf-8")
LANGUAGES = ("es", "en", "ca")
# Sin Node, el test del aviso de PLACSP se salta. En la integracion continua
# Node esta: test_score_js.py para la ejecucion si falta
NODE = shutil.which("node")


def i18n() -> dict:
    block = re.search(r'<script type="application/json" id="i18n">(.*?)</script>', HTML, flags=re.S)
    assert block, "falta el bloque JSON de textos"
    return json.loads(block.group(1))


def reason_codes() -> set[str]:
    """Codigos de motivo que puede devolver el score, leidos de su codigo fuente."""
    return set(re.findall(r'_(?:reason|discarded)\("(\w+)"', SCORE_SOURCE))


# --- Textos ---

def test_i18n_block_is_valid_json_with_three_languages():
    assert set(i18n()) == set(LANGUAGES)


def test_every_reason_code_has_a_text_in_every_language():
    codes = reason_codes()
    assert len(codes) >= 12
    for lang in LANGUAGES:
        assert set(i18n()[lang]["reasons"]) == codes, lang


def test_every_technology_scope_and_label_has_a_text_in_every_language():
    for lang in LANGUAGES:
        texts = i18n()[lang]
        assert set(texts["technologies"]) == set(TECHNOLOGIES), lang
        assert set(texts["scopes"]) == set(SCOPES), lang
        assert set(texts["labels"]) == set(LABELS), lang


def test_every_language_has_the_same_ui_keys():
    texts = i18n()
    assert set(texts["en"]["ui"]) == set(texts["es"]["ui"]) == set(texts["ca"]["ui"])
    assert all(value.strip() for lang in LANGUAGES for value in texts[lang]["ui"].values())


def test_no_em_dashes_in_the_page():
    assert "—" not in HTML and "–" not in HTML


# --- Seguridad ---

def test_page_never_builds_html_from_data():
    # La pagina crea los elementos con createElement y textContent. Sin innerHTML,
    # un titulo con HTML dentro no se puede ejecutar: se muestra como texto.
    assert re.findall(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", HTML) == []


def test_links_from_the_api_go_through_safe_url():
    assert "function safeUrl(" in HTML
    assert re.search(r"href\s*=\s*safeUrl\(", HTML) or re.search(r'href:\s*safeUrl\(', HTML)


def test_page_loads_nothing_from_the_internet():
    assert re.findall(r'(?:src|href)\s*=\s*"https?://', HTML) == []
    assert "@import" not in HTML and "fonts.googleapis" not in HTML and "cdn." not in HTML


# --- Datos ---

def test_page_uses_relative_json_paths():
    # La demo vive en una subruta (usuario.github.io/repo/): una ruta que empiece por "/" fallaria alli
    for path in ('"api/profiles.json"', '"api/status.json"', '"api/radar/"', '"api/run-pipeline"'):
        assert path in HTML, path
    assert '"/api/' not in HTML
    for old in ("api/tenders", "api/filters", "api/stats"):
        assert old not in HTML


def test_static_site_has_no_update_button():
    # En la web estatica no hay servidor que pueda lanzar el pipeline ni estado que sondear
    assert "status.static" in HTML
    assert re.search(r"button\.hidden\s*=\s*Boolean\(demo \|\| isStatic\)", HTML)
    assert re.search(r"if \(running && !isStatic\) watchRun\(\)", HTML)


# --- Empaquetado: la pagina viaja dentro del paquete instalado ---

def test_index_html_travels_inside_the_package():
    assert resources.files("radar.dashboard").joinpath("index.html").is_file()


def test_dashboard_reads_the_page_from_the_package(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import radar.dashboard.app as app_module
    monkeypatch.chdir(tmp_path)
    assert "<html" in TestClient(app_module.app).get("/").text.lower()


# --- Datos fijos que ensena la pagina: deben coincidir con el codigo ---

def facts() -> dict:
    block = re.search(r'<script type="application/json" id="facts">(.*?)</script>', HTML, flags=re.S)
    assert block, "falta el bloque JSON de datos fijos"
    return json.loads(block.group(1))


def test_score_weights_on_the_page_are_the_ones_in_the_code():
    from radar.scoring.score import FIT_THRESHOLD, REVIEW_THRESHOLD, WEIGHTS
    assert facts()["weights"] == {
        "technology": WEIGHTS["technology"], "scope": WEIGHTS["scope"], "country": WEIGHTS["country_home"],
        "value": WEIGHTS["value_in_range"], "deadline": WEIGHTS["deadline"],
    }
    assert sum(facts()["weights"].values()) == 100
    assert facts()["thresholds"] == {"fit": FIT_THRESHOLD, "review": REVIEW_THRESHOLD}


def test_browser_score_reads_the_same_weights_as_the_code():
    # La pagina calcula la nota del perfil propio con estos pesos (ver tests/test_score_js.py)
    from radar.scoring.score import WEIGHTS
    assert facts()["score_weights"] == WEIGHTS


def test_browser_score_reads_the_same_far_factor_as_the_code():
    from radar.scoring.score import FAR_FACTOR
    assert facts()["value_far_factor"] == FAR_FACTOR


def test_every_reason_code_belongs_to_a_weight():
    # La ficha pinta una barra por motivo: toma el maximo del criterio por el principio del codigo
    scored = {code for code in reason_codes() if code not in ("deadline_passed", "country_outside", "scope_excluded")}
    assert {code.split("_")[0] for code in scored} == set(facts()["weights"])


# --- Navegacion y ajustes ---

def test_every_view_has_a_route():
    for part in ('"licitaciones"', '"licitacion"', '"mercado"', '"metodo"', '"perfil"'):
        assert part in HTML, part
    for name in ("viewHome", "viewList", "viewTender", "viewMarket", "viewMethod", "viewProfile", "viewMissing"):
        assert f"function {name}(" in HTML, name


def test_theme_is_one_button_that_swaps_sun_and_moon():
    # Peticion de Iker: un solo boton, no uno para claro y otro para oscuro
    assert len(re.findall(r'<button[^>]*id="theme"', HTML)) == 1
    assert 'class="rays"' in HTML and 'class="cut"' in HTML          # el sol y el recorte que lo vuelve luna
    ui = i18n()["es"]["ui"]
    assert "toLight" in ui and "toDark" in ui
    assert "themeDark" not in ui and "themeLight" not in ui


def test_every_text_key_used_by_the_page_exists():
    ui = set(i18n()["es"]["ui"])
    # t("clave") o t("clave", {...}). Las claves que se construyen, como t("step" + n), van aparte
    used = set(re.findall(r'\bt\("(\w+)"\s*[,)]', HTML)) | set(re.findall(r'data-t="(\w+)"', HTML))
    assert len(used) > 80
    assert used <= ui, sorted(used - ui)
    # Claves que se construyen: los cinco pasos del metodo, los nombres de los pesos y los tramos de importe
    built = {f"step{n}{suffix}" for n in range(1, 6) for suffix in ("", "t")}
    built |= {"wTechnology", "wScope", "wCountry", "wValue", "wDeadline", "sizeS", "sizeM", "sizeL", "sizeXL", "sizeNone"}
    assert built <= ui, sorted(built - ui)


def test_animations_stop_for_people_who_ask_for_less_motion():
    # Toda animacion vive dentro de un bloque "prefers-reduced-motion: no-preference"
    css = re.search(r"<style>(.*?)</style>", HTML, flags=re.S).group(1)
    outside = re.sub(r"@media \(prefers-reduced-motion: no-preference\) \{.*?\n\}", "", css, flags=re.S)
    assert "animation:" not in outside and "@keyframes" not in outside
    assert 'matchMedia("(prefers-reduced-motion: reduce)")' in HTML


def test_radar_plot_links_every_dot_to_its_tender():
    assert "function radarPlot(" in HTML
    assert re.search(r'svg\("a",\s*\{\s*class: "blip', HTML)       # cada punto es un enlace: se puede abrir con teclado
    assert "aria-label" in HTML


# --- Perfil propio del visitante ---

def test_own_profile_never_leaves_the_browser():
    # La pagina solo habla con el servidor en dos sitios: leer un .json y lanzar el pipeline.
    # El perfil propio se guarda en el navegador y no se envia a ningun sitio.
    assert len(re.findall(r"\bfetch\(", HTML)) == 2
    assert "XMLHttpRequest" not in HTML and "sendBeacon" not in HTML and "WebSocket" not in HTML
    assert '"radar-own-profile"' in HTML


def test_own_profile_goes_through_clean_profile_wherever_it_comes_from():
    # Del formulario, del navegador (localStorage) y de un enlace compartido
    assert len(re.findall(r"\bcleanProfile\(", HTML)) >= 4      # la funcion y tres usos


# --- Dos fuentes: TED y PLACSP ---

def test_page_names_both_sources_in_every_language():
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        for key in ("eyebrow", "step1t", "emptyRun", "footData"):
            assert "TED" in ui[key] and "PLACSP" in ui[key], (lang, key)


def test_page_cites_the_origin_of_the_spanish_data_and_its_date():
    """Condiciones de reutilizacion de PLACSP: citar la fuente y la fecha de actualizacion."""
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        # El origen se cita siempre; la fecha, cuando se conoce
        assert "Ministerio de Hacienda" in ui["footData"] and "{date}" in ui["footPlacsp"], lang
    assert 't("footPlacsp"' in HTML and "placsp_updated" in HTML


def test_footer_has_a_warning_text_for_old_placsp_data_in_every_language():
    for lang in LANGUAGES:
        late = i18n()[lang]["ui"]["footPlacspLate"]
        assert "PLACSP" in late and "{date}" in late, lang
    assert 't("footPlacspLate"' in HTML and "placspLate(placspDate" in HTML


@pytest.mark.skipif(NODE is None, reason="hace falta Node para ejecutar el JavaScript de la pagina")
@pytest.mark.parametrize("placsp_date, today, late", [
    ("2026-12-11", "2026-12-11", False),                 # al dia
    ("2026-12-08", "2026-12-11", False),                 # tres dias: un fin de semana largo
    ("2026-12-07", "2026-12-11", True),                  # cuatro dias: aviso
    ("2026-11-30", "2026-12-09", True),                  # el caso real de diciembre de 2026
    ("2026-11-30T20:07:41.554000+01:00", "2026-12-09", True),
    (None, "2026-12-09", False),                         # sin fecha no hay nada que avisar
    ("2026-11-30", None, False),
])
def test_footer_warns_when_placsp_data_is_more_than_three_days_old(tmp_path, placsp_date, today, late):
    block = re.search(r"/\* <placsp-late> \*/(.*?)/\* </placsp-late> \*/", HTML, flags=re.S)
    assert block, "falta el bloque placsp-late en la pagina"
    script = tmp_path / "late.js"
    script.write_text(
        f'"use strict";\n{block.group(1)}\n'
        f"process.stdout.write(JSON.stringify(placspLate({json.dumps(placsp_date)}, {json.dumps(today)})));",
        encoding="utf-8")
    result = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30, check=True)
    assert json.loads(result.stdout) is late


def test_every_tender_shows_its_source_and_links_to_it():
    for lang in LANGUAGES:
        sources = i18n()[lang]["sources"]
        assert set(sources) == {"TED-Europa", "PLACSP"}, lang
    # La ficha ensena la fuente, y el boton lleva a la plataforma de esa fuente
    assert 'fact("source"' in HTML
    assert 't("openPlacsp")' in HTML and 't("openTed")' in HTML


def test_placsp_titles_are_never_split_like_ted_titles():
    """TED escribe 'Pais - categoria - objeto'. Un titulo de PLACSP con rayas es un titulo entero."""
    assert re.search(r'function titleParts\(tender\) \{\s*const parts = titleOf\(tender\)\.split\(DASH\);\s*'
                     r'if \(tender\.source === "PLACSP" \|\| parts\.length < 3\)', HTML)


# --- Pliegos: condiciones oficiales y lectura de la IA ---

def test_tender_sheet_shows_the_official_terms_and_the_ai_reading():
    assert "function termsSection(" in HTML and "function readingSection(" in HTML
    assert "...readingSection(tender)" in HTML and "...termsSection(tender)" in HTML


def test_every_reading_status_has_its_own_message():
    """Un pliego escaneado o sin leer no puede parecer un pliego sin requisitos."""
    from radar.demo import READING_STATUS
    for status in READING_STATUS:
        assert f'"{status}"' in HTML, status
    for key in ("readingPending", "readingNoText", "readingUnreadable", "readingNoPassages", "readingEmpty"):
        assert f'"{key}"' in HTML, key


def test_document_links_from_the_data_go_through_safe_url():
    assert "safeUrl(reading.doc_url)" in HTML and "safeUrl(doc.url)" in HTML


def test_the_page_says_which_part_is_official_data_and_which_part_is_ai():
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert "PLACSP" in ui["termsOrigin"], lang
        assert re.search(r"\bIA\b|\bAI\b", ui["readingOrigin"]), lang
        # La cuenta que hace el codigo no es una cifra del pliego: se marca como aproximada
        assert ui["computed"].startswith("≈"), lang


def test_keys_built_for_the_terms_exist_in_every_language():
    built = {"awardPrice", "awardAuto", "awardJudgement", "unitMON", "unitDAY", "unitANN",
             "guaranteeFinal", "guaranteeProvisional", "guaranteeSpecial", "solvEconomic", "solvTechnical",
             "visitMandatory", "visitOptional", "pliego1", "pliego2", "pliego3", "pliego4",
             "pliegoLimit1", "pliegoLimit2", "pliegoLimit3", "pliegoLimit4"}
    for lang in LANGUAGES:
        assert built <= set(i18n()[lang]["ui"]), lang


def test_method_page_explains_the_reading_and_its_limits():
    assert 't("pliegosTitle")' in HTML and 'fold("pliegoLimitsTitle"' in HTML


def test_the_sheet_says_when_the_pliego_asks_for_no_solvency():
    assert "facts.no_solvency" in HTML and '"no_solvency"' in HTML
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert ui["factSolvency"] and ui["solvencyNotRequired"], lang


def test_a_fact_from_the_annex_names_the_annex_and_links_to_it():
    assert 'fact.doc === "annex"' in HTML and "safeUrl(facts.annex.url)" in HTML
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert "{n}" in ui["quotePageAnnex"] and ui["openAnnex"], lang


def test_method_page_says_the_ai_does_not_always_answer_the_same():
    assert '"pliegoLimit5"' in HTML
    for lang in LANGUAGES:
        assert i18n()[lang]["ui"]["pliegoLimit5"], lang


def test_method_page_shows_the_ai_next_to_both_rules_in_every_language():
    # La pagina ensena la IA al lado de las dos reglas sin IA: la del codigo y la de palabras
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert ui["evalRule"] and ui["evalWords"] and ui["evalRule"] != ui["evalWords"], lang
    assert '["ai", "evalAi"], ["cpv", "evalRule"], ["words", "evalWords"]' in HTML


# --- Mesa de trabajo: decidir, guardar y descartar ---

def test_marks_never_leave_the_browser():
    assert 'store("radar-marks"' in HTML
    # Lo guardado se valida al leerlo, igual que el perfil propio
    assert 'cleanMarks(JSON.parse(stored("radar-marks")))' in HTML


def test_the_list_has_four_desks_with_a_text_in_every_language():
    keys = ("deskTodo", "deskSaved", "deskDismissed", "deskAll", "save", "saved", "dismiss", "dismissed",
            "undo", "nextTodo", "emptyTodo", "emptySaved", "emptyDismissed", "closedNow")
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert [key for key in keys if not ui.get(key)] == [], lang
    assert "deskCounts(" in HTML and "inDesk(" in HTML


def js_function(name: str) -> str:
    """El cuerpo de una funcion de la pagina, hasta la siguiente linea que cierra en la columna 0."""
    found = re.search(r"^function " + name + r"\(.*?^\}", HTML, flags=re.S | re.M)
    assert found, name
    return found.group(0)


def test_a_decided_row_stays_in_place_until_the_visitor_leaves_the_view():
    # Guardar o descartar no saca la fila de la lista que se esta mirando. Las listas se
    # reparten con las marcas tal como estaban al entrar en la vista (state.placed);
    # los numeros de las bandejas y el dibujo de la fila usan las marcas de ahora.
    assert "inDesk(x, state.marks, desk[0])" not in HTML
    assert "inDesk(x, state.placed, desk[0])" in HTML
    assert 'inDesk(x, state.placed, "todo")' in HTML
    assert 'markState(state.placed, x.id) === "saved"' in HTML
    assert "deskCounts(filtered, state.marks)" in HTML
    # Tomar una decision no recoloca nada. Cambiar de pagina o de bandeja, si.
    assert "state.placed" not in js_function("decide")
    assert re.search(r'addEventListener\("hashchange", \(\) => \{[^}]*state\.placed = state\.marks;[^}]*render\(\);', HTML)
    assert "state.filters.desk = key; state.placed = state.marks;" in HTML


def test_saving_plays_a_short_animation_on_the_icon_and_on_the_tray_number():
    # El boton recien pulsado lleva la clase "just" una sola vez; el numero de su bandeja, "bump"
    assert "state.just = { id: tender.id, decision };" in js_function("decide")
    assert "state.just = null;" in js_function("decide")
    assert '" just"' in js_function("decideButtons")
    assert '" bump"' in HTML
    css = re.search(r"<style>(.*?)</style>", HTML, flags=re.S).group(1)
    assert "@keyframes stamp" in css and "@keyframes bump" in css
    assert re.search(r"\.just svg \{[^}]*animation: stamp", css)
    assert re.search(r"\.bump \{[^}]*animation: bump", css)


def test_the_saved_toast_says_where_the_tender_is_and_opens_that_tray():
    for lang, tray in (("es", "Guardadas"), ("en", "Saved"), ("ca", "Desades")):
        ui = i18n()[lang]["ui"]
        assert ui["deskSaved"] == tray
        assert tray in ui["toastSaved"], lang
    body = js_function("decide")
    assert 't("seeSaved")' in body and "showDesk(\"saved\")" in body


def test_the_header_shows_the_logo_alone_and_a_way_to_the_saved_tenders():
    header = re.search(r'<header class="nav">(.*?)</header>', HTML, flags=re.S).group(1)
    # El nombre sigue en la pagina para quien usa un lector de pantalla, pero no se ve
    assert '<span class="sr-only">Energy Tender Radar</span>' in header
    assert 'id="saved"' in header and header.index('id="saved"') < header.index('id="lang"')
    assert "savedCount(state.marks)" in js_function("renderChrome")
    assert '$("saved").addEventListener("click", showDesk("saved"));' in HTML


def test_going_back_to_a_list_keeps_the_place():
    # El navegador no recoloca la pagina por su cuenta: lo hace la pagina, despues de pintar
    assert 'history.scrollRestoration = "manual"' in HTML
    assert "scrollAfter(lastView, now.name, leftAt)" in js_function("render")
    assert "leftAt[lastView] = window.scrollY;" in HTML


def test_a_row_shows_the_ai_summary_and_keeps_the_official_title_one_hover_away():
    row = js_function("tenderRow")
    assert "headline(summaryOf(tender), state.lang) || official" in row
    assert "title: head !== official ? official : null" in row
    # Lo que se ve en la fila se puede buscar
    assert 'summaryOf(x)).toLowerCase()' in HTML


def test_the_sheet_offers_the_next_tender_to_decide():
    assert "nextTodo(state.radar.tenders, state.marks, tender.id)" in HTML


def test_opening_a_sheet_marks_the_tender_as_seen():
    assert "markSeen(state.marks, id, realToday())" in HTML


def test_csv_says_what_the_visitor_decided():
    assert '"mi_estado"' in HTML


def test_a_list_never_writes_the_word_false_on_the_page():
    # replaceChildren(false) escribe el texto "false" en la pagina. Una lista de nodos con
    # condiciones se filtra antes y se pasa con "...": replaceChildren(...[a, b && c].filter(Boolean))
    assert re.findall(r"replaceChildren\((?!\.\.\.)[^;]*?&&", HTML) == []


# --- Paises ---

def test_countries_are_chosen_in_a_search_box_not_with_one_button_per_country():
    assert 'role: "combobox"' in HTML and 'role: "listbox"' in HTML
    assert "function picks(" not in HTML
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert ui.get("countrySearch") and ui.get("countryNone") and "{name}" in ui["countryRemove"], lang


def test_the_page_shows_every_country_in_the_visitor_language():
    # Los datos y los perfiles guardan el nombre en ingles. La fila, la ficha (dos sitios),
    # el filtro de la lista, el mercado y el resumen del perfil lo ensenan traducido.
    assert len(re.findall(r"countryText\(tender\.country, state\.lang\)", HTML)) == 3
    assert "(c) => [c, countryText(c, state.lang)]" in HTML
    assert "(key) => countryText(key, state.lang), (key) => ({ country: key })" in HTML
    assert "(c) => countryText(c, state.lang))]," in HTML


def test_work_types_are_one_list_with_three_answers():
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert ui.get("workYes") and ui.get("workAny") and ui.get("workNo") and "{n}" in ui["fWorkHelp"], lang
        assert "fExclude" not in ui, lang


# --- Cuantas ha leido la IA y de cuando son los datos ---

def test_the_page_says_how_many_tenders_the_ai_has_read_out_of_the_total():
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert "{read}" in ui["mkReadOf"] and "{total}" in ui["mkReadOf"], lang
        assert "{n}" in ui["readPending"], lang
    assert "readShare(" in HTML


def test_the_date_on_the_cover_is_the_date_of_the_data():
    # sourceDates parte de dataDate: la fecha de TED es la de la ultima descarga
    assert "sourceDates(state.status, state.radar.today)" in HTML


def test_the_sheet_says_whether_the_company_of_the_visitor_can_bid():
    # El resultado va antes de los datos del pliego: es la respuesta, y los datos son la prueba
    sheet = js_function("viewTender")
    assert "...bidSection(tender)," in sheet
    assert sheet.index("...bidSection(tender),") < sheet.index("...readingSection(tender),")
    assert "canBid(state.company, facts, tender.budget_eur)" in HTML
    # La fila dice el resultado en una palabra, y solo si el visitante dio sus datos
    assert "bidMark(tender)" in js_function("tenderRow")


def test_the_company_data_stays_in_the_browser_and_is_asked_in_two_places():
    assert 'store("radar-company", JSON.stringify(' in HTML
    assert 'cleanCompany(JSON.parse(stored("radar-company")))' in HTML
    # En la ficha, donde hace falta, y en el perfil, donde se busca
    assert "companyForm(" in js_function("bidSection")
    assert "companyForm(" in js_function("viewProfile")


def test_the_sheet_does_not_promise_to_read_a_pliego_it_cannot_download():
    body = js_function("readingSection")
    assert "pliego_readable === false" in body and 't("' in HTML
    assert '"readingElsewhere"' in body and '"readingPending"' in body


def test_the_yearly_average_is_shown_as_such_and_not_as_an_amount():
    assert 't("timesAnnual"' in HTML and 't("bidNeedAnnual"' in HTML


def test_the_home_button_opens_the_tenders_it_counts():
    # El inicio cuenta "encajan" y "a revisar": su boton abre exactamente esas, no todas las que tienen score
    hero = re.search(r"function viewHome\(\)(.*?)\nfunction ", HTML, flags=re.S).group(1)
    assert 'openLabel("candidates")' in hero
    assert "counts.fit + counts.review" in hero
    assert "seeScored" not in hero


def test_a_reading_whose_facts_all_failed_the_check_does_not_say_it_found_nothing():
    # Murcia, 16/12/2026: la IA dio tres datos y ninguno paso la comprobacion.
    # "No encontro requisitos" seria falso: la pagina lo dice de otra forma.
    for lang in LANGUAGES:
        assert "readingAllDropped" in i18n()[lang]["ui"]
    section = js_function("readingSection")
    assert section.index('"readingAllDropped"') < section.index('stateBox("readingEmpty")')


def test_the_sheet_opens_with_amount_deadline_and_authority_and_folds_the_full_table():
    sheet = js_function("viewTender")
    order = [sheet.index(piece) for piece in (
        't("summary")', 'key("amount"', 'key("deadline"', 'key("authority"', "bidSection(tender)",
        "readingSection(tender)", "termsSection(tender)", 'class: "alldata"', 'class: "facts"')]
    assert order == sorted(order)


def test_the_home_shows_the_best_tenders_before_the_totals():
    home = js_function("viewHome")
    assert home.index('t("topTitle")') < home.index('class: "kpis rise"') < home.index('t("criteriaTitle")')


def test_days_are_written_with_the_right_number():
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert "{n}" in ui["daysLeft"] and "{n}" not in ui["dayLeft"] + ui["closesToday"]
        assert ui["soonOne"] != ui["soonMany"]


def test_the_sheet_says_when_placsp_and_ted_give_different_deadlines():
    sheet = js_function("viewTender")
    assert 't("deadlinesDiffer"' in sheet
    for lang in LANGUAGES:
        text = i18n()[lang]["ui"]["deadlinesDiffer"]
        assert "{placsp}" in text and "{ted}" in text


# --- Las explicaciones largas se abren con un boton ---

LONG_TEXTS = ("heroLead", "listLead", "marketLead", "methodLead", "weightsLead", "evalLead", "pliegosLead",
              "profileFormLead", "coLead", "bidNote", "yourCallHelp", "termsOrigin", "readingOrigin",
              "readingPendingMore", "deadlinesMore", "fWorkHelp", "fValueHelp")


def test_long_explanations_are_behind_an_info_button_and_never_loose_on_the_page():
    for key in LONG_TEXTS:
        assert f't("{key}"' in HTML, f"{key}: la explicacion se ha perdido"
        assert not re.search(r'el\("p", \{[^}]*text: t\("' + key + '"', HTML), f"{key}: sale suelta en la pagina"


def test_the_info_button_says_what_it_opens_and_whether_it_is_open():
    body = js_function("titled")
    assert '"aria-expanded"' in body and '"aria-controls"' in body and '"aria-label"' in body
    for lang in LANGUAGES:
        assert "{about}" in i18n()[lang]["ui"]["infoAbout"]


def test_the_origin_of_the_pliego_data_is_visible_without_opening_anything():
    assert 't("readingTag")' in js_function("readingSection") and 't("termsTag")' in js_function("termsSection")
    for lang in LANGUAGES:
        ui = i18n()[lang]["ui"]
        assert re.search(r"\b(IA|AI)\b", ui["readingTag"]) and re.search(r"\b(IA|AI)\b", ui["termsTag"])


def test_the_method_page_folds_its_lists():
    body = js_function("viewMethod")
    for key in ("pliegosHow", "pliegoLimitsTitle", "limitsTitle", "flawsTitle"):
        assert f'fold("{key}"' in body, key


def test_every_bundled_profile_has_a_name_in_every_language():
    # 18/12/2026: en ingles la portada decia "EPC fotovoltaico y almacenamiento"
    from radar.scoring.profiles import load_profiles
    bundled = load_profiles()
    for lang in LANGUAGES:
        names = i18n()[lang]["profiles"]
        assert set(names) == set(bundled), lang
        assert all(value.strip() for value in names.values()), lang
    assert i18n()["es"]["profiles"] == {slug: profile.name for slug, profile in bundled.items()}
    assert len(set(i18n()["en"]["profiles"].values()) & set(i18n()["es"]["profiles"].values())) == 0


def test_the_page_shows_profile_names_through_the_translation():
    assert "text: p.name" not in HTML and 'profile.name : ""' not in HTML
    assert HTML.count("profileText(") == 3



def test_the_other_requirements_of_the_pliego_are_shown_in_the_visitor_language():
    # La IA los escribe en castellano; un paso aparte guarda text_en y text_ca
    assert 'other["text_" + state.lang] || other.text' in HTML
    assert HTML.count("otherText(") == 2
    assert "other.text))" not in HTML and "other.text," not in HTML


def test_the_quote_of_the_pliego_says_it_is_the_original_wording():
    for lang in ("es", "en", "ca"):
        assert i18n()[lang]["ui"]["quoteOriginal"]
    assert 't("quoteOriginal")' in HTML

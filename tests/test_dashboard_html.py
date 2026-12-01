"""
Tests de la pagina del dashboard. Leen el HTML como texto: comprueban que los
textos de la interfaz estan completos en los tres idiomas, que la pagina no
puede ejecutar texto que venga de fuera y que no carga nada de internet.
"""
import json
import re
from importlib import resources
from pathlib import Path

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.dashboard.payloads import LABELS

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
SCORE_SOURCE = (ROOT / "radar" / "scoring" / "score.py").read_text(encoding="utf-8")
LANGUAGES = ("es", "en", "ca")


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

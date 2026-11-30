"""
Tests de la pagina del dashboard: todo texto que viene de TED o de la IA
se escapa antes de pintarlo, para que un titulo con HTML no se ejecute.
"""
import re
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "radar" / "dashboard" / "index.html").read_text(encoding="utf-8")
SAFE = ("esc(", "safeUrl(", "Number(")


def test_escape_helpers_exist():
    assert "function esc(" in HTML and "function safeUrl(" in HTML


def test_no_tender_field_is_inserted_raw():
    # Toda interpolacion ${...} que usa un campo de la licitacion (d.campo) pasa por un filtro
    raw = [m for m in re.findall(r"\$\{[^}]*\bd\.[a-z_]+[^}]*\}", HTML)
           if not any(safe in m for safe in SAFE)]
    assert raw == []


def test_filter_options_are_escaped():
    assert "${c}" not in HTML


# --- Empaquetado: la pagina viaja dentro del paquete instalado ---

from importlib import resources


def test_index_html_travels_inside_the_package():
    assert resources.files("radar.dashboard").joinpath("index.html").is_file()


def test_dashboard_reads_the_page_from_the_package(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    import radar.dashboard.app as app_module
    monkeypatch.chdir(tmp_path)
    assert "<html" in TestClient(app_module.app).get("/").text.lower()

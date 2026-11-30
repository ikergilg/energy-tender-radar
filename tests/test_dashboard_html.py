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

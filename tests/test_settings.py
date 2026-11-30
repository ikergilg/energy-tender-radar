"""
Tests de la configuracion: carpeta de datos y ajustes retirados.
"""
from pathlib import Path

import radar.settings as settings
import radar.processing.database as db


def test_home_comes_from_radar_home():
    assert settings.resolve_home({"RADAR_HOME": "/datos"}, Path("/otra")) == Path("/datos")


def test_home_defaults_to_current_folder():
    assert settings.resolve_home({}, Path("/otra")) == Path("/otra")


def test_empty_radar_home_counts_as_missing():
    assert settings.resolve_home({"RADAR_HOME": ""}, Path("/otra")) == Path("/otra")


def test_paths_hang_from_home():
    assert settings.DB_PATH == settings.BASE_DIR / "pipeline.db"
    assert settings.RAW_DIR == settings.BASE_DIR / "data" / "raw"


def test_unused_settings_are_gone():
    for name in ("ANTHROPIC_API_KEY", "AI_MODEL", "AI_MAX_TOKENS", "TENDER_SOURCES", "ARCHIVE_DIR"):
        assert not hasattr(settings, name)


def test_database_creates_missing_home(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nueva" / "pipeline.db")
    db.init_database()
    assert (tmp_path / "nueva" / "pipeline.db").is_file()


def test_groq_model_configurable_from_env(monkeypatch):
    import importlib
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    try:
        assert importlib.reload(settings).GROQ_MODEL == "openai/gpt-oss-20b"
    finally:
        monkeypatch.undo()
        importlib.reload(settings)

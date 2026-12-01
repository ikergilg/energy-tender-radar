"""
Tests de la exportacion a web estatica: los archivos que escribe `radar site`
tienen la misma forma que las respuestas de la API local.
"""
import json
from importlib import resources

import pytest
from fastapi.testclient import TestClient

import radar.dashboard.app as app_module
import radar.pipeline_lock as lock_module
import radar.processing.database as db
from radar.site import export_site

PROFILES = ("comercializadora", "epc_fotovoltaico", "ingenieria")


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")
    db.init_database()
    db.insert_tenders([
        {"id": "FIT", "title": "Planta FV", "country": "Spain", "form_type": "competition",
         "deadline": "2999-01-01", "budget_eur": 1_000_000.0},
        {"id": "PENDING", "title": "Otra", "country": "Spain", "form_type": "competition",
         "deadline": "2999-01-01"},
    ])
    db.save_extractions([{"tender_id": "FIT", "prompt_version": "v1", "model": "m",
        "technology": "solar_pv", "scope": "build", "capacity_kw": None, "title_es": "Planta FV",
        "title_en": "", "title_ca": "", "summary_es": "s", "summary_en": "", "summary_ca": "",
        "extracted_at": "x"}])
    db.log_pipeline_run({"started_at": "2026-12-01T05:17:00+00:00", "status": "success",
                         "raw_count": 2, "clean_count": 2, "ai_analyzed_count": 1})
    out = tmp_path / "site"
    assert export_site(out) == 3
    return out


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_site_has_the_page_and_one_file_per_profile(site):
    files = sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file())
    assert files == [".nojekyll", "api/profiles.json", "api/radar/comercializadora.json",
                     "api/radar/epc_fotovoltaico.json", "api/radar/ingenieria.json",
                     "api/status.json", "index.html"]


def test_static_files_have_the_same_shape_as_the_api(site):
    client = TestClient(app_module.app)
    assert read(site / "api/profiles.json") == client.get("/api/profiles.json").json()
    for slug in PROFILES:
        assert read(site / f"api/radar/{slug}.json") == client.get(f"/api/radar/{slug}.json").json()
    live = client.get("/api/status.json").json()
    assert read(site / "api/status.json") == {**live, "static": True}


def test_radar_files_carry_the_score(site):
    body = read(site / "api/radar/epc_fotovoltaico.json")
    assert body["counts"]["fit"] == 1 and body["tenders"][0]["score"] == 100


def test_status_says_static_and_never_running(site):
    with lock_module.pipeline_lock():
        export_site(site)
    status = read(site / "api/status.json")
    assert status["static"] is True and status["running"] is False
    assert status["last_run"]["status"] == "success"


def test_page_is_the_packaged_page(site):
    packaged = resources.files("radar.dashboard").joinpath("index.html").read_bytes()
    assert (site / "index.html").read_bytes() == packaged


def test_export_replaces_old_files(site):
    (site / "api/radar/viejo.json").write_text("{}", encoding="utf-8")
    export_site(site)
    assert not (site / "api/radar/viejo.json").exists()


def test_export_keeps_files_it_does_not_own(site):
    # El flujo diario guarda el estado en site/state/: exportar otra vez no lo borra
    (site / "state").mkdir()
    (site / "state/snapshot.json").write_text("{}", encoding="utf-8")
    export_site(site)
    assert (site / "state/snapshot.json").exists()


def test_json_keeps_accents_readable(site):
    assert "Auditorías" in (site / "api/profiles.json").read_text(encoding="utf-8") or \
           "auditor" in (site / "api/profiles.json").read_text(encoding="utf-8").lower()
    assert "\\u00" not in (site / "api/profiles.json").read_text(encoding="utf-8")

import pytest
from fastapi.testclient import TestClient
import radar.dashboard.app as app_module
import radar.processing.database as db

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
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
    return TestClient(app_module.app)

def test_profiles_endpoint_lists_the_three_profiles(client):
    body = client.get("/api/profiles.json").json()
    assert [p["slug"] for p in body] == ["comercializadora", "epc_fotovoltaico", "ingenieria"]
    assert body[1]["technologies"] == ["solar_pv", "storage"] and body[1]["min_value_eur"] == 300000

def test_radar_endpoint_scores_for_the_chosen_profile(client):
    body = client.get("/api/radar/epc_fotovoltaico.json").json()
    assert body["profile"] == "epc_fotovoltaico" and len(body["today"]) == 10
    assert body["counts"] == {"open": 2, "fit": 1, "review": 0, "no_fit": 0, "discarded": 0, "pending": 1}
    assert [t["id"] for t in body["tenders"]] == ["FIT", "PENDING"]
    assert body["tenders"][0]["score"] == 100

def test_radar_endpoint_changes_with_the_profile(client):
    body = client.get("/api/radar/comercializadora.json").json()
    assert body["tenders"][0]["label"] == "discarded"

def test_old_query_endpoints_are_gone(client):
    for old in ("/api/profiles", "/api/status", "/api/radar"):
        assert client.get(old).status_code == 404, old

def test_unknown_profile_is_a_404_with_a_clear_message(client):
    response = client.get("/api/radar/no_existe.json")
    assert response.status_code == 404
    assert response.json() == {"detail": "Perfil desconocido: no_existe"}


def test_status_endpoint_reports_last_run_and_idle_state(client, tmp_path, monkeypatch):
    import radar.pipeline_lock as lock_module
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")
    assert client.get("/api/status.json").json() == {"running": False, "last_run": None, "demo_date": None, "static": False,
                                                     "placsp_updated": None}

    db.log_pipeline_run({"started_at": "2026-11-30T10:00:00+00:00", "status": "partial",
                         "raw_count": 5, "clean_count": 5, "ai_analyzed_count": 2,
                         "errors": ["Cuota diaria de Groq agotada: quedan 3 sin extraer"]})
    body = client.get("/api/status.json").json()
    assert body["running"] is False
    assert body["last_run"] == {"started_at": "2026-11-30T10:00:00+00:00", "status": "partial",
                                "raw_count": 5, "ai_count": 2,
                                "notes": "Cuota diaria de Groq agotada: quedan 3 sin extraer"}


def test_status_endpoint_reports_the_demo_date(client, tmp_path, monkeypatch):
    import radar.pipeline_lock as lock_module
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")
    db.set_meta("demo_date", "2026-11-30")
    assert client.get("/api/status.json").json()["demo_date"] == "2026-11-30"


def test_radar_endpoint_uses_the_demo_date_as_today(client):
    db.set_meta("demo_date", "2026-11-30")
    assert client.get("/api/radar/comercializadora.json").json()["today"] == "2026-11-30"


@pytest.mark.parametrize("path", ["/api/tenders", "/api/filters", "/api/stats"])
def test_old_endpoints_are_gone(client, path):
    assert client.get(path).status_code == 404



def test_status_endpoint_reports_how_fresh_the_placsp_data_is(client):
    """
    Las condiciones de reutilizacion piden decir la fecha de la ultima actualizacion.
    Con dos ficheros oficiales, la fecha es la del mas atrasado: del 30/11 al 10/12/2026
    'perfiles' no publico nada y la pagina enseno la fecha de 'agregadas', que si avanzaba.
    """
    db.set_meta("placsp_since2:perfiles", "2026-11-30T20:07:41.554000+01:00")
    db.set_meta("placsp_since2:agregadas", "2026-12-09T00:00:59.586000+01:00")
    assert client.get("/api/status.json").json()["placsp_updated"] == "2026-11-30"

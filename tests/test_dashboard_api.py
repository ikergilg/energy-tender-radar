"""
Tests del boton "Actualizar datos": no lanza otra ejecucion si ya hay una en curso.
"""
import pytest
from fastapi.testclient import TestClient

import radar.dashboard.app as app_module
import radar.pipeline_lock as lock_module
from radar.pipeline_lock import pipeline_lock


@pytest.fixture
def launched(tmp_path, monkeypatch):
    """Sustituye el lanzamiento real del pipeline y usa un bloqueo temporal."""
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")
    calls = []
    monkeypatch.setattr(app_module.subprocess, "Popen",
                        lambda args, **kwargs: calls.append(args))
    return calls


def test_run_button_starts_pipeline_when_idle(launched):
    response = TestClient(app_module.app).post("/api/run-pipeline")
    assert response.json()["status"] == "started"
    assert len(launched) == 1


def test_run_button_refuses_while_pipeline_running(launched):
    with pipeline_lock():
        response = TestClient(app_module.app).post("/api/run-pipeline")
    assert response.status_code == 409
    assert response.json()["status"] == "running"
    assert launched == []


def test_run_button_launches_the_cli(launched):
    TestClient(app_module.app).post("/api/run-pipeline")
    assert launched[0][1:] == ["-m", "radar", "run"]

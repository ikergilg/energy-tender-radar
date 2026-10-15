"""
Tests para el modulo de base de datos.
"""
import pytest
import sqlite3
from pathlib import Path
from src.processing.database import (
    init_database,
    insert_tenders,
    query_tenders,
    DB_PATH,
)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Usa una base de datos temporal para cada test."""
    import src.processing.database as db_module
    test_db = tmp_path / "test_pipeline.db"
    monkeypatch.setattr(db_module, "DB_PATH", test_db)
    db_module.init_database()
    yield test_db


def test_init_creates_tables():
    """Verifica que init_database crea las tablas correctas."""
    from src.processing.database import DB_PATH, get_connection
    conn = get_connection()
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    table_names = [t["name"] for t in tables]
    assert "tenders" in table_names
    assert "pipeline_runs" in table_names
    conn.close()


def test_insert_and_query():
    """Verifica insercion y consulta basica."""
    tenders = [{
        "id": "TEST-001",
        "title": "Solar Farm Germany",
        "category": "Solar Energy",
        "cpv_codes": ["09330000"],
        "country": "Germany",
        "country_code": "DEU",
        "authority": "Ministry of Energy",
        "publication_date": "2025-01-15",
        "is_energy_relevant": True,
        "source": "TED-Europa",
        "fetched_at": "2025-01-15T10:00:00",
        "processed_at": "2025-01-15T10:01:00",
        "ai_analyzed": True,
        "ai_analysis": {
            "technology": "Solar PV",
            "strategic_score": 5,
            "strategic_reason": "Large scale solar project",
            "target_company": "EPC Contractor",
            "market_signal": "Growing solar market",
        }
    }]

    new, updated = insert_tenders(tenders)
    assert new == 1
    assert updated == 0

    results = query_tenders(country="Germany")
    assert len(results) == 1
    assert results[0]["title"] == "Solar Farm Germany"
    assert results[0]["ai_strategic_score"] == 5


def test_update_existing():
    """Verifica que insertar el mismo id actualiza en lugar de duplicar."""
    tender = [{
        "id": "TEST-002", "title": "Wind Farm", "category": "Wind",
        "cpv_codes": [], "country": "Spain", "country_code": "ESP",
        "authority": "Test", "publication_date": "2025-01-01",
        "is_energy_relevant": True, "source": "TED", "fetched_at": "",
        "processed_at": "", "ai_analyzed": False, "ai_analysis": {}
    }]
    insert_tenders(tender)
    new, updated = insert_tenders(tender)
    assert new == 0
    assert updated == 1


def test_query_with_min_score():
    """Verifica filtro por score minimo."""
    from src.processing.database import insert_tenders
    tenders = [
        {"id": "S1", "title": "High Score", "category": "Solar",
         "cpv_codes": [], "country": "Spain", "country_code": "ESP",
         "authority": "", "publication_date": "", "is_energy_relevant": True,
         "source": "", "fetched_at": "", "processed_at": "",
         "ai_analyzed": True,
         "ai_analysis": {"technology": "Solar PV", "strategic_score": 5,
                         "strategic_reason": "", "target_company": "",
                         "market_signal": ""}},
        {"id": "S2", "title": "Low Score", "category": "Other",
         "cpv_codes": [], "country": "Spain", "country_code": "ESP",
         "authority": "", "publication_date": "", "is_energy_relevant": True,
         "source": "", "fetched_at": "", "processed_at": "",
         "ai_analyzed": True,
         "ai_analysis": {"technology": "Other", "strategic_score": 1,
                         "strategic_reason": "", "target_company": "",
                         "market_signal": ""}},
    ]
    insert_tenders(tenders)
    results = query_tenders(min_score=4)
    assert len(results) == 1
    assert results[0]["title"] == "High Score"


def _tender(tid, score=None, **extra):
    """Licitacion minima; con score se marca como analizada por IA."""
    t = {
        "id": tid, "title": f"Tender {tid}", "category": "Electricity",
        "cpv_codes": [], "country": "Spain", "country_code": "ESP",
        "authority": "", "publication_date": "2026-10-15",
        "is_energy_relevant": True, "source": "TED", "fetched_at": "",
        "processed_at": "", "ai_analyzed": score is not None,
        "ai_analysis": {"technology": "Solar PV", "strategic_score": score,
                        "strategic_reason": "Motivo"} if score is not None else None,
    }
    t.update(extra)
    return t


def test_reinsert_without_analysis_keeps_previous_analysis():
    """Un fallo de IA en una ejecucion posterior no debe borrar el analisis previo."""
    insert_tenders([_tender("K1", score=5)])
    insert_tenders([_tender("K1")])
    row = query_tenders()[0]
    assert row["ai_analyzed"] == 1
    assert row["ai_strategic_score"] == 5
    assert row["ai_technology"] == "Solar PV"


def test_reinsert_backfills_empty_fields():
    """Filas antiguas sin plazo/presupuesto se completan al volver a descargarlas."""
    insert_tenders([_tender("B1", deadline="", budget="", description="")])
    insert_tenders([_tender("B1", deadline="2026-11-19", budget="500 EUR",
                            description="Supply of electricity")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == "500 EUR"
    assert row["description"] == "Supply of electricity"


def test_reinsert_with_empty_fields_keeps_existing_values():
    insert_tenders([_tender("B2", deadline="2026-11-19", budget="500 EUR")])
    insert_tenders([_tender("B2", deadline="", budget="")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == "500 EUR"


def test_query_min_score_1_includes_unanalyzed():
    """El filtro por defecto del dashboard (1+) debe mostrar tambien las no analizadas."""
    insert_tenders([_tender("U1"), _tender("A1", score=3)])
    results = query_tenders(min_score=1)
    assert [r["id"] for r in results] == ["A1", "U1"]


def test_api_tenders_default_includes_unanalyzed():
    from fastapi.testclient import TestClient
    from src.dashboard.app import app
    insert_tenders([_tender("U2"), _tender("A2", score=4)])
    response = TestClient(app).get("/api/tenders")
    assert response.status_code == 200
    assert {r["id"] for r in response.json()} == {"U2", "A2"}


def test_api_tenders_reports_total_when_truncated():
    """Si la tabla corta en limit, la API indica cuantas hay en total con esos filtros."""
    from fastapi.testclient import TestClient
    from src.dashboard.app import app
    insert_tenders([_tender("L1"), _tender("L2", score=4), _tender("L3", score=5)])
    client = TestClient(app)

    response = client.get("/api/tenders", params={"limit": 2})
    assert len(response.json()) == 2
    assert response.headers["X-Total-Count"] == "3"

    filtered = client.get("/api/tenders", params={"limit": 2, "min_score": 5})
    assert filtered.headers["X-Total-Count"] == "1"


def test_get_analyzed_ids_returns_only_analyzed():
    from src.processing.database import get_analyzed_ids
    insert_tenders([_tender("A1", score=3), _tender("U1")])
    assert get_analyzed_ids() == {"A1"}


def test_filter_options_lists_every_country_and_technology():
    """Las opciones de filtro salen de toda la tabla, no del resultado filtrado."""
    from src.processing.database import filter_options
    insert_tenders([
        _tender("F1", score=3, country="Spain"),
        _tender("F2", country="Germany"),
        {**_tender("F3", score=4, country="Poland"),
         "ai_analysis": {"technology": "Wind Onshore", "strategic_score": 4}},
    ])
    assert filter_options() == {
        "countries": ["Germany", "Poland", "Spain"],
        "technologies": ["Solar PV", "Wind Onshore"],
    }


def test_api_filters_ignores_current_selection():
    from fastapi.testclient import TestClient
    from src.dashboard.app import app
    insert_tenders([_tender("G1", country="Spain"), _tender("G2", country="Germany")])
    response = TestClient(app).get("/api/filters", params={"country": "Spain"})
    assert response.json()["countries"] == ["Germany", "Spain"]

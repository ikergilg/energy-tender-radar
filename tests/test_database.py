"""
Tests para el modulo de base de datos.
"""
import pytest
import sqlite3
from pathlib import Path
from radar.processing.database import (
    init_database,
    insert_tenders,
    query_tenders,
    DB_PATH,
)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Usa una base de datos temporal para cada test."""
    import radar.processing.database as db_module
    test_db = tmp_path / "test_pipeline.db"
    monkeypatch.setattr(db_module, "DB_PATH", test_db)
    db_module.init_database()
    yield test_db


def test_init_creates_tables():
    """Verifica que init_database crea las tablas correctas."""
    from radar.processing.database import DB_PATH, get_connection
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
    from radar.processing.database import insert_tenders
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
    insert_tenders([_tender("B1", deadline="", budget=None, currency="", description="")])
    insert_tenders([_tender("B1", deadline="2026-11-19", budget=500.0, currency="EUR",
                            description="Supply of electricity")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == 500.0
    assert row["currency"] == "EUR"
    assert row["description"] == "Supply of electricity"


def test_reinsert_with_empty_fields_keeps_existing_values():
    insert_tenders([_tender("B2", deadline="2026-11-19", budget=500.0, currency="EUR")])
    insert_tenders([_tender("B2", deadline="", budget=None, currency="")])
    row = query_tenders()[0]
    assert row["deadline"] == "2026-11-19"
    assert row["budget"] == 500.0
    assert row["currency"] == "EUR"


def test_reinsert_updates_budget_and_currency_together():
    """Importe y moneda son una pareja: no puede quedar el importe nuevo con la moneda vieja."""
    insert_tenders([_tender("B3", budget=500.0, currency="EUR")])
    insert_tenders([_tender("B3", budget=900.0, currency="PLN")])
    row = query_tenders()[0]
    assert (row["budget"], row["currency"]) == (900.0, "PLN")


def _columns():
    from radar.processing.database import get_connection
    conn = get_connection()
    columns = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(tenders)")}
    conn.close()
    return columns


def _raw_row(tender_id):
    from radar.processing.database import get_connection
    conn = get_connection()
    row = conn.execute(
        "SELECT *, typeof(budget) AS budget_type FROM tenders WHERE id = ?", (tender_id,)
    ).fetchone()
    conn.close()
    return dict(row)


def test_new_database_has_numeric_budget_and_currency_column():
    columns = _columns()
    assert columns["budget"] == "REAL"
    assert columns["currency"] == "TEXT"


def test_budget_is_stored_as_a_number():
    """Con budget numerico SQL puede sumar, promediar y ordenar sin convertir texto."""
    insert_tenders([_tender("N1", budget=518905.97, currency="EUR")])
    row = _raw_row("N1")
    assert (row["budget_type"], row["budget"], row["currency"]) == ("real", 518905.97, "EUR")


def test_missing_budget_is_stored_as_null():
    insert_tenders([_tender("N2", budget=None, currency="")])
    row = _raw_row("N2")
    assert row["budget"] is None
    assert row["currency"] is None


# Esquema anterior a esta version: budget era texto ("12900000 CZK") y no habia currency
OLD_SCHEMA = """
    CREATE TABLE tenders (
        id TEXT PRIMARY KEY, title TEXT, category TEXT, cpv_codes TEXT, country TEXT,
        country_code TEXT, authority TEXT, publication_date TEXT,
        is_energy_relevant INTEGER, source TEXT, fetched_at TEXT, processed_at TEXT,
        ai_technology TEXT, ai_strategic_score INTEGER, ai_strategic_reason TEXT,
        ai_target_company TEXT, ai_market_signal TEXT, ai_analyzed INTEGER DEFAULT 0,
        inserted_at TEXT, ai_strategic_reason_en TEXT, ai_strategic_reason_ca TEXT,
        ai_market_signal_en TEXT, ai_market_signal_ca TEXT, ai_title_es TEXT,
        ai_title_en TEXT, ai_title_ca TEXT, tender_link TEXT, deadline TEXT,
        budget TEXT, description TEXT
    )
"""


@pytest.fixture
def old_database(tmp_path, monkeypatch):
    """Base de datos creada por la version anterior, con filas reales de ejemplo."""
    import radar.processing.database as db_module
    old_db = tmp_path / "old_pipeline.db"
    conn = sqlite3.connect(old_db)
    conn.execute(OLD_SCHEMA)
    conn.executemany(
        "INSERT INTO tenders (id, title, ai_strategic_score, ai_analyzed, deadline, "
        "budget, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("OLD-1", "Dodavka elektriny", 4, 1, "2026-11-19", "12900000 CZK", "Texto"),
            ("OLD-2", "Solar plant", None, 0, "", "134056.00 EUR", ""),
            ("OLD-3", "Sin presupuesto", None, 0, "", "", ""),
            ("OLD-4", "Presupuesto cero", None, 0, "", "0 CZK", ""),
            ("OLD-5", "Solo numero", None, 0, "", "700000", ""),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(db_module, "DB_PATH", old_db)
    return old_db


def test_old_database_gets_currency_column_and_numeric_budget(old_database):
    init_database()
    columns = _columns()
    assert columns["budget"] == "REAL"
    assert "currency" in columns


def test_old_database_budgets_are_split_into_amount_and_currency(old_database):
    init_database()
    assert [(_raw_row(i)["budget"], _raw_row(i)["currency"], _raw_row(i)["budget_type"])
            for i in ("OLD-1", "OLD-2", "OLD-3", "OLD-4", "OLD-5")] == [
        (12900000.0, "CZK", "real"),
        (134056.0, "EUR", "real"),
        (None, None, "null"),
        (None, None, "null"),
        (700000.0, None, "real"),
    ]


def test_old_database_keeps_the_rest_of_the_data(old_database):
    init_database()
    row = _raw_row("OLD-1")
    assert row["title"] == "Dodavka elektriny"
    assert row["ai_strategic_score"] == 4
    assert row["ai_analyzed"] == 1
    assert row["deadline"] == "2026-11-19"
    assert row["description"] == "Texto"


def test_migration_is_safe_to_repeat(old_database):
    init_database()
    init_database()
    assert _raw_row("OLD-1")["budget"] == 12900000.0
    assert _raw_row("OLD-1")["currency"] == "CZK"


def test_migrated_database_accepts_new_tenders(old_database):
    init_database()
    new, updated = insert_tenders([_tender("NEW-1", score=5, budget=1000.0, currency="EUR"),
                                   _tender("OLD-2", budget=200000.0, currency="EUR")])
    assert (new, updated) == (1, 1)
    assert _raw_row("NEW-1")["budget"] == 1000.0
    assert _raw_row("OLD-2")["budget"] == 200000.0


def test_failed_analysis_leaves_existing_row_untouched():
    """Si la IA falla en una licitacion ya guardada, esa fila queda exactamente como estaba."""
    insert_tenders([_tender("F9", deadline="2026-11-19", budget=500.0, currency="EUR",
                            description="Original")])
    before = _raw_row("F9")

    new, updated = insert_tenders([{
        **_tender("F9", deadline="2026-12-01", budget=900.0, currency="PLN",
                  description="Otra"),
        "ai_failed": True,
    }])

    assert (new, updated) == (0, 0)
    assert _raw_row("F9") == before


def test_failed_analysis_on_new_tender_is_saved_without_analysis():
    """Una licitacion nueva se guarda aunque la IA falle: se analizara en la proxima ejecucion."""
    new, updated = insert_tenders([{**_tender("F10"), "ai_failed": True}])
    assert (new, updated) == (1, 0)
    assert _raw_row("F10")["ai_analyzed"] == 0


def test_query_min_score_1_includes_unanalyzed():
    """El filtro por defecto del dashboard (1+) debe mostrar tambien las no analizadas."""
    insert_tenders([_tender("U1"), _tender("A1", score=3)])
    results = query_tenders(min_score=1)
    assert [r["id"] for r in results] == ["A1", "U1"]


def test_api_tenders_default_includes_unanalyzed():
    from fastapi.testclient import TestClient
    from radar.dashboard.app import app
    insert_tenders([_tender("U2"), _tender("A2", score=4)])
    response = TestClient(app).get("/api/tenders")
    assert response.status_code == 200
    assert {r["id"] for r in response.json()} == {"U2", "A2"}


def test_api_tenders_reports_total_when_truncated():
    """Si la tabla corta en limit, la API indica cuantas hay en total con esos filtros."""
    from fastapi.testclient import TestClient
    from radar.dashboard.app import app
    insert_tenders([_tender("L1"), _tender("L2", score=4), _tender("L3", score=5)])
    client = TestClient(app)

    response = client.get("/api/tenders", params={"limit": 2})
    assert len(response.json()) == 2
    assert response.headers["X-Total-Count"] == "3"

    filtered = client.get("/api/tenders", params={"limit": 2, "min_score": 5})
    assert filtered.headers["X-Total-Count"] == "1"


def test_get_analyzed_ids_returns_only_analyzed():
    from radar.processing.database import get_analyzed_ids
    insert_tenders([_tender("A1", score=3), _tender("U1")])
    assert get_analyzed_ids() == {"A1"}


def test_filter_options_lists_every_country_and_technology():
    """Las opciones de filtro salen de toda la tabla, no del resultado filtrado."""
    from radar.processing.database import filter_options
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
    from radar.dashboard.app import app
    insert_tenders([_tender("G1", country="Spain"), _tender("G2", country="Germany")])
    response = TestClient(app).get("/api/filters", params={"country": "Spain"})
    assert response.json()["countries"] == ["Germany", "Spain"]


# --- Tipo de aviso ---

def test_notice_type_is_stored():
    import radar.processing.database as db
    db.insert_tenders([{"id": "T1", "title": "x", "form_type": "competition",
                        "notice_type": "cn-standard", "contract_nature": "works"}])
    row = db.query_tenders()[0]
    assert (row["form_type"], row["notice_type"], row["contract_nature"]) == \
        ("competition", "cn-standard", "works")


def test_reinsert_backfills_notice_type():
    import radar.processing.database as db
    db.insert_tenders([{"id": "T1", "title": "x"}])
    db.insert_tenders([{"id": "T1", "title": "x", "form_type": "competition"}])
    assert db.query_tenders()[0]["form_type"] == "competition"


def test_old_database_gets_notice_type_columns(old_database):
    import radar.processing.database as db
    db.init_database()
    assert db.query_tenders()[0]["form_type"] is None


# --- Importe en euros ---

def test_budget_eur_is_stored():
    import radar.processing.database as db
    db.insert_tenders([{"id": "T1", "title": "x", "budget": 10.0, "currency": "CZK", "budget_eur": 0.41}])
    assert db.query_tenders()[0]["budget_eur"] == 0.41


def test_backfill_budget_eur_fills_only_missing_rows():
    import radar.processing.database as db
    db.insert_tenders([
        {"id": "T1", "title": "x", "budget": 24435.0, "currency": "CZK"},
        {"id": "T2", "title": "x", "budget": 10.0, "currency": "MDL"},
        {"id": "T3", "title": "x", "budget": 5.0, "currency": "EUR", "budget_eur": 5.0},
        {"id": "T4", "title": "x"},
    ])
    assert db.backfill_budget_eur({"CZK": 24.435, "EUR": 1.0}) == 1
    by_id = {r["id"]: r["budget_eur"] for r in db.query_tenders()}
    assert by_id == {"T1": 1000.0, "T2": None, "T3": 5.0, "T4": None}

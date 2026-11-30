"""
Tests de sql/consultas.sql: todas las consultas se ejecutan contra el esquema real
y las cifras clave salen bien con datos conocidos.
"""
from pathlib import Path

import pytest

import radar.processing.database as db

SQL_FILE = Path(__file__).resolve().parent.parent / "sql" / "consultas.sql"


def load_queries() -> list[str]:
    """Separa el archivo en consultas, sin las lineas de comentario."""
    lines = SQL_FILE.read_text(encoding="utf-8").splitlines()
    sql = "\n".join(line for line in lines if not line.strip().startswith("--"))
    return [query.strip() for query in sql.split(";") if query.strip()]


def _tender(tid, score=None, **extra):
    t = {
        "id": tid, "title": f"Tender {tid}", "category": "Electricity",
        "cpv_codes": [], "country": "Spain", "country_code": "ESP",
        "authority": "Ayuntamiento", "publication_date": "2026-11-01",
        "is_energy_relevant": True, "source": "TED", "fetched_at": "",
        "processed_at": "", "ai_analyzed": score is not None,
        "ai_analysis": {"technology": "Solar PV", "strategic_score": score,
                        "title_es": f"Licitacion {tid}"} if score is not None else None,
    }
    t.update(extra)
    return t


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """Cuatro licitaciones: 2 paises, 2 analizadas, 2 con plazo, 3 con presupuesto."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    db.init_database()
    db.insert_tenders([
        _tender("A", score=5, deadline="2099-01-01", budget=1000.0, currency="EUR"),
        _tender("B", score=2, deadline="2020-01-01", budget=3000.0, currency="EUR"),
        _tender("C", country="Poland", budget=500.0, currency="PLN"),
        _tender("D", country="Poland"),
    ])
    db.log_pipeline_run({"started_at": "2026-11-10T08:00:00", "status": "success",
                         "raw_count": 4, "clean_count": 4, "ai_analyzed_count": 2,
                         "elapsed_seconds": 60})
    connection = db.get_connection()
    yield connection
    connection.close()


def _run(conn, fragment):
    """Ejecuta la consulta del archivo que contiene ese texto."""
    matches = [q for q in load_queries() if fragment in q]
    assert len(matches) == 1, f"{len(matches)} consultas contienen {fragment!r}"
    return [dict(row) for row in conn.execute(matches[0])]


def test_file_has_several_queries():
    assert len(load_queries()) >= 8


def test_queries_only_read():
    for query in load_queries():
        assert query.upper().startswith(("SELECT", "WITH")), query[:60]


def test_every_query_runs_on_the_real_schema(conn):
    for query in load_queries():
        conn.execute(query).fetchall()


def test_every_query_runs_on_an_empty_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "empty.db")
    db.init_database()
    empty = db.get_connection()
    for query in load_queries():
        empty.execute(query).fetchall()
    empty.close()


def test_data_quality_summary(conn):
    assert _run(conn, "pct_con_plazo") == [{
        "licitaciones": 4,
        "analizadas_ia": 2,
        "paises": 2,
        "pct_con_plazo": 50.0,
        "pct_con_presupuesto": 75.0,
    }]


def test_budget_is_never_added_across_currencies(conn):
    rows = _run(conn, "GROUP BY currency")
    assert [(r["moneda"], r["licitaciones"], r["total"]) for r in rows] == [
        ("EUR", 2, 4000.0),
        ("PLN", 1, 500.0),
    ]


def test_open_opportunities_exclude_expired_and_low_scores(conn):
    rows = _run(conn, "dias_restantes")
    assert [r["id"] for r in rows] == ["A"]
    assert rows[0]["dias_restantes"] > 0


def test_best_tender_per_country_uses_only_analyzed(conn):
    rows = _run(conn, "ROW_NUMBER()")
    assert [(r["pais"], r["score"]) for r in rows] == [("Spain", 5)]

# --- Consultas sobre los hechos extraidos por IA ---

def _extraction(tender_id, technology, scope="build"):
    return {"tender_id": tender_id, "prompt_version": "v1", "model": "m",
            "technology": technology, "scope": scope, "capacity_kw": None,
            "title_es": "t", "title_en": "", "title_ca": "",
            "summary_es": "s", "summary_en": "", "summary_ca": "", "extracted_at": "x"}


@pytest.fixture
def open_tenders(conn):
    """E y F abiertas, G vencida, H adjudicada. Todas con extraccion menos F."""
    db.insert_tenders([
        _tender("E", form_type="competition", deadline="2099-01-01"),
        _tender("F", form_type="competition", deadline="2099-01-01"),
        _tender("G", form_type="competition", deadline="2020-01-01"),
        _tender("H", form_type="result"),
    ])
    db.save_extractions([
        _extraction("E", "solar_pv"), _extraction("G", "wind"), _extraction("H", "wind"),
    ])
    return conn


def test_open_tenders_by_technology_and_scope(open_tenders):
    rows = _run(open_tenders, "licitaciones_abiertas")
    assert [(r["tecnologia"], r["alcance"], r["licitaciones_abiertas"]) for r in rows] == [
        ("solar_pv", "build", 1),
    ]


def test_extraction_coverage_counts_only_open_tenders(open_tenders):
    assert _run(open_tenders, "pct_cobertura") == [
        {"abiertas": 2, "con_extraccion": 1, "pct_cobertura": 50.0},
    ]

"""
Tests del orquestador: estado final de la ejecucion y licitaciones ya analizadas.
No llaman a TED ni a Groq.
"""
import pytest
import radar.pipeline as rp
import radar.pipeline_lock as lock_module
import radar.processing.database as db


RAW_TENDERS = [
    {"id": "T1", "title": "Electricity supply", "cpv_codes": ["09310000"], "country": "ESP"},
    {"id": "T2", "title": "Solar plant", "cpv_codes": ["09330000"], "country": "DEU"},
]


class FakeFetcher:
    errors = []

    def __init__(self, **kwargs):
        pass

    def fetch(self):
        return [dict(t) for t in RAW_TENDERS]


@pytest.fixture(autouse=True)
def isolated_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_pipeline.db")
    monkeypatch.setattr(rp, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(rp, "PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr(rp, "TedFetcher", FakeFetcher)
    monkeypatch.setattr(lock_module, "LOCK_FILE", tmp_path / "pipeline.lock")


def fake_analysis(failed_ids=(), seen=None):
    """analyze_batch simulado: falla en failed_ids y anota los skip_ids recibidos."""
    def analyze_batch(tenders, max_items, skip_ids=frozenset()):
        if seen is not None:
            seen.update(skip_ids)
        results = []
        for t in tenders:
            if t["id"] in skip_ids:
                results.append({**t, "ai_analysis": None, "ai_analyzed": False})
            elif t["id"] in failed_ids:
                results.append({**t, "ai_analysis": None, "ai_analyzed": False,
                                "ai_failed": True})
            else:
                results.append({**t, "ai_analysis": {"strategic_score": 3},
                                "ai_analyzed": True})
        return results
    return analyze_batch


def test_status_success_when_every_analysis_succeeds(monkeypatch):
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis())
    stats = rp.run_pipeline()
    assert stats["status"] == "success"
    assert stats["errors"] == []


def test_status_partial_when_some_analysis_fails(monkeypatch):
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis(failed_ids={"T2"}))
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert stats["errors"]


def test_status_failed_when_database_write_fails(monkeypatch):
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis())

    def broken_insert(tenders):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(rp, "insert_tenders", broken_insert)
    stats = rp.run_pipeline()
    assert stats["status"] == "failed"


def test_run_is_logged_with_status_and_errors(monkeypatch):
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis(failed_ids={"T2"}))
    rp.run_pipeline()
    conn = db.get_connection()
    row = conn.execute("SELECT status, notes FROM pipeline_runs").fetchone()
    conn.close()
    assert row["status"] == "partial"
    assert "IA" in row["notes"]


def test_already_analyzed_ids_are_skipped(monkeypatch):
    db.init_database()
    db.insert_tenders([{**RAW_TENDERS[0], "ai_analyzed": True,
                        "ai_analysis": {"strategic_score": 5}}])
    seen = set()
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis(seen=seen))

    rp.run_pipeline()

    assert seen == {"T1"}


def test_run_is_skipped_while_another_run_holds_the_lock(monkeypatch):
    """Una segunda ejecucion no descarga ni gasta cuota de Groq: se cancela al momento."""
    fetch_calls = []

    class CountingFetcher(FakeFetcher):
        def fetch(self):
            fetch_calls.append(1)
            return super().fetch()

    monkeypatch.setattr(rp, "TedFetcher", CountingFetcher)
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis())

    with lock_module.pipeline_lock():
        stats = rp.run_pipeline()

    assert stats["status"] == "skipped"
    assert fetch_calls == []


def test_status_partial_when_a_ted_page_fails(monkeypatch):
    class FlakyFetcher(FakeFetcher):
        errors = ["Pagina 2: sin respuesta de TED"]
    monkeypatch.setattr(rp, "TedFetcher", FlakyFetcher)
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis())
    stats = rp.run_pipeline()
    assert stats["status"] == "partial"
    assert "Pagina 2: sin respuesta de TED" in stats["errors"]


def test_status_failed_and_nothing_saved_when_download_is_garbage(monkeypatch):
    class GarbageFetcher(FakeFetcher):
        def fetch(self):
            return [{"id": f"T{i}", "title": "", "cpv_codes": []} for i in range(4)]
    monkeypatch.setattr(rp, "TedFetcher", GarbageFetcher)
    monkeypatch.setattr(rp, "analyze_batch", fake_analysis())
    stats = rp.run_pipeline()
    assert stats["status"] == "failed"
    assert db.count_tenders() == 0

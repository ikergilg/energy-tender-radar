"""
Tests de la tarea diaria que publica la demo (.github/workflows/demo.yml).

No ejecutan GitHub Actions: leen el archivo y comprueban las reglas que
protegen la clave y la web publicada.
"""
from pathlib import Path

WORKFLOW = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "demo.yml").read_text(
    encoding="utf-8")
# La parte de "on:" hasta la siguiente clave de primer nivel
TRIGGERS = WORKFLOW.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]


def test_runs_daily_and_by_hand():
    assert "schedule:" in TRIGGERS and "cron:" in TRIGGERS
    assert "workflow_dispatch:" in TRIGGERS


def test_never_runs_on_pull_requests_or_pushes():
    # Un pull request de un desconocido no debe poder ejecutar codigo con la clave de Groq
    assert "pull_request" not in WORKFLOW
    assert "push:" not in TRIGGERS


def test_the_groq_key_is_a_secret():
    assert "GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}" in WORKFLOW
    assert "gsk_" not in WORKFLOW


def test_does_not_run_while_the_repository_is_private():
    assert "if: ${{ !github.event.repository.private }}" in WORKFLOW


def test_state_comes_from_the_published_branch_or_the_bundled_demo():
    assert "FETCH_HEAD:state/snapshot.json" in WORKFLOW
    assert "radar/demo_data.json" in WORKFLOW
    assert "radar restore --from" in WORKFLOW


def test_site_is_exported_after_the_pipeline_and_carries_the_state():
    run, site, snapshot, push = (WORKFLOW.index(step) for step in (
        "run: radar run", "radar site --out site", "radar snapshot --out site/state/snapshot.json",
        "git push --force"))
    assert run < site < snapshot < push


def test_the_published_branch_is_replaced_not_grown():
    # Un commit nuevo sin historia cada dia: la rama no acumula datos
    assert "git init" in WORKFLOW and "git push --force" in WORKFLOW
    assert "gh-pages" in WORKFLOW


def test_a_failed_pipeline_stops_the_job():
    # Ningun paso ignora los errores: si radar run falla, no se publica una web vacia
    assert "continue-on-error" not in WORKFLOW and "|| true" not in WORKFLOW


def test_the_state_carries_the_pending_placsp_tenders():
    # PLACSP se descarga por fechas: sin esto, lo que la IA no extrae hoy se pierde manana
    assert "radar snapshot --out site/state/snapshot.json --with-pending" in WORKFLOW

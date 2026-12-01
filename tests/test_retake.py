"""
Tests de repetir el examen con otro prompt: las mismas licitaciones, con las
respuestas nuevas de la IA. No llaman a la IA: usan un extractor de mentira.
"""
import json

import pytest

import radar.cli as cli
from radar.evaluation.evaluate import LabelError, evaluate
from radar.evaluation.sample import SAMPLE_FILE, SHEET_FILE, new_exam, retake
from radar.scoring.profiles import parse_profile

EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"], "exclude_scopes": ["commodity"],
    "countries": {"home": ["Spain"], "secondary": ["Portugal"]},
})


def tender(tender_id, technology="fuels", scope="commodity", **changes):
    base = {"id": tender_id, "title": f"titulo {tender_id}", "description": "texto de TED", "country": "Spain",
            "authority": "Ayto", "deadline": "2026-12-31", "budget_eur": 1000.0, "cpv_codes": ["09134200"],
            "contract_nature": "supplies", "link": f"https://ted/{tender_id}", "stratum": "random",
            "weight": 2.5, "ai": {"technology": technology, "scope": scope}}
    return {**base, **changes}


def old_exam():
    return {"sample_date": "2026-11-30", "profile": "epc", "seed": 7, "prompt_version": "v1",
            "population": 10, "tenders": [tender("A"), tender("B", stratum="candidate", weight=1)]}


def answer(technology="solar_pv", scope="build"):
    """Lo que devuelve la extraccion real: los dos hechos y mas campos."""
    return {"technology": technology, "scope": scope, "capacity_kw": None, "title_es": "t", "summary_es": "r"}


# --- Examen nuevo a partir de uno anterior ---

def test_new_exam_keeps_the_tenders_and_drops_the_old_answers():
    source = old_exam()
    exam = new_exam(source, prompt_version="v2", model="modelo-x")
    assert (exam["prompt_version"], exam["model"]) == ("v2", "modelo-x")
    assert {key: exam[key] for key in ("sample_date", "profile", "seed", "population")} == \
           {"sample_date": "2026-11-30", "profile": "epc", "seed": 7, "population": 10}
    assert [(t["id"], t["stratum"], t["weight"], t["ai"]) for t in exam["tenders"]] == \
           [("A", "random", 2.5, None), ("B", "candidate", 1, None)]
    assert source["tenders"][0]["ai"] == {"technology": "fuels", "scope": "commodity"}   # el original no cambia


# --- Pedir las respuestas ---

def test_retake_stores_only_the_two_facts():
    exam = new_exam(old_exam(), "v2", "m")
    assert retake(exam, lambda tender: answer()) == 0
    assert [t["ai"] for t in exam["tenders"]] == [{"technology": "solar_pv", "scope": "build"}] * 2


def test_retake_does_not_ask_again_for_what_is_already_answered():
    # Reanudar: si la cuota se acabo a medias, la segunda vez solo se pide lo que falta
    exam = new_exam(old_exam(), "v2", "m")
    exam["tenders"][0]["ai"] = {"technology": "wind", "scope": "build"}
    asked = []
    retake(exam, lambda tender: asked.append(tender["id"]) or answer())
    assert asked == ["B"]
    assert exam["tenders"][0]["ai"] == {"technology": "wind", "scope": "build"}


def test_retake_reports_each_answer_as_it_arrives():
    # Cada respuesta gasta cuota: quien llama la guarda al momento
    exam = new_exam(old_exam(), "v2", "m")
    seen = []
    retake(exam, lambda tender: answer(), on_answer=lambda: seen.append(
        sum(1 for t in exam["tenders"] if t["ai"])))
    assert seen == [1, 2]


def test_a_failed_extraction_stays_without_answer_and_is_counted():
    exam = new_exam(old_exam(), "v2", "m")
    assert retake(exam, lambda tender: None if tender["id"] == "A" else answer()) == 1
    assert [t["ai"] for t in exam["tenders"]] == [None, {"technology": "solar_pv", "scope": "build"}]


def test_the_ai_gets_the_same_data_as_in_the_pipeline():
    # En la base, los CPV son un texto JSON. La muestra los guarda como lista.
    exam = new_exam(old_exam(), "v2", "m")
    received = []
    retake(exam, lambda tender: received.append(tender) or answer())
    first = received[0]
    assert first["cpv_codes"] == '["09134200"]'
    assert (first["title"], first["description"], first["country"], first["authority"],
            first["contract_nature"]) == ("titulo A", "texto de TED", "Spain", "Ayto", "supplies")


def test_evaluate_refuses_an_exam_with_missing_answers():
    exam = new_exam(old_exam(), "v2", "m")
    labels = {"A": {"technology": "fuels", "scope": "commodity", "fit": False}}
    with pytest.raises(LabelError, match="2 licitaciones sin respuesta de la IA"):
        evaluate(exam, labels, {"epc": EPC})


# --- La orden ---

@pytest.fixture
def folders(tmp_path, monkeypatch):
    source, target = tmp_path / "v1", tmp_path / "v2"
    source.mkdir()
    (source / SAMPLE_FILE).write_text(json.dumps(old_exam()), encoding="utf-8")
    (source / SHEET_FILE).write_text("id;tecnologia;alcance;encaja;notas\nA;fuels;commodity;no;\n", encoding="utf-8")
    monkeypatch.setattr(cli, "PROMPT_VERSION", "v2")
    monkeypatch.setattr(cli, "GROQ_MODEL", "modelo-x")
    return source, target


def run_retake(source, target):
    return cli.main(["retake", "--from", str(source), "--dir", str(target)])


def test_retake_command_writes_the_new_exam_and_copies_the_sheet(folders, monkeypatch, capsys):
    source, target = folders
    monkeypatch.setattr(cli, "make_extractor", lambda: lambda tender: answer())
    assert run_retake(source, target) == 0
    exam = json.loads((target / SAMPLE_FILE).read_text(encoding="utf-8"))
    assert (exam["prompt_version"], exam["model"]) == ("v2", "modelo-x")
    assert all(t["ai"] == {"technology": "solar_pv", "scope": "build"} for t in exam["tenders"])
    assert (target / SHEET_FILE).read_text(encoding="utf-8") == (source / SHEET_FILE).read_text(encoding="utf-8")
    assert "2 de 2" in capsys.readouterr().out


def test_retake_command_keeps_a_sheet_that_already_exists(folders, monkeypatch):
    source, target = folders
    target.mkdir()
    (target / SHEET_FILE).write_text("hoja corregida a mano", encoding="utf-8")
    monkeypatch.setattr(cli, "make_extractor", lambda: lambda tender: answer())
    run_retake(source, target)
    assert (target / SHEET_FILE).read_text(encoding="utf-8") == "hoja corregida a mano"


def test_retake_command_resumes_and_saves_what_it_got_when_the_quota_ends(folders, monkeypatch, capsys):
    source, target = folders

    def quota_ends_at_b(tender):
        if tender["id"] == "B":
            raise cli.DailyQuotaExceeded("per day")
        return answer()

    monkeypatch.setattr(cli, "make_extractor", lambda: quota_ends_at_b)
    assert run_retake(source, target) == 1
    saved = json.loads((target / SAMPLE_FILE).read_text(encoding="utf-8"))
    assert [t["ai"] is not None for t in saved["tenders"]] == [True, False]
    assert "1 de 2" in capsys.readouterr().out

    asked = []
    monkeypatch.setattr(cli, "make_extractor", lambda: lambda tender: asked.append(tender["id"]) or answer())
    assert run_retake(source, target) == 0
    assert asked == ["B"]


def test_retake_command_starts_again_if_the_saved_exam_is_of_another_prompt(folders, monkeypatch):
    source, target = folders
    target.mkdir()
    stale = new_exam(old_exam(), "v-anterior", "m")
    stale["tenders"][0]["ai"] = {"technology": "wind", "scope": "build"}
    (target / SAMPLE_FILE).write_text(json.dumps(stale), encoding="utf-8")
    asked = []
    monkeypatch.setattr(cli, "make_extractor", lambda: lambda tender: asked.append(tender["id"]) or answer())
    run_retake(source, target)
    assert asked == ["A", "B"]


def test_retake_command_without_a_source_exam(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        run_retake(tmp_path / "nada", tmp_path / "v2")
    assert error.value.code == 2 and "no hay examen" in capsys.readouterr().err

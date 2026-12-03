"""
Tests de la muestra para evaluar: que licitaciones entran, con que peso, y que
la hoja que rellena una persona no ensena las respuestas del sistema.
"""
import csv
import json

import pytest

import radar.processing.database as db
from radar.ai_layer.extractor import PROMPT_VERSION
from radar.evaluation.sample import SHEET_COLUMNS, build_sample, write_sample
from radar.scoring.profiles import parse_profile

TODAY = "2026-11-30"
COUNTRIES = ("Spain", "Portugal")
EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"], "exclude_scopes": ["commodity"],
    "countries": {"home": ["Spain"], "secondary": ["Portugal"]},
})


def tender(tender_id, **changes):
    base = {"id": tender_id, "title": f"orig {tender_id}", "country": "Spain", "form_type": "competition",
            "deadline": "2026-12-31", "publication_date": "2026-11-20", "link": f"https://ted/{tender_id}",
            "budget": 1000.0, "currency": "EUR", "budget_eur": 1000.0, "authority": "Ayto",
            "contract_nature": "supplies", "cpv_codes": ["09134200"], "description": "texto de TED"}
    return {**base, **changes}


def extraction(tender_id, technology="fuels", scope="commodity"):
    return {"tender_id": tender_id, "prompt_version": PROMPT_VERSION, "model": "m", "technology": technology,
            "scope": scope, "capacity_kw": None, "title_es": f"TITULO-IA {tender_id}", "title_en": "",
            "title_ca": "", "summary_es": "RESUMEN-IA", "summary_en": "", "summary_ca": "",
            "extracted_at": "x"}


def solar(tender_id, **changes):
    return tender(tender_id, contract_nature="works", cpv_codes=["45261215"], **changes)


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init_database()


@pytest.fixture
def two_solar_ten_diesel():
    """S1 y S2 son obra fotovoltaica; D00 a D09 son compra de gasoleo."""
    diesel = [f"D{i:02d}" for i in range(10)]
    db.insert_tenders([solar("S1"), solar("S2")] + [tender(d) for d in diesel])
    db.save_extractions([extraction("S1", "solar_pv", "build"), extraction("S2", "solar_pv", "build")]
                        + [extraction(d) for d in diesel])


def by_id(sample):
    return {t["id"]: t for t in sample["tenders"]}


def sample_of(n=5, seed=1):
    return build_sample(EPC, COUNTRIES, n=n, seed=seed, today=TODAY)


def test_every_candidate_is_in_the_sample(two_solar_ten_diesel):
    tenders = by_id(sample_of())
    for tender_id in ("S1", "S2"):
        assert (tenders[tender_id]["stratum"], tenders[tender_id]["weight"]) == ("candidate", 1)


def test_the_rest_is_sampled_with_a_weight(two_solar_ten_diesel):
    sample = sample_of()
    rest = [t for t in sample["tenders"] if t["stratum"] == "random"]
    assert len(rest) == 3 and len(sample["tenders"]) == 5
    assert all(t["weight"] == pytest.approx(10 / 3) for t in rest)
    assert sample["population"] == 12


def test_sample_records_how_it_was_made(two_solar_ten_diesel):
    sample = sample_of(seed=7)
    assert (sample["sample_date"], sample["profile"], sample["seed"], sample["prompt_version"]) == \
        (TODAY, "epc", 7, PROMPT_VERSION)
    assert [t["id"] for t in sample["tenders"]] == sorted(t["id"] for t in sample["tenders"])
    s1 = by_id(sample)["S1"]
    assert s1["ai"] == {"technology": "solar_pv", "scope": "build"}
    assert s1["cpv_codes"] == ["45261215"] and s1["link"] == "https://ted/S1"
    assert s1["description"] == "texto de TED" and s1["contract_nature"] == "works"


def test_cpv_candidates_count_even_if_the_ai_disagrees():
    db.insert_tenders([solar("S1")])
    db.save_extractions([extraction("S1", "fuels", "commodity")])
    assert by_id(sample_of())["S1"]["stratum"] == "candidate"


def test_same_seed_gives_the_same_sample(two_solar_ten_diesel):
    assert sample_of(seed=3) == sample_of(seed=3)


def test_another_seed_changes_it(two_solar_ten_diesel):
    picks = {tuple(t["id"] for t in sample_of(seed=seed)["tenders"]) for seed in range(8)}
    assert len(picks) > 1


def test_excluded_tenders():
    db.insert_tenders([tender("IN"), tender("ABROAD", country="Poland"), tender("NOFACTS"),
                       tender("EXPIRED", deadline="2026-11-29"), tender("AWARDED", form_type="result")])
    db.save_extractions([extraction(t) for t in ("IN", "ABROAD", "EXPIRED", "AWARDED")])
    sample = sample_of()
    assert [t["id"] for t in sample["tenders"]] == ["IN"]
    assert sample["population"] == 1


def test_small_population_is_taken_whole(two_solar_ten_diesel):
    sample = sample_of(n=50)
    assert len(sample["tenders"]) == 12
    assert all(t["weight"] == 1 for t in sample["tenders"])


def test_more_candidates_than_the_size_are_all_kept():
    db.insert_tenders([solar(f"S{i}") for i in range(4)] + [tender("D")])
    db.save_extractions([extraction(f"S{i}", "solar_pv", "build") for i in range(4)] + [extraction("D")])
    assert [t["id"] for t in sample_of(n=2)["tenders"]] == ["S0", "S1", "S2", "S3"]


# --- Archivos ---

def read_sheet(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, delimiter=";"))


def test_sheet_hides_the_system_answers(two_solar_ten_diesel, tmp_path):
    sample_path, sheet_path = write_sample(sample_of(), tmp_path / "evaluation")
    rows = read_sheet(sheet_path)
    assert tuple(rows[0]) == SHEET_COLUMNS
    assert [row["id"] for row in rows] == [t["id"] for t in sample_of()["tenders"]]
    for row in rows:
        assert (row["tecnologia"], row["alcance"], row["encaja"], row["notas"]) == ("", "", "", "")
    text = sheet_path.read_text(encoding="utf-8-sig")
    for leak in ("TITULO-IA", "RESUMEN-IA", "solar_pv", "commodity", "candidate"):
        assert leak not in text
    first = rows[0]
    assert first["titulo"].startswith("orig ") and first["descripcion"] == "texto de TED"
    assert first["enlace"].startswith("https://ted/") and first["pais"] == "Spain"
    assert json.loads(sample_path.read_text(encoding="utf-8")) == sample_of()


def test_sheet_opens_in_excel(two_solar_ten_diesel, tmp_path):
    _, sheet_path = write_sample(sample_of(), tmp_path)
    raw = sheet_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")               # con BOM, Excel lee los acentos
    assert raw.split(b"\r\n")[0].count(b";") == len(SHEET_COLUMNS) - 1


def test_long_descriptions_are_cut_in_the_sheet_only(tmp_path):
    db.insert_tenders([tender("L", description="x" * 5000)])
    db.save_extractions([extraction("L")])
    sample = sample_of()
    _, sheet_path = write_sample(sample, tmp_path)
    assert len(read_sheet(sheet_path)[0]["descripcion"]) == 1500
    assert len(sample["tenders"][0]["description"]) == 5000


def test_labels_are_never_overwritten_by_accident(two_solar_ten_diesel, tmp_path):
    _, sheet_path = write_sample(sample_of(), tmp_path)
    sheet_path.write_text("trabajo de una hora", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_sample(sample_of(), tmp_path)
    assert sheet_path.read_text(encoding="utf-8") == "trabajo de una hora"
    write_sample(sample_of(), tmp_path, force=True)
    assert len(read_sheet(sheet_path)) == 5


# --- Que es una candidata ---

def test_profile_technology_is_a_candidate_even_if_discarded():
    # Compra de energia solar: el score la descarta por alcance, pero la tecnologia es la del perfil
    db.insert_tenders([tender("T")])
    db.save_extractions([extraction("T", "solar_pv", "commodity")])
    assert by_id(sample_of())["T"]["stratum"] == "candidate"


def test_review_without_the_profile_technology_is_not_a_candidate():
    # Obra que no es fotovoltaica: 65 puntos, "revisar". Hay muchas: van al estrato al azar
    db.insert_tenders([tender("R", contract_nature="works", cpv_codes=["45210000"])])
    db.save_extractions([extraction("R", "other", "build")])
    assert by_id(sample_of())["R"]["stratum"] == "random"


def test_population_ignores_extractions_of_an_older_prompt(two_solar_ten_diesel):
    # Un examen mide una version del prompt: una respuesta de otra version no entra
    db.insert_tenders([solar("OLD")])
    db.save_extractions([{**extraction("OLD", "solar_pv", "build"), "prompt_version": "v-anterior"}])
    sample = sample_of(n=20)
    assert "OLD" not in by_id(sample) and sample["population"] == 12


# --- Un examen nuevo: otras licitaciones, y de que fuente viene cada una ---

def test_excluded_ids_stay_out_of_the_sample_and_of_the_population(two_solar_ten_diesel):
    # Un examen nuevo no repite las licitaciones de uno anterior: el prompt ya se ajusto con ellas
    sample = build_sample(EPC, COUNTRIES, n=5, seed=1, today=TODAY, exclude=("S1", "D00", "D01", "NO-EXISTE"))
    ids = set(by_id(sample))
    assert not ids & {"S1", "D00", "D01"} and "S2" in ids
    assert sample["population"] == 9
    assert sample["excluded"] == 3          # las que estaban en la poblacion; "NO-EXISTE" no cuenta


def test_sample_without_exclusions_says_zero(two_solar_ten_diesel):
    assert sample_of()["excluded"] == 0


def test_sample_keeps_the_data_source_of_each_tender():
    db.insert_tenders([tender("T1", source="TED-Europa"), tender("P1", source="PLACSP")])
    db.save_extractions([extraction("T1"), extraction("P1")])
    tenders = by_id(sample_of())
    assert (tenders["T1"]["source"], tenders["P1"]["source"]) == ("TED-Europa", "PLACSP")

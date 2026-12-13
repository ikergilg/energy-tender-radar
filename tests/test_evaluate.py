"""
Tests de la evaluacion: leer la hoja que rellena una persona, comparar con el
sistema y con la regla CPV, y escribir el informe.
"""
import pytest

from radar.evaluation.evaluate import (
    LabelError, accuracy, evaluate, fit_metrics, read_labels, render_markdown,
)
from radar.scoring.profiles import parse_profile

EPC = parse_profile("epc", {
    "name": "EPC", "technologies": ["solar_pv"], "scopes": ["build"], "exclude_scopes": ["commodity"],
    "countries": {"home": ["Spain"], "secondary": []},
})
PROFILES = {"epc": EPC}

HEADER = "id;pais;organismo;titulo;descripcion;importe_eur;plazo;enlace;tecnologia;alcance;encaja;notas"


def sheet(tmp_path, *rows, header=HEADER, encoding="utf-8-sig"):
    """Escribe una hoja. Cada fila es (id, tecnologia, alcance, encaja) o una linea de texto ya hecha."""
    separator = ";" if ";" in header else ","
    lines = [header]
    for row in rows:
        if isinstance(row, str):
            lines.append(row)
        else:
            tender_id, technology, scope, fit = row
            lines.append(separator.join([tender_id, "Spain", "Ayto", "titulo", "texto", "1000",
                                         "2026-12-31", "https://ted", technology, scope, fit, ""]))
    path = tmp_path / "etiquetas.csv"
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode(encoding))
    return path


# --- Lectura de la hoja ---

def test_reads_semicolons(tmp_path):
    labels = read_labels(sheet(tmp_path, ("A", "solar_pv", "build", "si"), ("B", "fuels", "commodity", "no")))
    assert labels == {
        "A": {"technology": "solar_pv", "scope": "build", "fit": True},
        "B": {"technology": "fuels", "scope": "commodity", "fit": False},
    }


def test_reads_commas(tmp_path):
    path = sheet(tmp_path, ("A", "wind", "equipment", "no"), header=HEADER.replace(";", ","))
    assert read_labels(path) == {"A": {"technology": "wind", "scope": "equipment", "fit": False}}


def test_reads_windows_1252(tmp_path):
    # Excel en espanol guarda asi un CSV normal: sin BOM y con la ene en un solo byte
    line = "A;Spain;Ayto;titulo;texto;1000;2026-12-31;https://ted;heat;maintenance;sí;caldera de leña"
    assert read_labels(sheet(tmp_path, line, encoding="cp1252"))["A"]["fit"] is True


def test_values_ignore_case_and_spaces(tmp_path):
    labels = read_labels(sheet(tmp_path, ("A", " Solar_PV ", "BUILD", " Si ")))
    assert labels["A"] == {"technology": "solar_pv", "scope": "build", "fit": True}


@pytest.mark.parametrize("text, expected", [
    ("sí", True), ("si", True), ("s", True), ("yes", True), ("y", True), ("1", True), ("x", True),
    ("no", False), ("n", False), ("0", False),
])
def test_yes_and_no_spellings(tmp_path, text, expected):
    assert read_labels(sheet(tmp_path, ("A", "wind", "build", text)))["A"]["fit"] is expected


def test_blank_rows_are_skipped(tmp_path):
    labels = read_labels(sheet(tmp_path, ("A", "wind", "build", "no"), ("B", "", "", ""), ("C", " ", "", "")))
    assert list(labels) == ["A"]


def test_partial_row_keeps_what_it_has(tmp_path):
    labels = read_labels(sheet(tmp_path, ("A", "wind", "", "")))
    assert labels["A"] == {"technology": "wind", "scope": None, "fit": None}


def test_wrong_values_are_reported_together(tmp_path):
    path = sheet(tmp_path, ("A", "solar", "build", "si"), ("B", "wind", "obra", "quizas"), ("C", "wind", "build", "no"))
    with pytest.raises(LabelError) as error:
        read_labels(path)
    message = str(error.value)
    assert "A" in message and "'solar'" in message and "solar_pv" in message
    assert "'obra'" in message and "consulting" in message
    assert "'quizas'" in message
    assert "C:" not in message


def test_missing_column_is_reported(tmp_path):
    with pytest.raises(LabelError, match="alcance"):
        read_labels(sheet(tmp_path, "A;wind;no", header="id;tecnologia;encaja"))


# --- Metricas ---

def test_accuracy_uses_weights():
    assert accuracy([("a", "a", 1), ("a", "b", 3)]) == {"n": 2, "correct": 1, "accuracy": 0.25}


def test_accuracy_without_rows_is_none():
    assert accuracy([]) == {"n": 0, "correct": 0, "accuracy": None}


def test_fit_metrics_counts_and_weights():
    metrics = fit_metrics([(True, True, 1), (True, False, 1), (False, True, 4), (False, False, 4)])
    assert (metrics["tp"], metrics["fp"], metrics["fn"], metrics["tn"]) == (1, 1, 1, 1)
    assert metrics["precision"] == pytest.approx(0.5)
    assert metrics["recall"] == pytest.approx(0.2)


def test_no_positives_gives_none():
    metrics = fit_metrics([(False, False, 1), (False, False, 2)])
    assert (metrics["precision"], metrics["recall"], metrics["tn"]) == (None, None, 2)


# --- Conjunto ---

def sample_tender(tender_id, cpv, nature, ai_technology, ai_scope, weight):
    return {"id": tender_id, "title": "t", "description": "d", "country": "Spain", "authority": "Ayto",
            "deadline": "2026-12-31", "budget_eur": 1000.0, "cpv_codes": [cpv], "contract_nature": nature,
            "link": "https://ted", "stratum": "candidate" if weight == 1 else "random", "weight": weight,
            "ai": {"technology": ai_technology, "scope": ai_scope}}


SAMPLE = {
    "sample_date": "2026-11-30", "profile": "epc", "seed": 1, "prompt_version": "v1", "population": 10,
    "tenders": [
        # A: todos aciertan. Obra fotovoltaica.
        sample_tender("A", "45261215", "works", "solar_pv", "build", 1),
        # B: la IA ve obra fotovoltaica donde hay compra de electricidad. El CPV acierta.
        sample_tender("B", "09310000", "supplies", "solar_pv", "build", 1),
        # C: obra fotovoltaica con un CPV de gasoleo. IA y CPV fallan. Pesa 4.
        sample_tender("C", "09134200", "supplies", "fuels", "commodity", 4),
        # D: material que no es de energia. Todos aciertan. Pesa 4. Score 40: "revisar".
        sample_tender("D", "34300000", "supplies", "other", "equipment", 4),
    ],
}
LABELS = {
    "A": {"technology": "solar_pv", "scope": "build", "fit": True},
    "B": {"technology": "electricity_supply", "scope": "commodity", "fit": False},
    "C": {"technology": "solar_pv", "scope": "build", "fit": True},
    "D": {"technology": "other", "scope": "equipment", "fit": False},
}


def counts(metrics):
    return (metrics["tp"], metrics["fp"], metrics["fn"], metrics["tn"])


def test_evaluate_end_to_end():
    results = evaluate(SAMPLE, LABELS, PROFILES)

    assert results["sample"] == {"size": 4, "labelled": 4, "population": 10,
                                 "date": "2026-11-30", "profile": "epc"}

    fields = results["fields"]
    assert fields["technology"]["ai"] == {"n": 4, "correct": 2, "accuracy": pytest.approx(0.5)}
    assert fields["technology"]["cpv"] == {"n": 4, "correct": 3, "accuracy": pytest.approx(0.6)}
    assert fields["scope"]["ai"] == {"n": 4, "correct": 2, "accuracy": pytest.approx(0.5)}
    assert fields["scope"]["cpv"] == {"n": 4, "correct": 3, "accuracy": pytest.approx(0.6)}

    assert results["mistakes"] == [
        {"id": "B", "field": "technology", "human": "electricity_supply", "ai": "solar_pv"},
        {"id": "B", "field": "scope", "human": "commodity", "ai": "build"},
        {"id": "C", "field": "technology", "human": "solar_pv", "ai": "fuels"},
        {"id": "C", "field": "scope", "human": "build", "ai": "commodity"},
    ]

    human = results["human_fit"]
    assert counts(human["ai"]["fit"]) == (1, 1, 1, 1)
    assert human["ai"]["fit"]["precision"] == pytest.approx(0.5)
    assert human["ai"]["fit"]["recall"] == pytest.approx(0.2)
    assert counts(human["cpv"]["fit"]) == (1, 0, 1, 2)
    assert human["cpv"]["fit"]["precision"] == pytest.approx(1.0)
    # Con "encaja o revisar", D (score 40) pasa a ser una falsa alarma que pesa 4
    assert counts(human["ai"]["fit_or_review"]) == (1, 2, 1, 0)
    assert human["ai"]["fit_or_review"]["precision"] == pytest.approx(1 / 6)

    # Referencia: la etiqueta que da el score con los hechos de la persona
    facts = results["facts_fit"]["epc"]
    assert counts(facts["ai"]) == (1, 1, 1, 1)
    assert counts(facts["cpv"]) == (1, 0, 1, 2)


def test_unlabelled_tenders_are_counted_not_scored():
    labels = {key: LABELS[key] for key in ("A", "B", "C")}
    results = evaluate(SAMPLE, labels, PROFILES)
    assert results["sample"]["labelled"] == 3 and results["sample"]["size"] == 4
    assert results["fields"]["technology"]["ai"]["n"] == 3


def test_each_measure_uses_the_rows_that_have_its_data():
    labels = {**LABELS, "C": {"technology": "solar_pv", "scope": None, "fit": None}}
    results = evaluate(SAMPLE, labels, PROFILES)
    assert results["fields"]["technology"]["ai"]["n"] == 4
    assert results["fields"]["scope"]["ai"]["n"] == 3
    assert sum(counts(results["human_fit"]["ai"]["fit"])) == 3
    assert sum(counts(results["facts_fit"]["epc"]["ai"])) == 3


def test_id_outside_the_sample_is_an_error():
    labels = {**LABELS, "ZZZ": {"technology": "wind", "scope": "build", "fit": False}}
    with pytest.raises(LabelError, match="ZZZ"):
        evaluate(SAMPLE, labels, PROFILES)


# --- Informe ---

def test_report_has_the_tables():
    report = render_markdown(evaluate(SAMPLE, LABELS, PROFILES))
    assert "## Acierto por campo" in report
    assert "| Tecnología | 50 % (2 de 4) | 60 % (3 de 4) |" in report
    assert "4 licitaciones" in report and "población de 10" in report
    assert "| IA | encaja | 50 % | 20 % | 1 | 1 | 1 |" in report
    assert "| B | tecnología | electricity_supply | solar_pv |" in report
    assert "epc" in report


def test_report_says_no_data():
    labels = {key: {**value, "fit": False} for key, value in LABELS.items() if key in ("B", "D")}
    report = render_markdown(evaluate(SAMPLE, labels, PROFILES))
    assert "sin datos" in report


def test_report_without_mistakes_says_so():
    labels = {"A": LABELS["A"], "D": LABELS["D"]}
    assert "La IA no falla ningún campo" in render_markdown(evaluate(SAMPLE, labels, PROFILES))


def test_empty_sheet_is_reported(tmp_path):
    path = tmp_path / "etiquetas.csv"
    path.write_bytes(b"")
    with pytest.raises(LabelError, match="vac"):
        read_labels(path)


def test_report_does_not_claim_a_human_labelled():
    # Quien pone la referencia depende de cada evaluacion: lo explica evaluation/LEEME.md
    report = render_markdown(evaluate(SAMPLE, LABELS, PROFILES))
    assert "4 con etiqueta de referencia" in report
    assert "| Licitación | Campo | Referencia | IA |" in report
    assert "evaluation/LEEME.md" in report
    assert "a mano" not in report and "persona" not in report.lower()


# --- Por fuente de datos: TED y PLACSP dan textos distintos a la IA ---

def with_sources(*sources):
    import copy
    sample = copy.deepcopy(SAMPLE)
    for tender, source in zip(sample["tenders"], sources):
        tender["source"] = source
    return sample


def test_results_split_the_fields_by_data_source():
    sample = with_sources("TED-Europa", "TED-Europa", "PLACSP", "PLACSP")
    by_source = evaluate(sample, LABELS, PROFILES)["by_source"]
    assert list(by_source) == ["PLACSP", "TED-Europa"]
    # TED: A acierta y B falla. PLACSP: C falla y D acierta, y las dos pesan 4.
    assert by_source["TED-Europa"]["technology"]["ai"] == {"n": 2, "correct": 1, "accuracy": pytest.approx(0.5)}
    assert by_source["PLACSP"]["technology"]["ai"] == {"n": 2, "correct": 1, "accuracy": pytest.approx(0.5)}
    assert by_source["TED-Europa"]["technology"]["cpv"]["correct"] == 2
    assert by_source["PLACSP"]["scope"]["cpv"]["correct"] == 1


def test_one_source_or_none_gives_no_split():
    assert evaluate(SAMPLE, LABELS, PROFILES)["by_source"] == {}
    assert evaluate(with_sources("PLACSP", "PLACSP", "PLACSP", "PLACSP"), LABELS, PROFILES)["by_source"] == {}


def test_report_shows_the_split_only_when_it_exists():
    split = render_markdown(evaluate(with_sources("TED-Europa", "TED-Europa", "PLACSP", "PLACSP"), LABELS, PROFILES))
    assert "## Acierto de la IA por fuente de datos" in split
    assert "| PLACSP | Tecnología | 50 % (1 de 2) |" in split
    assert "por fuente de datos" not in render_markdown(evaluate(SAMPLE, LABELS, PROFILES))


# --- Regla de palabras: la segunda referencia sin IA ---

def with_titles():
    """La muestra con titulos que dicen lo que se compra. D no nombra la energia."""
    import copy
    sample = copy.deepcopy(SAMPLE)
    titles = {"A": "Obra de una planta fotovoltaica", "B": "Suministro de energía eléctrica",
              "C": "Obra de una planta fotovoltaica"}
    for tender in sample["tenders"]:
        tender["title"] = titles.get(tender["id"], tender["title"])
    return sample


def test_without_words_in_the_text_the_word_rule_says_other_and_takes_the_scope_of_the_cpv_rule():
    fields = evaluate(SAMPLE, LABELS, PROFILES)["fields"]
    # Solo D es "other" en la referencia, y pesa 4 de 10
    assert fields["technology"]["words"] == {"n": 4, "correct": 1, "accuracy": pytest.approx(0.4)}
    assert fields["scope"]["words"] == fields["scope"]["cpv"]


def test_the_word_rule_reads_the_title():
    # C: obra fotovoltaica con un CPV de gasoleo. El CPV falla; las palabras del titulo aciertan
    results = evaluate(with_titles(), LABELS, PROFILES)
    assert results["fields"]["technology"]["words"] == {"n": 4, "correct": 4, "accuracy": pytest.approx(1.0)}
    assert results["fields"]["scope"]["words"] == {"n": 4, "correct": 4, "accuracy": pytest.approx(1.0)}
    assert counts(results["human_fit"]["words"]["fit"]) == (2, 0, 0, 2)
    assert counts(results["facts_fit"]["epc"]["words"]) == (2, 0, 0, 2)


def test_report_has_a_column_for_each_rule():
    report = render_markdown(evaluate(with_titles(), LABELS, PROFILES))
    assert "| Campo | IA | Regla CPV | Regla de palabras |" in report
    assert "| Tecnología | 50 % (2 de 4) | 60 % (3 de 4) | 100 % (4 de 4) |" in report
    assert "| Regla de palabras | encaja | 100 % | 100 % | 2 | 0 | 0 |" in report
    assert "| epc | Regla de palabras | 100 % | 100 % | 2 | 0 | 0 |" in report


def test_report_split_by_data_source_has_the_word_rule_too():
    sample = with_titles()
    for tender, source in zip(sample["tenders"], ("TED-Europa", "TED-Europa", "PLACSP", "PLACSP")):
        tender["source"] = source
    report = render_markdown(evaluate(sample, LABELS, PROFILES))
    assert "| Fuente | Campo | IA | Regla CPV | Regla de palabras |" in report
    assert "| PLACSP | Tecnología | 50 % (1 de 2) | 50 % (1 de 2) | 100 % (2 de 2) |" in report

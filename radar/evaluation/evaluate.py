"""
Evaluacion: compara el sistema con unas etiquetas de referencia.

La referencia la pone alguien que no ve las respuestas del sistema: una
persona o un segundo modelo. Quien la puso en cada caso esta escrito en
evaluation/LEEME.md.

Mide tres cosas distintas:

1. Hechos. Cuantas veces la IA acierta la tecnologia y el alcance. Al lado,
   lo mismo para dos reglas sin IA: la que solo mira el CPV y la que busca
   palabras en el texto. Asi se ve cuanto aporta la IA.
2. Decision, juicio directo. La referencia dice si la licitacion encaja con un
   perfil. Se compara con la etiqueta del sistema. Esto pone a prueba tambien
   los pesos del score, no solo los hechos.
3. Decision, efecto de los hechos. Para cada perfil se calcula la etiqueta con
   los hechos de la referencia y con los del sistema, con el mismo score. Dice si
   un fallo en los hechos cambia la decision.

El score es siempre la misma funcion. Solo cambia de donde vienen los hechos.
Todas las metricas usan el peso de cada licitacion (ver sample.py).
"""
import csv
import io
from pathlib import Path

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.evaluation.baseline import baseline_facts
from radar.evaluation.words import word_facts
from radar.scoring.profiles import Profile
from radar.scoring.score import score_tender

YES = ("si", "sí", "s", "yes", "y", "1", "x", "true")
NO = ("no", "n", "0", "false")

LABEL_COLUMNS = ("id", "tecnologia", "alcance", "encaja")
FIELDS = ("technology", "scope")
SOURCES = ("ai", "cpv", "words")


class LabelError(ValueError):
    """La hoja de etiquetas tiene un dato que no se puede usar."""


# --- Lectura de la hoja ---

def _decode(raw: bytes) -> str:
    """Excel guarda en UTF-8 o en Windows-1252 segun la opcion elegida al guardar."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def read_labels(path: Path) -> dict[str, dict]:
    """
    Lee la hoja rellenada. Devuelve, por id, technology, scope y fit (True, False
    o None si la celda esta vacia). Las filas sin ningun dato no aparecen.

    Acepta ";" o "," como separador, mayusculas y espacios de mas.
    Si hay valores que no son de las listas, lanza LabelError con todos a la vez.
    """
    text = _decode(Path(path).read_bytes())
    if not text.strip():
        raise LabelError("La hoja esta vacia")
    delimiter = ";" if ";" in text.splitlines()[0] else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)

    missing = [column for column in LABEL_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        raise LabelError(f"A la hoja le faltan columnas: {', '.join(missing)}")

    labels, errors = {}, []
    for row in reader:
        tender_id = (row["id"] or "").strip()
        technology, scope, fit = ((row[column] or "").strip().lower() for column in LABEL_COLUMNS[1:])
        if not tender_id or not (technology or scope or fit):
            continue

        if technology and technology not in TECHNOLOGIES:
            errors.append(f"{tender_id}: tecnologia '{technology}' no vale. Valores: {', '.join(TECHNOLOGIES)}")
        if scope and scope not in SCOPES:
            errors.append(f"{tender_id}: alcance '{scope}' no vale. Valores: {', '.join(SCOPES)}")
        if fit and fit not in YES + NO:
            errors.append(f"{tender_id}: encaja '{fit}' no vale. Valores: si, no")

        labels[tender_id] = {
            "technology": technology or None,
            "scope": scope or None,
            "fit": None if not fit else fit in YES,
        }
    if errors:
        raise LabelError("\n".join(errors))
    return labels


# --- Metricas ---

def accuracy(pairs: list[tuple[str, str, float]]) -> dict:
    """
    Acierto de un campo. Cada elemento es (valor del sistema, valor real, peso).
    n y correct son recuentos de la muestra; accuracy usa los pesos.
    """
    total = sum(weight for _, _, weight in pairs)
    right = sum(weight for predicted, truth, weight in pairs if predicted == truth)
    return {
        "n": len(pairs),
        "correct": sum(1 for predicted, truth, _ in pairs if predicted == truth),
        "accuracy": right / total if total else None,
    }


def fit_metrics(rows: list[tuple[bool, bool, float]]) -> dict:
    """
    Precision y cobertura de un "si". Cada elemento es (dice el sistema, es verdad, peso).

    tp: acierto. fp: falsa alarma. fn: oportunidad perdida. tn: descarte correcto.
    Precision: de lo que el sistema marca, cuanto es bueno. Cobertura: de lo
    bueno, cuanto marca el sistema. Sin denominador, None.
    """
    count = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    weight_of = dict(count)
    for predicted, truth, weight in rows:
        cell = ("t" if predicted == truth else "f") + ("p" if predicted else "n")
        count[cell] += 1
        weight_of[cell] += weight
    marked = weight_of["tp"] + weight_of["fp"]
    good = weight_of["tp"] + weight_of["fn"]
    return {
        **count,
        "precision": weight_of["tp"] / marked if marked else None,
        "recall": weight_of["tp"] / good if good else None,
    }


# --- Evaluacion ---

def _label(tender: dict, facts: dict, profile: Profile, today: str) -> str:
    return score_tender({**tender, **facts}, profile, today)["label"]


def evaluate(sample: dict, labels: dict[str, dict], profiles: dict[str, Profile]) -> dict:
    """
    Compara la muestra con las etiquetas. profiles debe incluir el perfil de la muestra.
    Las licitaciones sin etiquetar se cuentan, pero no entran en ninguna medida.
    """
    tenders = {tender["id"]: tender for tender in sample["tenders"]}
    unknown = sorted(set(labels) - set(tenders))
    if unknown:
        raise LabelError(f"La hoja tiene licitaciones que no estan en la muestra: {', '.join(unknown)}")

    unanswered = sum(1 for tender in sample["tenders"] if not tender["ai"])
    if unanswered:
        raise LabelError(f"El examen tiene {unanswered} licitaciones sin respuesta de la IA. "
                         "Termina antes con: radar retake")

    today = sample["sample_date"]
    judged_profile = profiles[sample["profile"]]

    field_pairs = {field: {source: [] for source in SOURCES} for field in FIELDS}
    human_rows = {source: {"fit": [], "fit_or_review": []} for source in SOURCES}
    facts_rows = {slug: {source: [] for source in SOURCES} for slug in profiles}
    origin_pairs = {}     # por fuente de datos (TED, PLACSP): los mismos pares que field_pairs
    mistakes = []

    for tender_id in sorted(labels):
        tender, human, weight = tenders[tender_id], labels[tender_id], tenders[tender_id]["weight"]
        facts = {"ai": tender["ai"],
                 "cpv": baseline_facts(tender["cpv_codes"], tender["contract_nature"]),
                 "words": word_facts(tender)}

        # 1. Hechos
        for field in FIELDS:
            if human[field] is None:
                continue
            by_origin = origin_pairs.setdefault(
                tender.get("source"), {name: {source: [] for source in SOURCES} for name in FIELDS})
            for source in SOURCES:
                field_pairs[field][source].append((facts[source][field], human[field], weight))
                by_origin[field][source].append((facts[source][field], human[field], weight))
            if facts["ai"][field] != human[field]:
                mistakes.append({"id": tender_id, "field": field,
                                 "human": human[field], "ai": facts["ai"][field]})

        # 2. Decision: juicio directo de la referencia para el perfil de la muestra
        if human["fit"] is not None:
            for source in SOURCES:
                label = _label(tender, facts[source], judged_profile, today)
                human_rows[source]["fit"].append((label == "fit", human["fit"], weight))
                human_rows[source]["fit_or_review"].append(
                    (label in ("fit", "review"), human["fit"], weight))

        # 3. Decision: misma funcion de score, con los hechos de la referencia
        if human["technology"] and human["scope"]:
            human_facts = {"technology": human["technology"], "scope": human["scope"]}
            for slug, profile in profiles.items():
                truth = _label(tender, human_facts, profile, today) == "fit"
                for source in SOURCES:
                    predicted = _label(tender, facts[source], profile, today) == "fit"
                    facts_rows[slug][source].append((predicted, truth, weight))

    return {
        "sample": {"size": len(tenders), "labelled": len(labels), "population": sample["population"],
                   "date": today, "profile": sample["profile"]},
        "fields": {field: {source: accuracy(pairs) for source, pairs in by_source.items()}
                   for field, by_source in field_pairs.items()},
        # Solo hay reparto si la muestra mezcla fuentes de datos y todas las filas dicen la suya
        "by_source": {} if len(origin_pairs) < 2 or None in origin_pairs else {
            origin: {field: {source: accuracy(pairs) for source, pairs in by_source.items()}
                     for field, by_source in origin_pairs[origin].items()}
            for origin in sorted(origin_pairs)},
        "mistakes": mistakes,
        "human_fit": {source: {threshold: fit_metrics(rows) for threshold, rows in by_threshold.items()}
                      for source, by_threshold in human_rows.items()},
        "facts_fit": {slug: {source: fit_metrics(rows) for source, rows in by_source.items()}
                      for slug, by_source in facts_rows.items()},
    }


# --- Informe ---

FIELD_NAMES = {"technology": "Tecnología", "scope": "Alcance"}
SOURCE_NAMES = {"ai": "IA", "cpv": "Regla CPV", "words": "Regla de palabras"}
THRESHOLD_NAMES = {"fit": "encaja", "fit_or_review": "encaja o revisar"}


def _percent(value: float | None) -> str:
    return "sin datos" if value is None else f"{value * 100:.0f} %"


def _accuracy_cell(result: dict) -> str:
    return f"{_percent(result['accuracy'])} ({result['correct']} de {result['n']})"


def _metrics_cells(metrics: dict) -> str:
    return (f"{_percent(metrics['precision'])} | {_percent(metrics['recall'])} | "
            f"{metrics['tp']} | {metrics['fp']} | {metrics['fn']}")


def render_markdown(results: dict) -> str:
    """El informe en Markdown, listo para guardar o para copiar al README."""
    info = results["sample"]
    lines = [
        "# Evaluación del radar",
        "",
        f"Muestra del {info['date']}: {info['size']} licitaciones, {info['labelled']} con etiqueta de referencia, "
        f"de una población de {info['population']}. Perfil juzgado: `{info['profile']}`.",
        "",
        "## Acierto por campo",
        "",
        "| Campo | " + " | ".join(SOURCE_NAMES[source] for source in SOURCES) + " |",
        "| --- |" + " --- |" * len(SOURCES),
    ]
    for field in FIELDS:
        cells = " | ".join(_accuracy_cell(results["fields"][field][source]) for source in SOURCES)
        lines.append(f"| {FIELD_NAMES[field]} | {cells} |")

    if results.get("by_source"):
        lines += [
            "",
            "## Acierto de la IA por fuente de datos",
            "",
            "TED y PLACSP dan a la IA textos distintos: PLACSP no trae descripción.",
            "",
            "| Fuente | Campo | " + " | ".join(SOURCE_NAMES[source] for source in SOURCES) + " |",
            "| --- | --- |" + " --- |" * len(SOURCES),
        ]
        for origin, by_field in results["by_source"].items():
            for field in FIELDS:
                cells = " | ".join(_accuracy_cell(by_field[field][source]) for source in SOURCES)
                lines.append(f"| {origin} | {FIELD_NAMES[field]} | {cells} |")

    lines += [
        "",
        f"## ¿Encaja con el perfil `{info['profile']}`? Juicio directo de la referencia",
        "",
        "| Hechos | El sistema dice sí con | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for source in SOURCES:
        for threshold, name in THRESHOLD_NAMES.items():
            cells = _metrics_cells(results["human_fit"][source][threshold])
            lines.append(f"| {SOURCE_NAMES[source]} | {name} | {cells} |")

    lines += [
        "",
        "## Efecto de los fallos de hechos en la etiqueta \"encaja\", por perfil",
        "",
        "Se compara con la etiqueta que da el mismo score con los hechos de la referencia.",
        "",
        "| Perfil | Hechos | Precisión | Cobertura | Aciertos | Falsas alarmas | Perdidas |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for slug, by_source in results["facts_fit"].items():
        for source in SOURCES:
            lines.append(f"| {slug} | {SOURCE_NAMES[source]} | {_metrics_cells(by_source[source])} |")

    lines += ["", "## Fallos de la IA", ""]
    if results["mistakes"]:
        lines += ["| Licitación | Campo | Referencia | IA |", "| --- | --- | --- | --- |"]
        lines += [
            f"| {m['id']} | {FIELD_NAMES[m['field']].lower()} | {m['human']} | {m['ai']} |"
            for m in results["mistakes"]
        ]
    else:
        lines.append("La IA no falla ningún campo en las licitaciones etiquetadas.")

    lines += [
        "",
        "## Cómo leer estos números",
        "",
        "- Los porcentajes usan pesos: la muestra tiene todas las candidatas y solo una parte del resto.",
        "  Los recuentos son de la muestra, sin peso.",
        "- Precisión: de lo que el sistema marca, cuánto es bueno. Cobertura: de lo bueno, cuánto marca.",
        "- Regla CPV: solo mira el código CPV. Regla de palabras: busca palabras en el título y en la",
        "  descripción, en cuatro idiomas; si ninguna decide, usa la regla CPV. Ninguna de las dos usa IA.",
        "- Es una muestra pequeña. Da una idea, no una garantía.",
        "- Quién puso las etiquetas de referencia y cómo: `evaluation/LEEME.md`.",
        "",
    ]
    return "\n".join(lines)

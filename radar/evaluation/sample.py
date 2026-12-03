"""
Muestra de licitaciones para evaluar el sistema, y hoja para etiquetarla a mano.

La muestra es estratificada. Las licitaciones que encajan con un perfil son
pocas: en una muestra al azar saldria una o ninguna, y no se podria medir
nada sobre "encaja". Por eso:

- entran todas las candidatas: las que la IA o la regla CPV dejan en "encaja"
  para el perfil, y las que tienen una tecnologia del perfil;
- del resto entra una parte, elegida al azar con semilla fija.

Cada licitacion lleva un peso: a cuantas de la poblacion representa. Una
candidata se representa a si misma (peso 1). Si del resto se elige 1 de cada
5, cada una de esas pesa 5. Las metricas usan el peso.

La muestra se guarda entera en un archivo (muestra.json): la evaluacion se
puede repetir aunque la base de datos cambie.
"""
import copy
import csv
import json
import random
from collections.abc import Callable, Iterable
from pathlib import Path

from radar.ai_layer.extractor import PROMPT_VERSION
from radar.evaluation.baseline import baseline_facts
from radar.processing.database import open_tenders_with_extraction
from radar.scoring.profiles import Profile
from radar.scoring.score import score_tender

SAMPLE_FILE = "muestra.json"
SHEET_FILE = "etiquetas.csv"

# Columnas de la hoja. Las cuatro ultimas las rellena la persona.
# No hay ninguna respuesta del sistema: verla antes de etiquetar sesga a quien etiqueta.
SHEET_COLUMNS = (
    "id", "pais", "organismo", "titulo", "descripcion", "importe_eur", "plazo", "enlace",
    "tecnologia", "alcance", "encaja", "notas",
)
SHEET_DESCRIPTION_MAX_CHARS = 1500

def _is_candidate(tender: dict, cpv_codes: list[str], profile: Profile, today: str) -> bool:
    """
    Candidata: con los hechos de la IA o con los del CPV, el score dice "encaja"
    o la tecnologia es una de las del perfil.

    La segunda condicion recoge los casos dudosos: una licitacion fotovoltaica
    que el score descarta por el alcance puede ser un fallo del alcance.
    "Revisar" no cuenta: son muchas, y dejarian sin sitio a la parte al azar.
    """
    ai = {"technology": tender.get("technology"), "scope": tender.get("scope")}
    cpv = baseline_facts(cpv_codes, tender.get("contract_nature"))
    return any(
        facts["technology"] in profile.technologies
        or score_tender({**tender, **facts}, profile, today)["label"] == "fit"
        for facts in (ai, cpv)
    )


def build_sample(profile: Profile, countries: Iterable[str], n: int, seed: int, today: str,
                 exclude: Iterable[str] = ()) -> dict:
    """
    Elige la muestra entre las licitaciones abiertas, con extraccion, de esos paises.

    n es el tamano deseado. Si hay mas candidatas que n, entran todas igualmente.
    today va en formato AAAA-MM-DD y queda guardado: la evaluacion lo usa como "hoy".
    exclude son ids que no pueden entrar, ni en la muestra ni en la poblacion: las
    licitaciones de un examen anterior, con las que ya se ajusto el prompt.
    """
    countries, excluded = set(countries), set(exclude)
    eligible = [row for row in open_tenders_with_extraction(PROMPT_VERSION, today, fallback=False)
                if row.get("technology") and row.get("country") in countries]
    population = sorted((row for row in eligible if row["id"] not in excluded), key=lambda row: row["id"])
    cpv_codes = {row["id"]: json.loads(row.get("cpv_codes") or "[]") for row in population}

    candidates = [r for r in population if _is_candidate(r, cpv_codes[r["id"]], profile, today)]
    candidate_ids = {row["id"] for row in candidates}
    rest = [row for row in population if row["id"] not in candidate_ids]

    wanted = min(max(n - len(candidates), 0), len(rest))
    chosen = random.Random(seed).sample(rest, wanted)
    rest_weight = len(rest) / wanted if wanted else 0

    tenders = [
        {
            "id": row["id"],
            "title": row.get("title"),
            "description": row.get("description"),
            "country": row.get("country"),
            "authority": row.get("authority"),
            "deadline": row.get("deadline"),
            "budget_eur": row.get("budget_eur"),
            "cpv_codes": cpv_codes[row["id"]],
            "contract_nature": row.get("contract_nature"),
            "link": row.get("tender_link"),
            "source": row.get("source"),
            "stratum": stratum,
            "weight": weight,
            "ai": {"technology": row["technology"], "scope": row["scope"]},
        }
        for rows, stratum, weight in ((candidates, "candidate", 1), (chosen, "random", rest_weight))
        for row in rows
    ]
    tenders.sort(key=lambda tender: tender["id"])
    return {
        "sample_date": today,
        "profile": profile.slug,
        "seed": seed,
        "prompt_version": PROMPT_VERSION,
        "population": len(population),
        "excluded": len(eligible) - len(population),
        "tenders": tenders,
    }


def _sheet_row(tender: dict) -> dict:
    value = tender["budget_eur"]
    return {
        "id": tender["id"],
        "pais": tender["country"],
        "organismo": tender["authority"],
        "titulo": tender["title"],
        "descripcion": (tender["description"] or "")[:SHEET_DESCRIPTION_MAX_CHARS],
        "importe_eur": "" if value is None else round(value),
        "plazo": (tender["deadline"] or "")[:10],
        "enlace": tender["link"],
        "tecnologia": "", "alcance": "", "encaja": "", "notas": "",
    }


def write_sample(sample: dict, directory: Path, force: bool = False) -> tuple[Path, Path]:
    """
    Escribe muestra.json y etiquetas.csv en la carpeta. Devuelve las dos rutas.

    Si etiquetas.csv ya existe no escribe nada y lanza FileExistsError: puede
    tener una hora de trabajo dentro. force=True la sobrescribe.
    La hoja usa ";" y UTF-8 con BOM: asi Excel la abre bien en un Windows en espanol.
    """
    directory = Path(directory)
    sample_path, sheet_path = directory / SAMPLE_FILE, directory / SHEET_FILE
    if sheet_path.exists() and not force:
        raise FileExistsError(f"{sheet_path} ya existe")

    directory.mkdir(parents=True, exist_ok=True)
    sample_path.write_text(
        json.dumps(sample, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    with open(sheet_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SHEET_COLUMNS, delimiter=";")
        writer.writeheader()
        writer.writerows(_sheet_row(tender) for tender in sample["tenders"])
    return sample_path, sheet_path


# --- Repetir el examen con otro prompt ---

def new_exam(source: dict, prompt_version: str, model: str) -> dict:
    """
    Examen nuevo a partir de uno anterior: las mismas licitaciones, con el mismo
    peso, sin las respuestas de la IA. Asi dos versiones del prompt se miden
    con las mismas preguntas. El examen anterior no cambia.
    """
    exam = copy.deepcopy(source)
    exam["prompt_version"], exam["model"] = prompt_version, model
    for tender in exam["tenders"]:
        tender["ai"] = None
    return exam


def _tender_for_ai(tender: dict) -> dict:
    """La licitacion como la recibe la IA en el pipeline: en la base, los CPV son un texto JSON."""
    return {**tender, "cpv_codes": json.dumps(tender["cpv_codes"])}


def retake(
    exam: dict,
    extract: Callable[[dict], dict | None],
    on_answer: Callable[[], None] | None = None,
) -> int:
    """
    Pide a la IA los hechos de cada licitacion del examen que aun no tiene
    respuesta, y los guarda en el propio examen. Devuelve cuantas quedan sin
    respuesta (extract devuelve None si la extraccion falla).

    Las que ya tienen respuesta no se vuelven a pedir: si la cuota se acaba a
    medias, la orden se repite otro dia y sigue donde quedo. on_answer se llama
    despues de cada respuesta, para guardar el examen al momento.
    """
    for tender in exam["tenders"]:
        if tender["ai"]:
            continue
        facts = extract(_tender_for_ai(tender))
        if facts is None:
            continue
        tender["ai"] = {"technology": facts["technology"], "scope": facts["scope"]}
        if on_answer:
            on_answer()
    return sum(1 for tender in exam["tenders"] if not tender["ai"])

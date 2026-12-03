"""
Punto de entrada unico del proyecto.

    radar demo       arranca el dashboard con datos de demostracion
    radar run        descarga, limpia, guarda, lee pliegos y extrae hechos con IA
    radar serve      arranca el dashboard
    radar export     escribe el CSV para Power BI
    radar snapshot   guarda la base actual como datos de demostracion

Demo en linea, sin servidor:

    radar site       exporta el dashboard a una web estatica
    radar restore    carga un archivo de `radar snapshot` en una base vacia

Evaluacion del sistema contra unas etiquetas de referencia:

    radar label-sheet   elige la muestra y escribe la hoja para etiquetar
    radar evaluate      compara la hoja rellenada con el sistema
    radar retake        repite un examen con el prompt actual
"""
import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import uvicorn

from radar.dashboard.app import app
from radar.ai_layer.extractor import PROMPT_VERSION, DailyQuotaExceeded, make_extractor
from radar.demo import DEMO_PATH, build_snapshot, load_demo
from radar.evaluation.evaluate import LabelError, evaluate, read_labels, render_markdown
from radar.evaluation.sample import (
    SAMPLE_FILE, SHEET_FILE, build_sample, new_exam, retake, write_sample,
)
from radar.export_powerbi import EXPORT_PATH, export_powerbi
from radar.pipeline import run_pipeline
from radar.processing.database import init_database, open_tenders_with_extraction
from radar.scoring.profiles import load_profiles, priority_countries
from radar.scoring.radar import current_day
from radar.settings import BASE_DIR, GROQ_MODEL
from radar.site import export_site

EVALUATION_DIR = BASE_DIR / "evaluation"
REPORT_FILE = "resultados.md"


def _add_server_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8501)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radar", description="Radar de licitaciones publicas de energia de la UE y de Espana"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser(
        "demo", help="arranca el dashboard con datos de demostracion (sin clave ni descarga)"
    )
    _add_server_options(demo)

    run = commands.add_parser("run", help="descarga, limpia, guarda y extrae hechos con IA")
    run.add_argument("--pages", type=int, default=20,
                     help="paginas de TED a descargar, 100 licitaciones cada una")
    run.add_argument("--max-ai", type=int, default=100,
                     help="maximo de licitaciones a enviar a la IA")
    run.add_argument("--max-pliegos", type=int, default=5,
                     help="maximo de pliegos de PLACSP que lee la IA (uno gasta la cuota de "
                          "unas tres licitaciones); 0 = no leer ninguno")
    run.add_argument("--placsp-days", type=int, default=30,
                     help="dias hacia atras que se descargan de PLACSP la primera vez "
                          "(despues solo lo nuevo); 0 = no descargar PLACSP")

    serve = commands.add_parser("serve", help="arranca el dashboard")
    _add_server_options(serve)

    export = commands.add_parser("export", help="escribe el CSV para Power BI")
    export.add_argument("--out", type=Path, default=EXPORT_PATH)
    export.add_argument("--profile", default=None,
                        help="perfil de empresa para el score (por defecto, el primero)")

    snapshot = commands.add_parser(
        "snapshot", help="guarda la base actual como datos de demostracion"
    )
    snapshot.add_argument("--out", type=Path, default=DEMO_PATH)
    snapshot.add_argument("--with-pending", action="store_true",
                          help="guarda tambien las licitaciones de PLACSP sin extraer y la fecha "
                               "de su ultima descarga (estado de la demo en linea)")

    site = commands.add_parser("site", help="exporta el dashboard a una web estatica")
    site.add_argument("--out", type=Path, default=BASE_DIR / "site")

    restore = commands.add_parser(
        "restore", help="carga un archivo de radar snapshot si la base esta vacia"
    )
    restore.add_argument("--from", dest="source", type=Path, required=True)

    sheet = commands.add_parser(
        "label-sheet", help="elige la muestra de evaluacion y escribe la hoja para etiquetar a mano"
    )
    sheet.add_argument("--profile", default="epc_fotovoltaico",
                       help="perfil para la pregunta de si encaja")
    sheet.add_argument("--n", type=int, default=60, help="tamano de la muestra")
    sheet.add_argument("--seed", type=int, default=2026,
                       help="semilla del azar: la misma semilla da la misma muestra")
    sheet.add_argument("--dir", type=Path, default=EVALUATION_DIR)
    sheet.add_argument("--exclude-from", dest="exclude_from", type=Path, action="append", default=[],
                       help="carpeta de un examen anterior: sus licitaciones no entran en este")
    sheet.add_argument("--force", action="store_true",
                       help="sobrescribe una hoja que ya existe (se pierden sus etiquetas)")

    evaluation = commands.add_parser(
        "evaluate", help="compara la hoja rellenada con el sistema y escribe los resultados"
    )
    evaluation.add_argument("--dir", type=Path, default=EVALUATION_DIR)

    again = commands.add_parser(
        "retake", help="repite un examen con el prompt actual: mismas licitaciones, respuestas nuevas"
    )
    again.add_argument("--from", dest="source", type=Path, required=True,
                       help="carpeta del examen anterior")
    again.add_argument("--dir", type=Path, default=EVALUATION_DIR, help="carpeta del examen nuevo")

    return parser


def _label_sheet(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    profiles = load_profiles()
    if args.profile not in profiles:
        parser.error(f"perfil desconocido: {args.profile}. Disponibles: {', '.join(profiles)}")
    init_database()
    today = current_day()
    countries = priority_countries(profiles.values())

    # Un examen nuevo no repite las licitaciones de uno anterior
    exclude = set()
    for directory in args.exclude_from:
        earlier = directory / SAMPLE_FILE
        if not earlier.exists():
            parser.error(f"no hay examen anterior en {directory}: falta {SAMPLE_FILE}")
        exclude.update(tender["id"] for tender in json.loads(earlier.read_text(encoding="utf-8"))["tenders"])

    sample = build_sample(profiles[args.profile], countries, n=args.n, seed=args.seed, today=today,
                          exclude=exclude)
    try:
        _, sheet_path = write_sample(sample, args.dir, force=args.force)
    except FileExistsError:
        parser.error(f"{args.dir / SHEET_FILE} ya existe y puede tener etiquetas. "
                     "Para sobrescribirla, anade --force")

    candidates = sum(1 for tender in sample["tenders"] if tender["stratum"] == "candidate")
    pending = sum(1 for row in open_tenders_with_extraction(PROMPT_VERSION, today, fallback=False)
                  if not row.get("technology") and row.get("country") in countries)
    print(f"Muestra de {len(sample['tenders'])} licitaciones: {candidates} candidatas y "
          f"{len(sample['tenders']) - candidates} al azar, de una poblacion de {sample['population']}")
    print(f"Quedan fuera {pending} sin extraccion en los paises de los perfiles")
    if args.exclude_from:
        print(f"Quedan fuera {sample['excluded']} de un examen anterior")
    print(f"Hoja para rellenar: {sheet_path}")
    return 0


def _evaluate(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    sample_path, sheet_path = args.dir / SAMPLE_FILE, args.dir / SHEET_FILE
    if not sample_path.exists() or not sheet_path.exists():
        parser.error(f"no hay muestra en {args.dir}. Creala antes con: radar label-sheet")
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    try:
        labels = read_labels(sheet_path)
        if not labels:
            parser.error(f"la hoja {sheet_path} esta sin rellenar")
        results = evaluate(sample, labels, load_profiles())
    except LabelError as error:
        parser.error(f"la hoja {sheet_path} tiene datos que no valen:\n{error}")

    report = render_markdown(results)
    (args.dir / REPORT_FILE).write_text(report, encoding="utf-8", newline="\n")
    print(report)
    return 0


def _retake(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    source_path, target_path = args.source / SAMPLE_FILE, args.dir / SAMPLE_FILE
    if not source_path.exists():
        parser.error(f"no hay examen en {args.source}")
    if args.source.resolve() == args.dir.resolve():
        parser.error("el examen nuevo va en otra carpeta: el anterior no se sobrescribe")

    # Si ya hay un examen a medias de este prompt y este modelo, se sigue donde quedo
    exam = None
    if target_path.exists():
        saved = json.loads(target_path.read_text(encoding="utf-8"))
        if (saved.get("prompt_version"), saved.get("model")) == (PROMPT_VERSION, GROQ_MODEL):
            exam = saved
    if exam is None:
        exam = new_exam(json.loads(source_path.read_text(encoding="utf-8")), PROMPT_VERSION, GROQ_MODEL)

    args.dir.mkdir(parents=True, exist_ok=True)
    source_sheet, sheet = args.source / SHEET_FILE, args.dir / SHEET_FILE
    if source_sheet.exists() and not sheet.exists():
        shutil.copyfile(source_sheet, sheet)

    def save() -> None:
        target_path.write_text(
            json.dumps(exam, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )

    try:
        extract = make_extractor()
    except RuntimeError as error:
        parser.error(str(error))

    out_of_quota = False
    try:
        retake(exam, extract, on_answer=save)
    except DailyQuotaExceeded:
        out_of_quota = True
    save()

    total = len(exam["tenders"])
    missing = sum(1 for tender in exam["tenders"] if not tender["ai"])
    print(f"Examen con el prompt {PROMPT_VERSION}: {total - missing} de {total} licitaciones "
          f"con respuesta, en {target_path}")
    if out_of_quota:
        print("La cuota diaria de la IA se ha agotado. Repite la orden manana: sigue donde quedo.")
    elif missing:
        print(f"{missing} extracciones han fallado. Repite la orden para pedirlas otra vez.")
    return 1 if missing else 0


def main(argv: list[str] | None = None) -> int:
    """
    Ejecuta la suborden pedida. Devuelve el codigo de salida del proceso:
    0 si ha ido bien, 1 si el pipeline ha fallado.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        stats = run_pipeline(max_pages=args.pages, max_ai_items=args.max_ai,
                             placsp_days=args.placsp_days, max_pliegos=args.max_pliegos)
        # partial y skipped no son un fallo: los datos estan guardados o ya habia otra ejecucion
        return 1 if stats.get("status") == "failed" else 0

    if args.command == "demo":
        if load_demo():
            print("Base vacia: cargados los datos de demostracion")
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    if args.command == "serve":
        init_database()
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    if args.command == "snapshot":
        today = datetime.now(timezone.utc).date().isoformat()
        data = build_snapshot(today, with_pending=args.with_pending)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"{len(data['tenders'])} licitaciones guardadas en {args.out}")
        return 0

    if args.command == "site":
        init_database()
        count = export_site(args.out)
        print(f"Web estatica de {count} perfiles escrita en {args.out}")
        return 0

    if args.command == "restore":
        if load_demo(args.source):
            print(f"Estado cargado desde {args.source}")
        else:
            print("La base ya tiene datos: no se ha cargado nada")
        return 0

    if args.command == "label-sheet":
        return _label_sheet(args, parser)

    if args.command == "evaluate":
        return _evaluate(args, parser)

    if args.command == "retake":
        return _retake(args, parser)

    profiles = load_profiles()
    slug = args.profile or next(iter(profiles))
    if slug not in profiles:
        # Mismo trato que una opcion mal escrita: mensaje y codigo de salida 2
        parser.error(f"perfil desconocido: {slug}. Disponibles: {', '.join(profiles)}")
    count = export_powerbi(args.out, profiles[slug])
    print(f"{count} licitaciones exportadas a {args.out} (perfil {slug})")
    return 0

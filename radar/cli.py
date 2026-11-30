"""
Punto de entrada unico del proyecto.

    radar demo       arranca el dashboard con datos de demostracion
    radar run        descarga, limpia, guarda y extrae hechos con IA
    radar serve      arranca el dashboard
    radar export     escribe el CSV para Power BI
    radar snapshot   guarda la base actual como datos de demostracion
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import uvicorn

from radar.dashboard.app import app
from radar.demo import DEMO_PATH, build_snapshot, load_demo
from radar.export_powerbi import EXPORT_PATH, export_powerbi
from radar.pipeline import run_pipeline
from radar.processing.database import init_database
from radar.scoring.profiles import load_profiles


def _add_server_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8501)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radar", description="Radar de licitaciones publicas de energia de la UE"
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

    return parser


def main(argv: list[str] | None = None) -> int:
    """
    Ejecuta la suborden pedida. Devuelve el codigo de salida del proceso:
    0 si ha ido bien, 1 si el pipeline ha fallado.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        stats = run_pipeline(max_pages=args.pages, max_ai_items=args.max_ai)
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
        data = build_snapshot(today)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        print(f"{len(data['tenders'])} licitaciones guardadas en {args.out}")
        return 0

    profiles = load_profiles()
    slug = args.profile or next(iter(profiles))
    if slug not in profiles:
        # Mismo trato que una opcion mal escrita: mensaje y codigo de salida 2
        parser.error(f"perfil desconocido: {slug}. Disponibles: {', '.join(profiles)}")
    count = export_powerbi(args.out, profiles[slug])
    print(f"{count} licitaciones exportadas a {args.out} (perfil {slug})")
    return 0

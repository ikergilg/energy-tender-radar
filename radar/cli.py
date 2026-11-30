"""
Punto de entrada unico del proyecto.

    radar run      descarga, limpia, analiza y guarda
    radar serve    arranca el dashboard
    radar export   escribe el CSV para Power BI
"""
import argparse
from pathlib import Path

import uvicorn

from radar.dashboard.app import app
from radar.export_powerbi import EXPORT_PATH, export_powerbi
from radar.pipeline import run_pipeline
from radar.processing.database import init_database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="radar", description="Radar de licitaciones publicas de energia de la UE"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="descarga, limpia, analiza y guarda")
    run.add_argument("--pages", type=int, default=20,
                     help="paginas de TED a descargar, 100 licitaciones cada una")
    run.add_argument("--max-ai", type=int, default=100,
                     help="maximo de licitaciones a analizar con IA")

    serve = commands.add_parser("serve", help="arranca el dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8501)

    export = commands.add_parser("export", help="escribe el CSV para Power BI")
    export.add_argument("--out", type=Path, default=EXPORT_PATH)

    return parser


def main(argv: list[str] | None = None) -> int:
    """
    Ejecuta la suborden pedida. Devuelve el codigo de salida del proceso:
    0 si ha ido bien, 1 si el pipeline ha fallado.
    """
    args = build_parser().parse_args(argv)

    if args.command == "run":
        stats = run_pipeline(max_pages=args.pages, max_ai_items=args.max_ai)
        # partial y skipped no son un fallo: los datos estan guardados o ya habia otra ejecucion
        return 1 if stats.get("status") == "failed" else 0

    if args.command == "serve":
        init_database()
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    count = export_powerbi(args.out)
    print(f"{count} licitaciones exportadas a {args.out}")
    return 0

"""
Script de ejecucion: descarga licitaciones reales de TED y las guarda en data/raw/.
Ejecutar con: venv\Scripts\python run_fetch.py
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from loguru import logger

from src.logger import setup_logger
from src.ingestion.ted_fetcher import TedFetcher
from config.settings import RAW_DIR


def save_raw_data(tenders: list[dict], output_dir: Path) -> Path:
    """
    Guarda la lista de licitaciones en un archivo JSON con timestamp en el nombre.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = output_dir / f"tenders_ted_{timestamp}.json"

    with open(filename, "w", encoding="utf-8") as f:
        json.dump(tenders, f, ensure_ascii=False, indent=2)

    logger.info(f"Datos guardados en: {filename}")
    return filename


def main():
    logger.info("=" * 50)
    logger.info("INICIO DEL PIPELINE — Fase de Ingesta TED")
    logger.info("=" * 50)

    fetcher = TedFetcher(max_pages=2)

    logger.info("Conectando con TED Europa API...")
    tenders = fetcher.fetch()

    if not tenders:
        logger.error("No se obtuvieron licitaciones. Revisa la conexion.")
        return

    logger.info(f"Total de licitaciones obtenidas: {len(tenders)}")

    logger.info("Preview de las primeras 3 licitaciones:")
    for i, tender in enumerate(tenders[:3], 1):
        title = tender.get("title", "Sin titulo")[:70]
        country = tender.get("country", "??")
        logger.info(f"  [{i}] [{country}] {title}")

    saved_path = save_raw_data(tenders, RAW_DIR)

    logger.info("=" * 50)
    logger.info(f"INGESTA COMPLETADA — {len(tenders)} licitaciones guardadas")
    logger.info(f"Archivo: {saved_path}")
    logger.info("=" * 50)


if __name__ == "__main__":
    main()

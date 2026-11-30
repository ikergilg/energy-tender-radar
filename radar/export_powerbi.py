"""
Exporta el radar de un perfil a un CSV listo para cargar en Power BI.
Ejecutar con: radar export [--profile SLUG] [--out RUTA]
Resultado por defecto: data/export/licitaciones_powerbi.csv
"""
import csv
from pathlib import Path

from loguru import logger

from radar.processing.database import init_database
from radar.scoring.profiles import Profile
from radar.scoring.radar import build_radar
from radar.settings import DATA_DIR

EXPORT_PATH = DATA_DIR / "export" / "licitaciones_powerbi.csv"

# Nombre de cada columna del CSV y de que campo del radar sale.
# Nombres pensados para quien monta el informe, en castellano.
COLUMNS = (
    ("id", "id"),
    ("titulo", None),               # titulo en espanol si la IA lo tradujo; si no, el original
    ("pais", "country"),
    ("organismo", "authority"),
    ("tecnologia", "technology"),
    ("alcance", "scope"),
    ("potencia_kw", "capacity_kw"),
    ("fecha_publicacion", "publication_date"),
    ("fecha_limite", "deadline"),
    ("presupuesto", "budget"),
    ("moneda", "currency"),
    ("presupuesto_eur", "budget_eur"),
    ("score", "score"),
    ("etiqueta", "label"),
    ("enlace", "link"),
)
# Importes: se redondean a unidades. Sin separador decimal, el CSV se lee igual
# con Power BI en espanol (coma decimal) que en ingles (punto decimal).
ROUNDED = ("presupuesto", "presupuesto_eur", "potencia_kw")


def _cell(row: dict, name: str, field: str | None):
    if name == "titulo":
        return row.get("title_es") or row.get("title")
    value = row.get(field)
    if name in ROUNDED and value is not None:
        return round(value)
    if name in ("fecha_publicacion", "fecha_limite"):
        return (value or "")[:10] or None
    return value


def export_powerbi(output_path: Path, profile: Profile, today: str | None = None) -> int:
    """
    Escribe una fila por licitacion abierta, con sus hechos y su score para
    ese perfil. Devuelve el numero de licitaciones exportadas.
    """
    init_database()
    rows = build_radar(profile, today)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig anade una marca al inicio (BOM) con la que Power BI y Excel
    # reconocen la codificacion y muestran bien acentos y enes
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([name for name, _ in COLUMNS])
        for row in rows:
            writer.writerow([_cell(row, name, field) for name, field in COLUMNS])

    logger.info(f"Exportadas {len(rows)} licitaciones ({profile.slug}) a {output_path}")
    return len(rows)

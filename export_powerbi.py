"""
Exporta las licitaciones de SQLite a un CSV listo para cargar en Power BI.
Ejecutar con: venv\\Scripts\\python export_powerbi.py
Resultado: data/export/licitaciones_powerbi.csv
"""
import csv
from pathlib import Path
from loguru import logger

from src.logger import setup_logger
from config.settings import DATA_DIR
from src.processing.database import get_connection, init_database

EXPORT_PATH = DATA_DIR / "export" / "licitaciones_powerbi.csv"

# Una fila por licitacion, con nombres de columna pensados para quien monta el informe.
# El presupuesto va redondeado a unidades: sin separador decimal, el CSV se lee igual
# con Power BI en espanol (coma decimal) que en ingles (punto decimal).
EXPORT_QUERY = """
    SELECT
        id,
        COALESCE(NULLIF(ai_title_es, ''), title) AS titulo,
        title                                    AS titulo_original,
        country                                  AS pais,
        country_code                             AS codigo_pais,
        authority                                AS organismo,
        category                                 AS categoria_cpv,
        ai_technology                            AS tecnologia,
        ai_strategic_score                       AS score_estrategico,
        ai_target_company                        AS empresa_objetivo,
        ai_market_signal                         AS senal_mercado,
        publication_date                         AS fecha_publicacion,
        NULLIF(deadline, '')                     AS fecha_limite,
        CAST(ROUND(budget) AS INTEGER)           AS presupuesto,
        currency                                 AS moneda,
        ai_analyzed                              AS analizada_ia,
        tender_link                              AS enlace
    FROM tenders
    ORDER BY publication_date DESC, id DESC
"""


def export_powerbi(output_path: Path = EXPORT_PATH) -> int:
    """
    Ejecuta EXPORT_QUERY y escribe el resultado en output_path.
    Devuelve el numero de licitaciones exportadas.
    """
    init_database()
    conn = get_connection()
    cursor = conn.execute(EXPORT_QUERY)
    headers = [column[0] for column in cursor.description]
    rows = cursor.fetchall()
    conn.close()

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # utf-8-sig anade una marca al inicio (BOM) con la que Power BI y Excel
    # reconocen la codificacion y muestran bien acentos y enes
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)

    logger.info(f"Exportadas {len(rows)} licitaciones a {output_path}")
    return len(rows)


if __name__ == "__main__":
    export_powerbi()

"""
Sistema de logging centralizado para el pipeline.
Usa loguru para registrar eventos en pantalla y en archivo.
"""
import sys
from pathlib import Path
from loguru import logger

# Importar configuración
from config.settings import LOG_LEVEL, LOG_FILE, PIPELINE_NAME

def setup_logger():
    """
    Configura el logger para escribir en pantalla y en archivo.
    Llama a esta función UNA sola vez al inicio del programa.
    """
    # Eliminar el logger por defecto de loguru
    logger.remove()

    # Logger en pantalla — con colores y formato legible
    logger.add(
        sys.stdout,
        level=LOG_LEVEL,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan> - "
               "<level>{message}</level>",
        colorize=True,
    )

    # Logger en archivo — guarda todo para revisión posterior
    logger.add(
        LOG_FILE,
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name} - {message}",
        rotation="10 MB",
        retention="30 days",
        encoding="utf-8",
    )

    logger.info(f"Logger iniciado — {PIPELINE_NAME}")
    return logger


# Logger listo para importar desde cualquier módulo
setup_logger()

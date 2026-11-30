"""
Test básico para verificar que el sistema de logging funciona.
"""
import pytest
from pathlib import Path

def test_logs_directory_exists():
    """Verifica que la carpeta de logs existe."""
    logs_dir = Path("logs")
    assert logs_dir.exists(), "La carpeta logs/ no existe"

def test_logger_importable():
    """Verifica que el módulo logger se puede importar sin errores."""
    try:
        from radar.logger import logger
        assert logger is not None
    except Exception as e:
        pytest.fail(f"Error al importar el logger: {e}")

def test_logger_creates_log_file():
    """Verifica que el logger crea el archivo de log."""
    from radar.logger import logger
    log_file = Path("logs/pipeline.log")
    assert log_file.exists(), "El archivo logs/pipeline.log no fue creado"

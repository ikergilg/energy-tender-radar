"""
Configuracion central del proyecto.
"""
import os
from collections.abc import Mapping
from pathlib import Path

from dotenv import load_dotenv

# Cargar variables secretas desde .env
load_dotenv()


def resolve_home(env: Mapping[str, str], cwd: Path) -> Path:
    """
    Carpeta donde viven la base de datos, los datos y los logs.
    Es RADAR_HOME si esta definida; si no, la carpeta desde la que se ejecuta.
    El codigo instalado no sabe donde estan tus datos: no se usa su propia ruta.
    """
    home = env.get("RADAR_HOME", "")
    return Path(home) if home else cwd


# --- RUTAS ---
BASE_DIR = resolve_home(os.environ, Path.cwd())
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
LOGS_DIR = BASE_DIR / "logs"

# --- CONFIGURACION DE LA IA ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
# Modelo y limite de salida configurables en .env (Groq retira modelos con el tiempo).
# Los modelos gpt-oss razonan antes de responder y ese razonamiento cuenta en max_tokens.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "2000"))
# Limite de salida al leer un pliego. La peticion entera (texto enviado mas esta
# salida) tiene que caber en el limite por minuto del plan gratuito: 8000 tokens.
GROQ_PLIEGO_MAX_TOKENS = int(os.getenv("GROQ_PLIEGO_MAX_TOKENS", "2500"))
# Reintentos del SDK ante 429: respeta retry-after (limite por minuto, 8000 TPM en plan gratuito)
GROQ_MAX_RETRIES = int(os.getenv("GROQ_MAX_RETRIES", "6"))

# --- CONFIGURACION DEL PIPELINE ---
PIPELINE_NAME = "Energy Tender Radar"
PIPELINE_VERSION = "0.2.0"
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

# --- LOGGING ---
LOG_LEVEL = "DEBUG"
LOG_FILE = LOGS_DIR / "pipeline.log"

DB_PATH = BASE_DIR / "pipeline.db"

# Archivo de bloqueo para que no corran dos ejecuciones del pipeline a la vez
LOCK_FILE = BASE_DIR / "pipeline.lock"

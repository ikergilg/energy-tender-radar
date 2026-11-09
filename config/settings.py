"""
Configuración central del proyecto AI Energy Tenders Pipeline.
"""
from pathlib import Path
from dotenv import load_dotenv
import os

# Cargar variables secretas desde .env
load_dotenv()

# --- RUTAS BASE DEL PROYECTO ---
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
ARCHIVE_DIR = DATA_DIR / "archive"
LOGS_DIR = BASE_DIR / "logs"

# --- CONFIGURACIÓN DE LA IA ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
# Modelo y limite de salida configurables en .env (Groq retira modelos con el tiempo).
# Los modelos gpt-oss razonan antes de responder y ese razonamiento cuenta en max_tokens.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "2000"))
# Reintentos del SDK ante 429: respeta retry-after (limite por minuto, 8000 TPM en plan gratuito)
GROQ_MAX_RETRIES = int(os.getenv("GROQ_MAX_RETRIES", "6"))
AI_MODEL = "claude-sonnet-4-20250514"
AI_MAX_TOKENS = 1000

# --- CONFIGURACIÓN DEL PIPELINE ---
PIPELINE_NAME = "AI Energy Tenders Pipeline"
PIPELINE_VERSION = "0.1.0"
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

# --- FUENTES DE DATOS ---
TENDER_SOURCES = [
    "https://contrataciondelestado.es",
]

# --- LOGGING ---
LOG_LEVEL = "DEBUG"
LOG_FILE = LOGS_DIR / "pipeline.log"

DB_PATH = BASE_DIR / "pipeline.db"

# Archivo de bloqueo para que no corran dos ejecuciones del pipeline a la vez
LOCK_FILE = BASE_DIR / "pipeline.lock"

"""
Conversion de importes a euros con los tipos de cambio de referencia del BCE.

Las licitaciones llegan en la moneda de cada pais (PLN, CZK, RON...). Sin una
moneda comun no se pueden comparar ni filtrar por tamano de contrato.
"""
import json
import re
from collections.abc import Callable
from pathlib import Path

import requests
from loguru import logger

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

# Tipos que no cambian. Bulgaria entro en el euro con ese cambio fijo,
# y el BCE dejo de publicar el lev.
FIXED_RATES = {"EUR": 1.0, "BGN": 1.95583}

# Copia de los tipos de un dia, dentro del paquete: se usa si el BCE no responde
SNAPSHOT_PATH = Path(__file__).parent / "fx_snapshot.json"

_RATE_PATTERN = re.compile(r"currency='([A-Z]{3})'\s+rate='([0-9.]+)'")


def parse_ecb(xml: str) -> dict[str, float]:
    """
    Lee los tipos del XML diario del BCE: unidades de cada moneda por 1 euro.
    Ejemplo: <Cube currency='CZK' rate='24.435'/> -> {"CZK": 24.435}
    """
    return {currency: float(rate) for currency, rate in _RATE_PATTERN.findall(xml)}


def _download(url: str) -> str:
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    return response.text


def load_rates(fetch: Callable[[str], str] | None = None) -> dict[str, float]:
    """
    Devuelve los tipos de cambio de hoy. Nunca lanza excepcion: si el BCE no
    responde o responde algo que no son tipos, usa la copia guardada.
    Un tipo de cambio de hace unos dias es mejor que parar la ejecucion.
    """
    fetch = fetch or _download
    try:
        rates = parse_ecb(fetch(ECB_URL))
        if not rates:
            raise ValueError("la respuesta del BCE no contiene tipos de cambio")
    except Exception as e:
        logger.warning(f"Tipos de cambio del BCE no disponibles ({e}): se usa la copia guardada")
        rates = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))["rates"]
    return {**rates, **FIXED_RATES}


def to_eur(amount: float | None, currency: str | None, rates: dict[str, float]) -> float | None:
    """
    Convierte un importe a euros. None si falta el importe, la moneda o su tipo
    de cambio (el BCE no publica todas las monedas).
    Ejemplo: to_eur(24435.0, "CZK", {"CZK": 24.435}) -> 1000.0
    """
    if amount is None or not currency:
        return None
    rate = rates.get(currency)
    if not rate:
        return None
    return round(amount / rate, 2)

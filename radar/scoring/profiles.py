"""
Perfiles de empresa.

Un perfil dice que busca una empresa: en que paises trabaja, que tecnologias
hace, que tipo de contrato quiere y de que tamano. Es configuracion, no
codigo: vive en un archivo TOML que se puede editar sin tocar el programa.

El score de una licitacion se calcula contra un perfil (ver score.py).
"""
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from radar.ai_layer.extractor import SCOPES, TECHNOLOGIES
from radar.settings import BASE_DIR

# Perfiles de ejemplo que viajan dentro del paquete
BUNDLED_DIR = Path(__file__).parent / "bundled_profiles"


@dataclass(frozen=True)
class Profile:
    slug: str                              # nombre del archivo sin extension
    name: str
    home_countries: tuple[str, ...]
    secondary_countries: tuple[str, ...]
    technologies: tuple[str, ...]
    scopes: tuple[str, ...]
    exclude_scopes: tuple[str, ...]
    min_value_eur: float | None
    max_value_eur: float | None
    min_days_to_deadline: int


def _checked(slug: str, field: str, values, allowed: tuple[str, ...]) -> tuple[str, ...]:
    """Comprueba que cada valor esta en la lista cerrada. Una errata debe parar la carga."""
    values = tuple(values or ())
    unknown = [v for v in values if v not in allowed]
    if unknown:
        raise ValueError(
            f"Perfil {slug}: {field} tiene valores desconocidos: {', '.join(map(str, unknown))}. "
            f"Validos: {', '.join(allowed)}"
        )
    return values


def parse_profile(slug: str, data: dict) -> Profile:
    """
    Convierte el contenido de un TOML en un perfil. Lanza ValueError, con el
    nombre del perfil y el valor, si falta el nombre, si no hay paises
    principales o si una tecnologia o un alcance no existe.

    Motivo de ser estricto: una errata como "solar_pb" haria que el perfil no
    encajara con ninguna licitacion, sin dar ningun aviso.
    """
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError(f"Perfil {slug}: falta name")

    countries = data.get("countries") or {}
    home = tuple(countries.get("home") or ())
    if not home:
        raise ValueError(f"Perfil {slug}: countries.home debe tener al menos un pais")

    value = data.get("contract_value_eur") or {}
    return Profile(
        slug=slug,
        name=name,
        home_countries=home,
        secondary_countries=tuple(countries.get("secondary") or ()),
        technologies=_checked(slug, "technologies", data.get("technologies"), TECHNOLOGIES),
        scopes=_checked(slug, "scopes", data.get("scopes"), SCOPES),
        exclude_scopes=_checked(slug, "exclude_scopes", data.get("exclude_scopes"), SCOPES),
        min_value_eur=value.get("min"),
        max_value_eur=value.get("max"),
        min_days_to_deadline=int(data.get("min_days_to_deadline") or 0),
    )


def _read_dir(directory: Path) -> dict[str, Profile]:
    profiles = {}
    for path in sorted(directory.glob("*.toml")):
        with open(path, "rb") as f:
            profiles[path.stem] = parse_profile(path.stem, tomllib.load(f))
    return profiles


def load_profiles(extra_dir: Path | None = None) -> dict[str, Profile]:
    """
    Carga los perfiles del paquete y despues los de extra_dir (por defecto,
    la carpeta profiles/ de RADAR_HOME, si existe). Un perfil propio con el
    mismo nombre de archivo sustituye al de ejemplo.
    """
    profiles = _read_dir(BUNDLED_DIR)
    extra_dir = extra_dir if extra_dir is not None else BASE_DIR / "profiles"
    if extra_dir.is_dir():
        profiles.update(_read_dir(extra_dir))
    return profiles


def priority_countries(profiles: Iterable[Profile]) -> tuple[str, ...]:
    """Paises que interesan a algun perfil: sus licitaciones van primero a la IA."""
    countries = set()
    for profile in profiles:
        countries.update(profile.home_countries, profile.secondary_countries)
    return tuple(sorted(countries))

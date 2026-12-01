"""
Exporta el radar a una web estatica.

La demo en linea no tiene servidor: son archivos servidos por GitHub Pages.
Cuesta cero, no se duerme y no hay nada que atacar.

La pagina es la misma que en local. Pide api/profiles.json, api/status.json y
api/radar/<perfil>.json: en local las contesta la API; aqui son archivos con
el score ya calculado. Las dos cosas salen de radar/dashboard/payloads.py.
"""
import json
import shutil
from importlib import resources
from pathlib import Path

from radar.dashboard.payloads import profiles_payload, radar_payload, status_payload


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")


def export_site(out_dir: Path) -> int:
    """
    Escribe la web en out_dir y devuelve el numero de perfiles exportados.

    Sustituye la pagina y la carpeta api/ entera: no quedan archivos de un
    perfil que ya no existe. No toca nada mas de out_dir.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    page = resources.files("radar.dashboard").joinpath("index.html").read_bytes()
    (out_dir / "index.html").write_bytes(page)
    # GitHub Pages pasa los sitios por Jekyll salvo que exista este archivo
    (out_dir / ".nojekyll").write_bytes(b"")

    api_dir = out_dir / "api"
    if api_dir.exists():
        shutil.rmtree(api_dir)

    profiles = profiles_payload()
    _write_json(api_dir / "profiles.json", profiles)
    _write_json(api_dir / "status.json", status_payload(static=True))
    for profile in profiles:
        _write_json(api_dir / "radar" / f"{profile['slug']}.json", radar_payload(profile["slug"]))
    return len(profiles)

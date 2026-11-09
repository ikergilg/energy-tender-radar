"""
Bloqueo para que no corran dos ejecuciones del pipeline a la vez
(terminal, tarea programada y boton "Actualizar datos" del dashboard).

Usa un bloqueo del sistema operativo sobre un archivo: si el proceso muere
(cierre de ventana, kill, apagado) el sistema lo libera solo y no queda
un bloqueo colgado que impida las siguientes ejecuciones.
"""
import os
from contextlib import contextmanager
from pathlib import Path

from config.settings import LOCK_FILE

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class PipelineAlreadyRunning(Exception):
    """Ya hay otra ejecucion del pipeline en curso."""


@contextmanager
def pipeline_lock(path=None):
    """
    Mantiene el bloqueo mientras dura el bloque with.
    Lanza PipelineAlreadyRunning si otro proceso ya lo tiene.
    """
    lock_path = Path(path or LOCK_FILE)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+")
    try:
        _lock(handle)
    except OSError:
        handle.close()
        raise PipelineAlreadyRunning(f"Bloqueo ocupado: {lock_path}") from None
    try:
        yield
    finally:
        _unlock(handle)
        handle.close()


def is_pipeline_running(path=None) -> bool:
    """
    Comprueba si otro proceso tiene el bloqueo, sin quedarselo.
    """
    try:
        with pipeline_lock(path):
            return False
    except PipelineAlreadyRunning:
        return True


def _lock(handle) -> None:
    if os.name == "nt":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    if os.name == "nt":
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle, fcntl.LOCK_UN)

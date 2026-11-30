"""
Tests del bloqueo que impide dos ejecuciones del pipeline a la vez.
"""
import subprocess
import sys
from pathlib import Path

import pytest
from radar.pipeline_lock import PipelineAlreadyRunning, is_pipeline_running, pipeline_lock

ROOT = Path(__file__).resolve().parent.parent


def test_second_lock_is_refused_while_first_is_held(tmp_path):
    lock_file = tmp_path / "pipeline.lock"
    with pipeline_lock(lock_file):
        with pytest.raises(PipelineAlreadyRunning):
            with pipeline_lock(lock_file):
                pass


def test_lock_is_released_after_the_run(tmp_path):
    lock_file = tmp_path / "pipeline.lock"
    with pipeline_lock(lock_file):
        pass
    with pipeline_lock(lock_file):
        pass


def test_lock_is_released_when_the_run_fails(tmp_path):
    lock_file = tmp_path / "pipeline.lock"
    with pytest.raises(RuntimeError):
        with pipeline_lock(lock_file):
            raise RuntimeError("fallo en mitad de la ejecucion")
    assert not is_pipeline_running(lock_file)


def test_is_pipeline_running_reflects_the_lock(tmp_path):
    lock_file = tmp_path / "pipeline.lock"
    assert not is_pipeline_running(lock_file)
    with pipeline_lock(lock_file):
        assert is_pipeline_running(lock_file)
    assert not is_pipeline_running(lock_file)


def test_lock_blocks_another_process(tmp_path):
    """El caso real: dos procesos lanzados a la vez (terminal y boton del dashboard)."""
    lock_file = tmp_path / "pipeline.lock"
    script = (
        "import sys\n"
        "from radar.pipeline_lock import is_pipeline_running\n"
        "sys.exit(3 if is_pipeline_running(sys.argv[1]) else 0)\n"
    )
    with pipeline_lock(lock_file):
        result = subprocess.run([sys.executable, "-c", script, str(lock_file)], cwd=ROOT)
    assert result.returncode == 3


def test_lock_is_freed_if_the_process_dies(tmp_path):
    """Si el proceso muere sin liberar (cierre, kill), no queda un bloqueo colgado."""
    lock_file = tmp_path / "pipeline.lock"
    script = (
        "import os, sys\n"
        "from radar.pipeline_lock import pipeline_lock\n"
        "pipeline_lock(sys.argv[1]).__enter__()\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", script, str(lock_file)], cwd=ROOT, check=True)
    assert not is_pipeline_running(lock_file)

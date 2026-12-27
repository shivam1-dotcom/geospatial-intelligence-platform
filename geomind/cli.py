"""Command-line workflows. Load analytical libraries only when needed."""

import json
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

import psutil
import typer

from geomind.config import Settings

app = typer.Typer(
    no_args_is_help=True,
    help="GeoMind AI · New York mobility and spatial analytics",
    pretty_exceptions_show_locals=False,
)


def emit(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, default=str, allow_nan=False))


def runtime() -> dict[str, Any]:
    gpu = None
    if gpu_tool := shutil.which("nvidia-smi"):
        try:
            gpu = subprocess.check_output(
                [
                    gpu_tool,
                    "--query-gpu=name,memory.total,memory.free,driver_version",
                    "--format=csv",
                ],
                timeout=5,
                text=True,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            gpu = "Driver query unavailable"
    return {
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu": platform.processor(),
        "logical_cores": psutil.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "disk_free_bytes": shutil.disk_usage(Path.cwd()).free,
        "nvidia": gpu,
        "tools": {tool: bool(shutil.which(tool)) for tool in ("git", "node", "docker", "psql")},
    }


@app.command()
def doctor() -> None:
    """Check local capabilities without installing or changing system software."""
    cfg = Settings()
    emit({**runtime(), "profile": cfg.profile, "months": cfg.study.months, "home": cfg.home})


@app.command()
def init() -> None:
    """Validate settings and initialize local data directories."""
    cfg = Settings()
    cfg.init()
    emit({"home": cfg.home, "profile": cfg.profile, "study": cfg.study.model_dump()})


if __name__ == "__main__":
    app()

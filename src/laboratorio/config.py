"""Carga de configuraciones YAML y utilidades de hashing/git."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import yaml

from laboratorio.schemas import ExperimentConfig, MarketProfile


def find_project_root(start: Path | None = None) -> Path:
    """Localiza la raiz del proyecto buscando pyproject.toml."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists():
            return candidate
    return current


def load_market_profile(name_or_path: str | Path, root: Path | None = None) -> MarketProfile:
    """Carga un perfil de mercado por nombre (configuracion/mercados/<name>.yaml) o ruta."""
    path = Path(name_or_path)
    if not path.exists():
        base = find_project_root(root)
        path = base / "configuracion" / "mercados" / f"{name_or_path}.yaml"
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return MarketProfile.model_validate(data)


def load_experiment_config(path: str | Path) -> ExperimentConfig:
    """Carga un YAML de pre-registro de experimento."""
    with Path(path).open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return ExperimentConfig.model_validate(data)


def sha256_file(path: str | Path) -> str:
    """Calcula el hash SHA-256 de un archivo."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def current_git_commit(root: Path | None = None) -> str:
    """Obtiene el commit de Git actual o 'no-git' si no hay repositorio."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(find_project_root(root)),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except OSError:
        pass
    return "no-git"

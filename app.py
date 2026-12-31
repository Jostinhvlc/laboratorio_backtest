"""Entrypoint de Vercel para el dashboard del Laboratorio de Backtesting.

Vercel ejecuta la app FastAPI como una unica Vercel Function. El bundle de la
funcion es de solo lectura, por lo que en Vercel se prepara un root escribible
efimero en ``/tmp/laboratorio_backtest`` (configuracion, resultados y datos) y
se exporta la instancia ``app`` de ``laboratorio.web.app``.

En local este archivo tambien funciona como wrapper: agrega ``src`` al
``sys.path`` y exporta ``app`` sin tocar el filesystem.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _copy_missing(src: Path, dst: Path) -> None:
    """Copia archivos de ``src`` a ``dst`` sin sobrescribir los ya existentes."""
    if not src.is_dir():
        return
    for item in src.rglob("*"):
        target = dst / item.relative_to(src)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def _prepare_writable_root() -> None:
    """Prepara ``/tmp/laboratorio_backtest`` cuando se ejecuta en Vercel."""
    if not os.getenv("VERCEL"):
        return

    target = Path(os.getenv("LAB_PROJECT_ROOT") or "/tmp/laboratorio_backtest")
    target.mkdir(parents=True, exist_ok=True)

    # Configuracion (perfiles de mercado y experimentos) y pyproject de referencia.
    _copy_missing(PROJECT_ROOT / "configuracion", target / "configuracion")
    pyproject = PROJECT_ROOT / "pyproject.toml"
    if pyproject.is_file() and not (target / "pyproject.toml").exists():
        shutil.copy2(pyproject, target / "pyproject.toml")

    # Semilla opcional con resultados/datos de demo (si existe en el repo).
    _copy_missing(PROJECT_ROOT / "deploy_seed", target)

    for rel in (
        "datos/crudo",
        "datos/procesado",
        "datos/metadata",
        "datos/holdout",
        "resultados",
    ):
        (target / rel).mkdir(parents=True, exist_ok=True)

    os.environ["LAB_PROJECT_ROOT"] = str(target)


_prepare_writable_root()

from laboratorio.web.app import app  # noqa: E402

__all__ = ["app"]

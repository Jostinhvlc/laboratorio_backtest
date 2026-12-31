"""Entrypoint del dashboard para Vercel y contenedores (Railway/Docker).

Expone la instancia ``app`` de ``laboratorio.web.app`` y prepara un root
escribible cuando el codigo vive en un bundle de solo lectura o cuando se
configura un volumen persistente:

- **Vercel**: usa ``LAB_PROJECT_ROOT`` o, por defecto, el root efimero
  ``/tmp/laboratorio_backtest`` (se recrea en cada cold start).
- **Railway / Docker**: si se define ``LAB_PROJECT_ROOT`` (p. ej. ``/data``,
  punto de montaje de un volumen persistente), copia alli ``configuracion/``,
  ``pyproject.toml`` y crea los directorios de datos/resultados. La semilla de
  demo (``deploy_seed/``) se copia una sola vez por root, salvo que
  ``LAB_SEED_DEMO=0``; para re-sembrar un volumen persistente basta borrar
  ``<root>/.deploy_seed_applied``.
- **Local**: sin ``LAB_PROJECT_ROOT`` ni ``VERCEL`` no toca el filesystem.

En todos los casos agrega ``src`` al ``sys.path`` y exporta ``app``.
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

SEED_MARKER = ".deploy_seed_applied"
_DATA_DIRS = (
    "datos/crudo",
    "datos/procesado",
    "datos/metadata",
    "datos/holdout",
    "resultados",
)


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


def _seed_enabled() -> bool:
    """Indica si la semilla de demo debe copiarse en el primer arranque."""
    return os.getenv("LAB_SEED_DEMO", "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _prepare_project_root() -> None:
    """Prepara un root escribible/persistente fuera del bundle si aplica."""
    target_env = os.getenv("LAB_PROJECT_ROOT")
    if not target_env and os.getenv("VERCEL"):
        target_env = "/tmp/laboratorio_backtest"
    if not target_env:
        return

    target = Path(target_env).expanduser().resolve()
    os.environ["LAB_PROJECT_ROOT"] = str(target)
    if target == PROJECT_ROOT:
        return

    target.mkdir(parents=True, exist_ok=True)

    # Configuracion (perfiles de mercado y experimentos) y pyproject de referencia.
    _copy_missing(PROJECT_ROOT / "configuracion", target / "configuracion")
    pyproject = PROJECT_ROOT / "pyproject.toml"
    if pyproject.is_file() and not (target / "pyproject.toml").exists():
        shutil.copy2(pyproject, target / "pyproject.toml")

    for rel in _DATA_DIRS:
        (target / rel).mkdir(parents=True, exist_ok=True)

    # Semilla de demo: solo en la primera inicializacion de este root.
    marker = target / SEED_MARKER
    if not marker.exists():
        if _seed_enabled():
            _copy_missing(PROJECT_ROOT / "deploy_seed", target)
        marker.write_text("deploy_seed aplicado\n", encoding="utf-8")


_prepare_project_root()

from laboratorio.web.app import app  # noqa: E402

__all__ = ["app"]

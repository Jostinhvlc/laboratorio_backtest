"""Carga de configuraciones YAML, variables de entorno y utilidades de hashing/git."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import yaml
from dotenv import load_dotenv

from laboratorio.schemas import ExperimentConfig, MarketProfile

from .live_config import LiveConfig, VenueCredentials

# Cargar variables de entorno desde .env si existe
load_dotenv()


def find_project_root(start: Path | None = None) -> Path:
    """Localiza la raiz del proyecto buscando pyproject.toml.

    Si existe la variable de entorno ``LAB_PROJECT_ROOT`` se usa como raiz
    (util en despliegues serverless con filesystem de solo lectura).
    """
    override = os.getenv("LAB_PROJECT_ROOT")
    if override:
        return Path(override).expanduser().resolve()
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


def load_live_config_from_env() -> LiveConfig:
    """Carga la configuracion live/paper desde variables de entorno."""
    mode = os.getenv("LAB_MODE", "paper")
    venue = os.getenv("LAB_VENUE", "SANDBOX")
    venue_type = os.getenv("LAB_VENUE_TYPE", "sandbox")

    credentials = VenueCredentials(
        venue=venue,
        venue_type=venue_type,  # type: ignore[arg-type]
        account_id=os.getenv("IBKR_ACCOUNT_ID") or os.getenv("SANDBOX_VENUE"),
        api_key=os.getenv("IBKR_API_KEY") or os.getenv("SANDBOX_API_KEY"),
        api_secret=os.getenv("IBKR_API_SECRET") or os.getenv("SANDBOX_API_SECRET"),
        host=os.getenv("IBKR_HOST", "127.0.0.1"),
        port=int(os.getenv("IBKR_PORT", "7497")) if os.getenv("IBKR_PORT") else None,
        client_id=int(os.getenv("IBKR_CLIENT_ID", "1")),
        trading_mode=os.getenv("IBKR_TRADING_MODE", mode),  # type: ignore[arg-type]
        read_only_api=os.getenv("IBKR_READ_ONLY_API", "true").lower() == "true",
    )

    return LiveConfig(
        enabled=True,
        mode=mode,  # type: ignore[arg-type]
        venue=venue,
        venue_type=venue_type,  # type: ignore[arg-type]
        initial_capital=float(os.getenv("LAB_INITIAL_CAPITAL", "100000.0")),
        base_currency=os.getenv("LAB_BASE_CURRENCY", "USD"),
        max_positions=int(os.getenv("LAB_MAX_POSITIONS", "5")),
        max_gross_leverage=float(os.getenv("LAB_MAX_GROSS_LEVERAGE", "1.0")),
        max_daily_drawdown_pct=float(os.getenv("LAB_MAX_DAILY_DRAWDOWN_PCT", "0.05")),
        max_order_notional=(
            float(os.getenv("LAB_MAX_ORDER_NOTIONAL"))
            if os.getenv("LAB_MAX_ORDER_NOTIONAL")
            else None
        ),
        cancel_all_on_disconnect=os.getenv(
            "LAB_CANCEL_ALL_ON_DISCONNECT", "true"
        ).lower()
        == "true",
        reconcile_on_startup=os.getenv("LAB_RECONCILE_ON_STARTUP", "true").lower() == "true",
        credentials=credentials,
    )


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


__all__ = [
    "find_project_root",
    "load_experiment_config",
    "load_live_config_from_env",
    "load_market_profile",
    "sha256_file",
    "current_git_commit",
]

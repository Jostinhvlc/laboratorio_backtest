"""Interfaz web local (FastAPI + dashboard) para el laboratorio de backtesting."""

from laboratorio.web.app import app, run_server

__all__ = ["app", "run_server"]

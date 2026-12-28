"""Experiment tracker inmutable en SQLite (contador N_trials y guardia de Holdout)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class HoldoutAlreadyUsedError(RuntimeError):
    """Se lanza si se intenta evaluar el Holdout Vault mas de una vez para un experimento."""


class ExperimentRegistry:
    """Almacenamiento append-only en SQLite de todas las corridas del laboratorio."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS experiments (
                    trial_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    exp_id TEXT NOT NULL,
                    experiment_name TEXT NOT NULL,
                    strategy_name TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    git_commit TEXT NOT NULL,
                    data_sha256 TEXT NOT NULL,
                    random_seed INTEGER NOT NULL,
                    params_json TEXT NOT NULL,
                    sharpe REAL,
                    total_return REAL,
                    max_drawdown REAL,
                    n_trades INTEGER,
                    verdict TEXT NOT NULL,
                    output_dir TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()

    def count_trials(self, strategy_name: str | None = None) -> int:
        """Devuelve el numero acumulado de intentos (incluidos descartados)."""
        conn = self._connect()
        try:
            if strategy_name:
                cur = conn.execute(
                    "SELECT COUNT(*) FROM experiments WHERE strategy_name = ?",
                    (strategy_name,),
                )
            else:
                cur = conn.execute("SELECT COUNT(*) FROM experiments")
            row = cur.fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()

    def has_holdout_run(self, experiment_name: str) -> bool:
        """Comprueba si el Holdout Vault ya fue evaluado para este experimento."""
        conn = self._connect()
        try:
            cur = conn.execute(
                "SELECT COUNT(*) FROM experiments WHERE experiment_name = ? AND phase = 'holdout'",
                (experiment_name,),
            )
            row = cur.fetchone()
            return bool(row and row[0] > 0)
        finally:
            conn.close()

    def get_trial_sharpes(self, strategy_name: str | None = None) -> list[float]:
        """Obtiene los Sharpes historicos registrados para estimar varianza de DSR."""
        conn = self._connect()
        try:
            if strategy_name:
                cur = conn.execute(
                    "SELECT sharpe FROM experiments "
                    "WHERE strategy_name = ? AND sharpe IS NOT NULL",
                    (strategy_name,),
                )
            else:
                cur = conn.execute(
                    "SELECT sharpe FROM experiments WHERE sharpe IS NOT NULL"
                )
            return [float(r[0]) for r in cur.fetchall()]
        finally:
            conn.close()

    def record_run(
        self,
        *,
        exp_id: str,
        experiment_name: str,
        strategy_name: str,
        phase: str,
        git_commit: str,
        data_sha256: str,
        random_seed: int,
        params: dict[str, Any],
        sharpe: float | None,
        total_return: float | None,
        max_drawdown: float | None,
        n_trades: int | None,
        verdict: str,
        output_dir: str,
        allow_repeat_holdout: bool = False,
    ) -> int:
        """Registra un intento y devuelve el trial_id asignado."""
        if phase == "holdout" and not allow_repeat_holdout:
            if self.has_holdout_run(experiment_name):
                raise HoldoutAlreadyUsedError(
                    f"El Holdout Vault de '{experiment_name}' ya fue evaluado una vez. "
                    "No se permite re-evaluarlo para evitar contaminacion OOS."
                )

        conn = self._connect()
        try:
            cur = conn.execute(
                """
                INSERT INTO experiments (
                    exp_id, experiment_name, strategy_name, phase, created_at_utc,
                    git_commit, data_sha256, random_seed, params_json,
                    sharpe, total_return, max_drawdown, n_trades, verdict, output_dir
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exp_id,
                    experiment_name,
                    strategy_name,
                    phase,
                    datetime.now(UTC).isoformat(),
                    git_commit,
                    data_sha256,
                    int(random_seed),
                    json.dumps(params, sort_keys=True),
                    sharpe,
                    total_return,
                    max_drawdown,
                    n_trades,
                    verdict,
                    output_dir,
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)
        finally:
            conn.close()

    def list_runs(self) -> list[dict[str, Any]]:
        """Lista todos los experimentos registrados."""
        conn = self._connect()
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute("SELECT * FROM experiments ORDER BY trial_id ASC")
            return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

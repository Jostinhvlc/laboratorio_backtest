"""Capa 4a: Registro inmutable de experimentos (SQLite) para N_trials y Holdout Vault."""

from laboratorio.registro.tracker import ExperimentRegistry, HoldoutAlreadyUsedError

__all__ = ["ExperimentRegistry", "HoldoutAlreadyUsedError"]

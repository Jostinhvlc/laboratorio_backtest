"""Capa 4b: Bateria de falsificacion y pruebas de robustez estadistica."""

from laboratorio.validacion.pruebas import (
    coin_toss_test,
    cscv_pbo,
    deflated_sharpe_ratio,
    friction_stress_test,
    monte_carlo_sequence_test,
    outlier_dependence_test,
    parameter_sensitivity_test,
    purged_walk_forward,
    regime_stress_test,
    silent_failure_test,
    split_dev_holdout,
    timing_latency_test,
)

__all__ = [
    "coin_toss_test",
    "cscv_pbo",
    "deflated_sharpe_ratio",
    "friction_stress_test",
    "monte_carlo_sequence_test",
    "outlier_dependence_test",
    "parameter_sensitivity_test",
    "purged_walk_forward",
    "regime_stress_test",
    "silent_failure_test",
    "split_dev_holdout",
    "timing_latency_test",
]

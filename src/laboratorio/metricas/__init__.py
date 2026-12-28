"""Capa 5a: Calculo de metricas de rendimiento, riesgo, benchmark y costes."""

from laboratorio.metricas.calculo import (
    bootstrap_metric_ci,
    compute_all_metrics,
    compute_benchmark_metrics,
    compute_max_drawdown_stats,
    sharpe_ratio,
)

__all__ = [
    "bootstrap_metric_ci",
    "compute_all_metrics",
    "compute_benchmark_metrics",
    "compute_max_drawdown_stats",
    "sharpe_ratio",
]

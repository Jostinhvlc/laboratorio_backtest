"""Genera ``deploy_seed/`` (datasets sinteticos + experimento demo) para Vercel.

Uso (desde la raiz del repo, con el entorno instalado):

    python scripts/generar_deploy_seed.py

Crea un root temporal aislado (``LAB_PROJECT_ROOT``), materializa 3 activos
sinteticos con presets ``regime`` (600 barras, semilla 42) y ejecuta un
experimento completo en modo local usando la API real del dashboard. Copia a
``deploy_seed/`` solo lo necesario: ``datos/procesado/*.parquet``,
``datos/metadata/*.json``, ``resultados/registry.sqlite`` y la carpeta del
experimento (incluye 12 graficos PNG, informe HTML, metricas y manifiesto).

``app.py`` copia ``deploy_seed/`` a ``/tmp/laboratorio_backtest`` en cada cold
start de Vercel (sin sobrescribir archivos existentes), de modo que el
dashboard arranca con contenido de ejemplo.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
SEED = PROJECT / "deploy_seed"


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="lab_deploy_seed_"))
    print(f"Root temporal: {root}")
    try:
        # Mismo bootstrap que hace app.py en Vercel: configuracion + pyproject (+ .git para el commit).
        shutil.copytree(PROJECT / "configuracion", root / "configuracion")
        shutil.copy2(PROJECT / "pyproject.toml", root / "pyproject.toml")
        if (PROJECT / ".git").is_dir():
            shutil.copytree(PROJECT / ".git", root / ".git")

        os.environ["LAB_PROJECT_ROOT"] = str(root)
        os.environ.pop("VERCEL", None)
        sys.path.insert(0, str(PROJECT / "src"))

        from fastapi.testclient import TestClient  # noqa: E402
        from laboratorio.web.app import app  # noqa: E402

        client = TestClient(app)
        health = client.get("/api/health")
        assert health.status_code == 200, health.text

        mat = client.post(
            "/api/synthetic/materialize",
            json={
                "symbols": ["ACTIVO_A", "ACTIVO_B", "ACTIVO_C"],
                "market_profile": "cripto",
                "preset": "regime",
                "n_bars": 600,
                "seed": 42,
                "correlation": 0.35,
                "overwrite": True,
            },
        )
        assert mat.status_code == 200, mat.text
        print("Materializado:", mat.json().get("status"))

        run = client.post(
            "/api/experiments/run",
            json={
                "mode": "real",
                "experiment_name": "Demo inicial (sintetico regime)",
                "hypothesis": (
                    "Ejemplo pre-cargado: cruce de medias causales sobre datos "
                    "sinteticos regimen con gestion ATR."
                ),
                "strategy_name": "cruce_medias",
                "market_profile": "cripto",
                "symbols": ["ACTIVO_A", "ACTIVO_B", "ACTIVO_C"],
                "benchmark_symbol": "ACTIVO_A",
                "n_bars_demo": 600,
                "synthetic_preset": "regime",
                "synthetic_correlation": 0.35,
                "coin_toss_simulations": 300,
                "monte_carlo_simulations": 300,
                "walk_forward_splits": 3,
                "purge_bars": 3,
                "embargo_bars": 3,
                "random_seed": 42,
            },
        )
        assert run.status_code == 200, run.text
        payload = run.json()
        exp_id = payload["exp_id"]
        print(f"Experimento: {exp_id} | verdict={payload['verdict']} | data_source={payload['data_source']}")

        detail = client.get(f"/api/experiments/{exp_id}")
        assert detail.status_code == 200, detail.text
        assert client.get(f"/api/experiments/{exp_id}/report").status_code == 200

        if SEED.exists():
            shutil.rmtree(SEED)
        (SEED / "datos" / "procesado").mkdir(parents=True)
        (SEED / "datos" / "metadata").mkdir(parents=True)
        (SEED / "resultados").mkdir(parents=True)

        for f in (root / "datos" / "procesado").glob("*.parquet"):
            shutil.copy2(f, SEED / "datos" / "procesado" / f.name)
        for f in (root / "datos" / "metadata").glob("*"):
            if f.is_file():
                shutil.copy2(f, SEED / "datos" / "metadata" / f.name)
        shutil.copy2(root / "resultados" / "registry.sqlite", SEED / "resultados" / "registry.sqlite")
        shutil.copytree(root / "resultados" / exp_id, SEED / "resultados" / exp_id)

        files = [p for p in SEED.rglob("*") if p.is_file()]
        total_mb = sum(p.stat().st_size for p in files) / (1024 * 1024)
        print(f"Semilla lista en {SEED}: {len(files)} archivos, {total_mb:.2f} MB")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()

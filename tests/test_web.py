"""Tests de integracion de estrategias nuevas (invarianza causal), heatmap 2D y API web."""

from __future__ import annotations

import importlib
import io
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from laboratorio.config import load_market_profile
from laboratorio.estrategias import DonchianBreakoutStrategy, ReversionRSIStrategy
from laboratorio.ingesta.sintetica import generate_multi_asset_dataset
from laboratorio.motor import NautilusBacktestEngine as BacktestEngine
from laboratorio.validacion.pruebas import parameter_heatmap_2d
from laboratorio.web.app import app


@pytest.mark.parametrize(
    ("strategy_cls", "params"),
    [
        (DonchianBreakoutStrategy, {"entry_window": 18, "exit_window": 8, "stop_loss_atr": 2.0}),
        (
            ReversionRSIStrategy,
            {"rsi_window": 12, "oversold": 32.0, "overbought": 68.0, "exit_level": 50.0},
        ),
    ],
)
def test_new_strategies_truncation_causal_invariance(strategy_cls: type, params: dict) -> None:
    bars = generate_multi_asset_dataset(["A", "B"], n_bars=240, seed=19, regime_switch=True)
    cut_ts = bars["A"].index[160]
    trunc_bars = {sym: df.loc[df.index <= cut_ts] for sym, df in bars.items()}

    eng = BacktestEngine(load_market_profile("cripto"), initial_capital=50_000.0, max_positions=2)
    strat = strategy_cls(params=params)
    res_full = eng.run(bars, strategy=strat)
    res_trunc = eng.run(trunc_bars, strategy=strat)

    eq_full_slice = res_full.equity_curve.loc[res_full.equity_curve.index <= cut_ts]
    pd.testing.assert_frame_equal(eq_full_slice, res_trunc.equity_curve, check_freq=False)


def test_parameter_heatmap_2d_shape() -> None:
    bars = generate_multi_asset_dataset(["A"], n_bars=180, seed=5)
    eng = BacktestEngine(load_market_profile("cripto"), initial_capital=25_000.0, max_positions=1)
    hm = parameter_heatmap_2d(
        bars,
        eng,
        DonchianBreakoutStrategy,
        {"entry_window": 20, "exit_window": 10, "atr_window": 14, "stop_loss_atr": 2.0},
        "entry_window",
        "exit_window",
        multipliers=(0.8, 1.0, 1.2),
    )
    assert len(hm["x_values"]) == 3
    assert len(hm["y_values"]) == 3
    assert len(hm["z"]) == 3 and len(hm["z"][0]) == 3


def test_web_api_overview_upload_semicolon_preview_and_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Aislar el root del proyecto en tmp_path para no ensuciar datos reales
    (tmp_path / "configuracion" / "mercados").mkdir(parents=True)
    real_mkt = Path("configuracion/mercados/cripto.yaml").read_text(encoding="utf-8")
    (tmp_path / "configuracion" / "mercados" / "cripto.yaml").write_text(real_mkt, encoding="utf-8")
    (tmp_path / "resultados").mkdir(parents=True)

    web_mod = importlib.import_module("laboratorio.web.app")
    monkeypatch.setattr(web_mod, "_get_root", lambda: tmp_path)
    client = TestClient(app)

    ov = client.get("/api/overview").json()
    assert set(ov["strategies"]) == {"cruce_medias", "donchian_breakout", "reversion_rsi"}
    assert "donchian_breakout" in ov["strategy_schemas"]

    # CSV con separador ';' (formato Excel europeo)
    df = generate_multi_asset_dataset(["TESTSEM"], n_bars=40, seed=3)["TESTSEM"]
    csv_bytes = df.reset_index().to_csv(index=False, sep=";").encode("utf-8")
    res_up = client.post(
        "/api/data/upload",
        data={"symbol": "TESTSEM", "market": "cripto", "source_timezone": "UTC"},
        files={"file": ("testsem.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert res_up.status_code == 200
    assert res_up.json()["metadata"]["row_count"] == 40

    prev = client.get("/api/data/TESTSEM/preview")
    assert prev.status_code == 200
    assert len(prev.json()["head"]) == 5

    # Archivo con vela imposible debe devolver 400
    bad_df = df.copy()
    bad_df.iloc[3, bad_df.columns.get_loc("high")] = bad_df.iloc[3]["low"] - 5.0
    bad_bytes = bad_df.reset_index().to_csv(index=False).encode("utf-8")
    res_bad = client.post(
        "/api/data/upload",
        data={"symbol": "BAD", "market": "cripto", "source_timezone": "UTC"},
        files={"file": ("bad.csv", io.BytesIO(bad_bytes), "text/csv")},
    )
    assert res_bad.status_code == 400
    assert "Integridad OHLCV" in res_bad.json()["detail"]

    # Verificar endpoint de reporte HTML con una corrida demo minima
    res_run = client.post(
        "/api/experiments/run",
        json={
            "mode": "demo",
            "experiment_name": "smoke_web",
            "strategy_name": "donchian_breakout",
            "market_profile": "cripto",
            "symbols": ["A", "B"],
            "benchmark_symbol": "A",
            "n_bars_demo": 300,
            "coin_toss_simulations": 100,
            "monte_carlo_simulations": 100,
            "walk_forward_splits": 3,
            "strategy_params": {
                "entry_window": 20,
                "exit_window": 10,
                "atr_window": 14,
                "stop_loss_atr": 2.0,
                "take_profit_atr": 0.0,
            },
        },
    )
    assert res_run.status_code == 200
    exp_id = res_run.json()["exp_id"]
    rep = client.get(f"/api/experiments/{exp_id}/report")
    assert rep.status_code == 200
    assert "data:image/png;base64," in rep.text

    # Verificar que los graficos PNG salen en tema oscuro (sin fondo blanco)
    chart_png = tmp_path / "resultados" / exp_id / "graficos" / "01_equity_drawdown.png"
    assert chart_png.exists()
    import matplotlib.image as mpimg

    img = mpimg.imread(chart_png)
    # Esquina superior izquierda debe ser oscura (#0d1014 -> ~0.05, 0.06, 0.08)
    assert float(img[0, 0, :3].mean()) < 0.2

    # Comparador lado a lado incluye friction_2x_survives
    cmp_res = client.get(f"/api/experiments/compare?exp_a={exp_id}&exp_b={exp_id}")
    assert cmp_res.status_code == 200
    assert cmp_res.json()["a"]["exp_id"] == exp_id
    assert cmp_res.json()["b"]["strategy"] == "donchian_breakout"
    assert "friction_2x_survives" in cmp_res.json()["a"]

    # Verificar endpoint de detalle con monthly_returns, side_breakdown, benchmark y CSV
    detail = client.get(f"/api/experiments/{exp_id}")
    assert detail.status_code == 200
    d_json = detail.json()
    assert isinstance(d_json["monthly_returns"], list) and len(d_json["monthly_returns"]) >= 1
    assert set(d_json["side_breakdown"].keys()) == {"all", "long", "short"}
    assert any("benchmark_equity" in pt for pt in d_json["equity_series"])
    assert all("category" in c for c in d_json["charts"])

    csv_res = client.get(f"/api/experiments/{exp_id}/trades.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers.get("content-type", "")

    # Holdout status antes y despues
    st_before = client.get("/api/holdout-status?experiment_name=smoke_holdout_409")
    assert st_before.json()["used"] is False

    # Holdout Vault: primera vez OK (200), segunda vez 409 Conflict
    ho_payload = {
        "mode": "demo",
        "evaluate_holdout": True,
        "experiment_name": "smoke_holdout_409",
        "strategy_name": "donchian_breakout",
        "market_profile": "cripto",
        "symbols": ["A"],
        "benchmark_symbol": "A",
        "n_bars_demo": 300,
        "strategy_params": {
            "entry_window": 20,
            "exit_window": 10,
            "atr_window": 14,
            "stop_loss_atr": 2.0,
            "take_profit_atr": 0.0,
        },
    }
    ho_1 = client.post("/api/experiments/run", json=ho_payload)
    assert ho_1.status_code == 200
    st_after = client.get("/api/holdout-status?experiment_name=smoke_holdout_409")
    assert st_after.json()["used"] is True
    ho_2 = client.post("/api/experiments/run", json=ho_payload)
    assert ho_2.status_code == 409

    # Mapeo manual de columnas
    renamed = df.reset_index().rename(
        columns={
            "timestamp": "MiFecha",
            "open": "Ap",
            "high": "Mx",
            "low": "Mn",
            "close": "Ci",
            "volume": "Vl",
        }
    )
    map_bytes = renamed.to_csv(index=False).encode("utf-8")
    res_map = client.post(
        "/api/data/upload",
        data={
            "symbol": "MAPTEST",
            "market": "cripto",
            "column_map_json": (
                '{"MiFecha":"timestamp","Ap":"open","Mx":"high",'
                '"Mn":"low","Ci":"close","Vl":"volume"}'
            ),
        },
        files={"file": ("map.csv", io.BytesIO(map_bytes), "text/csv")},
    )
    assert res_map.status_code == 200
    assert res_map.json()["metadata"]["row_count"] == 40

    # Borrado seguro
    res_del = client.delete("/api/data/MAPTEST")
    assert res_del.status_code == 200
    assert client.get("/api/data/MAPTEST/preview").status_code == 404


def test_web_synthetic_preview_materialize_and_real_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "configuracion" / "mercados").mkdir(parents=True)
    real_mkt = Path("configuracion/mercados/cripto.yaml").read_text(encoding="utf-8")
    (tmp_path / "configuracion" / "mercados" / "cripto.yaml").write_text(real_mkt, encoding="utf-8")
    (tmp_path / "resultados").mkdir(parents=True)

    web_mod = importlib.import_module("laboratorio.web.app")
    monkeypatch.setattr(web_mod, "_get_root", lambda: tmp_path)
    client = TestClient(app)

    ov = client.get("/api/overview").json()
    preset_names = {p["name"] for p in ov["synthetic_presets"]}
    assert {"random_walk", "regime", "trend", "vol_clustering", "crisis"} <= preset_names
    assert ov["has_local_data"] is False

    base = {
        "symbols": ["SYN_A", "SYN_B"],
        "market_profile": "cripto",
        "preset": "regime",
        "n_bars": 300,
        "seed": 7,
        "correlation": 0.5,
    }
    prev = client.post("/api/synthetic/preview", json=base)
    assert prev.status_code == 200
    body = prev.json()
    assert body["periods_per_year"] == 365
    assert len(body["symbols"]) == 2
    assert all(s["bars"] == 300 and s["volatility_annual_pct"] > 0 for s in body["symbols"])
    assert body["avg_realized_correlation"] is not None

    bad = client.post("/api/synthetic/preview", json={**base, "preset": "inventado"})
    assert bad.status_code == 400

    mat = client.post("/api/synthetic/materialize", json={**base, "overwrite": True})
    assert mat.status_code == 200
    assert len(mat.json()["datasets"]) == 2
    assert (tmp_path / "datos" / "procesado" / "SYN_A.parquet").exists()
    assert (tmp_path / "datos" / "metadata" / "SYN_B.json").exists()
    ov2 = client.get("/api/overview").json()
    assert ov2["has_local_data"] is True
    assert {d["symbol"] for d in ov2["datasets"]} == {"SYN_A", "SYN_B"}

    # Modo real sin simbolos locales: fallback sintetico automatico
    payload = {
        "mode": "real",
        "experiment_name": "fallback_web",
        "strategy_name": "cruce_medias",
        "market_profile": "cripto",
        "symbols": ["MISSING_A", "MISSING_B"],
        "benchmark_symbol": "MISSING_A",
        "n_bars_demo": 300,
        "synthetic_preset": "trend",
        "coin_toss_simulations": 100,
        "monte_carlo_simulations": 100,
        "walk_forward_splits": 3,
    }
    res = client.post("/api/experiments/run", json=payload)
    assert res.status_code == 200, res.text
    assert res.json()["data_source"] == "synthetic_fallback"
    manifest = client.get(f"/api/experiments/{res.json()['exp_id']}").json()["manifest"]
    assert manifest["data_source"] == "synthetic_fallback"

    # Sin fallback: error 400 claro
    res_off = client.post(
        "/api/experiments/run",
        json={**payload, "experiment_name": "fallback_off", "auto_fallback_synthetic": False},
    )
    assert res_off.status_code == 400
    assert "MISSING_A" in res_off.json()["detail"]

    # Modo real con datasets locales: usa local
    res_local = client.post(
        "/api/experiments/run",
        json={
            **payload,
            "experiment_name": "local_ok",
            "symbols": ["SYN_A", "SYN_B"],
            "benchmark_symbol": "SYN_A",
        },
    )
    assert res_local.status_code == 200, res_local.text
    assert res_local.json()["data_source"] == "local"


def test_web_data_catalog_inspect_detail_and_chart_only_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "configuracion" / "mercados").mkdir(parents=True)
    real_mkt = Path("configuracion/mercados/cripto.yaml").read_text(encoding="utf-8")
    (tmp_path / "configuracion" / "mercados" / "cripto.yaml").write_text(real_mkt, encoding="utf-8")
    (tmp_path / "resultados").mkdir(parents=True)

    web_mod = importlib.import_module("laboratorio.web.app")
    monkeypatch.setattr(web_mod, "_get_root", lambda: tmp_path)
    client = TestClient(app)

    df = generate_multi_asset_dataset(["CAT_A"], n_bars=60, seed=11)["CAT_A"]
    csv_std = df.reset_index().to_csv(index=False).encode("utf-8")

    # 1) Inspect con columnas estandar: autodeteccion y validacion OK
    r_ok = client.post(
        "/api/data/inspect",
        data={"source_timezone": "UTC", "market": "cripto"},
        files={"file": ("cat_a.csv", io.BytesIO(csv_std), "text/csv")},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["ok"] is True and body["validated"] is True and body["needs_mapping"] is False
    assert body["rows"] == 60
    assert "quality" in body and 0 <= body["quality"]["quality_score"] <= 100
    assert body["quality"]["quality_grade"] in {"A", "B", "C", "D"}
    assert body["raw_rows"] == 60
    assert set(body["suggested_map"]) >= {"timestamp", "open", "high", "low", "close"}

    # 2) Inspect con encabezados desconocidos: pide mapeo manual
    custom = df.reset_index().rename(
        columns={
            "timestamp": "MiFecha",
            "open": "Ap",
            "high": "Mx",
            "low": "Mn",
            "close": "Ci",
            "volume": "Vl",
        }
    )
    csv_custom = custom.to_csv(index=False).encode("utf-8")
    r_map = client.post(
        "/api/data/inspect",
        data={"source_timezone": "UTC", "market": "cripto"},
        files={"file": ("custom.csv", io.BytesIO(csv_custom), "text/csv")},
    )
    assert r_map.status_code == 200
    b_map = r_map.json()
    assert b_map["ok"] is False and b_map["needs_mapping"] is True
    assert "mapeo" in b_map["error"].lower()
    assert b_map["suggested_map"] == {}
    assert b_map["raw_preview"] and len(b_map["raw_preview"]) <= 8

    # 3) Inspect con mapeo manual: valida
    mapping = (
        '{"MiFecha":"timestamp","Ap":"open","Mx":"high","Mn":"low","Ci":"close","Vl":"volume"}'
    )
    r_mapped = client.post(
        "/api/data/inspect",
        data={"source_timezone": "UTC", "market": "cripto", "column_map_json": mapping},
        files={"file": ("custom.csv", io.BytesIO(csv_custom), "text/csv")},
    )
    assert r_mapped.status_code == 200
    assert r_mapped.json()["ok"] is True and r_mapped.json()["validated"] is True
    assert r_mapped.json()["rows"] == 60

    # 4) Inspect con vela imposible: error de integridad sin persistir
    bad = df.copy()
    bad.iloc[4, bad.columns.get_loc("high")] = bad.iloc[4]["low"] - 2.0
    r_bad = client.post(
        "/api/data/inspect",
        data={"source_timezone": "UTC", "market": "cripto"},
        files={
            "file": (
                "bad.csv",
                io.BytesIO(bad.reset_index().to_csv(index=False).encode()),
                "text/csv",
            )
        },
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["ok"] is False and r_bad.json()["needs_mapping"] is False
    assert "Integridad OHLCV" in r_bad.json()["error"]

    # 5) Formato no soportado -> 400
    r_ext = client.post(
        "/api/data/inspect",
        data={"source_timezone": "UTC", "market": "cripto"},
        files={"file": ("notas.txt", io.BytesIO(b"hola"), "text/plain")},
    )
    assert r_ext.status_code == 400

    # 6) Ingesta y overview enriquecido
    r_up = client.post(
        "/api/data/upload",
        data={"symbol": "CAT_A", "market": "cripto", "source_timezone": "UTC"},
        files={"file": ("cat_a.csv", io.BytesIO(csv_std), "text/csv")},
    )
    assert r_up.status_code == 200
    ov = client.get("/api/overview").json()
    ds = next(d for d in ov["datasets"] if d["symbol"] == "CAT_A")
    assert ds["source_type"] == "local"
    assert ds["quality"]["quality_grade"] in {"A", "B", "C", "D"}
    assert isinstance(ds["sparkline"], list) and len(ds["sparkline"]) >= 2
    assert isinstance(ds["coverage_strip"], list) and len(ds["coverage_strip"]) >= 12
    assert ds["total_return_pct"] is not None
    assert ds["bars_per_year"] == 365

    # 7) Detalle del dataset para drawer
    det = client.get("/api/data/CAT_A/detail")
    assert det.status_code == 200
    dj = det.json()
    assert dj["symbol"] == "CAT_A" and dj["row_count"] == 60
    assert dj["metadata"]["sha256"] == ds["sha256"]
    assert dj["summary"]["return_pct"] is not None
    assert len(dj["series"]) >= 2 and "t" in dj["series"][0]
    assert any(row["name"] == "close" for row in dj["schema"])
    assert len(dj["head"]) == 6 and len(dj["tail"]) == 6
    assert isinstance(dj["gaps_total"], int)
    assert client.get("/api/data/NOPE/detail").status_code == 404

    # 8) Dataset sintetico se marca como synthetic
    mat = client.post(
        "/api/synthetic/materialize",
        json={
            "symbols": ["SYN_Z"],
            "market_profile": "cripto",
            "preset": "trend",
            "n_bars": 260,
            "seed": 3,
            "overwrite": True,
        },
    )
    assert mat.status_code == 200
    ov2 = client.get("/api/overview").json()
    ds_syn = next(d for d in ov2["datasets"] if d["symbol"] == "SYN_Z")
    assert ds_syn["source_type"] == "synthetic"
    assert len(ds_syn["sparkline"]) >= 2

    # 9) Experimento: detalle con series para charts SVG y reporte chart-only
    run = client.post(
        "/api/experiments/run",
        json={
            "mode": "demo",
            "experiment_name": "chart_only_web",
            "strategy_name": "cruce_medias",
            "market_profile": "cripto",
            "symbols": ["A", "B"],
            "benchmark_symbol": "A",
            "n_bars_demo": 360,
            "coin_toss_simulations": 100,
            "monte_carlo_simulations": 100,
            "walk_forward_splits": 3,
        },
    )
    assert run.status_code == 200, run.text
    exp_id = run.json()["exp_id"]
    detail = client.get(f"/api/experiments/{exp_id}").json()
    assert isinstance(detail["period_returns_pct"], list)
    assert len(detail["period_returns_pct"]) > 10
    assert isinstance(detail["benchmark_points"], list)
    assert detail["benchmark_points"] and {"s", "b"} <= set(detail["benchmark_points"][0])

    exp_dir = tmp_path / "resultados" / exp_id
    assert (exp_dir / "graficos" / "12_perfil_metricas.png").exists()
    report = client.get(f"/api/experiments/{exp_id}/report")
    assert report.status_code == 200
    assert "Métricas principales" not in report.text
    assert "<table" not in report.text
    assert "Perfil de métricas" in report.text
    assert report.text.count("<figure>") >= 10

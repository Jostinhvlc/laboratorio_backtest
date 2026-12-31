"""Tests para ParquetDataCatalog wrapper."""

from __future__ import annotations

import tempfile
from pathlib import Path

from laboratorio.ingesta.nautilus_catalog import NautilusParquetCatalog
from laboratorio.ingesta.nautilus_feed import build_instrument_catalog
from laboratorio.schemas import MarketProfile


def _sample_profile() -> MarketProfile:
    return MarketProfile(
        name="test",
        periods_per_year=252,
        tick_size=0.01,
        step_size=0.0001,
        commission_pct=0.001,
        min_commission=1.0,
        slippage_bps=5.0,
        spread_bps=4.0,
        short_borrow_fee_annual=0.02,
        funding_rate_per_period=0.0001,
        max_volume_participation=0.10,
        risk_free_rate_annual=0.04,
    )


def test_write_and_list_instruments() -> None:
    """Se escriben y listan instrumentos en el catalogo Parquet."""
    with tempfile.TemporaryDirectory() as tmpdir:
        catalog = NautilusParquetCatalog(tmpdir)
        instruments = build_instrument_catalog(
            ["AAPL", "MSFT"],
            {
                "AAPL": _sample_profile(),
                "MSFT": _sample_profile(),
            },
        )
        catalog.write_instruments(list(instruments.values()))

        listed = catalog.list_instruments()
        assert "AAPL.LAB" in listed
        assert "MSFT.LAB" in listed

        inst = catalog.get_instrument("AAPL.LAB")
        assert inst is not None
        assert str(inst.id) == "AAPL.LAB"


def test_catalog_path_creation() -> None:
    """El catalogo crea el directorio si no existe."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cat_dir = Path(tmpdir) / "nuevo_catalogo"
        NautilusParquetCatalog(cat_dir)
        assert cat_dir.exists()

"""Tests para adaptadores de datos de libro de ordenes y ticks."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
from nautilus_trader.model.identifiers import InstrumentId

from laboratorio.ingesta.nautilus_ticks import (
    OrderBookSnapshot,
    TickBuffer,
    create_quote_tick,
    create_trade_tick,
    dataframe_to_quote_ticks,
    dataframe_to_trade_ticks,
    quote_tick_to_snapshot,
)


def test_create_trade_tick() -> None:
    """Se crea un TradeTick valido."""
    iid = InstrumentId.from_str("AAPL.SANDBOX")
    tick = create_trade_tick(
        instrument_id=iid,
        timestamp_ns=1_000_000_000,
        price=150.50,
        size=100.0,
    )
    assert tick.instrument_id == iid
    assert float(tick.price) == 150.50
    assert float(tick.size) == 100.0


def test_create_quote_tick() -> None:
    """Se crea un QuoteTick valido."""
    iid = InstrumentId.from_str("AAPL.SANDBOX")
    tick = create_quote_tick(
        instrument_id=iid,
        timestamp_ns=1_000_000_000,
        bid_price=150.45,
        bid_size=10.0,
        ask_price=150.55,
        ask_size=15.0,
    )
    assert float(tick.bid_price) == 150.45
    assert float(tick.ask_price) == 150.55
    assert float(tick.bid_size) == 10.0
    assert float(tick.ask_size) == 15.0


def test_tick_buffer() -> None:
    """TickBuffer almacena y recupera ticks."""
    buffer = TickBuffer(max_size=100)
    iid = InstrumentId.from_str("AAPL.SANDBOX")

    trade_tick = create_trade_tick(iid, 1_000_000_000, 150.0, 100.0)
    quote_tick = create_quote_tick(iid, 1_000_000_000, 149.9, 10.0, 150.1, 15.0)

    buffer.add_trade_tick(trade_tick)
    buffer.add_quote_tick(quote_tick)

    assert buffer.get_latest_trade() is trade_tick
    assert buffer.get_latest_quote() is quote_tick
    assert buffer.get_latest_order_book() is None


def test_dataframe_to_trade_ticks() -> None:
    """Se convierte un DataFrame a lista de TradeTick."""
    df = pd.DataFrame({
        "timestamp": [
            datetime(2024, 1, 1, 9, 30, tzinfo=UTC),
            datetime(2024, 1, 1, 9, 31, tzinfo=UTC),
        ],
        "price": [100.0, 101.0],
        "size": [1000.0, 1100.0],
    })
    iid = InstrumentId.from_str("AAPL.SANDBOX")
    ticks = dataframe_to_trade_ticks(df, iid)
    assert len(ticks) == 2
    assert float(ticks[0].price) == 100.0
    assert float(ticks[1].price) == 101.0


def test_dataframe_to_quote_ticks() -> None:
    """Se convierte un DataFrame a lista de QuoteTick."""
    df = pd.DataFrame({
        "timestamp": [datetime(2024, 1, 1, 9, 30, tzinfo=UTC)],
        "bid_price": [100.0],
        "bid_size": [10.0],
        "ask_price": [101.0],
        "ask_size": [15.0],
    })
    iid = InstrumentId.from_str("AAPL.SANDBOX")
    ticks = dataframe_to_quote_ticks(df, iid)
    assert len(ticks) == 1
    assert float(ticks[0].bid_price) == 100.0
    assert float(ticks[0].ask_price) == 101.0


def test_quote_tick_to_snapshot() -> None:
    """QuoteTick se convierte a OrderBookSnapshot (L1)."""
    iid = InstrumentId.from_str("AAPL.SANDBOX")
    tick = create_quote_tick(
        instrument_id=iid,
        timestamp_ns=1_000_000_000,
        bid_price=100.0,
        bid_size=10.0,
        ask_price=101.0,
        ask_size=15.0,
    )
    snapshot = quote_tick_to_snapshot(tick)
    assert snapshot.symbol == "AAPL"
    assert snapshot.best_bid() == 100.0
    assert snapshot.best_ask() == 101.0
    assert snapshot.mid_price() == 100.5
    assert snapshot.spread() == 1.0


def test_order_book_spread_bps() -> None:
    """El spread en puntos básicos se calcula correctamente."""
    snapshot = OrderBookSnapshot(symbol="AAPL", timestamp=datetime.now(UTC))
    snapshot.bids = [(100.0, 10.0)]
    snapshot.asks = [(101.0, 15.0)]
    spread_bps = snapshot.spread_bps()
    expected = (1.0 / 100.5) * 10000.0
    assert abs(spread_bps - expected) < 1e-6


def test_order_book_no_spread_when_empty() -> None:
    """Sin bids/asks, spread es None."""
    snapshot = OrderBookSnapshot(symbol="AAPL", timestamp=datetime.now(UTC))
    assert snapshot.best_bid() is None
    assert snapshot.best_ask() is None
    assert snapshot.mid_price() is None
    assert snapshot.spread() is None
    assert snapshot.spread_bps() is None

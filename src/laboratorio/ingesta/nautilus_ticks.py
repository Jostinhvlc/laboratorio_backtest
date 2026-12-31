"""Adaptadores de datos de libro de órdenes y ticks para NautilusTrader.

Proporciona conversión entre datos de ticks/libro del laboratorio y los tipos
nativos de NautilusTrader (TradeTick, QuoteTick, OrderBookDelta, OrderBookDepth10).
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime

import pandas as pd
from nautilus_trader.model.data import (
    OrderBookDelta,
    OrderBookDepth10,
    QuoteTick,
    TradeTick,
)
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.identifiers import InstrumentId, TradeId
from nautilus_trader.model.objects import Price, Quantity


class OrderBookSnapshot:
    """Snapshot del libro de órdenes para un símbolo."""

    def __init__(self, symbol: str, timestamp: datetime) -> None:
        self.symbol = symbol
        self.timestamp = timestamp
        self.bids: list[tuple[float, float]] = []  # (price, size)
        self.asks: list[tuple[float, float]] = []  # (price, size)

    def best_bid(self) -> float | None:
        """Retorna el mejor precio de oferta (bid) o None."""
        return self.bids[0][0] if self.bids else None

    def best_ask(self) -> float | None:
        """Retorna el mejor precio de demanda (ask) o None."""
        return self.asks[0][0] if self.asks else None

    def mid_price(self) -> float | None:
        """Retorna el precio medio (mid) o None."""
        bid = self.best_bid()
        ask = self.best_ask()
        if bid is None or ask is None:
            return None
        return (bid + ask) / 2.0

    def spread(self) -> float | None:
        """Retorna el spread (ask - bid) o None."""
        bid = self.best_bid()
        ask = self.best_ask()
        if bid is None or ask is None:
            return None
        return ask - bid

    def spread_bps(self) -> float | None:
        """Retorna el spread en puntos básicos o None."""
        spread = self.spread()
        mid = self.mid_price()
        if spread is None or mid is None or mid == 0:
            return None
        return (spread / mid) * 10000.0


class TickBuffer:
    """Buffer circular de ticks para un símbolo."""

    def __init__(self, max_size: int = 10_000) -> None:
        self.max_size = max_size
        self.trade_ticks: deque[TradeTick] = deque(maxlen=max_size)
        self.quote_ticks: deque[QuoteTick] = deque(maxlen=max_size)
        self.order_book_deltas: deque[OrderBookDelta] = deque(maxlen=max_size)
        self.order_book_snapshots: deque[OrderBookDepth10] = deque(maxlen=max_size)

    def add_trade_tick(self, tick: TradeTick) -> None:
        self.trade_ticks.append(tick)

    def add_quote_tick(self, tick: QuoteTick) -> None:
        self.quote_ticks.append(tick)

    def add_order_book_delta(self, delta: OrderBookDelta) -> None:
        self.order_book_deltas.append(delta)

    def add_order_book_snapshot(self, snapshot: OrderBookDepth10) -> None:
        self.order_book_snapshots.append(snapshot)

    def get_latest_quote(self) -> QuoteTick | None:
        return self.quote_ticks[-1] if self.quote_ticks else None

    def get_latest_trade(self) -> TradeTick | None:
        return self.trade_ticks[-1] if self.trade_ticks else None

    def get_latest_order_book(self) -> OrderBookDepth10 | None:
        return self.order_book_snapshots[-1] if self.order_book_snapshots else None


def create_trade_tick(
    instrument_id: InstrumentId,
    timestamp_ns: int,
    price: float,
    size: float,
    aggressor_side: AggressorSide = AggressorSide.NO_AGGRESSOR,
) -> TradeTick:
    """Crea un TradeTick de NautilusTrader."""
    return TradeTick(
        instrument_id=instrument_id,
        price=Price.from_str(str(price)),
        size=Quantity.from_str(str(size)),
        aggressor_side=aggressor_side,
        trade_id=TradeId(f"T{timestamp_ns}"),
        ts_event=timestamp_ns,
        ts_init=timestamp_ns,
    )


def create_quote_tick(
    instrument_id: InstrumentId,
    timestamp_ns: int,
    bid_price: float,
    bid_size: float,
    ask_price: float,
    ask_size: float,
) -> QuoteTick:
    """Crea un QuoteTick de NautilusTrader."""
    return QuoteTick(
        instrument_id,
        Price.from_str(str(bid_price)),
        Price.from_str(str(ask_price)),
        Quantity.from_str(str(bid_size)),
        Quantity.from_str(str(ask_size)),
        timestamp_ns,
        timestamp_ns,
    )


def dataframe_to_trade_ticks(
    df: pd.DataFrame,
    instrument_id: InstrumentId,
    price_col: str = "price",
    size_col: str = "size",
    ts_col: str = "timestamp",
) -> list[TradeTick]:
    """Convierte un DataFrame de trades a lista de TradeTick."""
    ticks: list[TradeTick] = []
    for _, row in df.iterrows():
        ts = pd.Timestamp(row[ts_col])
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        ts_ns = int(ts.timestamp() * 1_000_000_000)
        ticks.append(
            create_trade_tick(
                instrument_id=instrument_id,
                timestamp_ns=ts_ns,
                price=float(row[price_col]),
                size=float(row[size_col]),
            )
        )
    return ticks


def dataframe_to_quote_ticks(
    df: pd.DataFrame,
    instrument_id: InstrumentId,
    bid_price_col: str = "bid_price",
    bid_size_col: str = "bid_size",
    ask_price_col: str = "ask_price",
    ask_size_col: str = "ask_size",
    ts_col: str = "timestamp",
) -> list[QuoteTick]:
    """Convierte un DataFrame de cotizaciones a lista de QuoteTick."""
    ticks: list[QuoteTick] = []
    for _, row in df.iterrows():
        ts = pd.Timestamp(row[ts_col])
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")
        ts_ns = int(ts.timestamp() * 1_000_000_000)
        ticks.append(
            create_quote_tick(
                instrument_id=instrument_id,
                timestamp_ns=ts_ns,
                bid_price=float(row[bid_price_col]),
                bid_size=float(row[bid_size_col]),
                ask_price=float(row[ask_price_col]),
                ask_size=float(row[ask_size_col]),
            )
        )
    return ticks


def order_book_delta_to_snapshot(
    delta: OrderBookDelta,
) -> OrderBookSnapshot:
    """Convierte un OrderBookDelta a OrderBookSnapshot."""
    symbol = str(delta.instrument_id).split(".")[0]
    ts = datetime.fromtimestamp(delta.ts_event / 1_000_000_000, tz=UTC)
    snapshot = OrderBookSnapshot(symbol=symbol, timestamp=ts)

    # OrderBookDelta tiene bids y asks como listas de (price, size)
    for bid_price, bid_size in delta.bids:
        snapshot.bids.append((float(bid_price), float(bid_size)))
    for ask_price, ask_size in delta.asks:
        snapshot.asks.append((float(ask_price), float(ask_size)))

    return snapshot


def quote_tick_to_snapshot(
    tick: QuoteTick,
) -> OrderBookSnapshot:
    """Convierte un QuoteTick a OrderBookSnapshot (L1)."""
    symbol = str(tick.instrument_id).split(".")[0]
    ts = datetime.fromtimestamp(tick.ts_event / 1_000_000_000, tz=UTC)
    snapshot = OrderBookSnapshot(symbol=symbol, timestamp=ts)
    snapshot.bids = [(float(tick.bid_price), float(tick.bid_size))]
    snapshot.asks = [(float(tick.ask_price), float(tick.ask_size))]
    return snapshot

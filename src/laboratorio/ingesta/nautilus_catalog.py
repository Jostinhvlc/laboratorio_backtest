"""Wrapper del ParquetDataCatalog de NautilusTrader para persistencia de datos.

Proporciona una interfaz simplificada para escribir y leer instrumentos,
barras, ticks y datos de libro de órdenes desde/hacia Parquet (Arrow).
"""

from __future__ import annotations

from pathlib import Path

from nautilus_trader.model.data import Bar, OrderBookDelta, OrderBookDepth10, QuoteTick, TradeTick
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog


class NautilusParquetCatalog:
    """Wrapper alrededor de ParquetDataCatalog del laboratorio.

    Gestiona la persistencia y lectura de:
      - Instrumentos
      - Barras OHLCV
      - Ticks (TradeTick, QuoteTick)
      - Datos de libro de órdenes (OrderBookDelta, OrderBookDepth10)
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self._catalog = ParquetDataCatalog(path=str(self.path))

    # ------------------------------------------------------------------
    # Instrumentos (escritos via write_data, ya que Instrument tiene instrument_id)
    # ------------------------------------------------------------------

    def write_instruments(self, instruments: list[Instrument]) -> None:
        """Escribe una lista de instrumentos al catálogo."""
        self._catalog.write_data(instruments)

    def write_instrument(self, instrument: Instrument) -> None:
        """Escribe un único instrumento al catálogo."""
        self._catalog.write_data([instrument])

    # ------------------------------------------------------------------
    # Datos de mercado
    # ------------------------------------------------------------------

    def write_bars(self, bars: list[Bar]) -> None:
        """Escribe una lista de barras OHLCV al catálogo."""
        self._catalog.write_data(bars)

    def write_bar(self, bar: Bar) -> None:
        """Escribe una única barra OHLCV al catálogo."""
        self._catalog.write_data([bar])

    def write_trade_ticks(self, ticks: list[TradeTick]) -> None:
        """Escribe una lista de TradeTick al catálogo."""
        self._catalog.write_data(ticks)

    def write_quote_ticks(self, ticks: list[QuoteTick]) -> None:
        """Escribe una lista de QuoteTick al catálogo."""
        self._catalog.write_data(ticks)

    def write_order_book_deltas(self, deltas: list[OrderBookDelta]) -> None:
        """Escribe una lista de OrderBookDelta al catálogo."""
        self._catalog.write_data(deltas)

    def write_order_book_depths(self, depths: list[OrderBookDepth10]) -> None:
        """Escribe una lista de OrderBookDepth10 al catálogo."""
        self._catalog.write_data(depths)

    # ------------------------------------------------------------------
    # Lectura (consulta)
    # ------------------------------------------------------------------

    def read_bars(
        self,
        instrument_id: str,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> list[Bar]:
        """Lee barras OHLCV del catálogo."""
        return self._catalog.read_data(
            cls=Bar,
            instrument_id=instrument_id,
            start_time=start_time,
            end_time=end_time,
        )

    def read_trade_ticks(
        self,
        instrument_id: str,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> list[TradeTick]:
        """Lee TradeTick del catálogo."""
        return self._catalog.read_data(
            cls=TradeTick,
            instrument_id=instrument_id,
            start_time=start_time,
            end_time=end_time,
        )

    def read_quote_ticks(
        self,
        instrument_id: str,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> list[QuoteTick]:
        """Lee QuoteTick del catálogo."""
        return self._catalog.read_data(
            cls=QuoteTick,
            instrument_id=instrument_id,
            start_time=start_time,
            end_time=end_time,
        )

    def read_order_book_deltas(
        self,
        instrument_id: str,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> list[OrderBookDelta]:
        """Lee OrderBookDelta del catálogo."""
        return self._catalog.read_data(
            cls=OrderBookDelta,
            instrument_id=instrument_id,
            start_time=start_time,
            end_time=end_time,
        )

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def list_instruments(self) -> list[str]:
        """Lista los IDs de instrumentos disponibles en el catálogo."""
        instruments = self._catalog.instruments()
        return [str(inst.id) for inst in instruments]

    def get_instrument(self, instrument_id: str) -> Instrument | None:
        """Obtiene un instrumento por su ID."""
        instruments = self._catalog.instruments()
        for inst in instruments:
            if str(inst.id) == instrument_id:
                return inst
        return None

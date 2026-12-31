"""Endpoints REST y WebSocket para vista de ejecucion live/paper."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from laboratorio.config.live_config import LiveConfig, VenueCredentials

if TYPE_CHECKING:
    from laboratorio.motor.live_engine import NautilusLiveEngine

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/live", tags=["live"])

# Estado global del motor live (singleton simple para el dashboard)
_live_engine: NautilusLiveEngine | None = None
_live_config: LiveConfig | None = None
_ws_connections: list[WebSocket] = []


def _get_engine() -> NautilusLiveEngine | None:
    return _live_engine


def _get_config() -> LiveConfig | None:
    return _live_config


async def _broadcast(message: dict[str, Any]) -> None:
    """Envía un mensaje a todas las conexiones WebSocket activas."""
    if not _ws_connections:
        return
    text = json.dumps(message, default=str)
    disconnected: list[WebSocket] = []
    for ws in _ws_connections:
        try:
            await ws.send_text(text)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        try:
            _ws_connections.remove(ws)
        except ValueError:
            pass


# ------------------------------------------------------------------
# Modelos de solicitud/respuesta
# ------------------------------------------------------------------

class LiveConnectRequest(BaseModel):
    """Solicitud de conexión al venue."""

    venue: str = Field(default="SANDBOX", description="Nombre del venue")
    venue_type: str = Field(default="sandbox", description="Tipo de venue (sandbox, ibkr)")
    mode: str = Field(default="paper", description="Modo (paper, live)")
    symbols: list[str] = Field(default_factory=lambda: ["AAPL", "MSFT"])


class LiveStatusResponse(BaseModel):
    """Estado del motor live."""

    connected: bool
    mode: str | None = None
    venue: str | None = None
    venue_type: str | None = None
    initial_capital: float | None = None
    base_currency: str | None = None
    max_positions: int | None = None
    max_gross_leverage: float | None = None


class PositionResponse(BaseModel):
    """Posición abierta."""

    symbol: str
    side: str
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float


class AccountResponse(BaseModel):
    """Estado de la cuenta."""

    account_id: str | None = None
    currency: str | None = None
    cash: float | None = None
    equity: float | None = None
    buying_power: float | None = None


class OrderResponse(BaseModel):
    """Orden abierta o reciente."""

    order_id: str
    symbol: str
    side: str
    quantity: float
    price: float | None = None
    status: str
    created_at: str | None = None


# ------------------------------------------------------------------
# Endpoints REST
# ------------------------------------------------------------------

@router.get("/status", response_model=LiveStatusResponse)
def live_status() -> LiveStatusResponse:
    """Retorna el estado actual del motor live/paper."""
    engine = _get_engine()
    config = _get_config()
    if engine is None or config is None:
        return LiveStatusResponse(
            connected=False,
            mode=None,
            venue=None,
            venue_type=None,
            initial_capital=None,
            base_currency=None,
            max_positions=None,
            max_gross_leverage=None,
        )
    return LiveStatusResponse(
        connected=engine.is_connected,
        mode=config.mode,
        venue=config.venue,
        venue_type=config.venue_type,
        initial_capital=config.initial_capital,
        base_currency=config.base_currency,
        max_positions=config.max_positions,
        max_gross_leverage=config.max_gross_leverage,
    )


@router.post("/connect")
def live_connect(req: LiveConnectRequest) -> dict[str, str]:
    """Conecta al venue configurado."""
    global _live_engine, _live_config

    if _live_engine is not None and _live_engine.is_connected:
        return {"status": "already_connected", "venue": _live_engine.config.venue}

    config = LiveConfig(
        enabled=True,
        mode=req.mode,  # type: ignore[arg-type]
        venue=req.venue,
        venue_type=req.venue_type,  # type: ignore[arg-type]
        credentials=VenueCredentials(
            venue=req.venue,
            venue_type=req.venue_type,  # type: ignore[arg-type]
        ),
    )

    try:
        # Import diferido: live/paper depende de nautilus_trader (extra "nautilus").
        from laboratorio.motor.live_engine import NautilusLiveEngine
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Live/Paper no esta disponible en este entorno: requiere nautilus_trader "
                "y un proceso persistente (no soportado en serverless como Vercel)."
            ),
        ) from exc

    engine = NautilusLiveEngine(config)
    try:
        engine.connect(req.symbols)
        _live_engine = engine
        _live_config = config
        return {"status": "connected", "venue": req.venue, "mode": req.mode}
    except Exception as exc:
        logger.exception("Error conectando al venue %s", req.venue)
        engine.disconnect()
        return {"status": "error", "message": str(exc)}


@router.post("/disconnect")
def live_disconnect() -> dict[str, str]:
    """Desconecta del venue actual."""
    global _live_engine, _live_config

    engine = _get_engine()
    if engine is None:
        return {"status": "not_connected"}

    try:
        engine.disconnect()
    except Exception as exc:
        logger.exception("Error desconectando del venue")
        return {"status": "error", "message": str(exc)}
    finally:
        _live_engine = None
        _live_config = None

    return {"status": "disconnected"}


@router.get("/positions", response_model=list[PositionResponse])
def live_positions() -> list[PositionResponse]:
    """Retorna las posiciones abiertas."""
    engine = _get_engine()
    if engine is None or not engine.is_connected:
        return []

    positions: list[PositionResponse] = []
    for pos in engine.get_positions():
        symbol = str(pos.instrument_id).split(".")[0]
        positions.append(
            PositionResponse(
                symbol=symbol,
                side="long" if pos.is_net_long else "short",
                quantity=float(pos.quantity),
                entry_price=float(pos.average_price),
                current_price=float(pos.average_price),  # Nautilus no provee mark price directo
                unrealized_pnl=float(pos.unrealized_pnl),
            )
        )
    return positions


@router.get("/account", response_model=AccountResponse)
def live_account() -> AccountResponse:
    """Retorna el estado de la cuenta."""
    engine = _get_engine()
    if engine is None or not engine.is_connected:
        return AccountResponse()

    account = engine.get_account()
    return AccountResponse(
        account_id=str(account.id) if hasattr(account, "id") else None,
        currency=account.base_currency if hasattr(account, "base_currency") else None,
        cash=float(account.cash) if hasattr(account, "cash") else None,
        equity=float(account.net_liquidation) if hasattr(account, "net_liquidation") else None,
        buying_power=float(account.buying_power) if hasattr(account, "buying_power") else None,
    )


@router.get("/orders", response_model=list[OrderResponse])
def live_orders() -> list[OrderResponse]:
    """Retorna las órdenes abiertas."""
    engine = _get_engine()
    if engine is None or not engine.is_connected:
        return []

    orders: list[OrderResponse] = []
    for order in engine.get_open_orders():
        orders.append(
            OrderResponse(
                order_id=str(order.client_order_id),
                symbol=str(order.instrument_id).split(".")[0],
                side=order.order_side.value,
                quantity=float(order.quantity),
                price=float(order.price) if order.price else None,
                status=str(order.status),
                created_at=None,
            )
        )
    return orders


@router.post("/cancel/{order_id}")
def live_cancel_order(order_id: str) -> dict[str, str]:
    """Cancela una orden por su ID."""
    engine = _get_engine()
    if engine is None or not engine.is_connected:
        return {"status": "error", "message": "No conectado"}

    try:
        engine.cancel_order(order_id)
        return {"status": "cancelled", "order_id": order_id}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@router.post("/cancel-all")
def live_cancel_all() -> dict[str, str]:
    """Cancela todas las órdenes abiertas."""
    engine = _get_engine()
    if engine is None or not engine.is_connected:
        return {"status": "error", "message": "No conectado"}

    try:
        engine.cancel_all_orders()
        return {"status": "all_cancelled"}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


# ------------------------------------------------------------------
# WebSocket para actualizaciones en tiempo real
# ------------------------------------------------------------------

@router.websocket("/ws")
async def live_websocket(websocket: WebSocket) -> None:
    """WebSocket para recibir actualizaciones en tiempo real del motor live."""
    await websocket.accept()
    _ws_connections.append(websocket)
    try:
        # Enviar estado inicial
        engine = _get_engine()
        config = _get_config()
        if engine and config:
            await websocket.send_text(json.dumps({
                "type": "status",
                "connected": engine.is_connected,
                "mode": config.mode,
                "venue": config.venue,
            }))

        # Mantener conexión abierta y recibir mensajes del cliente
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("action") == "get_status":
                    engine = _get_engine()
                    config = _get_config()
                    if engine and config:
                        await websocket.send_text(json.dumps({
                            "type": "status",
                            "connected": engine.is_connected,
                            "mode": config.mode,
                            "venue": config.venue,
                        }))
                elif msg.get("action") == "get_positions":
                    engine = _get_engine()
                    if engine and engine.is_connected:
                        positions = []
                        for pos in engine.get_positions():
                            symbol = str(pos.instrument_id).split(".")[0]
                            positions.append({
                                "symbol": symbol,
                                "side": "long" if pos.is_net_long else "short",
                                "quantity": float(pos.quantity),
                                "entry_price": float(pos.average_price),
                                "unrealized_pnl": float(pos.unrealized_pnl),
                            })
                        await websocket.send_text(json.dumps({
                            "type": "positions",
                            "positions": positions,
                        }))
            except json.JSONDecodeError:
                pass
            except Exception as exc:
                logger.exception("Error procesando mensaje WebSocket")
                await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in _ws_connections:
            _ws_connections.remove(websocket)


def register_live_routes(app: Any) -> None:
    """Registra las rutas de live en la aplicación FastAPI."""
    app.include_router(router)

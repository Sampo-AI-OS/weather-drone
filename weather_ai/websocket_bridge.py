"""FastAPI WebSocket bridge — pushes live Redis pub/sub events to browser clients.

Channels bridged:
  drone:events:weather   → ws message type "weather"
  drone:events:energy    → ws message type "energy"
  drone:events:anomaly   → ws message type "anomaly"

REST snapshot endpoints (for initial page load):
  GET /api/v1/snapshot/weather      → latest drone:predictions:6h
  GET /api/v1/snapshot/energy       → latest drone:energy:recommendations
  GET /api/v1/snapshot/coordination → latest dres:drone_coordination
  GET /api/v1/health                → broker connectivity

WebSocket:
  WS /ws                            → subscribes client to all three channels

Run:
  uvicorn weather_ai.websocket_bridge:app --host 0.0.0.0 --port 8010 --reload
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any, Dict, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

try:
    import redis.asyncio as aioredis
    REDIS_AVAILABLE = True
except ImportError:
    aioredis = None  # type: ignore
    REDIS_AVAILABLE = False

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

CHANNELS = [
    "drone:events:weather",
    "drone:events:energy",
    "drone:events:anomaly",
    "drone:events:fleet",
    "drone:events:bias",
    "drone:events:solar",
    "drone:events:accuracy",
    "drone:events:space_weather",
    "drone:events:coordination",
    "drone:events:market",
    "drone:events:intelligence",
    "drone:events:price_forecast",
]

KEY_PREDICTIONS = "drone:predictions:6h"
KEY_ENERGY = "drone:energy:recommendations"
KEY_COORDINATION = "dres:drone_coordination"
KEY_FLEET = "drone:fleet:status"
KEY_BIAS  = "drone:bias:corrections"
KEY_SOLAR = "drone:solar:fingrid"
KEY_ACCURACY = "drone:forecast:accuracy"
KEY_SPACE_WEATHER = "drone:space:weather"
KEY_COORD_ACCURACY = "drone:coordination:accuracy"
KEY_SPOT_PRICE     = "drone:market:spot_price"
KEY_INTELLIGENCE   = "drone:market:intelligence"
KEY_PRICE_FORECAST = "drone:market:price_forecast"

# ---------------------------------------------------------------------------
# Connection manager
# ---------------------------------------------------------------------------

class ConnectionManager:
    """Tracks active WebSocket connections and broadcasts messages."""

    def __init__(self) -> None:
        self._clients: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)
        logger.info("WS client connected  total=%d", len(self._clients))

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)
        logger.info("WS client disconnected  total=%d", len(self._clients))

    async def broadcast(self, data: Dict[str, Any]) -> None:
        """Send JSON payload to all connected clients; remove dead connections."""
        dead: Set[WebSocket] = set()
        payload = json.dumps(data, default=str)
        for ws in list(self._clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self._clients.discard(ws)


manager = ConnectionManager()

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Drone Weather Monitor — WebSocket Bridge",
    version="1.0.0",
    description="Live Redis → WebSocket relay for the drone weather dashboard",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Redis helpers
# ---------------------------------------------------------------------------

_redis_client: Any = None  # shared sync-like async client for snapshots


async def _get_redis() -> Any:
    """Return (or create) a shared async Redis client."""
    global _redis_client
    if not REDIS_AVAILABLE:
        return None
    if _redis_client is None:
        _redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis_client


async def _read_key(key: str) -> Any:
    r = await _get_redis()
    if r is None:
        return None
    try:
        raw = await r.get(key)
        return json.loads(raw) if raw else None
    except Exception as exc:
        logger.warning("Redis GET failed  key=%s : %s", key, exc)
        return None


# ---------------------------------------------------------------------------
# Background subscriber task
# ---------------------------------------------------------------------------

async def _redis_subscriber() -> None:
    """Subscribe to all drone event channels and broadcast to WS clients."""
    if not REDIS_AVAILABLE:
        logger.warning("redis package unavailable — subscriber disabled")
        return

    while True:
        try:
            r = aioredis.from_url(REDIS_URL, decode_responses=True)
            pubsub = r.pubsub()
            await pubsub.subscribe(*CHANNELS)
            logger.info("Redis subscriber listening on %s", CHANNELS)

            async for message in pubsub.listen():
                if message["type"] != "message":
                    continue
                channel: str = message["channel"]
                try:
                    data = json.loads(message["data"])
                except (json.JSONDecodeError, TypeError):
                    data = {"raw": message["data"]}

                # Map channel → message type for frontend routing
                msg_type = channel.split(":")[-1]   # "weather" | "energy" | "anomaly"

                # For weather/energy, re-read the full Redis key so the
                # dashboard always receives the complete snapshot, not just
                # the minimal pub/sub notification event.
                if msg_type == "weather":
                    full_data = await _read_key(KEY_PREDICTIONS)
                    if full_data:
                        data = full_data
                elif msg_type == "energy":
                    full_data = await _read_key(KEY_ENERGY)
                    if full_data:
                        data = full_data
                elif msg_type == "fleet":
                    full_data = await _read_key(KEY_FLEET)
                    if full_data:
                        data = full_data
                elif msg_type == "bias":
                    full_data = await _read_key(KEY_BIAS)
                    if full_data:
                        data = full_data
                elif msg_type == "solar":
                    full_data = await _read_key(KEY_SOLAR)
                    if full_data:
                        data = full_data
                elif msg_type == "accuracy":
                    full_data = await _read_key(KEY_ACCURACY)
                    if full_data:
                        data = full_data
                elif msg_type == "space_weather":
                    full_data = await _read_key(KEY_SPACE_WEATHER)
                    if full_data:
                        data = full_data
                elif msg_type == "coordination":
                    full_data = await _read_key(KEY_COORDINATION)
                    if full_data:
                        coord_acc = await _read_key(KEY_COORD_ACCURACY)
                        if coord_acc:
                            full_data["coord_accuracy"] = coord_acc
                        data = full_data
                elif msg_type == "market":
                    full_data = await _read_key(KEY_SPOT_PRICE)
                    if full_data:
                        data = full_data
                elif msg_type == "intelligence":
                    full_data = await _read_key(KEY_INTELLIGENCE)
                    if full_data:
                        data = full_data
                elif msg_type == "price_forecast":
                    full_data = await _read_key(KEY_PRICE_FORECAST)
                    if full_data:
                        data = full_data

                envelope = {
                    "type": msg_type,
                    "channel": channel,
                    "ts": time.time(),
                    "data": data,
                }
                await manager.broadcast(envelope)

        except Exception as exc:
            logger.error("Subscriber error — reconnecting in 5 s: %s", exc)
            await asyncio.sleep(5)


@app.on_event("startup")
async def startup_event() -> None:
    asyncio.create_task(_redis_subscriber())


# ---------------------------------------------------------------------------
# WebSocket endpoint
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Single WebSocket endpoint; client receives all drone events."""
    await manager.connect(ws)
    try:
        # Send current snapshots immediately on connect
        predictions = await _read_key(KEY_PREDICTIONS)
        energy = await _read_key(KEY_ENERGY)
        coordination = await _read_key(KEY_COORDINATION)
        fleet        = await _read_key(KEY_FLEET)
        bias         = await _read_key(KEY_BIAS)
        solar        = await _read_key(KEY_SOLAR)
        accuracy     = await _read_key(KEY_ACCURACY)
        space_weather = await _read_key(KEY_SPACE_WEATHER)
        spot_price    = await _read_key(KEY_SPOT_PRICE)
        intelligence  = await _read_key(KEY_INTELLIGENCE)
        price_forecast = await _read_key(KEY_PRICE_FORECAST)
        coord_accuracy = await _read_key(KEY_COORD_ACCURACY)

        for key_type, snapshot in [
            ("weather",        predictions),
            ("energy",         energy),
            ("coordination",   coordination),
            ("coord_accuracy", coord_accuracy),
            ("fleet",          fleet),
            ("bias",           bias),
            ("solar",          solar),
            ("accuracy",       accuracy),
            ("space_weather",  space_weather),
            ("market",         spot_price),
            ("intelligence",   intelligence),
            ("price_forecast", price_forecast),
        ]:
            if snapshot:
                await ws.send_text(json.dumps({
                    "type": key_type,
                    "snapshot": True,
                    "ts": time.time(),
                    "data": snapshot,
                }, default=str))

        # Keep connection alive — real updates arrive via broadcast()
        while True:
            await asyncio.sleep(30)
            await ws.send_text(json.dumps({"type": "ping", "ts": time.time()}))

    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(ws)


# ---------------------------------------------------------------------------
# REST snapshot endpoints
# ---------------------------------------------------------------------------

@app.get("/api/v1/snapshot/weather")
async def snapshot_weather() -> Dict[str, Any]:
    data = await _read_key(KEY_PREDICTIONS)
    return {"status": "ok", "data": data, "key": KEY_PREDICTIONS}


@app.get("/api/v1/snapshot/energy")
async def snapshot_energy() -> Dict[str, Any]:
    data = await _read_key(KEY_ENERGY)
    return {"status": "ok", "data": data, "key": KEY_ENERGY}


@app.get("/api/v1/snapshot/coordination")
async def snapshot_coordination() -> Dict[str, Any]:
    data = await _read_key(KEY_COORDINATION)
    return {"status": "ok", "data": data, "key": KEY_COORDINATION}


@app.get("/api/v1/snapshot/bias")
async def snapshot_bias() -> Dict[str, Any]:
    data = await _read_key(KEY_BIAS)
    return {"status": "ok", "data": data, "key": KEY_BIAS}


@app.get("/api/v1/snapshot/solar")
async def snapshot_solar() -> Dict[str, Any]:
    data = await _read_key(KEY_SOLAR)
    return {"status": "ok", "data": data, "key": KEY_SOLAR}


@app.get("/api/v1/snapshot/accuracy")
async def snapshot_accuracy() -> Dict[str, Any]:
    data = await _read_key(KEY_ACCURACY)
    return {"status": "ok", "data": data, "key": KEY_ACCURACY}


@app.get("/api/v1/snapshot/spot_price")
async def snapshot_spot_price() -> Dict[str, Any]:
    data = await _read_key(KEY_SPOT_PRICE)
    return {"status": "ok", "data": data, "key": KEY_SPOT_PRICE}


@app.get("/api/v1/snapshot/intelligence")
async def snapshot_intelligence() -> Dict[str, Any]:
    data = await _read_key(KEY_INTELLIGENCE)
    return {"status": "ok", "data": data, "key": KEY_INTELLIGENCE}


@app.get("/api/v1/snapshot/price_forecast")
async def snapshot_price_forecast() -> Dict[str, Any]:
    data = await _read_key(KEY_PRICE_FORECAST)
    return {"status": "ok", "data": data, "key": KEY_PRICE_FORECAST}


@app.get("/api/v1/health")
async def health() -> Dict[str, Any]:
    redis_ok = False
    if REDIS_AVAILABLE:
        try:
            r = await _get_redis()
            await r.ping()
            redis_ok = True
        except Exception:
            pass
    return {
        "status": "ok",
        "redis": redis_ok,
        "ws_clients": len(manager._clients),
        "channels": CHANNELS,
    }

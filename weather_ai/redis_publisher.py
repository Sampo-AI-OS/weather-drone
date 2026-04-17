"""Production-grade Redis publisher for the Weather Drone DRES integration.

Manages three cache namespaces:
  - drone:predictions:6h          TTL 360 s  (LSTM 6-hour forecast)
  - drone:energy:recommendations   TTL  60 s  (RL allocation, real-time)
  - dres:drone_coordination        TTL 600 s  (joint coordination state)

Additional Pub/Sub channels:
  - drone:events:weather           (broadcast on every 6-h update)
  - drone:events:energy            (broadcast on every allocation update)
  - drone:events:anomaly           (broadcast on anomaly detection)

Features:
  - Pipeline (atomic multi-SET) for consistent cache updates
  - Pub/Sub publish so DRES subscribers are notified instantly
  - Automatic reconnection on transient errors
  - Health-check helper
  - Prometheus metrics (cache set latency, pub errors)
  - Graceful fallback when Redis is unavailable
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    redis = None  # keeps the name patchable in tests
    REDIS_AVAILABLE = False

try:
    from prometheus_client import Counter, Histogram
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

class _NoOp:
    def labels(self, **_): return self
    def observe(self, v): pass
    def inc(self, v=1): pass


def _counter(name, help_, labels=None):
    if PROMETHEUS_AVAILABLE:
        return Counter(name, help_, labels or [])
    return _NoOp()


def _histogram(name, help_, labels=None):
    if PROMETHEUS_AVAILABLE:
        return Histogram(name, help_, labels or [])
    return _NoOp()


REDIS_SETS = _counter("drone_redis_set_total", "Total Redis SETEX operations", ["key"])
REDIS_ERRORS = _counter("drone_redis_errors_total", "Total Redis errors", ["operation"])
REDIS_SET_LATENCY = _histogram(
    "drone_redis_set_latency_seconds", "Redis SETEX latency in seconds", ["key"]
)
REDIS_PUB_LATENCY = _histogram(
    "drone_redis_publish_latency_seconds", "Redis PUBLISH latency in seconds", ["channel"]
)


# ---------------------------------------------------------------------------
# Cache key / TTL constants
# ---------------------------------------------------------------------------

KEY_PREDICTIONS_6H = "drone:predictions:6h"
KEY_ENERGY_RECS = "drone:energy:recommendations"
KEY_COORDINATION = "dres:drone_coordination"
KEY_FLEET_STATUS = "drone:fleet:status"
KEY_BIAS_CORRECTIONS = "drone:bias:corrections"
KEY_ACCURACY        = "drone:forecast:accuracy"
KEY_SPACE_WEATHER   = "drone:space:weather"
KEY_COORD_ACCURACY  = "drone:coordination:accuracy"
KEY_SPOT_PRICE      = "drone:market:spot_price"
KEY_INTELLIGENCE    = "drone:market:intelligence"
KEY_PRICE_FORECAST  = "drone:market:price_forecast"

TTL_PREDICTIONS = 1800   # 30 minutes
TTL_ENERGY = 1800        # 30 minutes
TTL_COORDINATION = 3600  # 1 hour
TTL_FLEET = 1800         # 30 minutes
TTL_BIAS = 86400         # 24 hours (FMI obs change slowly)
TTL_ACCURACY = 86400     # 24 hours — learning data must survive restarts
TTL_SPACE_WEATHER = 3600  # 1 hour
TTL_SPOT_PRICE    = 86400 # 24 hours (day-ahead published once/day)
TTL_INTELLIGENCE  = 3600  # 1 hour
TTL_PRICE_FORECAST = 86400 # 24 hours (forecast stays valid until next run)

CHANNEL_WEATHER = "drone:events:weather"
CHANNEL_ENERGY = "drone:events:energy"
CHANNEL_ANOMALY = "drone:events:anomaly"
CHANNEL_FLEET = "drone:events:fleet"
CHANNEL_BIAS = "drone:events:bias"
CHANNEL_ACCURACY = "drone:events:accuracy"
CHANNEL_SPACE_WEATHER = "drone:events:space_weather"
CHANNEL_COORDINATION  = "drone:events:coordination"
CHANNEL_MARKET        = "drone:events:market"
CHANNEL_INTELLIGENCE  = "drone:events:intelligence"
CHANNEL_PRICE_FORECAST = "drone:events:price_forecast"


# ---------------------------------------------------------------------------
# DroneRedisPublisher
# ---------------------------------------------------------------------------

class DroneRedisPublisher:
    """Production-ready Redis cache/pub-sub publisher for drone telemetry."""

    def __init__(self, redis_url: str = None) -> None:
        self._url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379")
        self._client: Optional[Any] = None
        self._connected = False
        self._connect()

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def _connect(self) -> None:
        if not REDIS_AVAILABLE:
            logger.warning(
                "redis-py not installed – DroneRedisPublisher running in NO-OP mode"
            )
            return
        try:
            self._client = redis.from_url(
                self._url,
                socket_connect_timeout=5,
                socket_timeout=5,
                retry_on_timeout=True,
                health_check_interval=30,
                decode_responses=False,
            )
            self._client.ping()
            self._connected = True
            logger.info("RedisPublisher connected to %s", self._url)
        except Exception as exc:
            logger.error("Redis connection failed: %s", exc)
            self._connected = False

    def _ensure_connected(self) -> bool:
        if not self._connected:
            self._connect()
        return self._connected

    def health_check(self) -> Dict[str, Any]:
        ok = False
        if self._ensure_connected():
            try:
                self._client.ping()
                ok = True
            except Exception:
                ok = False
        return {
            "connected": ok,
            "redis_available": REDIS_AVAILABLE,
            "url": self._url,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _setex(self, key: str, ttl: int, data: Dict[str, Any]) -> bool:
        """Serialise *data* to JSON and write to Redis with TTL."""
        if not self._ensure_connected():
            return False
        payload = json.dumps(data, default=str)
        start = time.perf_counter()
        try:
            self._client.setex(key, ttl, payload)
            elapsed = time.perf_counter() - start
            REDIS_SETS.labels(key=key).inc()
            REDIS_SET_LATENCY.labels(key=key).observe(elapsed)
            logger.debug("Redis SETEX  key=%s  ttl=%ds  lat=%.3fs", key, ttl, elapsed)
            return True
        except Exception as exc:
            REDIS_ERRORS.labels(operation="setex").inc()
            logger.error("Redis SETEX failed  key=%s : %s", key, exc)
            self._connected = False
            return False

    def _publish(self, channel: str, payload: Dict[str, Any]) -> bool:
        """Publish a message on a Pub/Sub channel."""
        if not self._ensure_connected():
            return False
        msg = json.dumps(payload, default=str)
        start = time.perf_counter()
        try:
            receivers = self._client.publish(channel, msg)
            elapsed = time.perf_counter() - start
            REDIS_PUB_LATENCY.labels(channel=channel).observe(elapsed)
            logger.debug(
                "Redis PUBLISH  channel=%s  receivers=%d  lat=%.3fs",
                channel, receivers, elapsed,
            )
            return True
        except Exception as exc:
            REDIS_ERRORS.labels(operation="publish").inc()
            logger.error("Redis PUBLISH failed  channel=%s : %s", channel, exc)
            return False

    def _pipeline_set_and_publish(
        self,
        key: str,
        ttl: int,
        cache_data: Dict[str, Any],
        channel: str,
        pub_data: Dict[str, Any],
    ) -> bool:
        """Atomically SETEX + PUBLISH in a single pipeline round-trip."""
        if not self._ensure_connected():
            return False
        try:
            pipe = self._client.pipeline()
            pipe.setex(key, ttl, json.dumps(cache_data, default=str))
            pipe.publish(channel, json.dumps(pub_data, default=str))
            pipe.execute()
            return True
        except Exception as exc:
            REDIS_ERRORS.labels(operation="pipeline").inc()
            logger.error("Redis pipeline failed  key=%s  channel=%s : %s", key, channel, exc)
            self._connected = False
            return False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_predictions_cache(self, forecast: Dict[str, Any]) -> bool:
        """Cache latest 6-hour weather forecast and notify subscribers.

        Args:
            forecast: Output from WeatherPredictor / LSTMWeatherPredictor.
                      All fields are optional but confidence and cloud_6h
                      are the most critical for downstream DRES services.

        Returns:
            True if both SETEX and PUBLISH succeeded.
        """
        predictions = forecast.get("predictions", {})
        if isinstance(predictions, dict):
            temp_list = predictions.get("temperature", [])
            wind_list = predictions.get("wind_speed", [])
            humidity_list = predictions.get("humidity", [])
        else:
            temp_list = forecast.get("temp_24h", [])
            wind_list = forecast.get("wind_24h", [])
            humidity_list = forecast.get("humidity_24h", [])

        # Prefer NWP surface arrays (from satellite_client) over LSTM stratospheric output
        if forecast.get("temp_24h"):
            temp_list = forecast["temp_24h"]
        if forecast.get("wind_24h"):
            wind_list = forecast["wind_24h"]
        if forecast.get("humidity_24h"):
            humidity_list = forecast["humidity_24h"]

        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            "timestamp": now_iso,
            # Current UTC hour — frontend uses this to index into 24h arrays correctly
            "current_utc_hour": forecast.get("current_utc_hour", 0),
            # 24h forecast arrays (index 0 = midnight UTC)
            "cloud_coverage_6h": [float(c) for c in forecast.get("cloud_6h", [])],
            "cloud_coverage_24h": [float(c) for c in forecast.get("cloud_24h", [])],
            "temperature_24h": [float(t) for t in temp_list],
            "wind_speed_24h": [float(w) for w in wind_list],
            "humidity_24h": [float(h) for h in humidity_list],
            "precipitation_24h": [float(v) for v in forecast.get("precipitation_24h", [])],
            "pressure_24h": [float(v) for v in forecast.get("pressure_24h", [])],
            "weathercode_24h": forecast.get("weathercode_24h", []),
            "confidence": float(forecast.get("confidence", 0.85)),
            # Satellite radiation — field names must match EnergyPanel.jsx expectations
            "shortwave_radiation_24h": forecast.get("shortwave_radiation_24h", []),
            "clear_sky_radiation_24h": forecast.get("clear_sky_radiation_24h", []),
            "cloud_shadow_factor_24h": forecast.get("cloud_shadow_factor_24h", []),
            "direct_radiation_24h": forecast.get("direct_radiation_24h", []),
            "diffuse_radiation_24h": forecast.get("diffuse_radiation_24h", []),
            "dni_24h": forecast.get("dni_24h", []),
            # Full 24h list — frontend indexes by current_utc_hour
            "solar_production_kwh_24h": forecast.get("solar_production_kwh_24h", []),
            # Scalar convenience value (last non-zero or current hour)
            "solar_production_kwh": (
                next(
                    (v for v in reversed(forecast.get("solar_production_kwh_24h") or []) if v and v > 0),
                    0.0,
                )
            ),
            # Flood data from GloFAS
            "flood": forecast.get("flood"),
            # FMI ground-truth observations (real surface measurements)
            # Sanitize NaN/Inf floats (e.g. missing rain gauge) → None for valid JSON
            "fmi_obs": {
                k: (None if isinstance(v, float) and (v != v or v == float('inf') or v == float('-inf')) else v)
                for k, v in (forecast.get("fmi_obs") or {}).items()
            } or None,
            # Bias correction stats
            "bias_stats": forecast.get("bias_stats"),
            "bias_correction": forecast.get("bias_correction"),
            # Drone position and altitude
            "drone_lat": forecast.get("drone_lat"),
            "drone_lon": forecast.get("drone_lon"),
            "drone_altitude_m": forecast.get("drone_altitude_m"),
            # Severe weather alerts from WMO weather codes
            "severe_weather": forecast.get("severe_weather", []),
            # Source metadata
            "satellite_source": forecast.get("satellite_source"),
            "expires_at": time.time() + TTL_PREDICTIONS,
            "update_id": str(uuid.uuid4()),
        }
        pub_data = {
            "event": "weather_prediction_updated",
            "timestamp": now_iso,
            "confidence": cache_data["confidence"],
            "horizon_6h_points": len(cache_data["cloud_coverage_6h"]),
        }
        ok = self._pipeline_set_and_publish(
            KEY_PREDICTIONS_6H, TTL_PREDICTIONS, cache_data, CHANNEL_WEATHER, pub_data
        )
        if ok:
            logger.info(
                "Prediction cache updated  confidence=%.2f  6h_points=%d",
                cache_data["confidence"],
                len(cache_data["cloud_coverage_6h"]),
            )
        return ok

    def update_energy_recommendations_cache(self, allocation: Dict[str, Any]) -> bool:
        """Cache latest RL energy recommendation and notify subscribers.

        Args:
            allocation: Output from RLEnergyOptimizer / EnergyOptimizationEngine.

        Returns:
            True if both SETEX and PUBLISH succeeded.
        """
        action = allocation.get("action", "idle")
        if action not in {"charge", "discharge", "idle"}:
            action = "idle"

        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            "timestamp": now_iso,
            "battery_charge_rate": float(allocation.get("charge_rate", 0.0)),
            "battery_discharge_rate": float(allocation.get("discharge_rate", 0.0)),
            "action": action,
            "power_kW": float(allocation.get("power_kW", 25.0)),
            "confidence": float(allocation.get("confidence", 0.80)),
            "efficiency_score": float(allocation.get("efficiency_score", 0.85)),
            "expires_at": time.time() + TTL_ENERGY,
            "update_id": str(uuid.uuid4()),
        }
        pub_data = {
            "event": "energy_recommendation_updated",
            "timestamp": now_iso,
            "action": action,
            "power_kW": cache_data["power_kW"],
        }
        ok = self._pipeline_set_and_publish(
            KEY_ENERGY_RECS, TTL_ENERGY, cache_data, CHANNEL_ENERGY, pub_data
        )
        if ok:
            logger.info(
                "Energy cache updated  action=%s  power_kW=%.1f  confidence=%.2f",
                action,
                cache_data["power_kW"],
                cache_data["confidence"],
            )
        return ok

    def update_coordination_status(self, status: Dict[str, Any]) -> bool:
        """Cache joint DRES–drone coordination state and notify subscribers.

        Args:
            status: Dict with keys: observation, planned_action,
                    combined_confidence, drone_id (optional).

        Returns:
            True if SETEX succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            "timestamp": now_iso,
            "drone_sees": status.get("observation", "unknown"),
            "dres_action": status.get("planned_action", "idle"),
            "confidence_combined": float(status.get("combined_confidence", 0.85)),
            "drone_id": status.get("drone_id"),
            "status": "coordinated",
            "coordination_id": str(uuid.uuid4()),
            "solar_availability_24h": status.get("solar_availability_24h", []),
            "hydro_opportunity": status.get("hydro_opportunity", False),
            "dres_action_reason": status.get("dres_action_reason", ""),
            "expires_at": time.time() + TTL_COORDINATION,
        }
        pub_data = {
            "event": "coordination_updated",
            "timestamp": now_iso,
            "drone_sees": cache_data["drone_sees"],
            "dres_action": cache_data["dres_action"],
            "confidence_combined": cache_data["confidence_combined"],
        }
        ok = self._pipeline_set_and_publish(
            KEY_COORDINATION, TTL_COORDINATION, cache_data, CHANNEL_COORDINATION, pub_data
        )
        if ok:
            logger.info(
                "Coordination status updated  drone_sees=%s  dres_action=%s  confidence=%.2f",
                cache_data["drone_sees"],
                cache_data["dres_action"],
                cache_data["confidence_combined"],
            )
        return ok

    def publish_anomaly_event(self, anomaly: Dict[str, Any]) -> bool:
        """Immediately push anomaly event to all Pub/Sub subscribers.

        Args:
            anomaly: Output from AnomalyDetector.

        Returns:
            True if PUBLISH succeeded.
        """
        pub_data = {
            "event": "drone_anomaly_detected",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "anomaly_id": anomaly.get("id", str(uuid.uuid4())),
            "type": anomaly.get("type", "unknown"),
            "severity": max(1, min(5, int(anomaly.get("severity", 1)))),
            "component": anomaly.get("component", "unknown"),
            "recommendation": anomaly.get("recommendation", "monitor"),
        }
        return self._publish(CHANNEL_ANOMALY, pub_data)

    def get_cached_predictions(self) -> Optional[Dict[str, Any]]:
        """Read current prediction cache (useful for DRES polling)."""
        if not self._ensure_connected():
            return None
        try:
            raw = self._client.get(KEY_PREDICTIONS_6H)
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.error("Redis GET failed  key=%s : %s", KEY_PREDICTIONS_6H, exc)
        return None

    def get_energy_recommendations(self) -> Optional[Dict[str, Any]]:
        """Read current energy recommendation cache."""
        if not self._ensure_connected():
            return None
        try:
            raw = self._client.get(KEY_ENERGY_RECS)
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.error("Redis GET failed  key=%s : %s", KEY_ENERGY_RECS, exc)
        return None

    def update_fleet_cache(self, fleet_data: Dict[str, Any]) -> bool:
        """Cache live drone fleet telemetry and notify subscribers.

        Args:
            fleet_data: Dict with key ``drones`` containing a list of drone
                        telemetry dicts produced by the runner.

        Returns:
            True if SET + PUBLISH succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            "timestamp": now_iso,
            "drones": fleet_data.get("drones", []),
            "fleet_summary": fleet_data.get("fleet_summary", {}),
            "expires_at": time.time() + TTL_FLEET,
            "update_id": str(uuid.uuid4()),
        }
        pub_data = {
            "event": "fleet_telemetry_updated",
            "timestamp": now_iso,
            "drone_count": len(cache_data["drones"]),
        }
        ok = self._pipeline_set_and_publish(
            KEY_FLEET_STATUS, TTL_FLEET, cache_data, CHANNEL_FLEET, pub_data
        )
        if ok:
            logger.info("Fleet cache updated  drones=%d", len(cache_data["drones"]))
        return ok

    def update_bias_cache(self, bias_data: Dict[str, Any]) -> bool:
        """Cache FMI metro bias corrections and notify subscribers.

        Args:
            bias_data: Output from MetroBiasTracker.update().
                       Contains ``corrections`` (per-model bias to subtract),
                       ``metro_mean_c``, ``metro_spread_c``, and per-station details.

        Returns:
            True if SET + PUBLISH succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        corrections = bias_data.get("corrections", {})
        cache_data = {
            "timestamp": now_iso,
            "corrections": corrections,
            "metro_mean_c": bias_data.get("metro_mean_c"),
            "metro_spread_c": bias_data.get("metro_spread_c"),
            "station_count": bias_data.get("station_count"),
            "stations": bias_data.get("stations", []),
            "expires_at": time.time() + TTL_BIAS,
            "update_id": str(uuid.uuid4()),
        }
        pub_data = {
            "event": "bias_corrections_updated",
            "timestamp": now_iso,
            "metro_mean_c": cache_data["metro_mean_c"],
            "metro_spread_c": cache_data["metro_spread_c"],
            "station_count": cache_data["station_count"],
            "corrections": corrections,
        }
        ok = self._pipeline_set_and_publish(
            KEY_BIAS_CORRECTIONS, TTL_BIAS, cache_data, CHANNEL_BIAS, pub_data
        )
        if ok:
            logger.info(
                "Bias cache updated  metro_mean=%.1f°C  spread=%.1f°C  stations=%d",
                cache_data["metro_mean_c"] or 0,
                cache_data["metro_spread_c"] or 0,
                cache_data["station_count"] or 0,
            )
        return ok

    def update_coordination_accuracy_cache(self, stats: Dict[str, Any]) -> bool:
        """Cache DRES coordination decision accuracy statistics.

        Args:
            stats: Output from CoordinationVerifier.get_accuracy_stats().

        Returns:
            True if SETEX succeeded.
        """
        cache_data = {
            **stats,
            "cached_at":  datetime.now(timezone.utc).isoformat(),
            "expires_at": time.time() + TTL_ACCURACY,
        }
        ok = self._setex(KEY_COORD_ACCURACY, TTL_ACCURACY, cache_data)
        if ok and stats.get("has_data"):
            logger.info(
                "Coordination accuracy cached  n_judged=%d  accuracy=%.1f%%  ewma=%.1f%%",
                stats.get("n_judged", 0),
                stats.get("accuracy_pct") or 0.0,
                stats.get("ewma_accuracy") or 0.0,
            )
        return ok

    def update_accuracy_cache(self, stats: Dict[str, Any]) -> bool:
        """Cache NWP forecast accuracy statistics and notify subscribers.

        Args:
            stats: Output from ForecastVerifier.get_accuracy_stats().
                   Contains per_model, per_lead, timeseries, best_model keys.

        Returns:
            True if SETEX + PUBLISH succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            **stats,
            "cached_at":  now_iso,
            "expires_at": time.time() + TTL_ACCURACY,
        }
        pub_data = {
            "event":      "accuracy_updated",
            "timestamp":  now_iso,
            "n_total":    stats.get("n_total", 0),
            "best_model": stats.get("best_model"),
            "has_data":   stats.get("has_data", False),
        }
        ok = self._pipeline_set_and_publish(
            KEY_ACCURACY, TTL_ACCURACY, cache_data, CHANNEL_ACCURACY, pub_data
        )
        if ok and stats.get("has_data"):
            logger.info(
                "Accuracy cache updated  n=%d  best_model=%s",
                stats.get("n_total", 0),
                stats.get("best_model", "–"),
            )
        return ok

    def update_space_weather_cache(self, conditions: Dict[str, Any]) -> bool:
        """Cache NOAA space weather conditions and notify subscribers.

        Args:
            conditions: Output from SpaceWeatherClient.get_conditions().

        Returns:
            True if SETEX + PUBLISH succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            **conditions,
            "cached_at":  now_iso,
            "expires_at": time.time() + TTL_SPACE_WEATHER,
        }
        pub_data = {
            "event":       "space_weather_updated",
            "timestamp":   now_iso,
            "kp_index":    conditions.get("kp_index"),
            "drone_risk":  conditions.get("drone_risk", "low"),
        }
        ok = self._pipeline_set_and_publish(
            KEY_SPACE_WEATHER, TTL_SPACE_WEATHER, cache_data, CHANNEL_SPACE_WEATHER, pub_data
        )
        if ok:
            logger.info(
                "Space weather cache updated  kp=%.1f  risk=%s",
                conditions.get("kp_index") or 0,
                conditions.get("drone_risk", "?"),
            )
        return ok

    def update_spot_price_cache(self, spot_data: Dict[str, Any]) -> bool:
        """Cache ENTSO-E Finnish spot price data and notify subscribers.

        Args:
            spot_data: Output from EntsoClient.get_spot_prices().

        Returns:
            True if SETEX + PUBLISH succeeded.
        """
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            **spot_data,
            "cached_at":  now_iso,
            "expires_at": time.time() + TTL_SPOT_PRICE,
        }
        pub_data = {
            "event":         "spot_price_updated",
            "timestamp":     now_iso,
            "current_price": spot_data.get("current_price"),
            "avg_price":     spot_data.get("avg_price"),
            "price_trend":   spot_data.get("price_trend", "stable"),
            "source":        spot_data.get("source", "synthetic"),
        }
        ok = self._pipeline_set_and_publish(
            KEY_SPOT_PRICE, TTL_SPOT_PRICE, cache_data, CHANNEL_MARKET, pub_data
        )
        if ok:
            logger.info(
                "Spot price cache updated  current=%.2f EUR/MWh  avg=%.2f  trend=%s  source=%s",
                spot_data.get("current_price") or 0.0,
                spot_data.get("avg_price") or 0.0,
                spot_data.get("price_trend", "?"),
                spot_data.get("source", "?"),
            )
        return ok

    def update_intelligence_cache(self, intel_data: Dict[str, Any]) -> bool:
        """Store WFEI analysis (fundamental price, speculation index, DRES action)."""
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {**intel_data, "cached_at": now_iso}
        pub_data = {
            "event":              "intelligence_updated",
            "timestamp":          now_iso,
            "fundamental_price":  intel_data.get("fundamental_price"),
            "market_price":       intel_data.get("market_price"),
            "speculation_index":  intel_data.get("speculation_index"),
            "clean_energy_index": intel_data.get("clean_energy_index"),
            "dres_action":        intel_data.get("dres_action"),
            "source":             intel_data.get("source"),
        }
        ok = self._pipeline_set_and_publish(
            KEY_INTELLIGENCE, TTL_INTELLIGENCE, cache_data, CHANNEL_INTELLIGENCE, pub_data
        )
        if ok:
            logger.info(
                "Intelligence cache updated  fund=%.2f  market=%.2f  spec=%+.2f  action=%s",
                intel_data.get("fundamental_price") or 0.0,
                intel_data.get("market_price") or 0.0,
                intel_data.get("speculation_index") or 0.0,
                intel_data.get("dres_action", "?"),
            )
        return ok

    def update_forecast_cache(self, forecast_hours: list) -> bool:
        """Store 48h fundamental price forecast list."""
        now_iso = datetime.now(timezone.utc).isoformat()
        cache_data = {
            "forecast": forecast_hours,
            "n_hours":  len(forecast_hours),
            "cached_at": now_iso,
        }
        pub_data = {
            "event":     "price_forecast_updated",
            "timestamp": now_iso,
            "n_hours":   len(forecast_hours),
        }
        ok = self._pipeline_set_and_publish(
            KEY_PRICE_FORECAST, TTL_PRICE_FORECAST, cache_data,
            CHANNEL_PRICE_FORECAST, pub_data,
        )
        if ok:
            logger.info("Price forecast cache updated: %d hours", len(forecast_hours))
        return ok

    def get_coordination_status(self) -> Optional[Dict[str, Any]]:
        if not self._ensure_connected():
            return None
        try:
            raw = self._client.get(KEY_COORDINATION)
            if raw:
                return json.loads(raw)
        except Exception as exc:
            logger.error("Redis GET failed  key=%s : %s", KEY_COORDINATION, exc)
        return None

    def close(self) -> None:
        """Close the Redis connection."""
        if self._client and self._connected:
            self._client.close()
            self._connected = False
            logger.info("RedisPublisher closed")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


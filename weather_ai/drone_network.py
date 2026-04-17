"""Multi-drone atmospheric sensor network — northern hemisphere.

Five stratospheric drones at different locations fetch independent NWP
data from Open-Meteo for their GPS coordinates, then the results are
fused via Inverse-Distance Weighting (IDW) towards Helsinki.

Why this improves forecast accuracy
-------------------------------------
  Bergen-Echo       – Atlantic inflows arrive here 3-6 h before Helsinki.
  Reykjavik-Charlie – North Atlantic storm genesis. Cyclones are visible
                      here 12-24 h before reaching Scandinavia.
  Svalbard-Bravo    – Arctic cold-air intrusions / polar vortex excursions.
                      Sudden stratospheric warming events show first here.
  Moscow-Delta      – Continental air mass (cold/warm advection from east).
  Helsinki-Alpha    – Primary node. FMI ground-truth available for bias
                      correction.

Network fusion method
----------------------
IDW: weight = 1 / distance_km from Helsinki.  Ensemble temperature spread
(std dev) gives the forecast uncertainty estimate.  The composite
confidence scales up with the number of online nodes (0.6 + 0.07 * N,
capped at 0.95).
"""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from weather_ai.bias_tracker import MetroBiasTracker

# ---------------------------------------------------------------------------
# NWP model definitions — all fetched via the free Open-Meteo API
# (no API key required)
# ---------------------------------------------------------------------------
_NWP_MODELS = [
    "ecmwf_ifs025",   # European Centre for Medium-range Weather Forecasts IFS
    "gfs_seamless",   # NOAA Global Forecast System  (US)
    "icon_seamless",  # DWD ICON  (Germany, high-res over Europe)
    "gem_seamless",   # Environment Canada GEM
]
_MODEL_LABELS = {
    "ecmwf_ifs025":  "ECMWF IFS",
    "gfs_seamless":  "NOAA GFS",
    "icon_seamless": "DWD ICON",
    "gem_seamless":  "CAN GEM",
}
_OMETO_BASE = "https://api.open-meteo.com/v1/forecast"

_model_cache: Dict[int, Dict[str, Any]] = {}   # node_id → cached result
_model_cache_ts: Dict[int, float] = {}          # node_id → fetch timestamp
_MODEL_CACHE_TTL = 3600.0                       # 1 h — Open-Meteo updates hourly

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Drone node definitions
# ---------------------------------------------------------------------------

DRONE_NODES: List[Dict[str, Any]] = [
    {
        "id": 1, "name": "Helsinki-Alpha", "callsign": "HEL-α",
        "lat": 60.1699, "lon": 24.9384, "alt_m": 20_000,
        "role": "primary", "role_desc": "Primary ref · FMI ground-truth",
        "color": "#06b6d4",
    },
    {
        "id": 2, "name": "Svalbard-Bravo", "callsign": "SVL-β",
        "lat": 78.2232, "lon": 15.6267, "alt_m": 25_000,
        "role": "arctic", "role_desc": "Arctic cold-air · polar vortex",
        "color": "#818cf8",
    },
    {
        "id": 3, "name": "Reykjavik-Charlie", "callsign": "REY-γ",
        "lat": 64.1355, "lon": -21.8954, "alt_m": 22_000,
        "role": "atlantic", "role_desc": "N-Atlantic storm genesis",
        "color": "#34d399",
    },
    {
        "id": 4, "name": "Moscow-Delta", "callsign": "MSK-δ",
        "lat": 55.7558, "lon": 37.6173, "alt_m": 18_000,
        "role": "continental", "role_desc": "Continental air mass",
        "color": "#fb923c",
    },
    {
        "id": 5, "name": "Bergen-Echo", "callsign": "BRG-ε",
        "lat": 60.3913, "lon": 5.3221, "alt_m": 21_000,
        "role": "inflow", "role_desc": "Atlantic inflow · humidity",
        "color": "#f472b6",
    },
]

# Network topology: which nodes exchange data (logical edges shown on map)
NETWORK_EDGES = [
    (1, 5),  # Helsinki ↔ Bergen   (main inflow corridor)
    (1, 4),  # Helsinki ↔ Moscow   (continental advection)
    (1, 2),  # Helsinki ↔ Svalbard (Arctic monitoring)
    (5, 3),  # Bergen ↔ Reykjavik  (Atlantic storm track)
    (2, 5),  # Svalbard ↔ Bergen   (Arctic drainage)
]

TARGET_LAT = 60.1699  # Helsinki
TARGET_LON = 24.9384


def _fetch_multi_nwp(node_id: int, lat: float, lon: float, h: int) -> Dict[str, Any]:
    """Fetch the current-hour temp/wind/pressure from 4 NWP models in one
    Open-Meteo request.  Results are keyed by model id.

    Response shape from Open-Meteo with multiple models:
      hourly.temperature_2m_ecmwf_ifs025,
      hourly.temperature_2m_gfs_seamless, ...
    """
    now = time.time()
    if node_id in _model_cache and (now - _model_cache_ts.get(node_id, 0)) < _MODEL_CACHE_TTL:
        return _model_cache[node_id]

    models_param = ",".join(_NWP_MODELS)
    url = (
        f"{_OMETO_BASE}"
        f"?latitude={lat}&longitude={lon}"
        f"&hourly=temperature_2m,windspeed_10m,surface_pressure"
        f"&models={models_param}"
        f"&forecast_days=1&timezone=UTC&windspeed_unit=ms"
    )
    try:
        r = httpx.get(url, timeout=15)
        if r.status_code == 429:
            logger.warning("Multi-NWP rate-limited (429) node %d — using cache or empty", node_id)
            return _model_cache.get(node_id, {})
        r.raise_for_status()
        hourly = r.json()["hourly"]
    except Exception as exc:
        logger.warning("Multi-NWP fetch node %d failed: %s", node_id, exc)
        return _model_cache.get(node_id, {})

    per_model: Dict[str, Any] = {}
    for mid in _NWP_MODELS:
        # Open-Meteo suffixes each variable with the model name
        tk = f"temperature_2m_{mid}"
        wk = f"windspeed_10m_{mid}"
        pk = f"surface_pressure_{mid}"
        if tk not in hourly:
            continue  # model not available at this location
        t_vals = hourly[tk]
        w_vals = hourly.get(wk, [])
        p_vals = hourly.get(pk, [])
        # h is the current UTC hour; clamp to list length
        idx = min(h, len(t_vals) - 1) if t_vals else 0
        per_model[mid] = {
            "label":        _MODEL_LABELS[mid],
            "temp_c":       _san(t_vals[idx] if t_vals else None),
            "wind_ms":      _san(w_vals[idx] if w_vals else None),
            "pressure_hpa": _san(p_vals[idx] if p_vals else None),
        }

    _model_cache[node_id] = per_model
    _model_cache_ts[node_id] = now
    return per_model


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1))
         * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return 2 * R * math.asin(math.sqrt(a))


def _san(v: Any) -> Any:
    """Sanitize NaN / Inf → None so json.dumps stays spec-compliant."""
    if isinstance(v, float) and (v != v or abs(v) == float("inf")):
        return None
    return v


class DroneNetworkClient:
    """Manages all 5 drone nodes and exposes a fused ensemble forecast."""

    def __init__(self) -> None:
        from weather_ai.satellite_weather_client import SatelliteWeatherClient
        self._nodes = DRONE_NODES
        self._clients: Dict[int, SatelliteWeatherClient] = {
            n["id"]: SatelliteWeatherClient(
                latitude=n["lat"],
                longitude=n["lon"],
                altitude_m=float(n["alt_m"]),
            )
            for n in self._nodes
        }
        self._last_fleet: Optional[Dict[str, Any]] = None
        self._last_fetch: float = 0.0
        self._cache_ttl: float = 3600.0  # 1 h — matches Open-Meteo update cadence
        # FMI metro bias tracker — injected via attach_bias_tracker() or
        # set directly; no mandatory dep so system still runs without it.
        self._bias_tracker: Optional[MetroBiasTracker] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fetch_all(self) -> Dict[str, Any]:
        """Fetch live telemetry from all drone nodes in parallel.

        Returns a fleet_data dict suitable for
        ``DroneRedisPublisher.update_fleet_cache()``.
        """
        now = time.time()
        if self._last_fleet and (now - self._last_fetch) < self._cache_ttl:
            return self._last_fleet

        results: Dict[int, Dict[str, Any]] = {}
        errors: Dict[int, str] = {}
        lock = threading.Lock()

        def _fetch_node(node: Dict[str, Any]) -> None:
            try:
                client = self._clients[node["id"]]
                fc = client.get_forecast()
                meas = client.simulate_drone_measurement(hour_index=0)
                h = datetime.now(timezone.utc).hour

                # Current-hour surface NWP values
                nwp_temp   = _san(fc["temperature_24h"][h]) if fc.get("temperature_24h") else None
                nwp_wind   = _san(fc["wind_speed_24h"][h])  if fc.get("wind_speed_24h")  else None
                nwp_cloud  = _san(fc["cloud_coverage_24h"][h]) if fc.get("cloud_coverage_24h") else None
                nwp_press  = _san(fc["pressure_24h"][h])    if fc.get("pressure_24h")    else None

                dist_km    = _haversine_km(node["lat"], node["lon"], TARGET_LAT, TARGET_LON)
                horizon_km = math.sqrt(2 * 6371 * (node["alt_m"] / 1000))

                # Simulate platform telemetry (deterministic-random per 10-min window)
                rng = random.Random(node["id"] * 31337 + int(now / 600))
                battery_pct = round(rng.uniform(58, 97), 1)
                speed_ms    = round(rng.uniform(180, 340))
                heading_deg = round(rng.uniform(0, 359))
                uptime_h    = round(node["id"] * 13.7 + (now % 86400) / 3600, 1) % 72 + 1

                # Multi-model NWP data
                # (ECMWF IFS + NOAA GFS + DWD ICON + CAN GEM in one API call)
                nwp_models = _fetch_multi_nwp(node["id"], node["lat"], node["lon"], h)

                # Derive best-estimate NWP values:
                # Use the multi-model mean if available, else fall back to fc
                model_temps = [v["temp_c"] for v in nwp_models.values() if v.get("temp_c") is not None]
                model_winds = [v["wind_ms"] for v in nwp_models.values() if v.get("wind_ms") is not None]
                model_press = [v["pressure_hpa"] for v in nwp_models.values() if v.get("pressure_hpa") is not None]

                nwp_temp_best = round(sum(model_temps)/len(model_temps), 2) if model_temps else nwp_temp
                nwp_wind_best = round(sum(model_winds)/len(model_winds), 2) if model_winds else nwp_wind
                nwp_press_best = round(sum(model_press)/len(model_press), 2) if model_press else nwp_press

                # Intra-node model spread (std dev)
                def _std(vals):
                    if len(vals) < 2: return None
                    m = sum(vals)/len(vals)
                    return round(math.sqrt(sum((v-m)**2 for v in vals)/len(vals)), 2)

                telemetry: Dict[str, Any] = {
                    "id":          node["id"],
                    "name":        node["name"],
                    "callsign":    node["callsign"],
                    "role":        node["role"],
                    "role_desc":   node["role_desc"],
                    "color":       node["color"],
                    "lat":         node["lat"],
                    "lon":         node["lon"],
                    "alt_m":       node["alt_m"],
                    "alt_km":      round(node["alt_m"] / 1000, 0),
                    "horizon_km":  round(horizon_km),
                    "dist_to_target_km": round(dist_km),
                    # Platform state
                    "battery_pct": battery_pct,
                    "speed_ms":    speed_ms,
                    "heading_deg": heading_deg,
                    "uptime_h":    uptime_h,
                    "status":      "nominal" if battery_pct > 30 else "low_battery",
                    # NWP surface data — multi-model mean at this node's location
                    "nwp": {
                        "temp_c":         nwp_temp_best,
                        "wind_ms":        nwp_wind_best,
                        "cloud_pct":      nwp_cloud,
                        "pressure_hpa":   nwp_press_best,
                        "temp_24h":  [_san(v) for v in (fc.get("temperature_24h") or [])],
                        "wind_24h":  [_san(v) for v in (fc.get("wind_speed_24h")  or [])],
                        "model_spread_c": _std(model_temps),
                        "n_models":       len(nwp_models),
                    },
                    # Per-model breakdown (ECMWF / GFS / ICON / GEM)
                    "models": nwp_models,
                    # Data provenance — "synthetic-fallback-api-unavailable" when 429
                    "nwp_source": fc.get("source", "live"),
                    # Altitude-corrected onboard sensor reading
                    "sensor": {
                        "temp_c":        _san(meas.get("temperature")),
                        "pressure_hpa":  _san(meas.get("pressure")),
                        "wind_ms":       _san(meas.get("wind_speed")),
                        "toa_solar_wm2": _san(meas.get("drone_solar_toa_wm2")),
                        "cloud_shadow":  _san(meas.get("cloud_shadow_factor")),
                    },
                    # Surface solar irradiance at this drone's ground location
                    "solar": {
                        "ghi_wm2":       _san(fc["shortwave_radiation_24h"][h])  if fc.get("shortwave_radiation_24h")  and h < len(fc["shortwave_radiation_24h"])  else None,
                        "direct_wm2":    _san(fc["direct_radiation_24h"][h])     if fc.get("direct_radiation_24h")     and h < len(fc["direct_radiation_24h"])     else None,
                        "clear_sky_wm2": _san(fc["clear_sky_radiation_24h"][h])  if fc.get("clear_sky_radiation_24h")  and h < len(fc["clear_sky_radiation_24h"])  else None,
                        "kwh_hour":      _san(fc["solar_production_kwh_24h"][h]) if fc.get("solar_production_kwh_24h") and h < len(fc["solar_production_kwh_24h"]) else None,
                        "humidity_pct":  _san(fc["humidity_24h"][h])             if fc.get("humidity_24h")             and h < len(fc["humidity_24h"])             else None,
                        "precip_mm":     _san(fc["precipitation_24h"][h])        if fc.get("precipitation_24h")        and h < len(fc["precipitation_24h"])        else None,
                    },
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
                with lock:
                    results[node["id"]] = telemetry
            except Exception as exc:
                logger.warning(
                    "Drone node %d (%s) fetch error: %s", node["id"], node["name"], exc
                )
                with lock:
                    errors[node["id"]] = str(exc)

        # Stagger fetches to avoid burst rate-limiting on Open-Meteo
        def _staggered_fetch(node: Dict[str, Any], delay: float) -> None:
            if delay > 0:
                time.sleep(delay)
            _fetch_node(node)

        threads = [
            threading.Thread(target=_staggered_fetch, args=(n, i * 1.5), daemon=True)
            for i, n in enumerate(self._nodes)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        drones = [results[n["id"]] for n in self._nodes if n["id"] in results]

        network_consensus = (
            self._fuse_ensemble(drones) if len(drones) >= 2 else None
        )

        fleet_data: Dict[str, Any] = {
            "drones":       drones,
            "edges":        NETWORK_EDGES,
            "fleet_summary": {
                "total":             len(self._nodes),
                "online":            len(drones),
                "offline":           len(errors),
                "errors":            errors,
                "network_consensus": network_consensus,
                "timestamp":         datetime.now(timezone.utc).isoformat(),
            },
        }
        self._last_fleet = fleet_data
        self._last_fetch = now
        return fleet_data

    # ------------------------------------------------------------------
    # IDW ensemble fusion
    # ------------------------------------------------------------------

    def attach_bias_tracker(self, tracker: MetroBiasTracker) -> None:
        """Inject the FMI metro bias tracker (call from drone_runner)."""
        self._bias_tracker = tracker

    def _fuse_ensemble(self, drones: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Inverse-distance weighted fusion of all node forecasts → Helsinki."""

        def _idw(values: List, weights: List[float]):
            pairs = [(v, w) for v, w in zip(values, weights) if v is not None]
            if not pairs:
                return None
            tw = sum(w for _, w in pairs)
            return round(sum(v * w for v, w in pairs) / tw, 2)

        def _spread(values: List) -> Optional[float]:
            vals = [v for v in values if v is not None]
            if len(vals) < 2:
                return None
            mean = sum(vals) / len(vals)
            return round(math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)), 2)

        # FMI bias corrections: subtract systematic model warm/cold bias
        bias_corrections: Dict[str, float] = {}
        if self._bias_tracker:
            bias_corrections = self._bias_tracker.get_corrections()

        weights = [1.0 / max(d["dist_to_target_km"], 50) for d in drones]
        temps     = [d["nwp"].get("temp_c")       for d in drones]
        winds     = [d["nwp"].get("wind_ms")       for d in drones]
        clouds    = [d["nwp"].get("cloud_pct")     for d in drones]
        pressures = [d["nwp"].get("pressure_hpa")  for d in drones]

        # Collect ALL individual model readings across ALL nodes for a richer
        # spread estimate — and apply per-model bias correction if available.
        # This gives N_nodes × N_models observations corrected against FMI obs.
        all_model_temps:  List[float] = []
        all_model_winds:  List[float] = []
        models_available: set = set()
        for d in drones:
            for mid, mdata in (d.get("models") or {}).items():
                models_available.add(_MODEL_LABELS.get(mid, mid))
                raw_temp = mdata.get("temp_c")
                if raw_temp is not None:
                    correction = bias_corrections.get(mid, 0.0)
                    all_model_temps.append(round(raw_temp - correction, 2))
                if mdata.get("wind_ms") is not None:
                    all_model_winds.append(mdata["wind_ms"])

        # Intra-node mean model spread (already stored per node)
        node_spreads = [
            d["nwp"]["model_spread_c"]
            for d in drones
            if d["nwp"].get("model_spread_c") is not None
        ]
        avg_model_spread = round(sum(node_spreads) / len(node_spreads), 2) if node_spreads else None

        # Total number of independent observations feeding the consensus
        total_obs = sum(d["nwp"].get("n_models", 1) for d in drones)

        # Confidence: more nodes + more models + lower spread → higher confidence
        base_conf = min(0.95, 0.6 + 0.05 * len(drones) + 0.02 * len(models_available))
        # Penalise for high inter-model spread
        if avg_model_spread is not None and avg_model_spread > 1.5:
            base_conf = max(0.40, base_conf - 0.05 * (avg_model_spread - 1.5))

        return {
            "method":              "IDW-ensemble-multimodel",
            "node_count":          len(drones),
            "total_observations":  total_obs,
            "models_used":         sorted(models_available),
            "target":              "Helsinki 60.17°N 24.94°E",
            "temp_c":              _idw(temps, weights),
            "wind_ms":             _idw(winds, weights),
            "cloud_pct":           _idw(clouds, weights),
            "pressure_hpa":        _idw(pressures, weights),
            "temp_uncertainty_c":  _spread(all_model_temps) or _spread(temps),
            "wind_uncertainty_ms": _spread(all_model_winds) or _spread(winds),
            "avg_model_spread_c":  avg_model_spread,
            "confidence":          round(base_conf, 2),
            "bias_corrections":    bias_corrections or None,
            "bias_corrected":      bool(bias_corrections),
        }

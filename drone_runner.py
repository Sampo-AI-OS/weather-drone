"""Drone live data runner — continuously fetches weather, runs AI models,
and pushes results to Redis + Kafka so the dashboard stays live.

Run:
    python drone_runner.py

Loop interval: 60 seconds (weather APIs update hourly, but we poll more
often so the dashboard feels responsive).
"""

from __future__ import annotations

import logging
import math
import os

# Load .env before anything else so ENTSOE_API_KEY etc. are available
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
import sys
import time

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger("drone_runner")

# Ensure repo root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database import SessionLocal, engine
from models import Base
from weather_ai.integrated_api import IntegratedAIAPI
from weather_ai.drone_network import DroneNetworkClient
from weather_ai.bias_tracker import MetroBiasTracker
from weather_ai.satellite_weather_client import SatelliteWeatherClient
from weather_ai.fingrid_solar import get_calibrator as _get_solar_calibrator
from weather_ai.forecast_verifier import get_verifier as _get_verifier
from weather_ai.coordination_verifier import get_coord_verifier as _get_coord_verifier
from weather_ai.space_weather_client import get_space_weather_client as _get_space_wx
from weather_ai.entso_client import EntsoClient as _EntsoClientClass
from weather_ai.price_fundamentals import FundamentalPriceModel as _FundPriceClass

# Singleton ENTSO-E client — preserves 1-hour API cache across cycles
_entso_client: _EntsoClientClass | None = None

def _get_entso_client() -> _EntsoClientClass:
    global _entso_client
    if _entso_client is None:
        _entso_client = _EntsoClientClass()
    return _entso_client

# Singleton WFEI fundamental price model — bootstraps historical data on first use
_fund_price_model: _FundPriceClass | None = None

def _get_fund_model() -> _FundPriceClass:
    global _fund_price_model
    if _fund_price_model is None:
        _fund_price_model = _FundPriceClass()
    return _fund_price_model

# Module-level singleton — preserves the 4.5-min API cache across cycles
_drone_network = DroneNetworkClient()

# Helsinki satellite client — persistent across cycles so Fingrid calibrator
# lambdas can always read the most recently cached GHI / temperature.
_hel_satellite_client = SatelliteWeatherClient()   # Helsinki coords (default)


def _get_cached_ghi() -> float | None:
    """Return current-hour GHI (W/m²) from the Helsinki satellite cache."""
    from datetime import datetime, timezone
    with _hel_satellite_client._lock:
        c = _hel_satellite_client._cache
        if c:
            ghi_24h: list = c.get("shortwave_radiation_24h", [])
            h = datetime.now(timezone.utc).hour
            return ghi_24h[h] if h < len(ghi_24h) else None
    return None


def _get_cached_temp() -> float | None:
    """Return current-hour temperature (°C) from the Helsinki satellite cache."""
    from datetime import datetime, timezone
    with _hel_satellite_client._lock:
        c = _hel_satellite_client._cache
        if c:
            temp_24h: list = c.get("temperature_24h", [])
            h = datetime.now(timezone.utc).hour
            return temp_24h[h] if h < len(temp_24h) else None
    return None

# FMI metro bias tracker — updates every 30 min in Step 6
# Redis client is injected after first connection in run_loop()
_bias_tracker: MetroBiasTracker = MetroBiasTracker()
_bias_tracker_attached = False
_solar_calibrator_started = False

# Last known Helsinki-Alpha telemetry — persists across cycles so energy/anomaly
# requests use real altitude + battery instead of random values.
_cached_hel_node: dict | None = None

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

POLL_INTERVAL_S = int(os.getenv("DRONE_POLL_INTERVAL", "60"))
DRONE_ID = int(os.getenv("DRONE_ID", "1"))


def _build_weather_request(satellite_forecast: dict | None) -> dict:
    """Build a weather prediction request from live satellite data."""
    from datetime import datetime, timezone
    hour = datetime.now(timezone.utc).hour

    def _pick(lst: list | None, fallback):
        if lst and hour < len(lst) and lst[hour] is not None:
            return lst[hour]
        if lst and lst[0] is not None:
            return lst[0]
        return fallback

    if satellite_forecast:
        t = _pick(satellite_forecast.get("temperature_24h"), None)
        w = _pick(satellite_forecast.get("wind_speed_24h"), None)
        h = _pick(satellite_forecast.get("humidity_24h"), None)
        p = _pick(satellite_forecast.get("pressure_24h"), None)
    else:
        t = w = h = p = None

    # Only use fallback if the API genuinely returned nothing
    if t is None:
        logger.warning("Satellite temp unavailable — weather request will use None (no fake defaults)")
    return_h = h  # avoid shadowing loop var

    return {
        "drone_id": DRONE_ID,
        "current_weather": {
            "temperature": t,
            "wind_speed": w,
            "humidity": return_h,
            "pressure": p,
        },
        "forecast_hours": 6,
    }


def _build_energy_request(weather_req: dict, satellite_forecast: dict | None = None) -> dict:
    """Build an energy optimisation request from current weather."""
    from datetime import datetime, timezone
    cw = weather_req["current_weather"]
    hour = datetime.now(timezone.utc).hour

    # Real GHI from satellite if available
    ghi_list = (satellite_forecast or {}).get("shortwave_radiation_24h", [])
    ghi = ghi_list[hour] if ghi_list and hour < len(ghi_list) else None

    # Real telemetry from Helsinki-Alpha node (previous cycle, 60 s lag is fine)
    node = _cached_hel_node or {}
    battery = (node.get("battery_pct") or 0) / 100 if node.get("battery_pct") is not None else None
    alt_km = node.get("alt_km")

    telemetry = {**cw}
    if ghi is not None:
        telemetry["solar_irradiance"] = round(ghi, 1)
    if battery is not None:
        telemetry["battery_level"] = round(battery, 3)
    if alt_km is not None:
        telemetry["altitude_km"] = alt_km

    return {
        "drone_id": DRONE_ID,
        "telemetry": telemetry,
    }


def _build_anomaly_request(weather_req: dict) -> dict:
    """Build an anomaly detection request."""
    cw = weather_req["current_weather"]
    node = _cached_hel_node or {}
    battery = (node.get("battery_pct") or 0) / 100 if node.get("battery_pct") is not None else None
    alt_km = node.get("alt_km")
    telemetry = {**cw}
    if battery is not None:
        telemetry["battery_level"] = round(battery, 3)
    if alt_km is not None:
        telemetry["altitude_km"] = alt_km
    return {
        "drone_id": DRONE_ID,
        "telemetry": telemetry,
    }


def run_loop() -> None:
    """Main polling loop."""
    # Ensure DB tables exist (idempotent)
    Base.metadata.create_all(bind=engine)

    logger.info("Drone runner starting  drone_id=%d  interval=%ds", DRONE_ID, POLL_INTERVAL_S)

    cycle = 0
    bias_update_counter = 0
    while True:
        cycle += 1
        logger.info("── Cycle %d ──────────────────────────────────", cycle)
        db = SessionLocal()
        try:
            api = IntegratedAIAPI(db_session=db)

            # Attach bias tracker + Redis client on first cycle
            global _bias_tracker_attached
            if not _bias_tracker_attached:
                _bias_tracker._redis = api.redis_publisher._client
                _drone_network.attach_bias_tracker(_bias_tracker)
                _bias_tracker.start_background_updates()
                _bias_tracker_attached = True
                logger.info("BiasTracker attached to drone network")

            # Start Fingrid solar calibrator on first cycle
            global _solar_calibrator_started
            if not _solar_calibrator_started:
                calib = _get_solar_calibrator(redis_client=api.redis_publisher._client)
                calib.start_background_updates(
                    get_current_ghi_fn=_get_cached_ghi,
                    get_current_temperature_fn=_get_cached_temp,
                )
                _solar_calibrator_started = True
                logger.info("FingridSolarCalibrator started (GHI-bin adaptive learning)")

            # 1. Fetch live satellite/NWP data first
            logger.info("Fetching live satellite forecast…")
            try:
                satellite_forecast = api.satellite_client.get_forecast()
                fmi_obs = api.satellite_client.get_fmi_observations()
                bias_stats = api.satellite_client.get_adaptive_bias_stats()
                from datetime import datetime, timezone as _tz
                _h = datetime.now(_tz.utc).hour
                _temps = satellite_forecast.get("temperature_24h", [])
                _t_now = _temps[_h] if _h < len(_temps) else 0.0
                logger.info(
                    "Satellite OK  temp=%.1f°C  fmi=%.1f°C  bias_conf=%.0f%%",
                    _t_now,
                    fmi_obs.get("temperature_c", 0),
                    bias_stats.get("confidence", 0) * 100,
                )
                # Sync global cache so _get_cached_ghi/_get_cached_temp work
                with _hel_satellite_client._lock:
                    _hel_satellite_client._cache = dict(satellite_forecast)
            except Exception as exc:
                logger.warning("Satellite fetch failed: %s — using defaults", exc)
                satellite_forecast = None

            # 1b. Publish latest Fingrid solar calibration snapshot to WS clients
            try:
                calib_summary = _get_solar_calibrator().get_summary()
                if calib_summary and api.redis_publisher._connected:
                    api.redis_publisher._client.publish(
                        "drone:events:solar", __import__("json").dumps(calib_summary)
                    )
            except Exception as exc:
                logger.debug("Solar event publish skipped: %s", exc)

            # 2. Weather prediction → Kafka + Redis
            weather_req = _build_weather_request(satellite_forecast)
            weather_resp = api.predict_weather_with_persistence(
                request=weather_req, client_id="drone_runner"
            )
            if weather_resp.get("status") == "success":
                logger.info(
                    "Weather prediction published  temp=%.1f°C  conf=%.0f%%",
                    weather_req["current_weather"]["temperature"],
                    weather_resp.get("forecast", {}).get("confidence", 0) * 100,
                )
            else:
                logger.warning("Weather prediction failed: %s", weather_resp.get("error"))

            # 3. Energy optimisation → Kafka + Redis
            energy_req = _build_energy_request(weather_req, satellite_forecast)
            energy_resp = api.optimize_energy_with_persistence(
                request=energy_req, client_id="drone_runner"
            )
            if energy_resp.get("status") == "success":
                logger.info(
                    "Energy optimisation published  power=%.1f kW",
                    energy_resp.get("optimization", {}).get("optimal_power_kW", 0),
                )
            else:
                logger.warning("Energy optimisation failed: %s", energy_resp.get("error"))

            # 3b. Coordination status → Redis Pub/Sub (DRES decision logic)
            try:
                sr_24h = satellite_forecast.get("shortwave_radiation_24h", [])
                cc_24h = satellite_forecast.get("cloud_coverage_24h", [])
                pr_24h = satellite_forecast.get("precipitation_24h", [])
                flood  = satellite_forecast.get("flood", {})

                solar_availability_24h = [
                    float(sr_24h[i]) * (1.0 - float(cc_24h[i]) / 100.0)
                    if i < len(sr_24h) and i < len(cc_24h) else 0.0
                    for i in range(24)
                ]
                hydro_opportunity = (
                    any(float(v) > 5.0 for v in pr_24h[:24] if v is not None)
                    or flood.get("risk_level", "low") in ("moderate", "high", "very_high")
                )
                from datetime import datetime, timezone as _tz_c
                _utc_h = datetime.now(_tz_c.utc).hour
                now_solar  = solar_availability_24h[_utc_h] if _utc_h < len(solar_availability_24h) else 0.0
                next4_avg  = (
                    sum(solar_availability_24h[_utc_h+1:_utc_h+5]) / 4
                    if len(solar_availability_24h) >= _utc_h + 5 else now_solar
                )
                solar_drop = (now_solar - next4_avg) / max(now_solar, 1.0)

                if solar_drop > 0.50:
                    dres_action = "charge_now"
                    dres_reason = f"solar drops {solar_drop:.0%} in next 4h"
                elif hydro_opportunity:
                    dres_action = "use_hydro"
                    dres_reason = "precipitation/flood flow available"
                elif next4_avg > now_solar * 1.2:
                    dres_action = "defer_charge"
                    dres_reason = "better solar window ahead"
                else:
                    dres_action = "sell_surplus"
                    dres_reason = "stable solar, export surplus"

                confidence = energy_resp.get("optimization", {}).get("confidence", 0.85)
                drone_sees = (
                    f"solar={now_solar:.0f} W/m²  "
                    f"cloud={cc_24h[0] if cc_24h else '?'}%  "
                    f"precip={float(pr_24h[0]) if pr_24h else 0.0:.1f} mm/h"
                )
                api.redis_publisher.update_coordination_status({
                    "observation": drone_sees,
                    "planned_action": dres_action,
                    "combined_confidence": confidence,
                    "drone_id": 1,
                    "solar_availability_24h": solar_availability_24h,
                    "hydro_opportunity": hydro_opportunity,
                    "dres_action_reason": dres_reason,
                })
                _get_coord_verifier().log_recommendation(
                    dres_action=dres_action,
                    drone_sees=drone_sees,
                    solar_now=now_solar,
                    solar_4h_avg=next4_avg,
                    precip_now=float(pr_24h[0]) if pr_24h else 0.0,
                    hydro_opportunity=hydro_opportunity,
                    confidence=confidence,
                    forecast_solar_4h=solar_availability_24h[4] if len(solar_availability_24h) >= 5 else 0.0,
                )
                logger.info(
                    "Coordination published  action=%s  reason=%s", dres_action, dres_reason
                )
            except Exception as exc:
                logger.warning("Coordination status failed: %s", exc)

            # 4. Anomaly detection → Kafka + Redis (every 5th cycle to avoid noise)
            if cycle % 5 == 0:
                anomaly_req = _build_anomaly_request(weather_req)
                api.detect_anomalies_with_persistence(
                    request=anomaly_req, client_id="drone_runner"
                )
                logger.info("Anomaly check published")

            # 5. Drone fleet telemetry — 5-node network across northern hemisphere
            try:
                fleet_data = _drone_network.fetch_all()
                api.redis_publisher.update_fleet_cache(fleet_data)
                summary = fleet_data["fleet_summary"]
                consensus = summary.get("network_consensus") or {}
                logger.info(
                    "Fleet published  online=%d/%d  IDW-temp=%.1f°C  conf=%.0f%%  bias_corrected=%s",
                    summary["online"], summary["total"],
                    consensus.get("temp_c") or 0,
                    (consensus.get("confidence") or 0) * 100,
                    consensus.get("bias_corrected", False),
                )

                # Log NWP forecasts for Helsinki-Alpha (node id=1)
                verifier = _get_verifier()
                hel_node = next(
                    (n for n in fleet_data.get("drones", fleet_data.get("nodes", [])) if n.get("id") == 1), None
                )
                if hel_node:
                    from datetime import datetime, timezone
                    global _cached_hel_node
                    _cached_hel_node = hel_node  # cache for energy/anomaly requests
                    nwp_source = hel_node.get("nwp_source", "live")
                    verifier.log_forecasts(
                        nwp_models=hel_node.get("models", {}),
                        temperature_24h=hel_node.get("nwp", {}).get("temp_24h", []),
                        now_utc=datetime.now(timezone.utc),
                        source=nwp_source,
                    )
                    if "synthetic" in nwp_source:
                        logger.debug("Forecast log skipped: synthetic NWP data (%s)", nwp_source)

            except Exception as exc:
                logger.warning("Fleet publish failed: %s", exc)

            # 6. FMI metro bias — runs every 30 cycles (= 30 min at 60s poll)
            bias_update_counter += 1
            if bias_update_counter >= 30:
                bias_update_counter = 0
                try:
                    bias_data = _bias_tracker.update()
                    if bias_data:
                        api.redis_publisher.update_bias_cache(bias_data)
                        logger.info(
                            "Bias update: metro_mean=%.1f°C  spread=%.1f°C",
                            bias_data.get("metro_mean_c") or 0,
                            bias_data.get("metro_spread_c") or 0,
                        )
                except Exception as exc:
                    logger.warning("Bias update failed: %s", exc)

            # 7. Forecast verification — log FMI actuals + compare with past predictions
            try:
                verifier = _get_verifier()
                # Log the FMI observation as ground truth for this cycle
                _fmi = locals().get("fmi_obs") or {}
                if _fmi.get("obs_time"):
                    verifier.log_actual(
                        temperature_c=_fmi.get("temperature_c"),
                        wind_ms=_fmi.get("wind_speed_ms"),
                        obs_time=_fmi["obs_time"],
                        source=_fmi.get("source", "fmi"),
                    )
                # Match pending forecasts against available actuals
                n_verified = verifier.verify_pending()
                # Compute and publish accuracy stats
                acc_stats = verifier.get_accuracy_stats()
                api.redis_publisher.update_accuracy_cache(acc_stats)
                if n_verified > 0:
                    logger.info(
                        "Accuracy: %d new verifications  best_model=%s  n_total=%d",
                        n_verified, acc_stats.get("best_model", "–"), acc_stats.get("n_total", 0),
                    )
            except Exception as exc:
                logger.warning("Forecast verification failed: %s", exc)

            # 7b. Coordination decision verification
            try:
                _sr = satellite_forecast.get("shortwave_radiation_24h", []) if satellite_forecast else []
                _cc = satellite_forecast.get("cloud_coverage_24h", [])       if satellite_forecast else []
                _pr = satellite_forecast.get("precipitation_24h", [])        if satellite_forecast else []
                _actual_solar  = (
                    float(_sr[0]) * (1.0 - float(_cc[0]) / 100.0)
                    if _sr and _cc else 0.0
                )
                _actual_precip = float(_pr[0]) if _pr else 0.0
                coord_v        = _get_coord_verifier()
                n_coord        = coord_v.verify_pending(_actual_solar, _actual_precip)
                coord_stats    = coord_v.get_accuracy_stats()
                api.redis_publisher.update_coordination_accuracy_cache(coord_stats)
                if n_coord > 0:
                    logger.info(
                        "Coord accuracy: %d resolved  accuracy=%.1f%%  ewma=%.1f%%",
                        n_coord,
                        coord_stats.get("accuracy_pct") or 0.0,
                        coord_stats.get("ewma_accuracy") or 0.0,
                    )
            except Exception as exc:
                logger.warning("Coordination verification failed: %s", exc)

            # 8. Space weather — NOAA SWPC (cached 15 min, fetch every 15 cycles)
            if cycle % 15 == 1:   # first cycle + every 15th (= ~15 min)
                try:
                    sw_conditions = _get_space_wx().get_conditions()
                    api.redis_publisher.update_space_weather_cache(sw_conditions)
                    logger.info(
                        "Space weather: Kp=%.1f  risk=%s  solar_wind=%s km/s  xray=%s",
                        sw_conditions.get("kp_index") or 0,
                        sw_conditions.get("drone_risk", "?"),
                        sw_conditions.get("solar_wind_km_s") or "—",
                        sw_conditions.get("xray_class", "?"),
                    )
                except Exception as exc:
                    logger.warning("Space weather fetch failed: %s", exc)

            # 9. ENTSO-E spot prices — Finnish day-ahead (1h cache, fetch every 60 cycles ~60min)
            if cycle % 60 == 1:
                try:
                    spot = _get_entso_client().get_spot_prices()
                    api.redis_publisher.update_spot_price_cache(spot)
                    logger.info(
                        "Spot price: %.2f EUR/MWh (now)  avg=%.2f  trend=%s  source=%s",
                        spot.get("current_price") or 0.0,
                        spot.get("avg_price") or 0.0,
                        spot.get("price_trend", "?"),
                        spot.get("source", "?"),
                    )
                except Exception as exc:
                    logger.warning("ENTSO-E spot price fetch failed: %s", exc)

            # 10. WFEI — Weather-Fundamental Energy Intelligence (every cycle)
            try:
                from datetime import datetime, timezone as _tz
                _now_utc = datetime.now(_tz.utc)
                # Pull live sensor readings from satellite forecast
                _sf = satellite_forecast or {}
                _h  = _now_utc.hour
                _ghi_list   = _sf.get("shortwave_radiation_24h") or []
                _wind_list  = _sf.get("wind_speed_24h") or []
                _temp_list  = _sf.get("temperature_24h") or []
                _cloud_list = _sf.get("cloud_coverage_24h") or []
                _ghi   = (_ghi_list[_h]   if _h < len(_ghi_list)   and _ghi_list[_h]   is not None else 0.0)
                _wind  = (_wind_list[_h]  if _h < len(_wind_list)  and _wind_list[_h]  is not None else 4.0)
                _temp  = (_temp_list[_h]  if _h < len(_temp_list)  and _temp_list[_h]  is not None else 10.0)
                _cloud = (_cloud_list[_h] if _h < len(_cloud_list) and _cloud_list[_h] is not None else 60.0)
                # Space weather flood proxy — use REY/SVL GloFAS if available
                _flood_prob = 0.3  # baseline; overridden below if space_weather has it
                try:
                    import redis as _redis_mod, json as _json_mod
                    _r = _redis_mod.Redis()
                    _sw_raw = _r.get("drone:space:weather")
                    if _sw_raw:
                        _sw = _json_mod.loads(_sw_raw)
                        # Use geomagnetic Kp as proxy: high Kp → disturbed → neutral
                        _kp = float(_sw.get("kp_index") or 2.0)
                        _flood_prob = max(0.1, 0.5 - _kp * 0.04)
                except Exception:
                    pass
                # Current market price from Redis
                _mkt_price = 60.0
                try:
                    import redis as _redis_mod2, json as _json_mod2
                    _r2 = _redis_mod2.Redis()
                    _sp_raw = _r2.get("drone:market:spot_price")
                    if _sp_raw:
                        _sp = _json_mod2.loads(_sp_raw)
                        _mkt_price = float(_sp.get("current_price") or 60.0)
                except Exception:
                    pass

                intel = _get_fund_model().predict(
                    solar_ghi    = float(_ghi),
                    wind_ms      = float(_wind),
                    temperature  = float(_temp),
                    cloud_pct    = float(_cloud),
                    flood_prob   = _flood_prob,
                    market_price = _mkt_price,
                    hour         = _h,
                    dow          = _now_utc.weekday(),
                )
                api.redis_publisher.update_intelligence_cache(intel)
                logger.info(
                    "WFEI: fund=%.2f market=%.2f spec=%+.2f CEI=%.2f action=%s",
                    intel["fundamental_price"],
                    intel["market_price"],
                    intel["speculation_index"],
                    intel["clean_energy_index"],
                    intel["dres_action"],
                )
            except Exception as exc:
                logger.warning("WFEI intelligence failed: %s", exc)

            # 11. WFEI 48h price forecast — every 60 cycles (~1 h)
            if cycle % 60 == 2:
                try:
                    # Build known spot price map from today's ENTSO-E data
                    _known_prices: dict = {}
                    try:
                        import redis as _r3_mod, json as _j3
                        _r3 = _r3_mod.Redis()
                        _sp3 = _r3.get("drone:market:spot_price")
                        if _sp3:
                            for _p in _j3.loads(_sp3).get("prices", []):
                                _known_prices[int(_p["hour"])] = float(_p["price_eur_mwh"])
                    except Exception:
                        pass

                    _forecast = _get_fund_model().forecast_48h(
                        flood_prob=_flood_prob,
                        known_spot_prices=_known_prices,
                    )
                    if _forecast:
                        api.redis_publisher.update_forecast_cache(_forecast)
                        _avg_fcst = sum(h["fund_price_eur_mwh"] for h in _forecast) / len(_forecast)
                        _cheap_w  = sum(1 for h in _forecast if h.get("cheapest_window"))
                        logger.info(
                            "WFEI forecast: %d hours  avg=%.1f EUR/MWh  cheapest_window=%d h",
                            len(_forecast), _avg_fcst, _cheap_w,
                        )
                except Exception as exc:
                    logger.warning("WFEI 48h forecast failed: %s", exc)

        except Exception as exc:
            logger.error("Cycle %d failed: %s", cycle, exc, exc_info=True)
        finally:
            db.close()

        logger.info("Sleeping %ds…", POLL_INTERVAL_S)
        time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    run_loop()

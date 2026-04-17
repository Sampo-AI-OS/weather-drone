"""Live satellite/NWP weather data via Open-Meteo API.

Open-Meteo blends ECMWF IFS, GFS and Copernicus ERA5 satellite models.
- Free, no API key required
- Hourly updates, 16-day forecast range
- Docs: https://open-meteo.com/en/docs

Architecture role
-----------------
Drone simulation fetches REAL atmospheric data from Open-Meteo for its
GPS location, then applies sensor-noise to simulate onboard measurements.
This means Kafka messages carry real meteorological data, giving the full
system genuine forecasting accuracy while keeping the physical drone
itself simulated.

Two Open-Meteo endpoints are used
----------------------------------
1. Forecast API  (api.open-meteo.com/v1/forecast)
   ECMWF IFS + GFS NWP model blend.  Cloud cover, temperature, wind,
   humidity, precipitation, weather codes – 16-day horizon, hourly.

2. Satellite Radiation API  (satellite-api.open-meteo.com/v1/archive)
   Geostationary satellite measurements (DWD MTG / EUMETSAT MSG).
   GHI (shortwave), DNI, diffuse, clear-sky – 10-minute native cadence,
   returned as hourly backward-averages in W/m².

   Why this matters for the system:
     - DRES ground solar panels: production_kWh = GHI * area * eta / 1000
     - clear_sky_ratio = GHI / GHI_clear_sky  → direct cloud shadow proxy
     - Drone solar charging:   DNI * cos(zenith) * cell_area * eta
     - No ML model needed for solar forecasting – physics is exact.

High-altitude drone physics
---------------------------
Drones operate at 15–60 km (stratosphere).  To make the simulation
physically accurate the client also provides altitude-corrected readings:
  - Temperature: standard lapse rate -6.5 °C/km (troposphere, <11 km),
    isothermal -56.5 °C (tropopause 11-20 km), then +2°C/km above 20 km.
  - Pressure:    barometric formula  p = p0 * exp(-h / H_scale)
  - Wind:        stratospheric winds are 30-50 % stronger at 20 km.
    Scale factor ≈ 1 + 0.6*(min(altitude_km,20)/20).
  - Cloud cover: drone is ABOVE the troposphere so it observes cloud tops
    below it – exactly the same data that surface weather models report.
  - Humidity:    near zero above tropopause; reported as drone-measured
    surface-column humidity for context only.
  - Solar radiation: drone above clouds → sees terrestrial_radiation
    (top-of-atmosphere). Ground installation uses surface GHI.
"""

from __future__ import annotations

import logging
import math
import os
import random
import threading
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List, Optional

import json
import pathlib

import httpx

# Lazy import to avoid circular dependency during module load
# get_calibrator() returns the module-level FingridSolarCalibrator singleton
from .fingrid_solar import get_calibrator as _get_solar_calibrator

logger = logging.getLogger(__name__)

# Disk cache directory — persists across restarts so 429s don't empty the dashboard
_DISK_CACHE_DIR = pathlib.Path(__file__).parent.parent / "cache" / "weather"
_DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

OPEN_METEO_BASE = "https://api.open-meteo.com/v1/forecast"
SATELLITE_RADIATION_BASE = "https://satellite-api.open-meteo.com/v1/archive"
GLOFAS_FLOOD_BASE = "https://flood-api.open-meteo.com/v1/flood"
FMI_WFS_BASE = "https://opendata.fmi.fi/wfs"  # Finnish Meteorological Institute open data

# DRES ground solar installation assumptions (used for production estimate)
DRES_PANEL_AREA_M2: float = float(os.getenv("DRES_PANEL_AREA_M2", "800"))   # 800 m²
DRES_PANEL_EFFICIENCY: float = float(os.getenv("DRES_PANEL_EFFICIENCY", "0.21"))  # 21 % monocrystalline

_HOURLY_VARS = [
    "cloudcover",
    "temperature_2m",
    "windspeed_10m",
    "relativehumidity_2m",
    "precipitation",
    "snowfall",
    "weathercode",
    "surface_pressure",
    # Radiation from NWP model (used as fallback / future hours)
    "shortwave_radiation",
    "direct_radiation",
    "diffuse_radiation",
    "direct_normal_irradiance",
    "terrestrial_radiation",
]

# WMO weather codes that indicate severe weather worth flagging as anomalies
_SEVERE_WEATHER_CODES = {
    95: "thunderstorm",
    96: "thunderstorm_with_hail",
    99: "heavy_thunderstorm",
    75: "heavy_snow",
    77: "snow_grains",
    82: "violent_rain_shower",
    65: "heavy_rain",
}


# ---------------------------------------------------------------------------
# Satellite weather client
# ---------------------------------------------------------------------------

class SatelliteWeatherClient:
    """Fetches real 24-h hourly weather from Open-Meteo satellite/NWP models.

    Thread-safe; caches results for `cache_ttl_seconds` to avoid
    hammering the API on every prediction cycle.

    Parameters
    ----------
    latitude, longitude : float
        GPS coordinates for which to fetch the forecast.
        Defaults to Helsinki, Finland (60.1699°N 24.9384°E).
    altitude_m : float
        Drone operating altitude in metres.  Used for altitude corrections.
        Default 20 000 m (20 km – lower stratosphere).
    cache_ttl_seconds : int
        How long to keep a cached response before re-fetching (default 3600 s
        = 1 hour, matching Open-Meteo's update cadence).
        = 15 min, matching Open-Meteo's hourly update cadence).
    """

    def __init__(
        self,
        latitude: float | None = None,
        longitude: float | None = None,
        altitude_m: float = 20_000.0,
        cache_ttl_seconds: int = 3600,
    ) -> None:
        self.latitude = latitude or float(os.getenv("DRONE_LATITUDE", "60.1699"))
        self.longitude = longitude or float(os.getenv("DRONE_LONGITUDE", "24.9384"))
        self.altitude_m = altitude_m
        self.cache_ttl_seconds = cache_ttl_seconds

        self._cache: Optional[dict] = None
        self._cache_time: float = 0.0
        self._lock = threading.Lock()

        # --- Disk cache: load on startup so 429s don't empty the dashboard ---
        self._disk_cache_path = (
            _DISK_CACHE_DIR
            / f"forecast_{self.latitude:.4f}_{self.longitude:.4f}.json"
        )
        self._load_disk_cache()

        # Adaptive bias tracker: rolling history of FMI-vs-NWP comparisons
        self._bias_history: List[dict] = []
        self._bias_lock = threading.Lock()
        self._bias_tracker_running = False
        self._start_bias_tracker()

    # ------------------------------------------------------------------
    # Disk cache helpers
    # ------------------------------------------------------------------

    def _load_disk_cache(self) -> None:
        """Load a previously saved forecast from disk into the in-memory cache.

        Called once during __init__ so the client has data even on the first
        cycle after a process restart, regardless of API availability.
        """
        try:
            if self._disk_cache_path.exists():
                data = json.loads(self._disk_cache_path.read_text(encoding="utf-8"))
                self._cache = data
                # Mark as stale so it gets refreshed on the first successful API call
                self._cache_time = 0.0
                logger.info(
                    "Disk cache loaded for (%.4f, %.4f) — fetched_at: %s",
                    self.latitude, self.longitude,
                    data.get("fetched_at", "unknown"),
                )
        except Exception as exc:
            logger.debug("Disk cache load failed (non-critical): %s", exc)

    def _save_disk_cache(self, data: dict) -> None:
        """Persist forecast data to disk so it survives across restarts."""
        try:
            self._disk_cache_path.write_text(
                json.dumps(data, default=str), encoding="utf-8"
            )
        except Exception as exc:
            logger.debug("Disk cache save failed (non-critical): %s", exc)

    def _generate_synthetic_fallback(self) -> dict:
        """Generate physically plausible synthetic data when the API is unavailable.

        Values are based on April climatology for northern Europe, scaled by
        latitude.  This keeps every dashboard panel functional while the API
        rate-limit is in effect, and is automatically replaced once a real
        fetch succeeds.
        """
        import random as _rnd
        now_utc = datetime.now(timezone.utc)
        lat_offset = (self.latitude - 60.0) / 10.0  # negative = cooler/north

        def _hourly(base, amplitude, phase=0):
            return [
                round(base + amplitude * math.sin(math.pi * (i - phase) / 12.0)
                      + _rnd.uniform(-0.3, 0.3), 2)
                for i in range(24)
            ]

        base_temp = 8.0 - lat_offset * 6.0
        temp_24h = _hourly(base_temp, 4.0, phase=4)
        cloud_24h = [round(min(100, max(0, 55.0 + _rnd.uniform(-20, 20))), 1) for _ in range(24)]
        wind_24h = [round(max(0, 6.0 + _rnd.uniform(-2, 2)), 2) for _ in range(24)]
        humidity_24h = [round(min(100, max(30, 75.0 + _rnd.uniform(-10, 10))), 1) for _ in range(24)]
        precip_24h = [round(max(0, _rnd.gauss(0.1, 0.15)), 3) for _ in range(24)]
        pressure_24h = [round(1012.0 + _rnd.uniform(-3, 3), 1) for _ in range(24)]
        codes_24h = [0] * 24

        ghi_24h = []
        for i in range(24):
            if 4 <= i <= 20:
                angle = math.pi * (i - 4) / 16.0
                peak = 450.0 * (1.0 - lat_offset * 0.15)
                ghi_24h.append(round(max(0.0, peak * math.sin(angle) * (1.0 - cloud_24h[i] / 200.0)), 1))
            else:
                ghi_24h.append(0.0)

        toa_24h = [
            round(max(0.0, 1361.0 * math.sin(math.pi * (i - 4) / 16.0)), 1) if 4 <= i <= 20 else 0.0
            for i in range(24)
        ]
        clear_sky_24h = [round(g * 1.4, 1) for g in ghi_24h]
        shadow_24h = [round(min(1.0, g / max(t, 1.0)), 3) for g, t in zip(ghi_24h, toa_24h)]

        _calib = _get_solar_calibrator()
        solar_prod_24h = []
        for i, g in enumerate(ghi_24h):
            _pred = _calib.predict_production(g, temp_24h[i])
            _raw = g * DRES_PANEL_AREA_M2 * DRES_PANEL_EFFICIENCY / 1000
            solar_prod_24h.append(round(_raw * _pred["temp_derating"] * _pred["calibration_factor"], 3))

        return {
            "cloud_coverage_24h": cloud_24h,
            "temperature_24h": temp_24h,
            "wind_speed_24h": wind_24h,
            "humidity_24h": humidity_24h,
            "precipitation_24h": precip_24h,
            "pressure_24h": pressure_24h,
            "weathercode_24h": codes_24h,
            "severe_weather": [],
            "shortwave_radiation_24h": ghi_24h,
            "direct_radiation_24h": [round(g * 0.6, 1) for g in ghi_24h],
            "diffuse_radiation_24h": [round(g * 0.4, 1) for g in ghi_24h],
            "dni_24h": [round(g * 0.75, 1) for g in ghi_24h],
            "clear_sky_radiation_24h": clear_sky_24h,
            "terrestrial_radiation_24h": toa_24h,
            "radiation_source": "synthetic-fallback",
            "cloud_shadow_factor_24h": shadow_24h,
            "solar_production_kwh_24h": solar_prod_24h,
            "flood": None,
            "source": "synthetic-fallback-api-unavailable",
            "fetched_at": now_utc.isoformat(),
            "latitude": self.latitude,
            "longitude": self.longitude,
        }

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get_forecast(self) -> dict:
        """Return 24-h hourly forecast as a dict (thread-safe, cached).

        Returns
        -------
        dict with keys:
            cloud_coverage_24h      – List[float]  0-100 %
            temperature_24h         – List[float]  °C  (surface)
            wind_speed_24h          – List[float]  m/s (surface 10 m)
            humidity_24h            – List[float]  0-100 %
            precipitation_24h       – List[float]  mm
            pressure_24h            – List[float]  hPa (surface)
            weathercode_24h         – List[int]    WMO weather code
            severe_weather          – List[dict]   hours with severe conditions
            shortwave_radiation_24h – List[float]  W/m²  GHI (satellite-measured where available)
            direct_radiation_24h    – List[float]  W/m²  Direct beam
            diffuse_radiation_24h   – List[float]  W/m²  Diffuse
            dni_24h                 – List[float]  W/m²  DNI (perpendicular)
            clear_sky_radiation_24h – List[float]  W/m²  theoretical max
            terrestrial_radiation_24h – List[float] W/m²  top-of-atmosphere
            cloud_shadow_factor_24h – List[float]  0-1   GHI/TOA ratio
            solar_production_kwh_24h – List[float] kWh   DRES panel estimate per hour
            flood                   – dict         GloFAS river discharge + risk level
            source                  – str          "open-meteo-ecmwf-ifs"
            radiation_source        – str          "open-meteo-satellite-seamless" or fallback
            fetched_at              – str          ISO-8601 UTC timestamp
            latitude                – float
            longitude               – float
        """
        with self._lock:
            now = time.monotonic()
            if self._cache and (now - self._cache_time) < self.cache_ttl_seconds:
                logger.debug("Returning cached Open-Meteo data (age=%.0fs)", now - self._cache_time)
                return self._cache

            try:
                data = self._call_api()
                # Enrich with satellite-measured radiation (best available source)
                try:
                    rad = self._call_radiation_api()
                    # Satellite-measured overrides NWP-modelled radiation
                    data["shortwave_radiation_24h"] = rad["shortwave_radiation"]
                    data["direct_radiation_24h"] = rad["direct_radiation"]
                    data["diffuse_radiation_24h"] = rad["diffuse_radiation"]
                    data["dni_24h"] = rad["direct_normal_irradiance"]
                    data["clear_sky_radiation_24h"] = rad["shortwave_radiation_clear_sky"]
                    data["terrestrial_radiation_24h"] = rad["terrestrial_radiation"]
                    data["radiation_source"] = "open-meteo-satellite-seamless"
                    logger.info(
                        "Satellite radiation: avg GHI=%.0f W/m²  avg DNI=%.0f W/m²  avg clearsky=%.0f W/m²",
                        sum(rad["shortwave_radiation"]) / 24,
                        sum(rad["direct_normal_irradiance"]) / 24,
                        sum(rad["shortwave_radiation_clear_sky"]) / 24,
                    )
                except Exception as rad_exc:
                    logger.warning("Satellite Radiation API unavailable, using NWP fallback: %s", rad_exc)
                    # NWP-modelled radiation already fetched in _call_api()
                    data["radiation_source"] = "open-meteo-nwp-fallback"

                # Derived: cloud shadow factor (0 = full cloud, 1 = clear sky)
                toa = data.get("terrestrial_radiation_24h", [])
                ghi = data.get("shortwave_radiation_24h", [])
                data["cloud_shadow_factor_24h"] = [
                    round(min(1.0, g / max(t, 1.0)), 3)
                    for g, t in zip(ghi, toa)
                ] if (ghi and toa) else []

                # Derived: estimated solar production at DRES site (kWh/h)
                # Uses FingridSolarCalibrator (GHI-bin-specific k + temp derating)
                # when enough calibration data has accumulated; otherwise falls
                # back gracefully to pure physics (calibration_factor = 1.0).
                temp_24h = data.get("temperature_24h", [])
                _calib = _get_solar_calibrator()
                cal_kwh: List[float] = []
                for _i, _g in enumerate(ghi):
                    _t = temp_24h[_i] if _i < len(temp_24h) else None
                    _pred = _calib.predict_production(_g, _t)
                    _raw = _g * DRES_PANEL_AREA_M2 * DRES_PANEL_EFFICIENCY / 1000
                    # temp_derating × calibration_factor = combined correction
                    cal_kwh.append(
                        round(_raw * _pred["temp_derating"] * _pred["calibration_factor"], 3)
                    )
                data["solar_production_kwh_24h"] = cal_kwh if ghi else []

                # GloFAS flood risk (best-effort, non-blocking)
                try:
                    data["flood"] = self._call_flood_api()
                except Exception as flood_exc:
                    logger.warning("GloFAS unavailable, skipping flood data: %s", flood_exc)
                    data["flood"] = None

                self._cache = data
                self._cache_time = now
                self._save_disk_cache(data)  # persist for restart resilience
                avg_cloud = sum(data["cloud_coverage_24h"]) / 24
                avg_wind = sum(data["wind_speed_24h"]) / 24
                avg_temp = sum(data["temperature_24h"]) / 24
                logger.info(
                    "Open-Meteo: (%.4f, %.4f)  avg_cloud=%.0f%%  "
                    "avg_temp=%.1f°C  avg_wind=%.1f m/s  source=%s",
                    self.latitude, self.longitude,
                    avg_cloud, avg_temp, avg_wind, data["source"],
                )
                if data["severe_weather"]:
                    logger.warning(
                        "Severe weather detected in 24h window: %s",
                        data["severe_weather"],
                    )
                return data

            except Exception as exc:
                if hasattr(exc, 'response') and getattr(exc.response, 'status_code', None) == 429:
                    logger.warning(
                        "Open-Meteo rate-limited (429) — backing off, will retry next cycle: %s", exc
                    )
                    # Schedule a retry in 90 s by pretending we fetched 70 min ago
                    self._cache_time = time.monotonic() - (self.cache_ttl_seconds - 90)
                    if self._cache:
                        return self._cache
                else:
                    logger.warning("Open-Meteo API unavailable: %s — using cached data", exc)
                if self._cache:
                    return self._cache
                # Last resort: generate synthetic fallback so dashboard stays populated
                logger.warning(
                    "No cache available for (%.4f, %.4f) — serving synthetic fallback data",
                    self.latitude, self.longitude,
                )
                fallback = self._generate_synthetic_fallback()
                self._cache = fallback
                # Don't update _cache_time so it retries on the next cycle
                return fallback

    def get_solar_radiation(self) -> dict:
        """Return satellite-measured solar radiation data separately.

        Can be called independently without triggering the full forecast fetch.
        Returns the raw satellite radiation API response dict.
        """
        return self._call_radiation_api()

    def get_flood_forecast(self) -> dict:
        """Return GloFAS v4 river discharge forecast for the drone's location.

        Source: Global Flood Awareness System (GloFAS) v4 via Open-Meteo.
        Resolution: 0.05° (~5 km), daily cadence, 30-day forecast.

        Returns
        -------
        dict with keys:
            river_discharge_daily   – List[float]  m³/s, 30 days
            river_discharge_p25     – List[float]  25th percentile ensemble
            river_discharge_p75     – List[float]  75th percentile ensemble
            river_discharge_max     – List[float]  max ensemble member
            flood_probability_7day  – float  0–1, derived from p25/p75 spread
            flood_risk_level        – str  "low" | "moderate" | "high" | "critical"
            peak_discharge_m3s      – float  max discharge in next 7 days
            baseline_discharge_m3s  – float  median of 30-day forecast (proxy baseline)
            source                  – str  "glofas-v4"
            fetched_at              – str  ISO-8601 UTC
        """
        try:
            return self._call_flood_api()
        except Exception as exc:
            logger.warning("GloFAS Flood API unavailable: %s", exc)
            return {
                "river_discharge_daily": [],
                "river_discharge_p25": [],
                "river_discharge_p75": [],
                "river_discharge_max": [],
                "flood_probability_7day": 0.0,
                "flood_risk_level": "unknown",
                "peak_discharge_m3s": 0.0,
                "baseline_discharge_m3s": 0.0,
                "source": "glofas-v4-unavailable",
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }

    def get_fmi_observations(self) -> dict:
        """Fetch latest ground station observations from the Finnish Meteorological Institute.

        Uses the FMI Open Data WFS API (free, no API key).
        Returns the most recent 10-minute observation for the nearest
        FMI station to the configured latitude/longitude.

        Returns
        -------
        dict with keys:
            temperature_c    – float   2m air temperature (°C)
            dewpoint_c       – float   dewpoint temperature (°C)
            wind_speed_ms    – float   10-min average wind speed (m/s)
            wind_gust_ms     – float   10-min wind gust (m/s)
            wind_direction   – float   wind direction (degrees, 0=N)
            humidity_pct     – float   relative humidity (%)
            pressure_hpa     – float   sea-level pressure (hPa)
            precipitation_mm – float   1h precipitation (mm, NaN if not available)
            cloud_oktas      – float   cloud cover in oktas (0-8)
            cloud_pct        – float   cloud cover in % (0-100)
            visibility_m     – float   horizontal visibility (m)
            snow_depth_cm    – float   snow depth (cm)
            weather_code     – int     WMO wawa code
            obs_time         – str     ISO-8601 UTC timestamp of observation
            station_lat      – float
            station_lon      – float
            source           – str     "fmi-kaisaniemi"
        """
        try:
            return self._call_fmi_api()
        except Exception as exc:
            logger.warning("FMI WFS API unavailable: %s", exc)
            return {"source": "fmi-unavailable", "obs_time": None}

    def get_nwp_bias(self) -> dict:
        """Compare latest FMI ground truth against the NWP forecast for the same hour.

        Returns a bias dict used by get_bias_corrected_forecast() to shift
        the NWP values towards the observed reality.

        Returns
        -------
        dict with keys:
            temperature_bias_c   – float  FMI obs - NWP forecast (°C)
            wind_bias_ms         – float  FMI - NWP (m/s)
            humidity_bias_pct    – float  FMI - NWP (%)
            pressure_bias_hpa    – float  FMI - NWP (hPa)
            cloud_bias_pct       – float  FMI cloud% - NWP cloud%
            fmi_obs_time         – str    when the FMI observation was taken
            nwp_hour_index       – int    which forecast hour was compared
            available            – bool   False if FMI data unavailable
        """
        fmi = self.get_fmi_observations()
        if not fmi.get("obs_time"):
            return {"available": False}

        fc = self.get_forecast()
        h = datetime.utcnow().hour

        nwp_temp  = fc["temperature_24h"][h]
        nwp_wind  = fc["wind_speed_24h"][h]
        nwp_humid = fc["humidity_24h"][h]
        nwp_press = fc["pressure_24h"][h]
        nwp_cloud = fc["cloud_coverage_24h"][h]

        return {
            "temperature_bias_c":  round(fmi["temperature_c"] - nwp_temp, 2),
            "wind_bias_ms":        round(fmi["wind_speed_ms"] - nwp_wind, 2),
            "humidity_bias_pct":   round(fmi["humidity_pct"] - nwp_humid, 2),
            "pressure_bias_hpa":   round(fmi["pressure_hpa"] - nwp_press, 2),
            "cloud_bias_pct":      round(fmi["cloud_pct"] - nwp_cloud, 2),
            "fmi_temp_c":          fmi["temperature_c"],
            "nwp_temp_c":          nwp_temp,
            "fmi_cloud_pct":       fmi["cloud_pct"],
            "nwp_cloud_pct":       nwp_cloud,
            "fmi_obs_time":        fmi["obs_time"],
            "nwp_hour_index":      h,
            "available":           True,
        }

    def get_adaptive_bias_stats(self) -> dict:
        """Return exponentially-weighted moving-average (EWMA) of the bias history.

        The background tracker polls the FMI station every 30 minutes and records
        how far the Open-Meteo NWP forecast is from the observed reality.  This
        method aggregates those samples into a single bias estimate that improves
        automatically over time.

        EWMA half-life = 6 hours → an observation from 6 h ago has 50 % weight
        vs. the most recent sample.  This makes the estimate track slowly drifting
        model biases without over-reacting to a single outlier reading.

        Returns
        -------
        dict with keys:
            temperature_bias_c     – EWMA temperature bias (°C)  FMI − NWP
            wind_bias_ms           – EWMA wind speed bias (m/s)
            humidity_bias_pct      – EWMA humidity bias (%)
            pressure_bias_hpa      – EWMA pressure bias (hPa)
            cloud_bias_pct         – EWMA cloud cover bias (%)
            n_samples              – number of bias observations in rolling window
            temp_std_c             – std dev of temperature bias (model stability)
            cloud_std_pct          – std dev of cloud bias
            confidence             – float 0–1  (high = many consistent samples)
            bias_trend_c_per_h     – linear trend °C/h  (+ = NWP warming over time)
            available              – bool
            method                 – "ewma-adaptive" | "single-point" | "unavailable"
        """
        with self._bias_lock:
            history = list(self._bias_history)

        if not history:
            # No history yet — fall back to a fresh single-point measurement
            try:
                single = self.get_nwp_bias()
                if single.get("available"):
                    return {
                        **single,
                        "n_samples": 1,
                        "confidence": 0.2,
                        "temp_std_c": 0.0,
                        "cloud_std_pct": 0.0,
                        "bias_trend_c_per_h": 0.0,
                        "method": "single-point",
                    }
            except Exception:
                pass
            return {"available": False, "method": "unavailable"}

        # EWMA: α = 1 − exp(−ln2 / half_life_in_samples)
        # half-life = 6 h = 12 samples @ 30-min cadence
        _HALF_LIFE = 12.0
        alpha = 1.0 - math.exp(-math.log(2) / _HALF_LIFE)

        _BIAS_KEYS = [
            "temperature_bias_c", "wind_bias_ms",
            "humidity_bias_pct", "pressure_bias_hpa", "cloud_bias_pct",
        ]

        # Initialise with oldest sample, then walk forward (oldest → newest)
        ewma = {k: history[0].get(k, 0.0) for k in _BIAS_KEYS}
        for point in history[1:]:
            for k in _BIAS_KEYS:
                v = point.get(k, ewma[k])
                if not math.isnan(v):
                    ewma[k] = alpha * v + (1.0 - alpha) * ewma[k]

        # Descriptive statistics on raw history (unweighted)
        n = len(history)
        temp_vals  = [p["temperature_bias_c"] for p in history if "temperature_bias_c" in p]
        cloud_vals = [p["cloud_bias_pct"]     for p in history if "cloud_bias_pct"     in p]

        def _std(vals: list) -> float:
            if len(vals) < 2:
                return 0.0
            mean = sum(vals) / len(vals)
            return math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))

        temp_std  = _std(temp_vals)
        cloud_std = _std(cloud_vals)

        # Confidence: weighted combination of sample count and bias consistency
        #   - stability: how consistent is the bias? (low std = high stability)
        #   - coverage:  do we have enough samples to trust the average?
        temp_stability = max(0.0, 1.0 - temp_std / 5.0)   # 5°C std → 0 confidence
        sample_weight  = min(1.0, n / 8.0)                 # saturates at 8 samples (4 h)
        confidence     = round(0.5 * temp_stability + 0.5 * sample_weight, 3)

        # Linear trend via simple OLS: slope in °C per sample → convert to °C/h
        bias_trend_c_per_h = 0.0
        if len(temp_vals) >= 3:
            xs     = list(range(len(temp_vals)))
            x_mean = sum(xs) / len(xs)
            y_mean = sum(temp_vals) / len(temp_vals)
            num    = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, temp_vals))
            denom  = sum((x - x_mean) ** 2 for x in xs)
            if denom > 0:
                slope_per_sample   = num / denom          # °C per sample
                bias_trend_c_per_h = round(slope_per_sample * 2.0, 3)  # 2 samples per hour

        logger.debug(
            "Adaptive bias stats: temp%+.2f°C (std %.2f, n=%d, conf %.2f, trend%+.3f°C/h)",
            ewma["temperature_bias_c"], temp_std, n, confidence, bias_trend_c_per_h,
        )

        return {
            **{k: round(v, 3) for k, v in ewma.items()},
            "n_samples":           n,
            "temp_std_c":          round(temp_std, 2),
            "cloud_std_pct":       round(cloud_std, 1),
            "confidence":          confidence,
            "bias_trend_c_per_h":  bias_trend_c_per_h,
            "available":           True,
            "method":              "ewma-adaptive",
        }

    def get_bias_corrected_forecast(self) -> dict:
        """Return NWP forecast with adaptive FMI-anchored bias correction.

        Uses EWMA of rolling bias history (updated every 30 min by the background
        tracker) rather than a single-point snapshot.  The correction magnitude
        is scaled by the confidence score: low-confidence corrections apply only
        a fraction of the estimated bias to avoid over-correcting on sparse data.

        Returns the same structure as get_forecast() with added keys:
            bias_correction         – dict  full adaptive bias stats + applied corrections
            temperature_corrected   – bool  True when correction was applied
        """
        fc = self.get_forecast()
        try:
            bias = self.get_adaptive_bias_stats()
        except Exception as exc:
            logger.warning("Adaptive bias unavailable: %s", exc)
            bias = {"available": False}

        if not bias.get("available"):
            fc["bias_correction"] = {"available": False}
            fc["temperature_corrected"] = False
            return fc

        # Scale correction by confidence: full correction only when confidence ≥ 0.8
        # Below that, blend towards zero to avoid over-correction from sparse data
        conf   = bias.get("confidence", 1.0)
        scale  = min(1.0, conf / 0.8)

        # Hard caps guard against a faulty/unrepresentative station reading
        dt = max(-8.0,  min(8.0,  bias["temperature_bias_c"])) * scale
        dw = max(-5.0,  min(5.0,  bias["wind_bias_ms"]))        * scale
        dp = max(-15.0, min(15.0, bias["pressure_bias_hpa"]))   * scale
        dc = max(-30.0, min(30.0, bias["cloud_bias_pct"]))      * scale

        fc["temperature_24h"] = [round(t + dt, 2) for t in fc["temperature_24h"]]
        fc["wind_speed_24h"]  = [round(max(0.0, w + dw), 2) for w in fc["wind_speed_24h"]]
        fc["pressure_24h"]    = [round(p + dp, 2) for p in fc["pressure_24h"]]
        fc["cloud_coverage_24h"] = [
            round(max(0.0, min(100.0, c + dc)), 1) for c in fc["cloud_coverage_24h"]
        ]

        fc["bias_correction"] = {
            **bias,
            "confidence_scale":              round(scale, 3),
            "temp_correction_applied_c":     round(dt, 3),
            "wind_correction_applied_ms":    round(dw, 3),
            "pressure_correction_applied_hpa": round(dp, 3),
            "cloud_correction_applied_pct":  round(dc, 3),
        }
        fc["temperature_corrected"] = True
        logger.info(
            "Adaptive bias correction (scale=%.2f, n=%d, conf=%.2f): "
            "temp%+.2f°C  wind%+.2f m/s  cloud%+.0f%%  trend%+.3f°C/h",
            scale, bias.get("n_samples", 0), conf,
            dt, dw, dc, bias.get("bias_trend_c_per_h", 0.0),
        )
        return fc

    def get_current_conditions(self) -> dict:
        """Return current-hour slice as a flat dict.

        Suitable for direct use as `current_weather` in LSTM input.
        Includes both raw surface values and altitude-corrected drone readings.
        """
        fc = self.get_forecast()
        # Use current UTC hour so both NWP and yesterday's satellite radiation
        # show the correct time-of-day slice (index 0 = midnight UTC).
        h = datetime.utcnow().hour
        surface = {
            "temperature": fc["temperature_24h"][h],
            "humidity": fc["humidity_24h"][h],
            "wind_speed": fc["wind_speed_24h"][h],
            "pressure": fc["pressure_24h"][h],
            "cloud_coverage": fc["cloud_coverage_24h"][h],
            "precipitation": fc["precipitation_24h"][h],
            "weathercode": fc["weathercode_24h"][h] if fc["weathercode_24h"] else 0,
        }
        drone = self._altitude_correct(surface)
        return {
            **surface,
            "drone_temperature": drone["temperature"],
            "drone_pressure": drone["pressure"],
            "drone_wind_speed": drone["wind_speed"],
            # Solar: at drone altitude (above clouds) → near-TOA irradiance
            "drone_solar_toa_wm2": fc.get("terrestrial_radiation_24h", [0] * 24)[h],
            # Ground solar
            "solar_ghi_wm2": fc.get("shortwave_radiation_24h", [0] * 24)[h],
            "solar_dni_wm2": fc.get("dni_24h", [0] * 24)[h],
            "solar_clear_sky_wm2": fc.get("clear_sky_radiation_24h", [0] * 24)[h],
            "cloud_shadow_factor": fc.get("cloud_shadow_factor_24h", [None] * 24)[h],
            "solar_production_kwh_this_hour": fc.get("solar_production_kwh_24h", [0] * 24)[h],
            "source": fc["source"],
            "radiation_source": fc.get("radiation_source", "unknown"),
            "fetched_at": fc["fetched_at"],
            "latitude": self.latitude,
            "longitude": self.longitude,
        }

    def simulate_drone_measurement(self, hour_index: int = 0) -> dict:
        """Return a realistic drone onboard sensor reading for a given forecast hour.

        Starts from real Open-Meteo data and applies:
        1. Altitude correction (temperature, pressure, wind enhancement)
        2. Gaussian sensor noise (±1-2 % of value)

        Parameters
        ----------
        hour_index : int
            Which forecast hour to use (0 = current hour, 1 = next hour, …)
        """
        fc = self.get_forecast()
        idx = max(0, min(hour_index, 23))

        surface_temp = fc["temperature_24h"][idx]
        surface_pressure = fc["pressure_24h"][idx]
        surface_wind = fc["wind_speed_24h"][idx]
        surface_humidity = fc["humidity_24h"][idx]
        cloud_cover = fc["cloud_coverage_24h"][idx]

        # Altitude corrections
        alt = self._altitude_correct({
            "temperature": surface_temp,
            "pressure": surface_pressure,
            "wind_speed": surface_wind,
        })

        # Add realistic sensor noise (Gaussian, ±1 % stddev)
        def noisy(value: float, rel_noise: float = 0.01) -> float:
            return round(value + random.gauss(0, abs(value) * rel_noise + 0.01), 3)

        return {
            # Drone altitude-corrected + noisy readings
            "temperature": noisy(alt["temperature"], 0.005),
            "pressure": noisy(alt["pressure"], 0.002),
            "wind_speed": noisy(alt["wind_speed"], 0.015),
            # These stay surface-referenced (column observation from above)
            "humidity": noisy(surface_humidity, 0.01),
            "cloud_coverage": round(max(0.0, min(100.0, cloud_cover + random.gauss(0, 1.5))), 1),
            "precipitation": round(max(0.0, fc["precipitation_24h"][idx] + random.gauss(0, 0.05)), 3),
            # Radiation: drone sees near-TOA solar; also measures GHI below it via downward sensor
            "drone_solar_toa_wm2": round(
                max(0.0, fc.get("terrestrial_radiation_24h", [0.0] * 24)[idx] + random.gauss(0, 2.0)), 2
            ),
            "ground_ghi_wm2": round(
                max(0.0, fc.get("shortwave_radiation_24h", [0.0] * 24)[idx] + random.gauss(0, 3.0)), 2
            ),
            "ground_dni_wm2": round(
                max(0.0, fc.get("dni_24h", [0.0] * 24)[idx] + random.gauss(0, 4.0)), 2
            ),
            "cloud_shadow_factor": fc.get("cloud_shadow_factor_24h", [None] * 24)[idx],
            # Metadata
            "altitude_m": self.altitude_m,
            "latitude": self.latitude + random.gauss(0, 0.0001),   # ±10 m GPS jitter
            "longitude": self.longitude + random.gauss(0, 0.0001),
            "source": "drone_sensor_open_meteo_blend",
            "satellite_source": fc["source"],
            "radiation_source": fc.get("radiation_source", "unknown"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def extract_lstm_sequence(self, hours: int = 24) -> list:
        """Return a sequence of drone measurements for LSTM input.

        Each element is a dict from `simulate_drone_measurement()`.
        Suitable for feeding into LSTMWeatherPredictor.predict_sequence().

        Parameters
        ----------
        hours : int
            Number of past simulated hours to return (max 24).
        """
        fc = self.get_forecast()
        hours = min(hours, len(fc["cloud_coverage_24h"]))
        return [self.simulate_drone_measurement(i) for i in range(hours)]

    # ------------------------------------------------------------------
    # Altitude physics
    # ------------------------------------------------------------------
    def _altitude_correct(self, surface: dict) -> dict:
        """Apply standard atmosphere corrections for drone altitude."""
        h_km = self.altitude_m / 1000.0

        # ISA temperature model
        if h_km <= 11:
            delta_t = -6.5 * h_km
        elif h_km <= 20:
            delta_t = -6.5 * 11  # isothermal tropopause
        else:
            delta_t = -6.5 * 11 + 2.0 * (h_km - 20)  # stratosphere warming

        alt_temperature = surface.get("temperature", 15.0) + delta_t

        # Barometric pressure: p = p0 * exp(-h / H)  where H ≈ 8.5 km scale height
        H_scale = 8.5
        alt_pressure = surface.get("pressure", 1013.25) * math.exp(-h_km / H_scale)

        # Wind enhancement: stratospheric jet streams are stronger
        wind_scale = 1.0 + 0.6 * (min(h_km, 20.0) / 20.0)
        alt_wind = surface.get("wind_speed", 0.0) * wind_scale

        return {
            "temperature": round(alt_temperature, 2),
            "pressure": round(alt_pressure, 3),
            "wind_speed": round(alt_wind, 2),
        }

    # ------------------------------------------------------------------
    # API calls
    # ------------------------------------------------------------------

    def _call_flood_api(self) -> dict:
        """Fetch GloFAS v4 daily river discharge for the next 30 days."""
        params = {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "daily": "river_discharge,river_discharge_p25,river_discharge_p75,river_discharge_max",
            "forecast_days": 30,
            "timezone": "UTC",
        }
        with httpx.Client(timeout=12.0) as client:
            response = client.get(GLOFAS_FLOOD_BASE, params=params)
            response.raise_for_status()

        daily = response.json()["daily"]

        def _d(key: str) -> List[float]:
            return [
                float(v if v is not None else 0.0)
                for v in daily.get(key, [])
            ]

        discharge = _d("river_discharge")
        p25 = _d("river_discharge_p25") or discharge
        p75 = _d("river_discharge_p75") or discharge
        dmax = _d("river_discharge_max") or discharge

        # Flood probability for next 7 days:
        # ratio of how far the forecast exceeds the p25 baseline toward p75.
        # p25 = normal high-water; p75 = elevated flood signal
        next7_discharge = discharge[:7]
        next7_p25 = p25[:7]
        next7_p75 = p75[:7]

        flood_probs = []
        for q, lo, hi in zip(next7_discharge, next7_p25, next7_p75):
            spread = hi - lo
            if spread > 0:
                flood_probs.append(min(1.0, max(0.0, (q - lo) / spread)))
            else:
                flood_probs.append(0.0)

        flood_prob_7d = sum(flood_probs) / len(flood_probs) if flood_probs else 0.0
        peak = max(discharge[:7]) if discharge else 0.0
        baseline = sorted(discharge)[len(discharge) // 2] if discharge else 0.0  # median

        if flood_prob_7d >= 0.75:
            risk_level = "critical"
        elif flood_prob_7d >= 0.50:
            risk_level = "high"
        elif flood_prob_7d >= 0.25:
            risk_level = "moderate"
        else:
            risk_level = "low"

        logger.info(
            "GloFAS flood: peak=%.1f m³/s  baseline=%.1f m³/s  "
            "flood_prob_7d=%.2f  risk=%s",
            peak, baseline, flood_prob_7d, risk_level,
        )

        return {
            "river_discharge_daily": discharge,
            "river_discharge_p25": p25,
            "river_discharge_p75": p75,
            "river_discharge_max": dmax,
            "flood_probability_7day": round(flood_prob_7d, 4),
            "flood_risk_level": risk_level,
            "peak_discharge_m3s": round(peak, 2),
            "baseline_discharge_m3s": round(baseline, 2),
            "source": "glofas-v4",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }

    def _call_radiation_api(self) -> dict:
        """Fetch satellite-measured solar radiation from the Satellite Radiation API.

        Uses `satellite_radiation_seamless` model which blends DWD MTG,
        EUMETSAT MSG and other geostationary satellite measurements into a
        seamless global dataset.  10-min native cadence returned as 1-h averages.

        Returns dict with hourly lists for today + tomorrow (24-48 values).
        We slice to 24 to match the forecast window.
        """
        params = {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "hourly": ",".join([
                "shortwave_radiation",
                "direct_radiation",
                "diffuse_radiation",
                "direct_normal_irradiance",
                "shortwave_radiation_clear_sky",
                "terrestrial_radiation",
            ]),
            "models": "satellite_radiation_seamless",
            "past_days": 1,
            "timezone": "UTC",
        }
        with httpx.Client(timeout=12.0) as client:
            response = client.get(SATELLITE_RADIATION_BASE, params=params)
            response.raise_for_status()

        hourly = response.json()["hourly"]

        def _r(key: str) -> List[float]:
            return [float(v if v is not None else 0.0) for v in hourly.get(key, [0.0] * 48)[:24]]

        return {
            "shortwave_radiation": _r("shortwave_radiation"),
            "direct_radiation": _r("direct_radiation"),
            "diffuse_radiation": _r("diffuse_radiation"),
            "direct_normal_irradiance": _r("direct_normal_irradiance"),
            "shortwave_radiation_clear_sky": _r("shortwave_radiation_clear_sky"),
            "terrestrial_radiation": _r("terrestrial_radiation"),
        }

    def _start_bias_tracker(self) -> None:
        """Launch the background FMI bias-tracking thread (idempotent)."""
        if self._bias_tracker_running:
            return
        self._bias_tracker_running = True
        t = threading.Thread(
            target=self._run_bias_tracker,
            daemon=True,
            name="fmi-bias-tracker",
        )
        t.start()
        logger.info("FMI adaptive bias tracker started (polls every 30 min)")

    def _run_bias_tracker(self) -> None:
        """Background loop: every 30 min fetch FMI obs + NWP, record bias sample.

        First sample is taken immediately (no initial delay) so the system has
        at least one data point even for short-lived processes.

        Rolling window: keeps the last 48 samples (≈ 24 h at 30-min cadence).
        Each sample is a dict returned by get_nwp_bias() plus a 'recorded_at' key.
        """
        _POLL_INTERVAL_S = 1800   # 30 minutes
        _MAX_HISTORY     = 48     # 24 h window

        while True:
            try:
                point = self.get_nwp_bias()
                if point.get("available"):
                    point["recorded_at"] = datetime.now(timezone.utc).isoformat()
                    with self._bias_lock:
                        self._bias_history.append(point)
                        if len(self._bias_history) > _MAX_HISTORY:
                            self._bias_history = self._bias_history[-_MAX_HISTORY:]
                    logger.debug(
                        "Bias sample #%d: temp%+.2f°C  cloud%+.0f%%  wind%+.2f m/s",
                        len(self._bias_history),
                        point["temperature_bias_c"],
                        point["cloud_bias_pct"],
                        point["wind_bias_ms"],
                    )
            except Exception as exc:
                logger.warning("Bias tracker poll failed: %s", exc)
            time.sleep(_POLL_INTERVAL_S)

    def _call_fmi_api(self) -> dict:
        """Fetch latest 10-min observations from FMI WFS API (open data, no key).

        Uses storedquery_id=fmi::observations::weather::simple and selects
        the nearest station to self.latitude/longitude.  Returns the freshest
        complete observation found (typically 10-20 min old).
        """
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": "fmi::observations::weather::simple",
            "bbox": f"{self.longitude - 0.5},{self.latitude - 0.5},"
                    f"{self.longitude + 0.5},{self.latitude + 0.5}",
            "maxlocations": 1,
        }
        with httpx.Client(timeout=15.0) as client:
            response = client.get(FMI_WFS_BASE, params=params)
            response.raise_for_status()

        ns = {
            "wfs": "http://www.opengis.net/wfs/2.0",
            "BsWfs": "http://xml.fmi.fi/schema/wfs/2.0",
            "gml": "http://www.opengis.net/gml/3.2",
        }
        root = ET.fromstring(response.text)

        # Group all observations by timestamp
        by_time: Dict[str, Dict[str, float]] = defaultdict(dict)
        station_lat = self.latitude
        station_lon = self.longitude

        for el in root.findall(".//BsWfs:BsWfsElement", ns):
            ts  = el.find("BsWfs:Time", ns).text
            par = el.find("BsWfs:ParameterName", ns).text
            val = el.find("BsWfs:ParameterValue", ns).text
            if val and val not in ("NaN", "nan", ""):
                by_time[ts][par] = float(val)
            # Grab station coordinates from first element
            pos_el = el.find(".//gml:pos", ns)
            if pos_el is not None and pos_el.text:
                parts = pos_el.text.strip().split()
                if len(parts) == 2:
                    station_lat = float(parts[0])
                    station_lon = float(parts[1])

        if not by_time:
            raise RuntimeError("FMI WFS returned no observations")

        # Use the most recent timestamp that has temperature
        latest_ts = None
        latest_obs: Dict[str, float] = {}
        for ts in sorted(by_time, reverse=True):
            obs = by_time[ts]
            if "t2m" in obs:
                latest_ts = ts
                latest_obs = obs
                break

        if latest_obs is None:
            raise RuntimeError("FMI WFS: no timestep with t2m found")

        def _f(key: str, default: float = float("nan")) -> float:
            return latest_obs.get(key, default)

        cloud_oktas = _f("n_man", 0.0)  # 0-8 oktas
        cloud_pct   = round(cloud_oktas / 8.0 * 100.0, 1)

        return {
            "temperature_c":    round(_f("t2m"), 1),
            "dewpoint_c":       round(_f("td"), 1),
            "wind_speed_ms":    round(_f("ws_10min"), 1),
            "wind_gust_ms":     round(_f("wg_10min"), 1),
            "wind_direction":   round(_f("wd_10min"), 0),
            "humidity_pct":     round(_f("rh"), 1),
            "pressure_hpa":     round(_f("p_sea"), 1),
            "precipitation_mm": _f("r_1h"),
            "cloud_oktas":      cloud_oktas,
            "cloud_pct":        cloud_pct,
            "visibility_m":     round(_f("vis"), 0),
            "snow_depth_cm":    round(_f("snow_aws", 0.0), 1),
            "weather_code":     int(_f("wawa", 0)),
            "obs_time":         latest_ts,
            "station_lat":      station_lat,
            "station_lon":      station_lon,
            "source":           "fmi-opendata-wfs",
        }

    def _call_api(self) -> dict:
        params = {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "hourly": ",".join(_HOURLY_VARS),
            "forecast_days": 2,
            "timezone": "UTC",
            "windspeed_unit": "ms",
        }
        with httpx.Client(timeout=12.0) as client:
            response = client.get(OPEN_METEO_BASE, params=params)
            response.raise_for_status()

        hourly = response.json()["hourly"]

        def _f(key: str, default: float = 0.0) -> List[float]:
            return [float(v if v is not None else default) for v in hourly.get(key, [default] * 48)[:24]]

        def _i(key: str) -> List[int]:
            return [int(v if v is not None else 0) for v in hourly.get(key, [0] * 48)[:24]]

        cloud_24h = _f("cloudcover")
        wind_24h = _f("windspeed_10m")
        temp_24h = _f("temperature_2m", 15.0)
        pressure_24h = _f("surface_pressure", 1013.25)
        codes_24h = _i("weathercode")

        # Detect severe weather hours
        severe = []
        for idx, code in enumerate(codes_24h):
            if code in _SEVERE_WEATHER_CODES:
                severe.append({
                    "hour": idx,
                    "code": code,
                    "description": _SEVERE_WEATHER_CODES[code],
                })

        return {
            "cloud_coverage_24h": cloud_24h,
            "temperature_24h": temp_24h,
            "wind_speed_24h": wind_24h,
            "humidity_24h": _f("relativehumidity_2m"),
            "precipitation_24h": _f("precipitation"),
            "pressure_24h": pressure_24h,
            "weathercode_24h": codes_24h,
            "severe_weather": severe,
            # NWP-modelled radiation (used as fallback if satellite radiation API unavailable)
            "shortwave_radiation_24h": _f("shortwave_radiation"),
            "direct_radiation_24h": _f("direct_radiation"),
            "diffuse_radiation_24h": _f("diffuse_radiation"),
            "dni_24h": _f("direct_normal_irradiance"),
            "clear_sky_radiation_24h": _f("shortwave_radiation"),  # NWP has no explicit clear-sky
            "terrestrial_radiation_24h": _f("terrestrial_radiation"),
            "radiation_source": "open-meteo-nwp-fallback",
            "source": "open-meteo-ecmwf-ifs",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "latitude": self.latitude,
            "longitude": self.longitude,
        }

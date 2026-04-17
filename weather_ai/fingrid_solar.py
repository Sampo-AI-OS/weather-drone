"""Fingrid solar production calibrator — learns GHI model accuracy from real grid data.

Dataset 247 = Finland solar power generation (MW, 15-min resolution).
Published by Fingrid Oyj under CC 4.0 BY — no API key required for the beta endpoint.
If you have an API key, set FINGRID_API_KEY env var for the stable v1 endpoint.

Calibration principle
---------------------
At each poll, compare:
  - Fingrid actual production (MW)   ← measured at transmission boundary
  - Theoretical production (MW)      ← FINLAND_SOLAR_CAPACITY_MW × (GHI / 1000)

The ratio  k = actual_mw / theoretical_mw  is the *calibration factor*.

  k < 1.0  →  Open-Meteo overestimates GHI (e.g. cloud cover too low in model)
  k > 1.0  →  Open-Meteo underestimates GHI (e.g. cloud cover too high in model)
  k ≈ 1.0  →  model is well-calibrated

EWMA of k over 12 h (≈ 24 × 30-min samples) is applied to the local DRES estimate:

    calibrated_production_kWh = model_kWh × k_ewma

This makes the production estimate *adaptive*: after a few hours of clear-sky
summer days the system will learn k ≈ 0.95–1.05; after a winter overcast period
it will learn k ≈ 0.6–0.8 (open-meteo underestimates clouds in long polar night).

Finland installed capacity assumption
--------------------------------------
~450 MW peak as of 2024-2025 (Energia.fi / Fingrid capacity review).
Override with env var FINLAND_SOLAR_CAPACITY_MW if you have a better figure.
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Fingrid API endpoints (tried in order)
# ---------------------------------------------------------------------------
_FINGRID_BETA = "https://api.beta.fingrid.fi/v1/data"
_FINGRID_V1   = "https://data.fingrid.fi/api/datasets/247/data"
_DATASET_ID   = 247                          # Solar power generation, Finland
_FINGRID_API_KEY = os.getenv("FINGRID_API_KEY", "")

# Finland total installed solar PV capacity (MW, ~2025 figure)
FINLAND_SOLAR_CAPACITY_MW: float = float(
    os.getenv("FINLAND_SOLAR_CAPACITY_MW", "450")
)

# EWMA half-life = 6 h at 30-min poll cadence → 12 samples
_EWMA_HALF_LIFE = 12.0

# Minimum GHI to accept a calibration sample (skip nighttime / deep twilight)
_MIN_GHI_WM2 = 20.0

# Sanity bounds for calibration factor (discard extreme outliers)
_K_MIN = 0.15
_K_MAX = 1.60

# GHI bins for per-bin adaptive calibration (W/m²)
# Each bin maintains its own EWMA — captures the non-linear GHI→production curve.
# dawn=twilight, low=overcast, medium=partial cloud, high=mostly clear, peak=full sun
_GHI_BINS:       List[Tuple[float, float]] = [(20, 100), (100, 250), (250, 450), (450, 650), (650, 5000)]
_GHI_BIN_LABELS: List[str]                 = ["dawn",   "low",     "medium",    "high",     "peak"]

# Silicon PV temperature derating — output drops ~0.4 %/°C above 25°C STC
_TEMP_COEFF_PER_C: float = -0.004   # typical mono-Si coefficient
_STC_TEMP_C:       float = 25.0     # Standard Test Condition reference

# Redis / TTL (mirrored in redis_publisher.py)
REDIS_KEY_SOLAR = "drone:solar:fingrid"
TTL_SOLAR       = 300   # 5 min (matches Fingrid 15-min update cadence)
POLL_INTERVAL_S = 900   # 15 min


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _std(vals: List[float]) -> float:
    if len(vals) < 2:
        return 0.0
    mean = sum(vals) / len(vals)
    return math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))


def _ewma_alpha(half_life: float) -> float:
    return 1.0 - math.exp(-math.log(2) / half_life)


def _ghi_bin(ghi_wm2: float) -> str:
    """Return the irradiance bin label for a given GHI value (W/m²)."""
    for (lo, hi), label in zip(_GHI_BINS, _GHI_BIN_LABELS):
        if lo <= ghi_wm2 < hi:
            return label
    return _GHI_BIN_LABELS[-1]


# ---------------------------------------------------------------------------
# Main calibrator class
# ---------------------------------------------------------------------------

class FingridSolarCalibrator:
    """Fetches Fingrid dataset-247 and produces a rolling GHI calibration factor.

    Thread-safe.  Intended as a module-level singleton (see ``get_calibrator()``)
    shared across all SatelliteWeatherClient instances.

    Usage
    -----
    calib = get_calibrator()
    calib.start_background_updates(get_current_ghi_fn=lambda: my_ghi)

    # In production estimate:
    raw_kwh = ghi * area * eff / 1000
    real_kwh = calib.calibrated_production(raw_kwh)
    """

    def __init__(self, redis_client=None) -> None:
        self._redis = redis_client
        self._lock  = threading.Lock()

        self._k_ewma: float = 1.0              # calibration factor (1.0 = perfect model)
        self._k_history: List[Dict[str, Any]] = []
        self._alpha: float = _ewma_alpha(_EWMA_HALF_LIFE)

        self._last_result: Optional[Dict[str, Any]] = None
        self._last_fetch: float = 0.0
        self._api_available: bool = True       # flipped to False after repeated failures
        self._fail_streak: int = 0

        # Per-bin EWMA — each irradiance range learns its own production ratio
        self._k_by_bin: Dict[str, float] = {label: 1.0 for label in _GHI_BIN_LABELS}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_calibration_factor(self) -> float:
        """Return current EWMA calibration factor (1.0 = model accurate)."""
        with self._lock:
            return self._k_ewma

    def calibrated_production(self, model_kwh: float) -> float:
        """Apply calibration to a model-based kWh estimate."""
        return round(model_kwh * self.get_calibration_factor(), 3)

    def predict_production(
        self,
        ghi_wm2: float,
        temperature_c: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Estimate solar production using learned per-bin calibration + temperature derating.

        More accurate than ``calibrated_production()`` because it uses the
        GHI-specific calibration factor rather than the global EWMA.
        After ~8 h of data the bin factor has seen enough samples to diverge
        from 1.0 — that is when the learning becomes visible.

        Parameters
        ----------
        ghi_wm2 : float
            Forecast GHI (W/m²) from Open-Meteo.
        temperature_c : float, optional
            Ambient air temperature (°C).  Defaults to 25 °C (STC) if omitted.
        """
        bin_label = _ghi_bin(ghi_wm2)
        temp_derating = 1.0
        if temperature_c is not None:
            temp_derating = 1.0 + _TEMP_COEFF_PER_C * (temperature_c - _STC_TEMP_C)
            temp_derating = max(0.5, min(1.15, temp_derating))
        with self._lock:
            k = self._k_by_bin.get(bin_label, self._k_ewma)
        theoretical_mw = FINLAND_SOLAR_CAPACITY_MW * (ghi_wm2 / 1000.0) * temp_derating
        calibrated_mw  = theoretical_mw * k
        return {
            "ghi_wm2":            round(ghi_wm2, 1),
            "ghi_bin":            bin_label,
            "temperature_c":      round(temperature_c, 1) if temperature_c is not None else None,
            "temp_derating":      round(temp_derating, 4),
            "calibration_factor": round(k, 4),
            "theoretical_mw":     round(theoretical_mw, 2),
            "calibrated_mw":      round(calibrated_mw, 2),
        }

    def get_summary(self) -> Optional[Dict[str, Any]]:
        """Return latest calibration summary (for Redis / dashboard)."""
        with self._lock:
            return self._last_result

    # ------------------------------------------------------------------
    # Core update cycle
    # ------------------------------------------------------------------

    def update(
        self,
        current_ghi_wm2: Optional[float] = None,
        current_temperature_c: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch Fingrid data, compute calibration, cache in Redis.

        ``current_ghi_wm2``: Open-Meteo GHI for the current hour (W/m²).
        ``current_temperature_c``: Ambient air temperature (°C) for derating.
        If None the last cached values are used so calibration still updates
        during the runner's second+ cycles.
        """
        records = self._fetch_fingrid()
        if not records:
            self._fail_streak += 1
            if self._fail_streak >= 4:
                self._api_available = False
                logger.warning(
                    "FingridSolar: 4 consecutive failures — API may be unavailable"
                )
            return self._last_result

        self._fail_streak = 0
        self._api_available = True

        # Use latest 1–2 records (average smooths 15-min noise)
        recent = records[-2:] if len(records) >= 2 else records
        actual_mw = sum(r["value"] for r in recent) / len(recent)

        # Fall back to cached GHI if not passed in
        if current_ghi_wm2 is None:
            with self._lock:
                if self._last_result:
                    current_ghi_wm2 = self._last_result.get("ghi_wm2")

        new_factor: Optional[float] = None
        if current_ghi_wm2 is not None and current_ghi_wm2 >= _MIN_GHI_WM2:
            new_factor = self._compute_factor(
                actual_mw, current_ghi_wm2, current_temperature_c
            )

        if new_factor is not None and current_ghi_wm2 is not None:
            bin_label = _ghi_bin(current_ghi_wm2)
            with self._lock:
                # Update global EWMA
                old = self._k_ewma
                self._k_ewma = self._alpha * new_factor + (1.0 - self._alpha) * old
                # Update per-bin EWMA — learns the non-linear GHI→production curve
                old_bin = self._k_by_bin[bin_label]
                self._k_by_bin[bin_label] = (
                    self._alpha * new_factor + (1.0 - self._alpha) * old_bin
                )
                self._k_history.append({
                    "ts":            datetime.now(timezone.utc).isoformat(),
                    "actual_mw":     round(actual_mw, 1),
                    "ghi_wm2":       round(current_ghi_wm2, 1),
                    "ghi_bin":       bin_label,
                    "temperature_c": round(current_temperature_c, 1)
                                     if current_temperature_c is not None else None,
                    "factor":        round(new_factor, 4),
                })
                self._k_history = self._k_history[-48:]   # 24 h @ 30-min polls
            logger.info(
                "FingridSolar  actual=%.1f MW  GHI=%.0f W/m² [%s]"
                "  k=%.3f → global=%.3f  bin=%.3f",
                actual_mw, current_ghi_wm2, bin_label,
                new_factor, self._k_ewma, self._k_by_bin[bin_label],
            )

        # Build summary dict for storage / frontend
        with self._lock:
            k_vals = [r["factor"] for r in self._k_history]
            k_std  = _std(k_vals)
            n      = len(self._k_history)
            confidence = round(
                min(1.0, n / 8.0) * max(0.0, 1.0 - k_std / 0.4),
                3,
            )
            # Trend: are recent factors higher or lower than the EWMA?
            recent_k = k_vals[-4:] if len(k_vals) >= 4 else k_vals
            trend    = round(
                (sum(recent_k) / len(recent_k) - self._k_ewma)
                if recent_k else 0.0,
                4,
            )
            result: Dict[str, Any] = {
                "timestamp":          datetime.now(timezone.utc).isoformat(),
                "actual_mw":          round(actual_mw, 1),
                "ghi_wm2":            round(current_ghi_wm2 or 0, 1),
                "calibration_factor": round(self._k_ewma, 4),
                "calibration_by_bin": {k: round(v, 4) for k, v in self._k_by_bin.items()},
                "n_samples":          n,
                "factor_std":         round(k_std, 4),
                "confidence":         confidence,
                "trend":              trend,
                "finland_capacity_mw": FINLAND_SOLAR_CAPACITY_MW,
                "api_available":      self._api_available,
                "recent_records":     records[-6:],   # last 1.5 h @ 15-min
            }
            self._last_result = result

        self._last_fetch = time.time()

        if self._redis:
            try:
                self._redis.setex(REDIS_KEY_SOLAR, TTL_SOLAR, json.dumps(result))
            except Exception as exc:
                logger.debug("FingridSolar Redis write failed: %s", exc)

        return result

    # ------------------------------------------------------------------
    # Background thread
    # ------------------------------------------------------------------

    def start_background_updates(
        self,
        get_current_ghi_fn: Optional[Callable[[], Optional[float]]] = None,
        get_current_temperature_fn: Optional[Callable[[], Optional[float]]] = None,
    ) -> None:
        """Spawn a daemon thread that calls update() every 15 min.

        ``get_current_ghi_fn``: callable returning current GHI (W/m²) or None.
        ``get_current_temperature_fn``: callable returning ambient temperature (°C) or None.
        Pass lambdas that read from the live satellite client.
        """
        def _loop() -> None:
            while True:
                try:
                    ghi  = get_current_ghi_fn() if get_current_ghi_fn else None
                    temp = get_current_temperature_fn() if get_current_temperature_fn else None
                    self.update(current_ghi_wm2=ghi, current_temperature_c=temp)
                except Exception as exc:
                    logger.debug("FingridSolar background update error: %s", exc)
                time.sleep(POLL_INTERVAL_S)

        t = threading.Thread(target=_loop, daemon=True, name="fingrid-solar")
        t.start()
        logger.info(
            "FingridSolarCalibrator started  "
            "capacity=%.0f MW  α=%.4f (half-life=%s samples)",
            FINLAND_SOLAR_CAPACITY_MW, self._alpha, _EWMA_HALF_LIFE,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _compute_factor(
        self,
        actual_mw: float,
        ghi_wm2: float,
        temperature_c: Optional[float] = None,
    ) -> Optional[float]:
        """Calibration factor for a single sample.

        k = actual_mw / theoretical_mw
        theoretical_mw = FINLAND_SOLAR_CAPACITY_MW × (GHI / 1000) × temp_derating

        Including temperature derating means k converges to 1.0 for a perfect model,
        whereas without it k would drift with season (summer panels run hot → lower k).

        Returns None when theoretical production is too small (near dark) or outlier.
        """
        # Temperature derating: silicon PV efficiency drops _TEMP_COEFF_PER_C per °C
        temp_derating = 1.0
        if temperature_c is not None:
            temp_derating = 1.0 + _TEMP_COEFF_PER_C * (temperature_c - _STC_TEMP_C)
            temp_derating = max(0.5, min(1.15, temp_derating))   # clamp to safe range

        cap_factor     = ghi_wm2 / 1000.0
        theoretical_mw = FINLAND_SOLAR_CAPACITY_MW * cap_factor * temp_derating

        if theoretical_mw < 8.0:
            return None   # too close to dark

        k = actual_mw / theoretical_mw
        if _K_MIN <= k <= _K_MAX:
            return round(k, 4)

        logger.debug(
            "FingridSolar: outlier k=%.3f (actual=%.1f MW, theory=%.1f MW, temp=%s°C) — rejected",
            k, actual_mw, theoretical_mw,
            f"{temperature_c:.1f}" if temperature_c is not None else "n/a",
        )
        return None

    def _fetch_fingrid(self) -> List[Dict[str, Any]]:
        """Fetch last 2 h of Fingrid solar data.  Returns [] on failure."""
        end   = datetime.now(timezone.utc)
        start = end - timedelta(hours=2)
        s_str = start.strftime("%Y-%m-%dT%H:%M:%SZ")
        e_str = end.strftime("%Y-%m-%dT%H:%M:%SZ")

        # Endpoint → params  (tried in order; break on first success)
        attempts = [
            (
                _FINGRID_BETA,
                {"dataset": _DATASET_ID, "start": s_str, "end": e_str, "format": "json"},
                {},
            ),
            (
                _FINGRID_V1,
                {"start_time": s_str, "end_time": e_str},
                {"x-api-key": _FINGRID_API_KEY} if _FINGRID_API_KEY else {},
            ),
        ]

        for url, params, headers in attempts:
            if url == _FINGRID_V1 and not _FINGRID_API_KEY:
                continue   # v1 always 401 without key — skip
            try:
                r = httpx.get(url, params=params, headers=headers, timeout=12)
                if r.status_code in (401, 403):
                    continue
                r.raise_for_status()
                body = r.json()

                # Normalise varying response shapes
                rows: List[Any] = []
                if isinstance(body, list):
                    rows = body
                elif isinstance(body, dict):
                    rows = body.get("data", body.get("rows", []))

                records: List[Dict[str, Any]] = []
                for row in rows:
                    ts_raw  = (row.get("start_time") or row.get("startTime")
                               or row.get("time") or row.get("dateTime"))
                    val_raw = row.get("value")
                    if ts_raw is None or val_raw is None:
                        continue
                    try:
                        records.append({"ts": str(ts_raw), "value": float(val_raw)})
                    except (TypeError, ValueError):
                        continue

                records.sort(key=lambda x: x["ts"])
                if records:
                    logger.debug(
                        "FingridSolar: %d records from %s", len(records), url
                    )
                    return records

            except Exception as exc:
                logger.debug("FingridSolar: endpoint %s → %s", url, exc)

        return []


# ---------------------------------------------------------------------------
# Module-level singleton — shared across all SatelliteWeatherClient instances
# ---------------------------------------------------------------------------
_calibrator_instance: Optional[FingridSolarCalibrator] = None
_calibrator_lock = threading.Lock()


def get_calibrator(redis_client=None) -> FingridSolarCalibrator:
    """Return (or create) the module-level FingridSolarCalibrator singleton."""
    global _calibrator_instance
    with _calibrator_lock:
        if _calibrator_instance is None:
            _calibrator_instance = FingridSolarCalibrator(redis_client=redis_client)
        elif redis_client is not None and _calibrator_instance._redis is None:
            _calibrator_instance._redis = redis_client
    return _calibrator_instance

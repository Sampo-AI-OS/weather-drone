"""Space weather conditions client — NOAA Space Weather Prediction Center.

Fetches real-time heliospheric and geomagnetic data relevant to drone
operations at high altitude (ionospheric disturbances, radiation, etc.).

All endpoints are public, require no API key, and return JSON.

Data cached in memory for 15 minutes to avoid hammering NOAA.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import httpx
    _HTTP_AVAILABLE = True
except ImportError:
    httpx = None  # type: ignore
    _HTTP_AVAILABLE = False

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# NOAA SWPC public endpoints (no auth required)
# ---------------------------------------------------------------------------
NOAA_BASE = "https://services.swpc.noaa.gov"

# Current solar wind from DSCOVR satellite (L1 point)
_URL_SOLAR_WIND     = f"{NOAA_BASE}/products/solar-wind/plasma-1-day.json"
_URL_SOLAR_WIND_MAG = f"{NOAA_BASE}/products/solar-wind/mag-1-day.json"

# Geomagnetic Kp index (3-hour planetary)
_URL_KP             = f"{NOAA_BASE}/json/planetary_k_index_1m.json"

# Planetary A-index and Kp forecast
_URL_KP_FORECAST    = f"{NOAA_BASE}/products/noaa-planetary-k-index-forecast.json"

# Solar X-ray flux (GOES-16 — current flare level A/B/C/M/X)
_URL_XRAY           = f"{NOAA_BASE}/json/goes/primary/xrays-7-day.json"

# Energetic particle flux (proton > 10 MeV — radiation hazard)
_URL_PROTON         = f"{NOAA_BASE}/json/goes/primary/integral-protons-7-day.json"

# Geomagnetic storm watches/warnings
_URL_ALERTS         = f"{NOAA_BASE}/products/alerts.json"

# CACHE
_CACHE_TTL_S = 900         # 15 minutes
_DISK_CACHE  = Path("cache/space_weather.json")


class SpaceWeatherClient:
    """Fetches and caches space weather indices for Helsinki drone operations.

    Kp ≥ 5  → potential GPS disruption, avoid precision manoeuvres
    Kp ≥ 7  → strong ionospheric disturbance, uplink reliability degraded
    X-flare → HF comms blackout possible (shortwave fadeout)
    Proton > 10 pfu → elevated radiation, electronics SEU risk at altitude
    """

    def __init__(self) -> None:
        self._lock  = threading.Lock()
        self._cache: Optional[Dict[str, Any]] = None
        self._fetched_at: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_conditions(self, force: bool = False) -> Dict[str, Any]:
        """Return current space weather conditions (cached ≤ 15 min).

        Returns
        -------
        dict:
            kp_index         float    Planetary K-index (0–9)
            kp_label         str      "quiet" | "unsettled" | "active" | "storm" | "severe"
            solar_wind_km_s  float    Solar wind speed at L1 (km/s)
            bz_nt            float    IMF Bz component (nT); negative = geoeffective
            bt_nt            float    IMF total field (nT)
            xray_class       str      Current GOES X-ray class ("A1.0", "C2.3", …)
            xray_w_m2        float    Flux in W/m²
            proton_pfu       float    Integral proton flux > 10 MeV (pfu)
            aurora_visible   bool     Kp ≥ 5 → auroras visible ≥60° latitude
            drone_risk       str      "low" | "moderate" | "high" | "severe"
            drone_risk_reasons list   Human-readable reasons for elevated risk
            alerts           list     Active NOAA watches/warnings (text)
            timestamp        str      ISO-8601 UTC of observation
            source           str      "noaa-swpc-live" | "noaa-swpc-cached" | "synthetic"
        """
        with self._lock:
            age = time.time() - self._fetched_at
            if not force and self._cache and age < _CACHE_TTL_S:
                return self._cache

        data = self._fetch_all()
        with self._lock:
            self._cache = data
            self._fetched_at = time.time()
            self._save_disk_cache(data)
        return data

    # ------------------------------------------------------------------
    # Fetching
    # ------------------------------------------------------------------

    def _fetch_all(self) -> Dict[str, Any]:
        if not _HTTP_AVAILABLE:
            return self._disk_cache_or_synthetic()

        try:
            kp          = self._fetch_kp()
            solar_wind  = self._fetch_solar_wind()
            xray        = self._fetch_xray()
            proton      = self._fetch_proton()
            alerts      = self._fetch_alerts()
        except Exception as exc:
            logger.warning("Space weather fetch failed: %s — using cache/synthetic", exc)
            return self._disk_cache_or_synthetic()

        now = datetime.now(timezone.utc).isoformat()
        result = {
            **kp,
            **solar_wind,
            **xray,
            **proton,
            "alerts":    alerts,
            "timestamp": now,
            "source":    "noaa-swpc-live",
        }
        result = self._compute_drone_risk(result)
        return result

    def _fetch_kp(self) -> Dict[str, Any]:
        """Fetch latest 1-minute Kp index (dict-based NOAA endpoint)."""
        try:
            r = httpx.get(_URL_KP, timeout=10)
            r.raise_for_status()
            rows: List[Dict] = r.json()
            kp = None
            for row in reversed(rows[-120:]):
                try:
                    val = float(row.get("estimated_kp") or row.get("kp_index") or 0)
                    kp = val
                    break
                except (TypeError, ValueError):
                    continue
        except Exception as exc:
            logger.debug("Kp fetch failed: %s", exc)
            kp = None

        if kp is None:
            return {"kp_index": None, "kp_label": "unknown"}

        label = (
            "severe"    if kp >= 8 else
            "storm"     if kp >= 5 else
            "active"    if kp >= 4 else
            "unsettled" if kp >= 3 else
            "quiet"
        )
        return {
            "kp_index":      round(kp, 1),
            "kp_label":      label,
            "aurora_visible": kp >= 5,  # ~60°N latitude threshold
        }

    def _fetch_solar_wind(self) -> Dict[str, Any]:
        """Fetch DSCOVR solar wind plasma (speed) and IMF Bz."""
        speed = None
        try:
            r = httpx.get(_URL_SOLAR_WIND, timeout=10)
            r.raise_for_status()
            rows = r.json()
            # Each row: [time_tag, density, speed, temperature]  (plasma-1-day)
            for row in reversed(rows[-30:]):
                try:
                    # row[0] is header in first item, skip
                    v = float(row[2]) if row[2] not in (None, "null", "", "speed") else None
                    if v and v > 200:
                        speed = round(v, 0)
                        break
                except (TypeError, ValueError, IndexError):
                    continue
        except Exception as exc:
            logger.debug("Solar wind speed fetch failed: %s", exc)

        bz = None
        bt = None
        try:
            r = httpx.get(_URL_SOLAR_WIND_MAG, timeout=10)
            r.raise_for_status()
            rows = r.json()
            # Each row: [time_tag, bx, by, bz, bt, lat_gse, lon_gse]
            for row in reversed(rows[-30:]):
                try:
                    bz_val = float(row[3]) if len(row) > 3 and row[3] not in (None, "null", "") else None
                    bt_val = float(row[4]) if len(row) > 4 and row[4] not in (None, "null", "") else None
                    if bz_val is not None:
                        bz = round(bz_val, 1)
                        bt = round(bt_val, 1) if bt_val else None
                        break
                except (TypeError, ValueError):
                    continue
        except Exception as exc:
            logger.debug("IMF Bz fetch failed: %s", exc)

        return {
            "solar_wind_km_s": speed,
            "bz_nt":           bz,
            "bt_nt":           bt,
        }

    def _fetch_xray(self) -> Dict[str, Any]:
        """Fetch latest GOES X-ray flux and classify flare level."""
        try:
            r = httpx.get(_URL_XRAY, timeout=10)
            r.raise_for_status()
            rows = r.json()
            # Each row: {time_tag, satellite, flux, observed_flux, electron_correction, …}
            # Use 0.1–0.8 nm channel (long channel, most common for flare classification)
            latest = None
            for row in reversed(rows[-30:]):
                try:
                    flux = row.get("flux") or row.get("observed_flux")
                    if flux is not None:
                        latest = float(flux)
                        break
                except (TypeError, ValueError):
                    continue
        except Exception as exc:
            logger.debug("GOES X-ray fetch failed: %s", exc)
            latest = None

        if latest is None:
            return {"xray_class": "unknown", "xray_w_m2": None}

        # Classify: A=1e-8, B=1e-7, C=1e-6, M=1e-5, X=1e-4
        if latest >= 1e-4:
            cls = f"X{latest/1e-4:.1f}"
        elif latest >= 1e-5:
            cls = f"M{latest/1e-5:.1f}"
        elif latest >= 1e-6:
            cls = f"C{latest/1e-6:.1f}"
        elif latest >= 1e-7:
            cls = f"B{latest/1e-7:.1f}"
        else:
            cls = f"A{latest/1e-8:.1f}"

        return {
            "xray_class": cls,
            "xray_w_m2":  latest,
        }

    def _fetch_proton(self) -> Dict[str, Any]:
        """Fetch GOES integral proton flux >= 10 MeV (dict-based endpoint)."""
        try:
            r = httpx.get(_URL_PROTON, timeout=10)
            r.raise_for_status()
            rows = r.json()
            # Each row is a dict: {time_tag, satellite, flux, energy}
            # Multiple energy channels — find latest >= 10 MeV (or >= 10 MeV threshold)
            for row in reversed(rows):
                try:
                    energy_str = row.get("energy", "")
                    # Accept ">= 10 MeV" or ">=10 MeV" channels
                    if "10" in str(energy_str) and ">=" in str(energy_str):
                        flux = row.get("flux")
                        if flux is not None:
                            return {"proton_pfu": round(float(flux), 2)}
                except (TypeError, ValueError):
                    continue
            # Fallback: use latest >=1 MeV as proxy
            for row in reversed(rows[-20:]):
                try:
                    flux = row.get("flux")
                    if flux is not None:
                        return {"proton_pfu": round(float(flux), 2)}
                except (TypeError, ValueError):
                    continue
        except Exception as exc:
            logger.debug("Proton fetch failed: %s", exc)
        return {"proton_pfu": None}

    def _fetch_alerts(self) -> List[str]:
        """Fetch active NOAA space weather watches/warnings/alerts."""
        try:
            r = httpx.get(_URL_ALERTS, timeout=10)
            r.raise_for_status()
            items = r.json()
            # Each item: {product_id, issue_datetime, message}
            active: List[str] = []
            for item in items[:10]:   # cap at 10
                msg = item.get("message", "")
                # Keep first line only (header)
                first_line = msg.strip().split("\n")[0][:120]
                if first_line:
                    active.append(first_line)
            return active
        except Exception as exc:
            logger.debug("Alerts fetch failed: %s", exc)
            return []

    # ------------------------------------------------------------------
    # Risk assessment
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_drone_risk(data: Dict[str, Any]) -> Dict[str, Any]:
        """Add drone_risk and drone_risk_reasons based on current conditions."""
        reasons: List[str] = []
        score   = 0   # 0=low, 1=moderate, 2=high, 3=severe

        kp = data.get("kp_index")
        if kp is not None:
            if kp >= 7:
                score = max(score, 3)
                reasons.append(f"Kp {kp} — severe geomagnetic storm, GPS unreliable")
            elif kp >= 5:
                score = max(score, 2)
                reasons.append(f"Kp {kp} — geomagnetic storm, possible GPS errors ±10 m")
            elif kp >= 4:
                score = max(score, 1)
                reasons.append(f"Kp {kp} — unsettled, minor GPS fluctuations possible")

        bz = data.get("bz_nt")
        if bz is not None and bz < -10:
            score = max(score, 2)
            reasons.append(f"IMF Bz {bz} nT — strongly southward, storm coupling likely")
        elif bz is not None and bz < -5:
            score = max(score, 1)
            reasons.append(f"IMF Bz {bz} nT — southward, watch for develop")

        xray = data.get("xray_class", "")
        if xray.startswith("X"):
            score = max(score, 3)
            reasons.append(f"X-class flare {xray} — radio blackout possible")
        elif xray.startswith("M"):
            score = max(score, 2)
            reasons.append(f"M-class flare {xray} — HF comms degraded")
        elif xray.startswith("C"):
            score = max(score, 1)
            reasons.append(f"C-class flare — minor HF effects at extreme latitudes")

        proton = data.get("proton_pfu")
        if proton is not None and proton >= 100:
            score = max(score, 3)
            reasons.append(f"Proton event {proton} pfu — electronics SEU risk at altitude")
        elif proton is not None and proton >= 10:
            score = max(score, 2)
            reasons.append(f"Elevated proton flux {proton} pfu")

        sw = data.get("solar_wind_km_s")
        if sw is not None and sw > 700:
            score = max(score, 2)
            reasons.append(f"Solar wind {sw:.0f} km/s — fast stream, geomagnetic impact likely")
        elif sw is not None and sw > 500:
            score = max(score, 1)
            reasons.append(f"Solar wind {sw:.0f} km/s — elevated")

        label = ["low", "moderate", "high", "severe"][score]
        data["drone_risk"] = label
        data["drone_risk_reasons"] = reasons
        return data

    # ------------------------------------------------------------------
    # Disk cache fallback
    # ------------------------------------------------------------------

    def _save_disk_cache(self, data: Dict[str, Any]) -> None:
        try:
            _DISK_CACHE.parent.mkdir(parents=True, exist_ok=True)
            _DISK_CACHE.write_text(json.dumps(data, default=str))
        except Exception as exc:
            logger.debug("Space weather disk cache write failed: %s", exc)

    def _disk_cache_or_synthetic(self) -> Dict[str, Any]:
        try:
            if _DISK_CACHE.exists():
                data = json.loads(_DISK_CACHE.read_text())
                data["source"] = "noaa-swpc-cached"
                return data
        except Exception:
            pass
        return self._synthetic()

    @staticmethod
    def _synthetic() -> Dict[str, Any]:
        """Return quiet-conditions placeholder when all fetches fail."""
        return {
            "kp_index":        1.3,
            "kp_label":        "quiet",
            "aurora_visible":  False,
            "solar_wind_km_s": 380.0,
            "bz_nt":           -1.0,
            "bt_nt":           5.0,
            "xray_class":      "A2.0",
            "xray_w_m2":       2e-8,
            "proton_pfu":      0.1,
            "drone_risk":      "low",
            "drone_risk_reasons": [],
            "alerts":          [],
            "timestamp":       datetime.now(timezone.utc).isoformat(),
            "source":          "synthetic-fallback",
        }


# Module-level singleton
_client: Optional[SpaceWeatherClient] = None


def get_space_weather_client() -> SpaceWeatherClient:
    global _client
    if _client is None:
        _client = SpaceWeatherClient()
    return _client

"""ENTSO-E Transparency Platform client — Finnish (FI) day-ahead spot prices.

Fetches hourly Day-Ahead prices for Finland (bidding zone 10YFI-1--------U)
via the ENTSO-E RESTful API (document type A44, process type A01).

Environment variable required:
    ENTSOE_API_KEY  — security token from transparency.entsoe.eu

Data is cached in memory for 1 hour (prices are published once per day at ~13:00 CET).
Falls back to synthetic data when the key is missing or the API is unreachable.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

try:
    import httpx
    _HTTP_AVAILABLE = True
except ImportError:
    httpx = None  # type: ignore
    _HTTP_AVAILABLE = False

try:
    from xml.etree import ElementTree as ET
    _XML_AVAILABLE = True
except ImportError:
    _XML_AVAILABLE = False

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_ENTSOE_BASE = "https://web-api.tp.entsoe.eu/api"
_AREA_FI = "10YFI-1--------U"
_DOC_TYPE_DAH = "A44"     # Day-ahead prices
_PROCESS_DAH  = "A01"     # Day-ahead

_CACHE_TTL_S = 3600       # 1 hour


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _period_start_end() -> tuple[str, str]:
    """Return today 00:00 UTC and tomorrow 24:00 UTC in YYYYMMDDTHHMM format."""
    today = _now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=2)
    fmt = "%Y%m%d%H%M"
    return today.strftime(fmt), tomorrow.strftime(fmt)


def _synthetic_prices() -> List[Dict[str, Any]]:
    """Return plausible synthetic hourly prices (EUR/MWh) when API unavailable."""
    import math
    now = _now_utc().replace(minute=0, second=0, microsecond=0)
    prices = []
    for h in range(24):
        ts = now.replace(hour=h)
        # Dual-peak shape: morning 07-09, evening 17-20
        morning = math.exp(-0.5 * ((h - 8) / 1.5) ** 2)
        evening = math.exp(-0.5 * ((h - 18) / 2.0) ** 2)
        price = 45.0 + 35.0 * (morning + evening) + (h % 3) * 1.5
        prices.append({
            "hour": h,
            "timestamp_utc": ts.isoformat(),
            "price_eur_mwh": round(price, 2),
        })
    return prices


# ---------------------------------------------------------------------------
# EntsoClient
# ---------------------------------------------------------------------------

class EntsoClient:
    """Fetches and caches Finnish day-ahead electricity spot prices."""

    def __init__(self) -> None:
        self._api_key: Optional[str] = os.getenv("ENTSOE_API_KEY")
        self._lock = threading.Lock()
        self._cache: Optional[Dict[str, Any]] = None
        self._cache_ts: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_spot_prices(self, force_refresh: bool = False) -> Dict[str, Any]:
        """Return day-ahead hourly prices for Finland.

        Returns dict with keys:
            source          : "entsoe" | "synthetic"
            currency        : "EUR/MWh"
            bidding_zone    : "10YFI-1--------U"
            fetch_ts_utc    : ISO timestamp of last fetch
            prices          : list[{hour, timestamp_utc, price_eur_mwh}]
            avg_price       : float   (EUR/MWh, 24h average)
            peak_price      : float   (max price of day)
            off_peak_price  : float   (00-06 average)
            current_price   : float   (current hour price)
            price_trend     : "rising" | "falling" | "stable"
        """
        with self._lock:
            age = time.time() - self._cache_ts
            if not force_refresh and self._cache and age < _CACHE_TTL_S:
                return self._cache

            data = self._fetch()
            self._cache = data
            self._cache_ts = time.time()
            return data

    # ------------------------------------------------------------------
    # Internal fetch
    # ------------------------------------------------------------------

    def _fetch(self) -> Dict[str, Any]:
        if not self._api_key:
            logger.warning("ENTSOE_API_KEY not set — using synthetic spot prices")
            return self._build_result(_synthetic_prices(), source="synthetic")

        if not _HTTP_AVAILABLE:
            logger.warning("httpx not available — using synthetic spot prices")
            return self._build_result(_synthetic_prices(), source="synthetic")

        period_start, period_end = _period_start_end()
        params = {
            "securityToken": self._api_key,
            "documentType": _DOC_TYPE_DAH,
            "in_Domain": _AREA_FI,
            "out_Domain": _AREA_FI,
            "periodStart": period_start,
            "periodEnd": period_end,
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.get(_ENTSOE_BASE, params=params)
                resp.raise_for_status()
            prices = self._parse_xml(resp.text)
            logger.info("ENTSO-E: fetched %d hourly prices for FI", len(prices))
            return self._build_result(prices, source="entsoe")

        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 401:
                logger.error("ENTSO-E: invalid API key (401)")
            elif status == 429:
                logger.warning("ENTSO-E: rate limited (429) — using synthetic")
            else:
                logger.error("ENTSO-E: HTTP %s — %s", status, exc)
            return self._build_result(_synthetic_prices(), source="synthetic")
        except Exception as exc:
            logger.error("ENTSO-E fetch error: %s", exc)
            return self._build_result(_synthetic_prices(), source="synthetic")

    # ------------------------------------------------------------------
    # XML parsing
    # ------------------------------------------------------------------

    def _parse_xml(self, xml_text: str) -> List[Dict[str, Any]]:
        """Parse ENTSO-E Publication_MarketDocument XML → list of hourly prices.

        Supports PT60M (hourly) and PT15M (15-min, aggregates to hourly avg).
        """
        root = ET.fromstring(xml_text)
        # Collect raw (timestamp_utc → price) pairs from all TimeSeries
        raw: Dict[str, List[float]] = {}

        for ts_elem in root.findall(".//{*}TimeSeries"):
            resolution = None
            period_start_str = None

            res_elem = ts_elem.find(".//{*}resolution")
            if res_elem is not None:
                resolution = res_elem.text  # "PT60M" | "PT15M" | "PT30M"

            start_elem = ts_elem.find(".//{*}timeInterval/{*}start")
            if start_elem is not None:
                period_start_str = start_elem.text

            if not period_start_str or resolution not in ("PT60M", "PT30M", "PT15M"):
                continue

            interval_minutes = {"PT60M": 60, "PT30M": 30, "PT15M": 15}[resolution]

            try:
                period_dt = datetime.fromisoformat(
                    period_start_str.replace("Z", "+00:00")
                )
            except ValueError:
                continue

            for point in ts_elem.findall(".//{*}Period/{*}Point"):
                pos_elem = point.find("{*}position")
                price_elem = point.find("{*}price.amount")
                if pos_elem is None or price_elem is None:
                    continue
                try:
                    position = int(pos_elem.text) - 1  # 1-based → 0-based
                    price = float(price_elem.text)
                except (ValueError, TypeError):
                    continue

                ts = period_dt + timedelta(minutes=position * interval_minutes)
                # Round to nearest hour for aggregation
                hour_ts = ts.replace(minute=0, second=0, microsecond=0)
                key = hour_ts.isoformat()
                raw.setdefault(key, []).append(price)

        # Aggregate to hourly averages
        prices: List[Dict[str, Any]] = []
        for ts_str, vals in raw.items():
            ts = datetime.fromisoformat(ts_str)
            prices.append({
                "hour": ts.hour,
                "timestamp_utc": ts_str,
                "price_eur_mwh": round(sum(vals) / len(vals), 2),
            })

        # Sort by timestamp, deduplicate, keep only today's 24h (UTC local-day window)
        today_utc = _now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
        tomorrow_utc = today_utc + timedelta(days=1)
        seen: set = set()
        unique: List[Dict[str, Any]] = []
        for p in sorted(prices, key=lambda x: x["timestamp_utc"]):
            if p["timestamp_utc"] not in seen:
                seen.add(p["timestamp_utc"])
                ts = datetime.fromisoformat(p["timestamp_utc"])
                if today_utc <= ts < tomorrow_utc:
                    unique.append(p)

        return unique

    # ------------------------------------------------------------------
    # Result builder
    # ------------------------------------------------------------------

    def _build_result(
        self,
        prices: List[Dict[str, Any]],
        source: str,
    ) -> Dict[str, Any]:
        now = _now_utc()
        current_hour = now.hour

        if not prices:
            prices = _synthetic_prices()
            source = "synthetic"

        values = [p["price_eur_mwh"] for p in prices]
        off_peak = [p["price_eur_mwh"] for p in prices if p["hour"] < 7]

        current_price = next(
            (p["price_eur_mwh"] for p in prices if p["hour"] == current_hour),
            values[0] if values else 0.0,
        )

        # Price trend: compare current hour to next 2 hours average
        next_prices = [p["price_eur_mwh"] for p in prices if p["hour"] in (current_hour + 1, current_hour + 2)]
        if next_prices:
            avg_next = sum(next_prices) / len(next_prices)
            if avg_next > current_price * 1.05:
                trend = "rising"
            elif avg_next < current_price * 0.95:
                trend = "falling"
            else:
                trend = "stable"
        else:
            trend = "stable"

        return {
            "source": source,
            "currency": "EUR/MWh",
            "bidding_zone": _AREA_FI,
            "fetch_ts_utc": now.isoformat(),
            "prices": prices,
            "avg_price": round(sum(values) / len(values), 2) if values else 0.0,
            "peak_price": round(max(values), 2) if values else 0.0,
            "off_peak_price": round(sum(off_peak) / len(off_peak), 2) if off_peak else 0.0,
            "current_price": round(current_price, 2),
            "price_trend": trend,
        }

"""Forecast accuracy tracker — compares NWP model predictions against
FMI ground-truth observations once those hours arrive.

SQLite backend (no extra service required).  Thread-safe.

Two main tables
---------------
  forecast_log    – one row per (cycle, model, variable, lead_hours)
  actual_log      – one row per (UTC hour, variable) from FMI observations

Verification is performed by joining forecasts against actuals where
  target_date == actual_date AND target_hour == actual_hour.

Redis key published: ``drone:forecast:accuracy``  (TTL 3 600 s)

Usage in production
-------------------
    from weather_ai.forecast_verifier import get_verifier

    verifier = get_verifier()
    verifier.log_forecasts(nwp_models, temperature_24h, now_utc)
    verifier.log_actual(temperature_c, wind_ms, obs_time)
    n_new = verifier.verify_pending()
    stats = verifier.get_accuracy_stats()  # → push to Redis
"""

from __future__ import annotations

import json
import logging
import math
import pathlib
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

_DB_PATH = pathlib.Path(__file__).parent.parent / "cache" / "forecast_accuracy.db"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# NWP model key → human label mapping (matches drone_network._NWP_MODELS)
_MODEL_KEY_MAP: Dict[str, str] = {
    "ecmwf_ifs025": "ECMWF",
    "gfs_seamless":  "NOAA",
    "icon_seamless": "DWD",
    "gem_seamless":  "CAN",
}

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS forecast_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at    TEXT    NOT NULL,
    target_date  TEXT    NOT NULL,
    target_hour  INTEGER NOT NULL,
    lead_hours   INTEGER NOT NULL,
    variable     TEXT    NOT NULL,
    model        TEXT    NOT NULL,
    value        REAL,
    source       TEXT    NOT NULL DEFAULT 'live'
);

CREATE TABLE IF NOT EXISTS actual_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at  TEXT    NOT NULL,
    obs_date     TEXT    NOT NULL,
    obs_hour     INTEGER NOT NULL,
    variable     TEXT    NOT NULL,
    source       TEXT    NOT NULL,
    value        REAL
);

CREATE TABLE IF NOT EXISTS verification (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    verified_at    TEXT    NOT NULL,
    target_date    TEXT    NOT NULL,
    target_hour    INTEGER NOT NULL,
    lead_hours     INTEGER NOT NULL,
    variable       TEXT    NOT NULL,
    model          TEXT    NOT NULL,
    forecast_value REAL,
    actual_value   REAL,
    error          REAL,
    abs_error      REAL
);

CREATE INDEX IF NOT EXISTS idx_fc_target  ON forecast_log(target_date, target_hour, variable, model);
CREATE INDEX IF NOT EXISTS idx_act_obs    ON actual_log(obs_date, obs_hour, variable);
CREATE INDEX IF NOT EXISTS idx_ver_model  ON verification(model, variable, verified_at);
"""


class ForecastVerifier:
    """Thread-safe forecast accuracy tracker backed by SQLite.

    Designed to run inside the drone_runner main loop.  All writes are
    batched so a single cycle adds at most ~30 rows total.
    """

    def __init__(self, db_path: pathlib.Path = _DB_PATH) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        with self._connect() as con:
            con.executescript(_SCHEMA)
        # Prune rows older than 7 days on startup
        self._prune()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self._db_path), check_same_thread=False, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def _prune(self) -> None:
        """Remove rows older than 7 days to keep the DB small."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
        with self._lock, self._connect() as con:
            con.execute("DELETE FROM forecast_log  WHERE target_date < ?", (cutoff,))
            con.execute("DELETE FROM actual_log    WHERE obs_date    < ?", (cutoff,))
            con.execute("DELETE FROM verification  WHERE target_date < ?", (cutoff,))

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------

    def log_forecasts(
        self,
        nwp_models: Dict[str, Dict[str, Any]],
        temperature_24h: List[float],
        now_utc: datetime,
        source: str = "live",
    ) -> None:
        """Log NWP model forecasts for the current hour and lead +1 h, +3 h, +6 h.

        Parameters
        ----------
        nwp_models
            Dict keyed by Open-Meteo model id (e.g. ``"ecmwf_ifs025"``)
            with sub-dicts containing ``temp_c``.
            Source: ``fleet_data["nodes"][0]["models"]`` (Helsinki-Alpha).
        temperature_24h
            24-element list of ENSEMBLE (multi-model mean) hourly temperatures.
            Source: ``fleet_data["nodes"][0]["nwp"]["temp_24h"]``.
        now_utc
            Current UTC datetime (call datetime.now(timezone.utc)).
        source
            Data provenance tag.  Pass ``"synthetic"`` when Open-Meteo returned
            a synthetic fallback so those rows are excluded from skill scores.
        """
        # Never record synthetic fallback data — it would corrupt skill scores
        if source and "synthetic" in source:
            logger.debug("Skipping forecast log: source='%s' (synthetic data)", source)
            return
        now_str  = now_utc.isoformat()
        h        = now_utc.hour
        date_str = now_utc.strftime("%Y-%m-%d")
        rows: List[tuple] = []

        # Per-model nowcast (lead = 0 h)
        for model_key, model_data in nwp_models.items():
            label = _MODEL_KEY_MAP.get(model_key)
            if label is None:
                continue
            t = model_data.get("temp_c")
            if t is not None:
                rows.append((now_str, date_str, h, 0, "temperature", label, float(t), source))

        # ENSEMBLE temperature at lead = 0, 1, 3, 6 h
        for lead in (0, 1, 3, 6):
            future_dt = now_utc + timedelta(hours=lead)
            tgt_date  = future_dt.strftime("%Y-%m-%d")
            tgt_hour  = future_dt.hour
            idx       = (h + lead) % 24     # index into 24-h array
            if idx < len(temperature_24h) and temperature_24h[idx] is not None:
                rows.append((
                    now_str, tgt_date, tgt_hour, lead,
                    "temperature", "ENSEMBLE", float(temperature_24h[idx]), source,
                ))

        if not rows:
            return

        with self._lock, self._connect() as con:
            # Add source column if it doesn't exist yet (migration)
            try:
                con.execute("ALTER TABLE forecast_log ADD COLUMN source TEXT NOT NULL DEFAULT 'live'")
            except Exception:
                pass  # column already exists
            con.executemany(
                "INSERT INTO forecast_log "
                "(logged_at, target_date, target_hour, lead_hours, variable, model, value, source) "
                "VALUES (?,?,?,?,?,?,?,?)",
                rows,
            )

    def log_actual(
        self,
        temperature_c: Optional[float],
        wind_ms: Optional[float],
        obs_time: str,
        source: str = "fmi",
    ) -> None:
        """Record an FMI observation as the verification ground truth.

        Overwrites any previous entry for the same (date, hour, variable)
        so each time-slot always holds the latest available value.
        """
        try:
            obs_dt = datetime.fromisoformat(obs_time.replace("Z", "+00:00"))
        except Exception:
            obs_dt = datetime.now(timezone.utc)

        obs_date    = obs_dt.strftime("%Y-%m-%d")
        obs_hour    = obs_dt.hour
        recorded_at = datetime.now(timezone.utc).isoformat()

        rows: List[tuple] = []
        if temperature_c is not None:
            rows.append((recorded_at, obs_date, obs_hour, "temperature", source, float(temperature_c)))
        if wind_ms is not None:
            rows.append((recorded_at, obs_date, obs_hour, "wind", source, float(wind_ms)))

        if not rows:
            return

        with self._lock, self._connect() as con:
            for row in rows:
                con.execute(
                    "DELETE FROM actual_log WHERE obs_date=? AND obs_hour=? AND variable=?",
                    (row[1], row[2], row[3]),
                )
            con.executemany(
                "INSERT INTO actual_log "
                "(recorded_at, obs_date, obs_hour, variable, source, value) "
                "VALUES (?,?,?,?,?,?)",
                rows,
            )

    # ------------------------------------------------------------------
    # Verification
    # ------------------------------------------------------------------

    def verify_pending(self) -> int:
        """Match logged forecasts against available actuals → store results.

        Returns the number of new verification rows created.
        Idempotent: already-verified (date, hour, lead, variable, model)
        combinations are skipped.
        """
        with self._lock, self._connect() as con:
            unverified = con.execute("""
                SELECT f.target_date, f.target_hour, f.lead_hours,
                       f.variable, f.model, f.value AS fc_val,
                       a.value AS actual_val
                FROM forecast_log f
                JOIN actual_log a
                  ON  f.target_date = a.obs_date
                  AND f.target_hour = a.obs_hour
                  AND f.variable    = a.variable
                WHERE f.source != 'synthetic'
                  AND NOT EXISTS (
                    SELECT 1 FROM verification v
                    WHERE v.target_date = f.target_date
                      AND v.target_hour = f.target_hour
                      AND v.lead_hours  = f.lead_hours
                      AND v.variable    = f.variable
                      AND v.model       = f.model
                )
                LIMIT 1000
            """).fetchall()

            if not unverified:
                return 0

            now_str  = datetime.now(timezone.utc).isoformat()
            ver_rows = []
            for r in unverified:
                if r["fc_val"] is None or r["actual_val"] is None:
                    continue
                err     = r["fc_val"] - r["actual_val"]
                abs_err = abs(err)
                ver_rows.append((
                    now_str,
                    r["target_date"], r["target_hour"], r["lead_hours"],
                    r["variable"],    r["model"],
                    r["fc_val"],      r["actual_val"],
                    round(err, 4),    round(abs_err, 4),
                ))

            if not ver_rows:
                return 0

            con.executemany(
                "INSERT INTO verification "
                "(verified_at, target_date, target_hour, lead_hours, variable, "
                " model, forecast_value, actual_value, error, abs_error) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                ver_rows,
            )
            logger.info("Forecast verifier: %d new verifications", len(ver_rows))
            return len(ver_rows)

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_accuracy_stats(self, window_hours: int = 48) -> Dict[str, Any]:
        """Compute accuracy metrics for the last *window_hours* hours.

        Returns a dict suitable for publication to Redis and the dashboard.

        Keys
        ----
        per_model     – MAE, RMSE, bias and sample count per NWP model
        per_lead      – MAE per lead-time bucket (0h, 1h, 3h, 6h)
        timeseries    – Last 48 ENSEMBLE verification points for charting
        best_model    – Model with lowest MAE over the window
        n_total       – Total verification samples in the window
        has_data      – False when the DB has no verifications yet
        updated_at    – ISO timestamp
        """
        with self._lock, self._connect() as con:
            # Per-model stats — temperature, last N hours
            model_rows = con.execute("""
                SELECT model,
                       COUNT(*)       AS n,
                       AVG(abs_error) AS mae,
                       AVG(error)     AS bias,
                       AVG(error*error) AS mse
                FROM verification
                WHERE variable = 'temperature'
                  AND verified_at >= datetime('now', ? || ' hours')
                GROUP BY model
                ORDER BY mae ASC
            """, (f"-{window_hours}",)).fetchall()

            per_model: Dict[str, Any] = {}
            best_model: Optional[str] = None
            best_mae = float("inf")
            for r in model_rows:
                mae  = round(r["mae"],  3) if r["mae"]  is not None else None
                rmse = round(math.sqrt(r["mse"]), 3) if r["mse"] is not None else None
                bias = round(r["bias"], 3) if r["bias"] is not None else None
                per_model[r["model"]] = {
                    "mae_c":  mae,
                    "rmse_c": rmse,
                    "bias_c": bias,
                    "n":      r["n"],
                }
                if mae is not None and mae < best_mae:
                    best_mae  = mae
                    best_model = r["model"]

            # Per-lead-time stats (ENSEMBLE)
            lead_rows = con.execute("""
                SELECT lead_hours,
                       AVG(abs_error) AS mae,
                       COUNT(*)       AS n
                FROM verification
                WHERE variable = 'temperature' AND model = 'ENSEMBLE'
                  AND verified_at >= datetime('now', ? || ' hours')
                GROUP BY lead_hours
                ORDER BY lead_hours
            """, (f"-{window_hours}",)).fetchall()

            per_lead: Dict[str, Any] = {}
            for r in lead_rows:
                key = f"{r['lead_hours']}h"
                per_lead[key] = {
                    "mae_c": round(r["mae"], 3) if r["mae"] is not None else None,
                    "n":     r["n"],
                }

            # Prediction vs actual time series (ENSEMBLE, last 48 points)
            ts_rows = con.execute("""
                SELECT target_date || 'T' || printf('%02d', target_hour) || ':00Z' AS hour,
                       model,
                       AVG(forecast_value) AS predicted,
                       AVG(actual_value)   AS actual,
                       AVG(error)          AS error
                FROM verification
                WHERE variable = 'temperature'
                  AND model IN ('ENSEMBLE', 'ECMWF')
                  AND verified_at >= datetime('now', ? || ' hours')
                GROUP BY target_date, target_hour, model
                ORDER BY target_date, target_hour
                LIMIT 96
            """, (f"-{window_hours}",)).fetchall()

            timeseries = [
                {
                    "hour":        r["hour"],
                    "model":       r["model"],
                    "predicted_c": round(r["predicted"], 2) if r["predicted"] is not None else None,
                    "actual_c":    round(r["actual"],    2) if r["actual"]    is not None else None,
                    "error_c":     round(r["error"],     3) if r["error"]     is not None else None,
                }
                for r in ts_rows
            ]

            n_total = sum(v["n"] for v in per_model.values()) if per_model else 0

        return {
            "per_model":   per_model,
            "per_lead":    per_lead,
            "timeseries":  timeseries,
            "best_model":  best_model,
            "n_total":     n_total,
            "has_data":    n_total > 0,
            "updated_at":  datetime.now(timezone.utc).isoformat(),
        }


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_verifier: Optional[ForecastVerifier] = None
_verifier_lock = threading.Lock()


def get_verifier() -> ForecastVerifier:
    """Return (or lazily create) the module-level ForecastVerifier."""
    global _verifier
    if _verifier is None:
        with _verifier_lock:
            if _verifier is None:
                _verifier = ForecastVerifier()
    return _verifier

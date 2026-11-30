"""Läser solprognos (kWh för en dag) från olika integrationer.

Ny källa? Lägg till en funktion i READERS och ett val i settings.py (solar_source).
"""
from __future__ import annotations

from datetime import datetime

UNAVAILABLE = ("unknown", "unavailable", "none", "", None)


def _f(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _energy_from_state(state: dict) -> float | None:
    if state.get("state") in UNAVAILABLE:
        return None
    v = _f(state.get("state"))
    if v is None:
        return None
    unit = str((state.get("attributes") or {}).get("unit_of_measurement") or "").strip().lower()
    return v * {"wh": 0.001, "mwh": 1000.0}.get(unit, 1.0)


def _solcast(state: dict, scenario: str) -> float | None:
    """Solcast PV Forecast (HACS): dagsensorerna har attributen estimate/estimate10/estimate90 (kWh)
    och detailedForecast med pv_estimate* (kW per period)."""
    attrs = state.get("attributes") or {}
    total = _f(attrs.get(scenario))
    if total is not None:
        return total
    detailed = attrs.get("detailedForecast") or attrs.get("detailed_forecast")
    if isinstance(detailed, list) and detailed:
        key = "pv_" + scenario
        rows = [x for x in detailed if isinstance(x, dict) and _f(x.get(key)) is not None]
        if rows:
            hours = 0.5  # Solcast använder 30-minutersperioder
            try:
                t0 = datetime.fromisoformat(str(rows[0]["period_start"]))
                t1 = datetime.fromisoformat(str(rows[1]["period_start"]))
                step = (t1 - t0).total_seconds() / 3600
                if 0 < step <= 1:
                    hours = step
            except (KeyError, IndexError, ValueError, TypeError):
                pass
            return sum(_f(x[key]) for x in rows) * hours
    return _energy_from_state(state)  # Sensorns värde = mest sannolikt (P50)


def _plain(state: dict, scenario: str) -> float | None:
    return _energy_from_state(state)


READERS = {
    "solcast": _solcast,
    "forecast_solar": _plain,
    "custom": _plain,
}


def read_forecast(state: dict | None, source: str, scenario: str = "estimate") -> float | None:
    if not state:
        return None
    return READERS.get(source, _plain)(state, scenario)

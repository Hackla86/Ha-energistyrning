"""Simulerad Home Assistant för demo/skärmdumpar (DEMO=1). Används aldrig i skarp drift."""
from __future__ import annotations

import json
import math
import os
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Stockholm")

DEMO_SETTINGS = {
    "ent_soc": "sensor.battery_level",
    "ent_grid": "sensor.import_power",
    "ent_grid_export": "sensor.export_power",
    "ent_battery": "sensor.battery_discharging_power",
    "ent_battery_charge": "sensor.battery_charging_power",
    "ent_pv": "sensor.total_dc_power",
    "ent_load": "sensor.load_power",
    "ent_price": "sensor.nordpool_kwh_se3_sek_3_10_025",
    "ent_solar_today": "sensor.solcast_pv_forecast_forecast_today",
    "ent_solar_tomorrow": "sensor.solcast_pv_forecast_forecast_tomorrow",
    "solar_source": "solcast",
    "scene_charge": "scene.batteri_ladda_fran_nat",
    "scene_self_consumption": "scene.batteri_sjalvforbrukning",
    "scene_peak": "scene.self_consumption_mode_max_battery_discharge",
    "ent_discharge_start": "number.battery_discharging_start_power",
    "scene_hold": "scene.batteri_vila",
    "scene_disabled": "scene.batteri_sjalvforbrukning",
    "ent_charge_power": "input_number.set_sg_forced_charge_discharge_power",
    "ent_ev_power": "sensor.goe_123456_nrg_11",
    "ent_ev_status": "sensor.goe_123456_car_value",
    "ent_ev_current": "number.goe_123456_amp",
    "ent_ev_soc": "sensor.polestar_2_battery_charge_level",
    "ent_ev_control": "select.goe_123456_frc",
    "ev_pause_option": "1",
    "ev_resume_option": "0",
}


def write_demo_settings(path: str) -> None:
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(DEMO_SETTINGS, fh)


def _price(hour: float, day_offset: int) -> float:
    """Typisk vinterdag i SE3: billig natt, topp morgon och kväll (kr/kWh)."""
    base = 0.55 + 0.1 * day_offset
    morning = 1.6 * math.exp(-((hour - 8.0) ** 2) / 2.2)
    evening = 2.1 * math.exp(-((hour - 18.0) ** 2) / 3.0)
    night_dip = -0.25 * math.exp(-((hour - 3.5) ** 2) / 4.0)
    return round(max(0.08, base + morning + evening + night_dip), 3)


class FakeHA:
    def __init__(self):
        self.scene = "scene.batteri_sjalvforbrukning"
        self.charge_power = 3000.0
        self.start_power = 500.0
        self.soc = 46.0
        self.enable = "on"
        self.ev_amp = 16.0
        self.ev_paused = False
        self.car_soc = 38.0
        self._ev = 0.0
        self._last = datetime.now(timezone.utc)

    def _prices(self):
        now = datetime.now(TZ)
        out = {}
        for off, key in ((0, "raw_today"), (1, "raw_tomorrow")):
            day = (now + timedelta(days=off)).date()
            start = datetime(day.year, day.month, day.day, tzinfo=TZ)
            rows = []
            for q in range(96):
                s = start + timedelta(minutes=15 * q)
                rows.append({"start": s.isoformat(), "end": (s + timedelta(minutes=15)).isoformat(),
                             "value": _price(q / 4, off)})
            out[key] = rows
        return out

    def _sim(self):
        now = datetime.now(timezone.utc)
        if getattr(self, "_cache", None) and (now - self._cache[0]).total_seconds() < 2:
            return self._cache[1]
        dt = (now - self._last).total_seconds()
        self._last = now
        local = now.astimezone(TZ)
        h = local.hour + local.minute / 60
        pv = max(0.0, 900 * math.sin(math.pi * (h - 8.5) / 7)) if 8.5 < h < 15.5 else 0.0
        load = 1400 + 900 * math.exp(-((h - 18) ** 2) / 4) + 600 * math.exp(-((h - 7.5) ** 2) / 1.5)
        load += random.uniform(-150, 150) + 1600 * (int(now.timestamp() / 60) % 11 == 0)
        ev = 0.0 if self.ev_paused or self.car_soc >= 80 else self.ev_amp * 230 * 3
        self.car_soc = min(80.0, self.car_soc + ev * dt / 3600 / 78000 * 100)
        load += ev
        if self.scene.endswith("ladda_fran_nat"):
            batt = -self.charge_power
        elif self.scene.endswith("vila"):
            batt = 0.0
        else:
            need = load - pv
            start = self.start_power if self.scene.endswith("max_battery_discharge") else 0.0
            batt = min(5000.0, need) if self.soc > 10 and need > start else 0.0
        self.soc = min(100.0, max(5.0, self.soc - batt * dt / 3600 / 9600 * 100))
        grid = load - pv - batt
        self._ev = ev
        self._cache = (now, (pv, load, batt, grid))
        return pv, load, batt, grid

    def _st(self, eid, state, unit="", **attrs):
        a = {"friendly_name": attrs.pop("name", eid.split(".")[1].replace("_", " ").capitalize()), **attrs}
        if unit:
            a["unit_of_measurement"] = unit
        return {"entity_id": eid, "state": str(state), "attributes": a}

    def _all(self):
        pv, load, batt, grid = self._sim()
        price_attrs = self._prices()
        now = datetime.now(TZ)
        cur = next((r["value"] for r in price_attrs["raw_today"]
                    if datetime.fromisoformat(r["start"]) <= now < datetime.fromisoformat(r["end"])), 1.0)
        return [
            self._st("sensor.battery_level", round(self.soc, 1), "%", name="Battery level"),
            self._st("sensor.import_power", round(max(grid, 0)), "W", name="Import power"),
            self._st("sensor.export_power", round(max(-grid, 0)), "W", name="Export power"),
            self._st("sensor.meter_active_power", round(-grid), "W", name="Meter active power"),
            self._st("sensor.battery_discharging_power", round(max(batt, 0)), "W", name="Battery discharging power"),
            self._st("sensor.battery_charging_power", round(max(-batt, 0)), "W", name="Battery charging power"),
            self._st("sensor.total_dc_power", round(pv), "W", name="Total DC power"),
            self._st("sensor.load_power", round(load), "W", name="Load power"),
            self._st("sensor.nordpool_kwh_se3_sek_3_10_025", cur, "SEK/kWh", name="Nordpool SE3",
                     tomorrow_valid=True, **price_attrs),
            self._st("sensor.energy_production_tomorrow", 1.8, "kWh", name="Solprognos imorgon"),
            self._st("sensor.solcast_pv_forecast_forecast_today", 2.1, "kWh", name="Solcast Forecast today",
                     estimate=2.1, estimate10=1.2, estimate90=3.4),
            self._st("sensor.solcast_pv_forecast_forecast_tomorrow", 3.6, "kWh", name="Solcast Forecast tomorrow",
                     estimate=3.6, estimate10=1.9, estimate90=6.2),
            self._st("sensor.energy_production_today", 2.4, "kWh", name="Solprognos idag"),
            self._st("scene.batteri_ladda_fran_nat", "2025-11-30T22:00:00", name="Batteri – ladda från nät"),
            self._st("scene.batteri_sjalvforbrukning", "2025-11-30T22:00:00", name="Batteri – självförbrukning"),
            self._st("scene.batteri_vila", "2025-11-30T22:00:00", name="Batteri – vila"),
            self._st("scene.self_consumption_mode_max_battery_discharge", "2025-11-30T22:00:00",
                     name="Self-consumption mode max battery discharge"),
            self._st("number.battery_discharging_start_power", self.start_power, "W",
                     name="Battery discharging start power", min=0, max=1500, step=10),
            self._st("scene.batteri_urladda", "2025-11-30T22:00:00", name="Batteri – urladda"),
            self._st("input_number.set_sg_forced_charge_discharge_power", self.charge_power, "W",
                     name="Forced charge/discharge power", min=0, max=5000, step=10),
            self._st("input_boolean.energistyrning", self.enable, name="Energistyrning på/av"),
            self._st("sensor.goe_123456_nrg_11", round(self._ev), "W", name="go-e Power total"),
            self._st("sensor.goe_123456_amp", round(self._ev / 690, 1) if self._ev else 0, "A", name="go-e Ampere"),
            self._st("number.goe_123456_amp", self.ev_amp, "A", name="go-e Requested current", min=6, max=16, step=1),
            self._st("sensor.goe_123456_car_value", "Charging" if self._ev > 0 else "Complete", name="go-e Car state"),
            self._st("sensor.polestar_2_battery_charge_level", round(self.car_soc), "%", name="Polestar 2 Battery charge level"),
            self._st("select.goe_123456_frc", "1" if self.ev_paused else "0", name="go-e Force state",
                     options=["0", "1", "2"]),
        ]

    async def get_config(self):
        return {"time_zone": "Europe/Stockholm"}

    async def get_states(self):
        return self._all()

    async def get_state(self, entity_id):
        return next((s for s in self._all() if s["entity_id"] == entity_id), None)

    async def call_service(self, domain, service, data, return_response=False):
        eid = data.get("entity_id", "")
        if service == "turn_on" and domain == "scene":
            self.scene = eid
        elif service == "select_option" and eid.startswith("select.goe"):
            self.ev_paused = data["option"] == "1"
        elif service == "set_value" and eid == "number.battery_discharging_start_power":
            self.start_power = float(data["value"])
        elif service == "set_value" and eid.startswith("number.goe"):
            self.ev_amp = float(data["value"])
        elif service == "set_value":
            self.charge_power = float(data["value"])
        elif domain == "input_boolean":
            self.enable = "on" if service == "turn_on" else "off"
        return []

    async def set_state(self, entity_id, state, attributes):
        return None

    async def ws_command(self, payload):
        return None

    async def close(self):
        return None

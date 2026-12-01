"""Integrationstester: Controller mot en simulerad Home Assistant."""
import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

from app import strategy as st
from app.controller import Controller
from app.demo import DEMO_SETTINGS, FakeHA
from app.settings import SettingsStore


class RecordingHA(FakeHA):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def call_service(self, domain, service, data, return_response=False):
        self.calls.append((domain, service, dict(data)))
        return await super().call_service(domain, service, data, return_response)


def make(tmp_path, **overrides):
    path = os.path.join(tmp_path, "settings.json")
    with open(path, "w") as fh:
        json.dump({**DEMO_SETTINGS, **overrides}, fh)
    ha = RecordingHA()
    ctl = Controller(ha, SettingsStore(path), str(tmp_path))
    return ha, ctl


def run(coro):
    return asyncio.run(coro)


def test_dry_run_never_calls_services(tmp_path):
    ha, ctl = make(tmp_path, dry_run=True)
    ctl.enabled = True
    run(ctl.cycle())
    assert ctl.status["ready"] and ctl.status["mode"] in st.MODES
    assert not [c for c in ha.calls if c[1] in ("turn_on", "set_value")]


def test_disabled_never_calls_services(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False)
    run(ctl.cycle())
    assert ha.calls == []
    assert ctl.status["mode"] == st.OFF


def test_enabled_activates_scene_once(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, reassert_min=0)
    ctl.enabled = True

    async def go():
        await ctl.cycle()
        await ctl.cycle()
    run(go())
    scenes = [c for c in ha.calls if c[0] == "scene"]
    assert len(scenes) == 1
    expected = {st.CHARGE: "scene.batteri_ladda_fran_nat",
                st.SELF: "scene.self_consumption_mode_max_battery_discharge",
                st.HOLD: "scene.batteri_vila"}[ctl.applied_mode]
    assert scenes[0][2]["entity_id"] == expected


def test_min_mode_time_blocks_flapping(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, min_mode_time_s=600, peak_shave_enabled=False)
    ctl.enabled = True
    ctl.applied_mode = st.HOLD
    ctl.mode_since = datetime.now(timezone.utc)
    d = st.Decision(st.SELF, "test")
    run(ctl._apply(d, datetime.now(timezone.utc), {}))
    assert ctl.applied_mode == st.HOLD and ctl.pending == st.SELF and ha.calls == []
    # Brådskande (t.ex. elbilen börjar ladda) går direkt
    run(ctl._apply(st.Decision(st.SELF, "brådskande", urgent=True), datetime.now(timezone.utc), {}))
    assert ctl.applied_mode == st.SELF and ha.calls[0][0] == "scene"


def test_charge_power_written_before_scene(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, peak_shave_enabled=False)
    ctl.enabled = True
    state = {"attributes": {"unit_of_measurement": "W", "min": 0, "max": 5000, "step": 10}}
    run(ctl._apply(st.Decision(st.CHARGE, "billigt", charge_w=3217), datetime.now(timezone.utc),
                   {"ent_charge_power": state}))
    assert ha.calls[0][1] == "set_value" and ha.calls[0][2]["value"] == 3220
    assert ha.calls[1][0] == "scene"
    # Liten höjning skrivs inte, sänkning skrivs
    run(ctl._apply(st.Decision(st.CHARGE, "x", charge_w=3300), datetime.now(timezone.utc), {"ent_charge_power": state}))
    assert len(ha.calls) == 2
    run(ctl._apply(st.Decision(st.CHARGE, "x", charge_w=2000), datetime.now(timezone.utc), {"ent_charge_power": state}))
    assert ha.calls[-1][2]["value"] == 2000


def test_kw_number_entity(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False)
    state = {"attributes": {"unit_of_measurement": "kW", "min": 0, "max": 5, "step": 0.1}}
    run(ctl._set_number("number.x", 2550, state))
    assert ha.calls[-1][2]["value"] == 2.6 or ha.calls[-1][2]["value"] == 2.5


def test_disable_activates_disable_scene(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False)
    ctl.enabled = True
    run(ctl.set_enabled(False))
    assert ("scene", "turn_on", {"entity_id": "scene.batteri_sjalvforbrukning"}) in ha.calls
    assert not ctl.enabled


def test_override_expires(tmp_path):
    ha, ctl = make(tmp_path, dry_run=True)
    ctl.enabled = True
    ctl.override = {"mode": st.HOLD, "until": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
    run(ctl.cycle())
    assert ctl.override is None


def test_missing_config_does_nothing(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ent_soc="")
    ctl.enabled = True
    run(ctl.cycle())
    assert not [c for c in ha.calls if c[0] == "scene"]
    assert ctl.status["errors"]


def test_state_persists(tmp_path):
    ha, ctl = make(tmp_path)
    run(ctl.set_enabled(True))
    _, ctl2 = make(tmp_path)
    assert ctl2.enabled


def test_price_source_auto_uses_attributes(tmp_path):
    ha, ctl = make(tmp_path, price_source="auto")
    run(ctl.cycle())
    assert ctl._slots and not ctl._price_error


def test_official_source_falls_back_to_attributes(tmp_path):
    # FakeHA har ingen Nord Pool-tjänst (ws_command ger None) men sensorn har prislista
    ha, ctl = make(tmp_path, price_source="nordpool_official")
    run(ctl.cycle())
    assert ctl._slots and "Automatiskt" in ctl._price_error


def test_auto_without_any_prices_gives_clear_error(tmp_path):
    ha, ctl = make(tmp_path, price_source="auto", ent_price="sensor.load_power")
    run(ctl.cycle())
    assert not ctl._slots and "prislista" in ctl._price_error


# ------------------------------------------------------------------ elbil

def test_ev_current_follows_peak_limit(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ev_enabled=True, peak_limit_day_w=11000, peak_limit_night_w=11000)
    ctl.enabled = True
    run(ctl.cycle())
    amps = [c for c in ha.calls if c[1] == "set_value" and c[2]["entity_id"].startswith("number.goe")]
    assert amps, "laddströmmen ska sättas"
    assert 6 <= amps[-1][2]["value"] <= 16


def test_ev_restored_when_disabled(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ev_enabled=True)
    ctl.enabled = True
    ctl.ev_paused = True
    run(ctl.set_enabled(False))
    assert ("select", "select_option", {"entity_id": "select.goe_123456_frc", "option": "0"}) in ha.calls
    assert any(c[2].get("value") == 16 for c in ha.calls if c[1] == "set_value")


def test_ev_dry_run_never_touches_charger(tmp_path):
    ha, ctl = make(tmp_path, dry_run=True, ev_enabled=True)
    ctl.enabled = True
    run(ctl.cycle())
    assert not [c for c in ha.calls if "goe" in str(c) or "bil_" in str(c)]
    assert ctl.status["ev"]["desired_a"] is not None



def test_ev_pause_via_select(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ev_enabled=True, peak_limit_day_w=3000, peak_limit_night_w=3000)
    ctl.enabled = True
    run(ctl._apply_ev(st.EVDecision(6, True, "test"), {}))
    assert ("select", "select_option", {"entity_id": "select.goe_123456_frc", "option": "1"}) in ha.calls
    run(ctl._apply_ev(st.EVDecision(8, False, "test"), {}))
    assert ("select", "select_option", {"entity_id": "select.goe_123456_frc", "option": "0"}) in ha.calls


def test_ev_pause_via_switch(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ent_ev_control="input_boolean.energistyrning")
    run(ctl._apply_ev(st.EVDecision(6, True, "test"), {}))
    assert ("input_boolean", "turn_off", {"entity_id": "input_boolean.energistyrning"}) in ha.calls


def test_car_shown_without_control(tmp_path):
    ha, ctl = make(tmp_path, ev_enabled=False)
    run(ctl.cycle())
    assert ctl.status["ev"]["enabled"] is False and ctl.status["ev"]["power"] is not None
    assert not [c for c in ha.calls if "goe" in str(c)]


# ------------------------------------------------------------------ toppkapning i växelriktaren

def test_peak_shave_uses_scene_and_sets_start_power_after_scene(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, discharge_start_w=800)
    ctl.enabled = True
    run(ctl._apply(st.Decision(st.SELF, "test"), datetime.now(timezone.utc), {}))
    assert ha.calls[0] == ("scene", "turn_on", {"entity_id": "scene.self_consumption_mode_max_battery_discharge"})
    assert ha.calls[1] == ("number", "set_value", {"entity_id": "number.battery_discharging_start_power", "value": 800.0})
    # Samma läge igen – inget skrivs
    run(ctl._apply(st.Decision(st.SELF, "test"), datetime.now(timezone.utc), {}))
    assert len(ha.calls) == 2


def test_peak_shave_disabled_leaves_start_power_alone(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, peak_shave_enabled=False)
    ctl.enabled = True
    run(ctl._apply(st.Decision(st.SELF, "test"), datetime.now(timezone.utc), {}))
    assert ha.calls == [("scene", "turn_on", {"entity_id": "scene.batteri_sjalvforbrukning"})]


def test_start_power_written_directly_in_other_modes(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, discharge_start_w=700)
    ctl.enabled = True
    run(ctl._apply(st.Decision(st.HOLD, "test"), datetime.now(timezone.utc), {}))
    starts = [c for c in ha.calls if "discharging_start" in str(c)]
    assert len(starts) == 1 and starts[0][2]["value"] == 700.0
    # Ändrad i GUI:t – skrivs nästa cykel utan att scenen aktiveras igen
    ctl.settings.update({"discharge_start_w": 900})
    n = len(ha.calls)
    run(ctl._apply(st.Decision(st.HOLD, "test"), datetime.now(timezone.utc), {}))
    assert ha.calls[n:] == [("number", "set_value", {"entity_id": "number.battery_discharging_start_power", "value": 900.0})]


def test_start_power_written_even_while_mode_change_waits(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, min_mode_time_s=600, discharge_start_w=600)
    ctl.enabled = True
    ctl.applied_mode = st.HOLD
    ctl.mode_since = datetime.now(timezone.utc)
    run(ctl._apply(st.Decision(st.SELF, "test"), datetime.now(timezone.utc), {}))
    assert ctl.pending == st.SELF
    assert [c[2]["value"] for c in ha.calls if "discharging_start" in str(c)] == [600.0]


def test_ev_current_sensor_is_shown_but_never_written(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ev_enabled=True, ent_ev_current="sensor.goe_123456_amp")
    ctl.enabled = True
    run(ctl.cycle())
    assert ctl.status["ev"]["amps"] is not None
    assert not [c for c in ha.calls if c[1] == "set_value" and "goe" in str(c)]
    assert any("number.goe" in w for w in ctl.status["warnings"])


def test_car_charging_holds_battery_without_controlling_charger(tmp_path):
    ha, ctl = make(tmp_path, dry_run=False, ev_enabled=False, ev_hold_battery=True)
    ctl.enabled = True
    ha.car_soc = 40.0
    run(ctl.cycle())
    assert ctl.status["ev"]["charging"] and ctl.status["ev"]["status"] == "Charging"
    assert ctl.decision.mode == st.HOLD and "Elbilen" in ctl.decision.reason
    assert not [c for c in ha.calls if "goe" in str(c)]

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import strategy as st
from app.prices import parse_nordpool_official, parse_price_attributes
from app.settings import DEFAULTS, validate

TZ = ZoneInfo("Europe/Stockholm")


def S(**kw):
    s = dict(DEFAULTS)
    s.update(kw)
    return s


def day_slots(prices, day=datetime(2026, 1, 15, tzinfo=TZ)):
    """Timpriser för en dag (lista med 24 värden)."""
    out = []
    for h, p in enumerate(prices):
        start = (day + timedelta(hours=h)).astimezone(timezone.utc)
        out.append(st.Slot(start, start + timedelta(hours=1), p))
    return out


def at(h, m=0, day=15):
    return datetime(2026, 1, day, h, m, tzinfo=TZ).astimezone(timezone.utc)


# Billig natt, dyr morgon 7-9 och kväll 17-20
WINTER = [0.30, 0.25, 0.20, 0.20, 0.25, 0.40, 0.80, 2.00, 2.20, 1.90, 1.00, 0.90,
          0.85, 0.80, 0.90, 1.10, 1.50, 2.50, 2.80, 2.60, 1.20, 0.80, 0.60, 0.50]


# ------------------------------------------------------------------ plan

def test_classify_relative():
    slots = day_slots(WINTER)
    st.classify(slots, S(expensive_pct=20), TZ)
    avg = sum(WINTER) / 24
    for sl in slots:
        assert (sl.level == "expensive") == (sl.price >= avg * 1.2)


def test_plan_charges_cheapest_before_morning_peak():
    s = S(battery_capacity_kwh=10, target_soc=100, charge_power_night_w=5000, peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(0, 30), soc=20, target=100, s=s, tz=TZ)
    charge_hours = [i for i, x in enumerate(plan.slots) if x.action == st.CHARGE]
    # Behov 8 kWh, 5 kW * ~0.95 => två billigaste timmar före kl 7 (02 och 03)
    assert 2 in charge_hours and 3 in charge_hours
    assert all(h < 7 for h in charge_hours if h < 10)
    assert plan.blocks[0].start == 7
    assert plan.blocks[0].filled


def test_plan_respects_spread():
    flat = [1.0] * 24
    flat[18] = 1.25  # Bara lite dyrare – inte värt med 90 % verkningsgrad + 0.3 marginal
    s = S(expensive_pct=20, min_spread=0.3, peak_enabled=False)
    plan = st.build_plan(day_slots(flat), at(1), soc=20, target=100, s=s, tz=TZ)
    assert plan.blocks, "kl 18 ska räknas som dyr"
    assert not any(x.action == st.CHARGE for x in plan.slots)


def test_no_grid_charge_when_disabled():
    s = S(grid_charge_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(1), soc=20, target=100, s=s, tz=TZ)
    assert not any(x.action == st.CHARGE for x in plan.slots)


def test_planned_charge_power_respects_peak_limit():
    # Gräns 2000 W, husets uppskattning 1500 + marginal 300 => bara 200 W kvar < min 500 => ingen laddning
    s = S(peak_enabled=True, peak_limit_night_w=2000, peak_limit_day_w=2000, est_load_w=1500)
    plan = st.build_plan(day_slots(WINTER), at(1), soc=20, target=100, s=s, tz=TZ)
    assert not any(x.action == st.CHARGE for x in plan.slots)


def test_hold_before_expensive():
    s = S(hold_for_expensive=True, peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(11), soc=100, target=100, s=s, tz=TZ)
    assert plan.slots[11].action == st.HOLD
    assert plan.slots[18].action == st.SELF
    assert plan.slots[22].action == st.SELF  # efter sista dyra perioden


def test_no_price_data():
    plan = st.build_plan([], at(1), soc=50, target=100, s=S(), tz=TZ)
    assert plan.cur is None
    d = st.decide(at(1), plan, st.Live(soc=50, grid_w=500, battery_w=0), S(peak_enabled=False), TZ)
    assert d.mode == st.SELF


# ------------------------------------------------------------------ beslut

def live(soc=50, grid=1000, batt=0, pv=0, load=None):
    return st.Live(soc=soc, grid_w=grid, battery_w=batt, pv_w=pv, load_w=load)


def test_decide_charge_in_cheap_slot():
    s = S(peak_enabled=False, charge_power_night_w=4000)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    d = st.decide(at(2, 10), plan, live(soc=20, grid=800), s, TZ)
    assert d.mode == st.CHARGE and d.charge_w == 4000


def test_charge_power_limited_by_peak():
    s = S(peak_enabled=True, peak_limit_night_w=6000, charge_power_night_w=5000, charge_margin_w=300, est_load_w=500)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    assert plan.current.action == st.CHARGE
    # Huset drar 2500 W (net): 6000-2500-300 = 3200 W
    d = st.decide(at(2, 10), plan, live(soc=20, grid=2500, batt=0), s, TZ)
    assert d.mode == st.CHARGE and d.charge_w == 3200
    # Medan batteriet laddar 3200 W visar nätet 5700 – net är fortfarande 2500
    d = st.decide(at(2, 10), plan, live(soc=20, grid=5700, batt=-3200), s, TZ)
    assert d.charge_w == 3200


def test_charge_paused_when_house_near_limit():
    s = S(peak_enabled=True, peak_limit_night_w=6000, est_load_w=500)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    d = st.decide(at(2, 10), plan, live(soc=20, grid=5500), s, TZ)
    assert d.mode == st.HOLD and d.urgent


def test_charge_blocked_without_grid_sensor():
    s = S(peak_enabled=True, peak_limit_night_w=8000, est_load_w=500)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    d = st.decide(at(2, 10), plan, st.Live(soc=20), s, TZ)
    assert d.mode != st.CHARGE


def test_stop_charging_at_target():
    s = S(peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    plan.target_soc = 80
    d = st.decide(at(2, 10), plan, live(soc=80), s, TZ)
    assert d.mode != st.CHARGE


def test_expensive_uses_battery_but_respects_reserve():
    s = S(peak_enabled=False, reserve_soc=25)
    plan = st.build_plan(day_slots(WINTER), at(18, 5), soc=60, target=100, s=s, tz=TZ)
    assert st.decide(at(18, 5), plan, live(soc=60), s, TZ).mode == st.SELF
    assert st.decide(at(18, 5), plan, live(soc=25), s, TZ).mode == st.HOLD


def test_override_wins():
    s = S(peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(18), soc=60, target=100, s=s, tz=TZ)
    d = st.decide(at(18), plan, live(soc=60), s, TZ, override=st.HOLD)
    assert d.mode == st.HOLD and d.urgent


def test_fallback_when_scene_missing():
    s = S(peak_enabled=False, hold_for_expensive=True)
    avail = {st.SELF, st.CHARGE}
    plan = st.build_plan(day_slots(WINTER), at(11), soc=100, target=100, s=s, tz=TZ)
    d = st.decide(at(11), plan, live(soc=100), s, TZ, available=avail)
    assert d.mode == st.SELF
    d = st.decide(at(11), plan, live(soc=10), s, TZ, available={st.SELF})
    assert d.mode == st.SELF


def test_idle_uses_surplus_energy():
    # 10 kWh batteri på 100 %, nästa dyra period 17-20 (3 h * 1.5 kW = 4.5 kWh) – överskott finns
    s = S(peak_enabled=False, battery_capacity_kwh=10, reserve_soc=25, est_load_w=1500)
    plan = st.build_plan(day_slots(WINTER), at(11), soc=100, target=100, s=s, tz=TZ)
    assert st.decide(at(11), plan, live(soc=100), s, TZ).mode == st.SELF
    # 60 %: användbart 3.5 kWh < behov 4.5 – håll
    assert st.decide(at(11), plan, live(soc=60), s, TZ).mode == st.HOLD


def test_pv_surplus_never_holds():
    s = S(peak_enabled=False, grid_charge_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(11), soc=60, target=100, s=s, tz=TZ)
    assert st.decide(at(11), plan, live(soc=60), s, TZ).mode == st.HOLD
    d = st.decide(at(11), plan, live(soc=60, pv=3000, load=800), s, TZ)
    assert d.mode == st.SELF


def test_large_pv_surplus_replaces_grid_charge():
    s = S(peak_enabled=False, charge_power_day_w=2000)
    plan = st.build_plan(day_slots(WINTER), at(11), soc=40, target=100, s=s, tz=TZ)
    assert plan.current.action == st.CHARGE
    assert st.decide(at(11), plan, live(soc=40, pv=3500, load=800), s, TZ).mode == st.SELF
    assert st.decide(at(11), plan, live(soc=40, pv=1500, load=800), s, TZ).mode == st.CHARGE


def test_soc_missing_returns_none():
    plan = st.build_plan(day_slots(WINTER), at(11), soc=None, target=100, s=S(), tz=TZ)
    assert st.decide(at(11), plan, st.Live(), S(), TZ) is None


def test_solar_target():
    s = S(solar_enabled=True, solar_threshold_kwh=10, solar_target_soc=40, target_soc=100)
    local = datetime(2026, 5, 1, 22, tzinfo=TZ)
    assert st.effective_target(s, local, None, 25)[0] == 40
    assert st.effective_target(s, local, None, 5)[0] == 100
    morning = datetime(2026, 5, 1, 3, tzinfo=TZ)
    assert st.effective_target(s, morning, 30, 0)[0] == 40


def test_day_night_window():
    s = S(day_start="06:00", day_end="22:00", weekend_as_night=True)
    assert st.is_day(datetime(2026, 1, 15, 12, tzinfo=TZ), s)          # torsdag
    assert not st.is_day(datetime(2026, 1, 15, 23, tzinfo=TZ), s)
    assert not st.is_day(datetime(2026, 1, 17, 12, tzinfo=TZ), s)      # lördag
    s2 = S(day_start="22:00", day_end="06:00")
    assert st.is_day(datetime(2026, 1, 15, 23, tzinfo=TZ), s2)


# ------------------------------------------------------------------ effekttoppar

def test_peak_tracker_hour_average():
    tr = st.PeakTracker()
    t = datetime(2026, 1, 15, 10, 0, tzinfo=TZ)
    for i in range(0, 3601, 10):
        tr.add(t + timedelta(seconds=i), 3000, 60)
    tr.add(t + timedelta(hours=1, seconds=10), 3000, 60)
    assert abs(tr.days["2026-01-15"] - 3000) < 30
    # Prognos: halva timmen gått med 2 kW, resten 6 kW => 4 kW
    tr2 = st.PeakTracker()
    for i in range(0, 1801, 10):
        tr2.add(t + timedelta(seconds=i), 2000, 60)
    proj = tr2.projected_w(t + timedelta(seconds=1800), 60, 6000)
    assert abs(proj - 4000) < 30


# ------------------------------------------------------------------ priser

def test_parse_nordpool_hacs():
    base = datetime(2026, 1, 15, tzinfo=TZ)
    raw = [{"start": (base + timedelta(minutes=15 * i)).isoformat(),
            "end": (base + timedelta(minutes=15 * (i + 1))).isoformat(), "value": i / 100} for i in range(96)]
    raw_tm = [{"start": (base + timedelta(days=1, hours=i)).isoformat(),
               "end": (base + timedelta(days=1, hours=i + 1)).isoformat(), "value": None} for i in range(24)]
    slots = parse_price_attributes({"raw_today": raw, "raw_tomorrow": raw_tm, "tomorrow_valid": False}, at(12), TZ)
    assert len(slots) == 96
    assert slots[0].start == base.astimezone(timezone.utc)
    assert slots[5].price == 0.05


def test_parse_number_list_dst():
    # 2026-03-29 har 23 timmar i Sverige
    slots = parse_price_attributes({"today": list(range(23))}, datetime(2026, 3, 29, 12, tzinfo=TZ), TZ)
    assert len(slots) == 23
    assert all(abs(s.hours - 1) < 1e-9 for s in slots)


def test_parse_entsoe():
    attrs = {"prices_today": [{"time": "2026-01-15 00:00:00+01:00", "price": 0.5},
                              {"time": "2026-01-15 01:00:00+01:00", "price": 0.6}]}
    slots = parse_price_attributes(attrs, at(0), TZ)
    assert len(slots) == 2 and slots[1].hours == 1


def test_parse_nordpool_official():
    resp = {"changed_states": [], "service_response": {"SE3": [
        {"start": "2026-01-14T23:00:00+00:00", "end": "2026-01-14T23:15:00+00:00", "price": 512.3}]}}
    slots = parse_nordpool_official(resp)
    assert len(slots) == 1 and abs(slots[0].price - 0.5123) < 1e-9


# ------------------------------------------------------------------ inställningar

def test_validate():
    v, e = validate({"peak_limit_day_w": "6000", "dry_run": False, "day_start": "07:30"})
    assert not e and v["peak_limit_day_w"] == 6000 and v["day_start"] == "07:30"
    _, e = validate({"peak_limit_day_w": "abc"})
    assert "peak_limit_day_w" in e
    _, e = validate({"scene_charge": "sensor.foo"})
    assert "scene_charge" in e
    _, e = validate({"min_soc": 50, "reserve_soc": 20})
    assert "reserve_soc" in e
    _, e = validate({"day_start": "25:00"})
    assert "day_start" in e
    v, e = validate({"min_spread": "0,25"})
    assert not e and v["min_spread"] == 0.25


def test_plan_uses_battery_when_cheaper_charge_follows():
    # Kl 21 (0,80) – billig laddning i natt (0,20) före morgonens topp => använd batteriet nu
    s = S(peak_enabled=False, hold_for_expensive=True)
    two_days = day_slots(WINTER) + day_slots(WINTER, datetime(2026, 1, 16, tzinfo=TZ))
    plan = st.build_plan(two_days, at(21), soc=60, target=100, s=s, tz=TZ)
    assert plan.slots[21].action == st.SELF
    assert any(x.action == st.CHARGE for x in plan.slots[24:31])
    d = st.decide(at(21), plan, live(soc=60), s, TZ)
    assert d.mode == st.SELF and "billigare" in d.reason


# ------------------------------------------------------------------ solprognos
from app.forecast import read_forecast  # noqa: E402


def test_solcast_scenarios():
    state = {"state": "3.6", "attributes": {"unit_of_measurement": "kWh", "estimate": 3.6,
                                            "estimate10": 1.9, "estimate90": 6.2}}
    assert read_forecast(state, "solcast", "estimate") == 3.6
    assert read_forecast(state, "solcast", "estimate10") == 1.9
    assert read_forecast(state, "solcast", "estimate90") == 6.2


def test_solcast_detailed_forecast_fallback():
    detailed = [{"period_start": f"2026-05-02T{h:02d}:{m:02d}:00+02:00", "pv_estimate": 2.0, "pv_estimate10": 1.0}
                for h in range(10, 12) for m in (0, 30)]
    state = {"state": "4", "attributes": {"detailedForecast": detailed}}
    assert read_forecast(state, "solcast", "estimate10") == 2.0   # 4 perioder * 1 kW * 0,5 h
    assert read_forecast(state, "solcast", "estimate") == 4.0


def test_forecast_plain_and_units():
    assert read_forecast({"state": "5400", "attributes": {"unit_of_measurement": "Wh"}}, "forecast_solar") == 5.4
    assert read_forecast({"state": "unavailable", "attributes": {}}, "solcast") is None
    assert read_forecast(None, "custom") is None



# ------------------------------------------------------------------ elbil

def EV(**kw):
    base = dict(ev_enabled=True, ev_phases="3", ev_voltage=230, ev_min_current=6, ev_max_current=16,
                ev_priority="car", ev_hold_battery=True, charge_margin_w=300)
    base.update(kw)
    return S(**base)


def test_ev_amps_limited_by_peak():
    s = EV(peak_enabled=True, peak_limit_day_w=11000)
    # Hus 2000 W + bil 11000 W => tillgängligt för bil: 11000-2000-300 = 8700 W = 12 A (690 W/A)
    d = st.ev_decide(datetime(2026, 1, 15, 12, tzinfo=TZ), st.Live(load_w=13000, pv_w=0, ev_w=11000), s, None)
    assert d.current_a == 12 and not d.paused


def test_ev_full_and_pause():
    s = EV(peak_enabled=True, peak_limit_day_w=20000)
    assert st.ev_decide(datetime(2026, 1, 15, 12, tzinfo=TZ), st.Live(load_w=2000, ev_w=0), s, None).current_a == 16
    s = EV(peak_enabled=True, peak_limit_day_w=5000)
    d = st.ev_decide(datetime(2026, 1, 15, 12, tzinfo=TZ), st.Live(load_w=5500, ev_w=4140), s, None)
    assert d.paused  # 5000-1360-300 = 3340 W < 6 A (4140 W)


def test_ev_resume_hysteresis():
    s = EV(peak_enabled=True, peak_limit_day_w=5000)
    t = datetime(2026, 1, 15, 12, tzinfo=TZ)
    # 5000-300-500 = 4200 W = 6 A – räcker för att fortsätta, men inte för att starta om efter paus
    assert not st.ev_decide(t, st.Live(load_w=500, ev_w=0), s, None).paused
    assert st.ev_decide(t, st.Live(load_w=500, ev_w=0), s, None, was_paused=True).paused


def test_ev_battery_priority():
    s = EV(peak_enabled=True, peak_limit_night_w=11000, ev_priority="battery")
    batt = st.Decision(st.CHARGE, "x", charge_w=3000)
    d = st.ev_decide(datetime(2026, 1, 15, 2, tzinfo=TZ), st.Live(load_w=1000, ev_w=0), s, batt)
    # 11000-1000-300-3000 = 6700 W => 9 A
    assert d.current_a == 9


def test_ev_no_limit_full_current():
    s = EV(peak_enabled=False)
    assert st.ev_decide(datetime(2026, 1, 15, 12, tzinfo=TZ), st.Live(load_w=9000), s, None).current_a == 16


def test_battery_held_while_car_charges():
    s = EV(peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(18, 5), soc=80, target=100, s=s, tz=TZ)
    d = st.decide(at(18, 5), plan, st.Live(soc=80, grid_w=12000, battery_w=0, load_w=12000, pv_w=0, ev_w=11000),
                  s, TZ)
    assert d.mode == st.HOLD and "Elbilen" in d.reason
    d = st.decide(at(18, 5), plan, st.Live(soc=80, load_w=1500, pv_w=0, ev_w=0), s, TZ)
    assert d.mode == st.SELF


def test_battery_priority_ignores_car_for_battery_charging():
    s = EV(peak_enabled=True, peak_limit_night_w=11000, ev_priority="battery", charge_power_night_w=5000)
    plan = st.build_plan(day_slots(WINTER), at(2, 10), soc=20, target=100, s=s, tz=TZ)
    live_ = st.Live(soc=20, load_w=12000, pv_w=0, ev_w=11000)  # hus 1000 W
    d = st.decide(at(2, 10), plan, live_, s, TZ)
    assert d.mode == st.CHARGE and d.charge_w == 5000
    s["ev_priority"] = "car"
    assert st.decide(at(2, 10), plan, live_, s, TZ).mode == st.HOLD  # bilen tar utrymmet


def test_guess_goe_frc_options():
    from app.settings import guess_ev_options
    assert guess_ev_options("select.goe_012345_frc", ["0", "1", "2"]) == {"ev_pause_option": "1", "ev_resume_option": "0"}
    assert guess_ev_options("select.x", ["Neutral", "Off", "On"]) == {"ev_pause_option": "Off", "ev_resume_option": "Neutral"}


def test_ev_status_detects_charging_without_power():
    assert st.Live(ev_status="Charging").ev_charging
    assert not st.Live(ev_status="Complete", ev_w=0).ev_charging
    assert st.Live(ev_status="Idle", ev_w=3000).ev_charging  # effekten räcker som bevis


def test_ev_hold_works_when_charger_not_controlled():
    s = S(ev_enabled=False, ev_hold_battery=True, peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(18, 5), soc=80, target=100, s=s, tz=TZ)
    d = st.decide(at(18, 5), plan, st.Live(soc=80, load_w=12000, pv_w=0, ev_w=11000, ev_status="Charging"), s, TZ)
    assert d.mode == st.HOLD and d.urgent
    s["ev_hold_battery"] = False
    d = st.decide(at(18, 5), plan, st.Live(soc=80, load_w=12000, pv_w=0, ev_w=11000, ev_status="Charging"), s, TZ)
    assert d.mode == st.SELF


def test_project_soc_follows_plan():
    s = S(peak_enabled=False, battery_capacity_kwh=10, reserve_soc=25, est_load_w=1000,
          charge_power_night_w=5000, round_trip_eff=100)
    plan = st.build_plan(day_slots(WINTER), at(0), soc=30, target=100, s=s, tz=TZ)
    proj = st.project_soc(plan, at(0), 30, s, TZ)
    assert proj[plan.cur] >= 25
    charged = [k for k in proj if plan.slots[k].action == st.CHARGE]
    assert charged and max(proj.values()) <= 100
    for k in proj:  # aldrig under reserven av självförbrukning
        assert proj[k] >= 25 - 1e-9
    held = [k for k in proj if plan.slots[k].action == st.HOLD and k - 1 in proj]
    assert all(proj[k] == proj[k - 1] for k in held)
    assert st.project_soc(plan, at(0), None, s, TZ) == {}


# ------------------------------------------------------------------ effekttariff (Dala Energi)

def test_swedish_holidays_2026():
    h = st.swedish_holidays(2026)
    from datetime import date
    for d in [(1, 1), (1, 6), (4, 3), (4, 5), (4, 6), (5, 1), (5, 14), (5, 24), (6, 6), (6, 20), (10, 31), (12, 25), (12, 26)]:
        assert date(2026, *d) in h, d
    assert date(2026, 6, 19) not in h  # midsommarafton är ingen röd dag


def test_highload_and_season():
    s = S()  # standard = Dala: vardagar 07–19, röda dagar låglast, högsäsong nov–mar
    jan = lambda d, h: datetime(2026, 1, d, h, tzinfo=TZ)
    assert st.is_highload(jan(15, 7), s) and st.is_day(jan(15, 7), s)
    assert not st.is_highload(jan(15, 19), s)
    assert not st.is_highload(jan(17, 12), s)  # lördag
    assert not st.is_highload(jan(6, 12), s)   # trettondagen
    may = datetime(2026, 5, 12, 12, tzinfo=TZ)
    assert st.is_highload(may, s) and not st.is_day(may, s)  # höglast men inte högsäsong
    assert st.tariff_price("high", jan(15, 12), s) == 105 and st.tariff_price("high", may, s) == 35
    assert st.is_day(may, S(high_season_only=False))


def test_month_tariff_top3_per_category():
    s = S()
    tr = st.PeakTracker({"cats": {"2026-01-12": {"high": 6000, "low": 9000}, "2026-01-13": {"high": 4000},
                                  "2026-01-14": {"high": 5000, "low": 3000}, "2026-01-15": {"high": 1000},
                                  "2025-12-30": {"high": 20000}}})
    m = tr.month_tariff(datetime(2026, 1, 20, 12, tzinfo=TZ), s)
    assert m["high"]["avg_w"] == 5000 and m["high"]["cost_kr"] == 525   # (6+5+4)/3 kW × 105
    assert m["low"]["avg_w"] == 6000 and m["low"]["cost_kr"] == 210     # (9+3)/2 kW × 35
    assert m["total_kr"] == 735


def test_tracker_records_category():
    tr = st.PeakTracker()
    t = datetime(2026, 1, 15, 10, 0, tzinfo=TZ)
    for i in range(0, 3601, 10):
        tr.add(t + timedelta(seconds=i), 4000, 60, "high")
    tr.add(t + timedelta(hours=1, seconds=10), 0, 60, "low")
    assert abs(tr.cats["2026-01-15"]["high"] - 4000) < 50


def test_plan_notes_explain_missing_charge():
    s = S(peak_enabled=False)
    plan = st.build_plan(day_slots(WINTER), at(0), soc=30, target=100, s=s, tz=TZ, can_charge=False)
    assert any("Ladda från nät" in n for n in plan.notes)
    plan = st.build_plan(day_slots(WINTER), at(0), soc=30, target=100, s=S(peak_enabled=False, min_spread=5), tz=TZ)
    assert any("inte billigare" in n for n in plan.notes)
    plan = st.build_plan(day_slots(WINTER), at(0), soc=30, target=100,
                         s=S(peak_enabled=False, price_mode="absolute", expensive_abs=0.1), tz=TZ)
    assert any("Alla kommande perioder" in n for n in plan.notes)
    plan = st.build_plan(day_slots(WINTER), at(0), soc=30, target=100, s=S(peak_enabled=False), tz=TZ)
    assert any(n.startswith("Laddar ca") for n in plan.notes)

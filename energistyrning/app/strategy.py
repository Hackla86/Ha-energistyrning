"""Beslutslogik – helt fri från Home Assistant-anrop så att allt kan enhetstestas.

Flöde varje cykel:
  1. build_plan()  – klassar prisperioder (dyr/normal/billig) och väljer
                     de billigaste perioderna före varje dyr period för laddning.
  2. decide()      – väljer läge för just nu utifrån plan, live-värden
                     och ev. manuellt läge.

Effekttoppar kapas av växelriktaren själv i självförbrukningsläget (startgräns för
urladdning), så här finns ingen egen toppdetektering.

Prioritet i decide(): manuellt läge > elbilsregeln > prisplan.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from functools import lru_cache

CHARGE = "charge"
SELF = "self_consumption"
HOLD = "hold"
DISCHARGE = "discharge"
OFF = "off"
MODES = (CHARGE, SELF, HOLD, DISCHARGE)

MODE_LABELS = {
    CHARGE: "Laddar från nät",
    SELF: "Självförbrukning",
    HOLD: "Håller batteriet",
    DISCHARGE: "Urladdning",
    OFF: "Inaktiv",
}

PV_SURPLUS_W = 200  # Solöverskott som räknas som "solen laddar batteriet"
EV_CHARGING_W = 500  # Laddaren räknas som aktiv över denna effekt


@dataclass
class Slot:
    start: datetime  # UTC
    end: datetime    # UTC
    price: float
    level: str = "normal"   # normal | expensive | cheap
    action: str = ""        # planerat läge, tomt för passerade perioder

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / 3600


@dataclass
class Block:
    """En sammanhängande dyr period."""
    start: int
    end: int  # exklusiv
    avg_price: float
    need_kwh: float = 0.0       # energi som behövs i batteriet inför perioden
    planned_kwh: float = 0.0    # energi som planerad laddning ger
    filled: bool = True         # räcker planerad laddning?


@dataclass
class Plan:
    slots: list[Slot]
    cur: int | None
    blocks: list[Block] = field(default_factory=list)
    target_soc: float = 100.0
    notes: list[str] = field(default_factory=list)  # varför nätladdning planeras eller inte

    @property
    def current(self) -> Slot | None:
        return self.slots[self.cur] if self.cur is not None else None

    def next_block(self) -> Block | None:
        if self.cur is None:
            return None
        return next((b for b in self.blocks if b.start > self.cur), None)


@dataclass
class Live:
    soc: float | None = None
    grid_w: float | None = None      # + = köp från nät
    battery_w: float | None = None   # + = urladdning
    pv_w: float | None = None
    load_w: float | None = None      # hela husets förbrukning, inklusive elbilen
    ev_w: float | None = None        # elbilsladdarens effekt (ingår i load_w)
    ev_status: str | None = None     # laddboxens bilstatus, t.ex. go-e car_value "Charging"

    @property
    def net_demand(self) -> float | None:
        """Husets behov minus sol, oberoende av vad batteriet gör (= vad nätet skulle leverera utan batteri)."""
        if self.load_w is not None:
            return self.load_w - (self.pv_w or 0.0)
        if self.grid_w is not None and self.battery_w is not None:
            return self.grid_w + self.battery_w
        return None

    @property
    def ev_charging(self) -> bool:
        if self.ev_status is not None and "charging" in self.ev_status.strip().lower().replace(" ", ""):
            return True
        return self.ev_w is not None and self.ev_w > EV_CHARGING_W

    @property
    def pv_surplus(self) -> bool:
        return (self.pv_w is not None and self.load_w is not None
                and self.pv_w - self.load_w > PV_SURPLUS_W)


@dataclass
class Decision:
    mode: str
    reason: str
    charge_w: int | None = None
    discharge_w: int | None = None
    urgent: bool = False   # Får byta läge direkt (förbi minsta tid mellan byten)
    peak: bool = False


# ---------------------------------------------------------------- hjälpfunktioner

def parse_hhmm(value: str) -> time:
    h, m = str(value).split(":")
    return time(int(h), int(m))


def in_window(t: time, start: time, end: time) -> bool:
    if start == end:
        return True
    if start < end:
        return start <= t < end
    return t >= start or t < end


def _easter(year: int) -> date:
    """Påskdagen (gregoriansk, anonym algoritm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


@lru_cache(maxsize=16)
def swedish_holidays(year: int) -> frozenset:
    """Svenska röda dagar (allmänna helgdagar)."""
    e = _easter(year)
    midsummer = next(date(year, 6, d) for d in range(20, 27) if date(year, 6, d).weekday() == 5)
    all_saints = next(d for d in (date(year, 10, 31) + timedelta(days=i) for i in range(7)) if d.weekday() == 5)
    return frozenset({
        date(year, 1, 1), date(year, 1, 6),
        e - timedelta(days=2), e, e + timedelta(days=1),     # långfredag, påskdagen, annandag påsk
        date(year, 5, 1), e + timedelta(days=39),             # första maj, Kristi himmelsfärd
        e + timedelta(days=49), date(year, 6, 6),             # pingstdagen, nationaldagen
        midsummer, all_saints, date(year, 12, 25), date(year, 12, 26),
    })


def is_highload(local_dt: datetime, s: dict) -> bool:
    """Höglasttid enligt nätbolaget (oavsett säsong): t.ex. vardagar 07–19, ej röda dagar."""
    if s["weekend_as_night"] and local_dt.weekday() >= 5:
        return False
    if s["holidays_as_night"] and local_dt.date() in swedish_holidays(local_dt.year):
        return False
    return in_window(local_dt.time(), parse_hhmm(s["day_start"]), parse_hhmm(s["day_end"]))


def is_high_season(local_dt: datetime, s: dict) -> bool:
    if not s["high_season_only"]:
        return True
    return local_dt.month >= int(s["high_season_start"]) or local_dt.month <= int(s["high_season_end"])


def is_day(local_dt: datetime, s: dict) -> bool:
    """'Dagtid' = när den dyra effektgränsen gäller: höglast under högsäsong."""
    return is_highload(local_dt, s) and is_high_season(local_dt, s)


def tariff_price(category: str, local_dt: datetime, s: dict) -> float:
    """kr/kW för en effekttopp i kategorin 'high' eller 'low' den månaden."""
    if category == "high":
        return float(s["tariff_high_kr_kw"] if is_high_season(local_dt, s) else s["tariff_high_summer_kr_kw"])
    return float(s["tariff_low_kr_kw"])


def charge_power_at(local_dt: datetime, s: dict) -> float:
    return float(s["charge_power_day_w"] if is_day(local_dt, s) else s["charge_power_night_w"])


def peak_limit_at(local_dt: datetime, s: dict) -> float:
    if not s["peak_enabled"]:
        return 0.0
    return float(s["peak_limit_day_w"] if is_day(local_dt, s) else s["peak_limit_night_w"])


def effective_target(s: dict, local_now: datetime, solar_today: float | None,
                     solar_tomorrow: float | None) -> tuple[float, str]:
    """Laddmål – sänks om en solig dag väntas."""
    target = float(s["target_soc"])
    if not s["solar_enabled"]:
        return target, ""
    # Efter lunch laddar vi inför morgondagen, före lunch gäller dagens prognos.
    forecast = solar_tomorrow if local_now.hour >= 12 else solar_today
    if forecast is not None and forecast >= s["solar_threshold_kwh"]:
        lowered = min(target, float(s["solar_target_soc"]))
        return lowered, f"Solig dag väntas ({forecast:.1f} kWh) – laddar bara till {lowered:.0f} %".replace(".", ",")
    return target, ""


def classify(slots: list[Slot], s: dict, tz: tzinfo) -> None:
    by_day: dict = {}
    for sl in slots:
        by_day.setdefault(sl.start.astimezone(tz).date(), []).append(sl.price)
    avg = {d: sum(p) / len(p) for d, p in by_day.items()}
    for sl in slots:
        if s["price_mode"] == "absolute":
            threshold = float(s["expensive_abs"])
        else:
            a = avg[sl.start.astimezone(tz).date()]
            threshold = a + abs(a) * float(s["expensive_pct"]) / 100.0
        sl.level = "expensive" if sl.price >= threshold else "normal"
        if (sl.level != "expensive" and s["always_charge_enabled"]
                and sl.price <= s["always_charge_below"]):
            sl.level = "cheap"


def price_threshold_info(slots: list[Slot], s: dict, tz: tzinfo, day) -> dict:
    prices = [sl.price for sl in slots if sl.start.astimezone(tz).date() == day]
    if not prices:
        return {}
    a = sum(prices) / len(prices)
    thr = float(s["expensive_abs"]) if s["price_mode"] == "absolute" else a + abs(a) * s["expensive_pct"] / 100
    return {"avg": a, "expensive_from": thr, "min": min(prices), "max": max(prices)}


# ---------------------------------------------------------------- planering

def build_plan(slots: list[Slot], now: datetime, soc: float | None, target: float,
               s: dict, tz: tzinfo, can_charge: bool = True) -> Plan:
    slots = [Slot(x.start, x.end, x.price) for x in sorted(slots, key=lambda x: x.start)]
    cur = next((i for i, x in enumerate(slots) if x.start <= now < x.end), None)
    plan = Plan(slots, cur, target_soc=target)
    if cur is None:
        return plan
    classify(slots, s, tz)

    # Sammanhängande dyra perioder framåt
    i = cur
    while i < len(slots):
        if slots[i].level == "expensive":
            j = i + 1
            while j < len(slots) and slots[j].level == "expensive" and slots[j].start == slots[j - 1].end:
                j += 1
            avg = sum(x.price for x in slots[i:j]) / (j - i)
            plan.blocks.append(Block(i, j, avg))
            i = j
        else:
            i += 1

    for k in range(cur, len(slots)):
        slots[k].action = SELF

    cap = float(s["battery_capacity_kwh"])
    rte = max(0.5, float(s["round_trip_eff"]) / 100.0)
    charge_eff = math.sqrt(rte)
    reserve = float(s["reserve_soc"])
    allow_grid = can_charge and s["grid_charge_enabled"]
    soc_est = float(soc) if soc is not None else reserve
    window_start = cur
    notes = plan.notes
    if not can_charge:
        notes.append("Ingen scen för 'Ladda från nät' är vald under Enheter → Styrning – nätladdning planeras aldrig.")
    elif not s["grid_charge_enabled"]:
        notes.append("'Tillåt laddning från nät' är avstängt under Strategi → Laddning.")
    if not plan.blocks:
        notes.append("Ingen dyr period framåt med nuvarande gräns för 'dyrt' – då finns inget att ladda inför.")
    elif plan.blocks[0].start == cur and plan.blocks[0].end == len(slots):
        notes.append("Alla kommande perioder räknas som dyra – det finns ingen billigare tid att ladda i. "
                     "Höj gränsen för 'dyrt' under Strategi → Elpris.")

    for bi, block in enumerate(plan.blocks):
        need = max(0.0, target - soc_est) / 100.0 * cap
        block.need_kwh = need
        got = 0.0
        when = f"kl {_hhmm(slots[block.start].start, tz)}"
        if slots[block.start].start.astimezone(tz).date() != now.astimezone(tz).date():
            when = "imorgon " + when
        why = ""
        if allow_grid and need <= 0.005 * cap:
            why = f"Batteriet beräknas vara fullt nog ({soc_est:.0f} %) inför dyr period {when}."
        elif allow_grid:
            candidates = sorted(range(window_start, block.start), key=lambda k: (slots[k].price, slots[k].start))
            if not candidates and block.start > cur:
                why = f"Ingen billigare tid före dyr period {when} att ladda i."
            limited = 0
            for k in candidates:
                sl = slots[k]
                if sl.price / rte + float(s["min_spread"]) > block.avg_price:
                    if got == 0 and not limited:
                        why = (f"Inför dyr period {when} (snitt {_fmt(block.avg_price)}): billigaste tid före kostar "
                               f"{_fmt(sl.price)}, med verkningsgrad och minsta prisskillnad {_fmt(sl.price / rte + float(s['min_spread']))} "
                               f"– inte billigare. Sänk 'Minsta prisskillnad' eller höj verkningsgraden om det borde löna sig.")
                    break  # sorterat på pris – resten är dyrare
                local = sl.start.astimezone(tz)
                power = charge_power_at(local, s)
                limit = peak_limit_at(local, s)
                if limit > 0:
                    power = min(power, limit - float(s["est_load_w"]) - float(s["charge_margin_w"]))
                if power < float(s["min_charge_power_w"]) or power <= 0:
                    limited += 1
                    if got == 0:
                        why = (f"Inför dyr period {when}: effektgränsen minus uppskattad förbrukning och marginal lämnar "
                               f"under {s['min_charge_power_w']} W för laddning.")
                    continue
                hours = (sl.end - max(sl.start, now)).total_seconds() / 3600
                sl.action = CHARGE
                got += power / 1000.0 * hours * charge_eff
                if got >= need:
                    break
        block.planned_kwh = got
        block.filled = got + 1e-9 >= need or need <= 0.005 * cap
        if got > 0:
            why = f"Laddar ca {got:.1f} kWh".replace(".", ",") + f" från nät inför dyr period {when}."
        if why and bi < 4:
            notes.append(why)
        soc_est = max(soc_est, min(target, soc_est + got / cap * 100.0))

        block_hours = sum(x.hours for x in slots[block.start:block.end])
        used_pct = float(s["est_load_w"]) / 1000.0 * block_hours / cap * 100.0
        for k in range(block.start, block.end):
            sell = s["sell_enabled"] and slots[k].price >= s["sell_price"]
            slots[k].action = DISCHARGE if sell else SELF
        if soc_est > reserve:
            soc_est = max(reserve, soc_est - used_pct)
        window_start = block.end

    if allow_grid and s["always_charge_enabled"]:
        cheap = [k for k in range(cur, len(slots)) if slots[k].level == "cheap"]
        for k in cheap:
            slots[k].action = CHARGE
        if not cheap:
            lowest = min(x.price for x in slots[cur:])
            notes.append(f"'Ladda alltid vid mycket lågt pris': inget pris framåt är under {_fmt(float(s['always_charge_below']))} "
                         f"(lägsta är {_fmt(lowest)}). Tänk på att påslag och avgifter i elpris-sensorn ingår.")

    if s["hold_for_expensive"] and plan.blocks:
        for k in range(cur, plan.blocks[-1].start):
            if slots[k].action != SELF or slots[k].level == "expensive":
                continue
            nb = next(b for b in plan.blocks if b.start > k)
            # Samma regel som decide(): använd batteriet nu om det laddas billigare senare
            later = [slots[j].price for j in range(k + 1, nb.start) if slots[j].action == CHARGE]
            if later and nb.filled and slots[k].price >= max(later) / rte + float(s["min_spread"]):
                continue
            slots[k].action = HOLD
    return plan


def project_soc(plan: Plan, now: datetime, soc: float | None, s: dict, tz: tzinfo) -> dict[int, float]:
    """Uppskattad laddnivå i slutet av varje kommande period om planen följs (index -> %).

    Förenklad: laddning med planerad effekt, självförbrukning med uppskattad förbrukning
    ner till effektreserven, ingen solproduktion.
    """
    if plan.cur is None or soc is None:
        return {}
    cap = float(s["battery_capacity_kwh"])
    charge_eff = math.sqrt(max(0.5, float(s["round_trip_eff"]) / 100.0))
    reserve, load = float(s["reserve_soc"]), float(s["est_load_w"])
    level = float(soc)
    out: dict[int, float] = {}
    for k in range(plan.cur, len(plan.slots)):
        sl = plan.slots[k]
        hours = (sl.end - max(sl.start, now)).total_seconds() / 3600
        local = sl.start.astimezone(tz)
        if sl.action == CHARGE:
            power = charge_power_at(local, s)
            limit = peak_limit_at(local, s)
            if limit > 0:
                power = min(power, limit - load - float(s["charge_margin_w"]))
            if level < plan.target_soc:
                level = min(plan.target_soc, level + max(0.0, power) / 1000 * hours * charge_eff / cap * 100)
        elif sl.action == SELF and level > reserve:
            level = max(reserve, level - load / 1000 * hours / cap * 100)
        elif sl.action == DISCHARGE:
            floor = float(s["sell_min_soc"])
            if level > floor:
                level = max(floor, level - float(s["max_discharge_w"]) / 1000 * hours / cap * 100)
        out[k] = round(level, 1)
    return out


# ---------------------------------------------------------------- effekttoppar

class PeakTracker:
    """Mäter medeleffekt från nätet per mätperiod (kvart/timme) och sparar dagens högsta."""

    def __init__(self, saved: dict | None = None):
        saved = saved or {}
        self.days: dict[str, float] = dict(saved.get("days", {}))  # "YYYY-MM-DD" -> högsta medel (W)
        # "YYYY-MM-DD" -> {"high": W, "low": W} – dygnets högsta per tariffkategori
        self.cats: dict[str, dict] = {k: dict(v) for k, v in (saved.get("cats") or {}).items()}
        self.period_cat = "low"
        self.period_key: str | None = None
        self.period_start: datetime | None = None
        self.energy_wh = 0.0
        self.last: datetime | None = None
        self.last_grid = 0.0

    @staticmethod
    def _period(local: datetime, minutes: int) -> tuple[str, datetime]:
        minutes = max(1, minutes)
        floor = (local.minute // minutes) * minutes if minutes < 60 else 0
        start = local.replace(minute=floor, second=0, microsecond=0)
        return start.isoformat(), start

    def add(self, local: datetime, grid_w: float | None, minutes: int, category: str = "low") -> None:
        minutes = minutes or 60
        key, start = self._period(local, minutes)
        if self.last is not None and grid_w is not None:
            dt = (local - self.last).total_seconds()
            if 0 < dt < 300:
                # Trapets – delas upp om vi passerat en periodgräns
                self.energy_wh += max(0.0, (self.last_grid + grid_w) / 2) * dt / 3600
        if key != self.period_key:
            self._finish(minutes)
            self.period_key, self.period_start, self.energy_wh = key, start, 0.0
            self.period_cat = category
        self.last = local
        if grid_w is not None:
            self.last_grid = grid_w

    def _finish(self, minutes: int) -> None:
        if self.period_key is None or self.period_start is None:
            return
        avg_w = self.energy_wh * 60.0 / minutes
        day = self.period_start.date().isoformat()
        if avg_w > self.days.get(day, 0.0):
            self.days[day] = round(avg_w)
        cat = self.cats.setdefault(day, {})
        if avg_w > cat.get(self.period_cat, 0.0):
            cat[self.period_cat] = round(avg_w)
        for old in sorted(self.days)[:-62]:
            del self.days[old]
        for old in sorted(self.cats)[:-62]:
            del self.cats[old]

    def current_avg_w(self, local: datetime, minutes: int) -> float:
        if self.period_start is None:
            return 0.0
        elapsed = max(1.0, (local - self.period_start).total_seconds())
        return self.energy_wh * 3600 / elapsed

    def projected_w(self, local: datetime, minutes: int, net_demand: float | None) -> float | None:
        """Prognos för periodens medeleffekt om huset fortsätter dra net_demand utan batteri."""
        if net_demand is None:
            return None
        if self.period_start is None:
            return net_demand
        period_s = minutes * 60
        elapsed = min(period_s, max(0.0, (local - self.period_start).total_seconds()))
        remaining = period_s - elapsed
        return (self.energy_wh * 3600 + max(0.0, net_demand) * remaining) / period_s

    def month_top(self, local: datetime, n: int = 3) -> list[dict]:
        prefix = local.strftime("%Y-%m")
        days = [(d, v) for d, v in self.days.items() if d.startswith(prefix)]
        days.sort(key=lambda x: -x[1])
        return [{"day": d, "w": v} for d, v in days[:n]]

    def month_tariff(self, local: datetime, s: dict, current: dict | None = None) -> dict:
        """Månadens N högsta dygnstoppar per kategori, snitt och beräknad kostnad.

        current = {"high"/"low": W} för pågående period, räknas med som om den avslutats nu.
        """
        n = int(s["tariff_top_n"])
        prefix = local.strftime("%Y-%m")
        out = {"total_kr": 0.0}
        for category in ("high", "low"):
            per_day = {d: v[category] for d, v in self.cats.items() if d.startswith(prefix) and v.get(category)}
            today = local.date().isoformat()
            if current and current.get(category):
                per_day[today] = max(per_day.get(today, 0), round(current[category]))
            top = sorted(per_day.items(), key=lambda x: -x[1])[:n]
            avg = sum(v for _, v in top) / len(top) if top else 0.0
            price = tariff_price(category, local, s)
            cost = avg / 1000 * price
            out[category] = {"top": [{"day": d, "w": v} for d, v in top], "avg_w": round(avg), "kr_kw": price,
                             "cost_kr": round(cost), "nth_w": top[-1][1] if len(top) >= n else 0}
            out["total_kr"] += cost
        out["total_kr"] = round(out["total_kr"])
        out["n"] = n
        return out

    def to_dict(self) -> dict:
        return {"days": self.days, "cats": self.cats}


# ---------------------------------------------------------------- beslut för just nu

def fallback(mode: str, available: set[str]) -> str:
    """Om en scen saknas – välj närmaste säkra läge."""
    if mode in available:
        return mode
    if mode == HOLD and SELF in available:
        return SELF
    if mode == DISCHARGE and SELF in available:
        return SELF
    if mode == CHARGE:
        return HOLD if HOLD in available else SELF
    return SELF


def _hhmm(dt: datetime, tz: tzinfo) -> str:
    return dt.astimezone(tz).strftime("%H:%M")


def _fmt(p: float) -> str:
    txt = f"{p:.2f}".rstrip("0").rstrip(".") if abs(p) < 100 else f"{p:.0f}"
    return txt.replace(".", ",")


def decide(now: datetime, plan: Plan, live: Live, s: dict, tz: tzinfo,
           override: str | None = None,
           available: set[str] | None = None) -> Decision | None:
    """Returnerar None om SOC saknas (då ändras ingenting)."""
    available = set(MODES) if available is None else available
    local = now.astimezone(tz)
    limit = peak_limit_at(local, s)
    net = live.net_demand

    def charge(reason: str, urgent: bool = False) -> Decision:
        if CHARGE not in available:
            return Decision(fallback(CHARGE, available), "Laddning önskas men ingen laddscen är vald", urgent=urgent)
        power = charge_power_at(local, s)
        if limit > 0:
            if net is None:
                return Decision(fallback(HOLD, available),
                                "Laddning blockerad – husets effekt okänd (nätsensor saknas), skyddar effektgränsen",
                                urgent=True)
            base = net
            if s["ev_enabled"] and s["ev_priority"] == "battery" and live.ev_w:
                base = net - live.ev_w  # Bilen får det som blir över
            headroom = limit - base - float(s["charge_margin_w"])
            if headroom < power:
                power = headroom
                reason += f" (begränsad av effektgräns {limit:.0f} W)"
            if power < float(s["min_charge_power_w"]):
                return Decision(fallback(HOLD, available),
                                f"Laddning pausad – huset drar {net:.0f} W, effektgräns {limit:.0f} W",
                                urgent=True)
        return Decision(CHARGE, reason, charge_w=int(max(0, power)), urgent=urgent)

    # 1. Manuellt läge
    if override in MODES:
        if override == CHARGE:
            return charge("Manuellt läge: ladda", urgent=True)
        mode = fallback(override, available)
        dw = int(s["max_discharge_w"]) if mode == DISCHARGE else None
        return Decision(mode, f"Manuellt läge: {MODE_LABELS[override].lower()}", discharge_w=dw, urgent=True)

    soc = live.soc
    if soc is None:
        return None

    reserve = float(s["reserve_soc"])

    def idle(reason_prefix: str = "") -> Decision:
        prefix = reason_prefix + " – " if reason_prefix else ""
        if live.pv_surplus:
            return Decision(SELF, prefix + "Solöverskott laddar batteriet")
        if soc <= reserve:
            return Decision(fallback(HOLD, available), prefix + f"Under effektreserven ({reserve:.0f} %) – sparar för toppar")
        if plan.cur is None:
            return Decision(SELF, prefix + "Elpris saknas – självförbrukning")
        nb = plan.next_block()
        if not s["hold_for_expensive"] or nb is None or HOLD not in available:
            return Decision(SELF, prefix + "Normalt pris – självförbrukning")
        cur = plan.current
        rte = max(0.5, float(s["round_trip_eff"]) / 100.0)
        charge_slots = [plan.slots[k] for k in range(plan.cur + 1, nb.start) if plan.slots[k].action == CHARGE]
        if charge_slots and nb.filled:
            max_cp = max(x.price for x in charge_slots)
            if cur.price >= max_cp / rte + float(s["min_spread"]):
                return Decision(SELF, prefix + f"Laddar billigare senare (kl {_hhmm(charge_slots[0].start, tz)}) – använder batteriet nu")
        usable = (soc - reserve) / 100.0 * float(s["battery_capacity_kwh"])
        block_hours = sum(x.hours for x in plan.slots[nb.start:nb.end])
        need = float(s["est_load_w"]) / 1000.0 * block_hours
        if usable > need * 1.1 + 0.3:
            return Decision(SELF, prefix + "Batteriet räcker till nästa dyra period – använder överskottet")
        return Decision(HOLD, prefix + f"Sparar batteriet till dyr period kl {_hhmm(plan.slots[nb.start].start, tz)}")

    # 2. Prisplan (+ elbilsregeln: hembatteriet ska inte ladda bilen)
    d = _plan_decision(plan, live, s, tz, local, soc, reserve, idle, charge, available)
    if (s["ev_hold_battery"] and live.ev_charging and d.mode == SELF
            and not live.pv_surplus and HOLD in available):
        kw = f" ({live.ev_w / 1000:.1f} kW)".replace(".", ",") if live.ev_w else ""
        return Decision(HOLD, f"Elbilen laddar{kw} – hembatteriet används inte till bilen", urgent=True)
    return d


def _plan_decision(plan, live, s, tz, local, soc, reserve, idle, charge, available) -> Decision:
    cur = plan.current
    if cur is None:
        return idle()
    if cur.action == CHARGE:
        if soc >= plan.target_soc:
            return idle(f"Laddmål {plan.target_soc:.0f} % nått")
        if live.pv_surplus and (live.pv_w - live.load_w) >= charge_power_at(local, s):
            return Decision(SELF, "Solöverskottet räcker för att ladda batteriet – ingen nätladdning behövs")
        return charge(f"Billigt pris ({_fmt(cur.price)}) – laddar till {plan.target_soc:.0f} %")
    if cur.action == DISCHARGE:
        if soc > s["sell_min_soc"] and DISCHARGE in available:
            return Decision(DISCHARGE, f"Extremt högt pris ({_fmt(cur.price)}) – säljer till nät",
                            discharge_w=int(s["max_discharge_w"]))
    if cur.level == "expensive":
        if soc <= reserve and not live.pv_surplus:
            return Decision(fallback(HOLD, available), f"Dyrt pris men effektreserven ({reserve:.0f} %) nådd")
        return Decision(SELF, f"Dyrt pris ({_fmt(cur.price)}) – använder batteriet")
    return idle()


# ---------------------------------------------------------------- elbil

@dataclass
class EVDecision:
    current_a: int
    paused: bool
    reason: str
    available_w: float | None = None


def ev_watts_per_amp(s: dict) -> float:
    return float(s["ev_voltage"]) * int(s["ev_phases"])


def ev_decide(local: datetime, live: Live, s: dict, battery: Decision | None,
              was_paused: bool = False) -> EVDecision:
    """Laddström för elbilen så att huset + bil (+ ev. hembatteri) håller sig under effektgränsen."""
    mn, mx = int(s["ev_min_current"]), int(s["ev_max_current"])
    per_amp = ev_watts_per_amp(s)
    limit = peak_limit_at(local, s)
    if limit <= 0:
        return EVDecision(mx, False, "Ingen effektgräns just nu – full laddström")
    net = live.net_demand
    if net is None:
        return EVDecision(mn, False, "Husets effekt okänd – lägsta laddström för säkerhets skull")
    house = net - (live.ev_w or 0.0)
    avail = limit - house - float(s["charge_margin_w"])
    if s["ev_priority"] == "battery" and battery is not None and battery.mode == CHARGE and battery.charge_w:
        avail -= battery.charge_w
    amps = math.floor(avail / per_amp)
    if was_paused and amps < mn + 1:
        # Hysteres: starta inte om förrän det finns minst 1 A extra marginal
        return EVDecision(mn, True, f"Pausad – {max(0, avail):.0f} W kvar under effektgränsen {limit:.0f} W", avail)
    if amps >= mx:
        return EVDecision(mx, False, f"Full laddström ({mx} A) – gott om utrymme under effektgränsen", avail)
    if amps >= mn:
        return EVDecision(amps, False, f"Begränsad till {amps} A av effektgränsen {limit:.0f} W", avail)
    return EVDecision(mn, True, f"Pausad – {max(0, avail):.0f} W kvar under effektgränsen {limit:.0f} W", avail)

"""Styrloopen: läser Home Assistant, kör strategin och aktiverar scener."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time as _time
from collections import deque
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import strategy as st
from .forecast import read_forecast
from .ha_client import HAError
from .prices import parse_nordpool_official, parse_price_attributes
from .settings import SettingsStore

_LOG = logging.getLogger(__name__)

UNAVAILABLE = ("unknown", "unavailable", "none", "", None)
PRICE_REFRESH_S = 300


def _num_state(state: dict | None, kind: str = "") -> float | None:
    if not state:
        return None
    raw = state.get("state")
    if raw in UNAVAILABLE:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if val != val:
        return None
    unit = str((state.get("attributes") or {}).get("unit_of_measurement") or "").strip().lower()
    if kind == "power":
        val *= {"kw": 1000.0, "mw": 1_000_000.0}.get(unit, 1.0)
    elif kind == "energy":
        val *= {"wh": 0.001, "mwh": 1000.0}.get(unit, 1.0)
    return val


class Controller:
    def __init__(self, ha, settings: SettingsStore, data_dir: str, version: str = ""):
        self.ha = ha
        self.settings = settings
        self.data_dir = data_dir
        self.version = version
        self.state_path = os.path.join(data_dir, "state.json")
        self.tz = ZoneInfo(os.environ.get("TZ", "Europe/Stockholm") or "Europe/Stockholm")
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()

        saved = self._load_state()
        self.enabled: bool = bool(saved.get("enabled", False))
        self.override: dict | None = saved.get("override")
        self.log: deque = deque(saved.get("log", []), maxlen=200)
        self.tracker = st.PeakTracker(saved.get("peaks"))

        self.applied_mode: str | None = None
        self.mode_since: datetime | None = None
        self.last_activation: datetime | None = None
        self.last_charge_w: int | None = None
        self.last_discharge_w: int | None = None
        self.last_start_w: int | None = None
        self.pending: str | None = None
        self.decision: st.Decision | None = None
        self.ev: st.EVDecision | None = None
        self.ev_set_a: int | None = None
        self.ev_paused: bool | None = None  # None = okänt (efter omstart) – första beslutet verkställs alltid
        self._ev_last_write = 0.0

        self._slots: list[st.Slot] = []
        self._price_unit = ""
        self._price_fetched = 0.0
        self._price_error = ""
        self._nordpool_entry: tuple[str, str] | None = None
        self._last_publish = 0.0
        self._last_published = None
        self._last_save = 0.0
        self._solar: dict = {}
        self._ev_soc_state = None
        self._ev_amp_state = None
        self._start_state = None
        self.status: dict = {"ready": False}

    # ------------------------------------------------------------ persistens
    def _load_state(self) -> dict:
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def save_state(self) -> None:
        data = {"enabled": self.enabled, "override": self.override,
                "log": list(self.log)[-200:], "peaks": self.tracker.to_dict()}
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.data_dir, prefix=".state")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, self.state_path)
            self._last_save = _time.monotonic()
        except OSError as err:
            _LOG.error("Kunde inte spara tillstånd: %s", err)

    def add_log(self, text: str, level: str = "info") -> None:
        entry = {"ts": datetime.now(timezone.utc).isoformat(), "text": text, "level": level}
        self.log.append(entry)
        getattr(_LOG, "warning" if level == "warning" else ("error" if level == "error" else "info"))(text)

    # ------------------------------------------------------------ start
    async def init(self) -> None:
        try:
            cfg = await self.ha.get_config()
            if cfg.get("time_zone"):
                self.tz = ZoneInfo(cfg["time_zone"])
        except (HAError, KeyError, ValueError) as err:
            _LOG.warning("Kunde inte läsa HA-konfiguration: %s", err)

    async def run(self) -> None:
        await self.init()
        while True:
            started = _time.monotonic()
            try:
                async with self.lock:
                    await self.cycle()
            except Exception as err:  # noqa: BLE001 – loopen får aldrig dö
                _LOG.exception("Fel i styrloopen")
                self.status["errors"] = [f"Internt fel: {err}"]
            interval = float(self.settings["interval_s"])
            wait = max(1.0, interval - (_time.monotonic() - started))
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
            self.wake.clear()

    # ------------------------------------------------------------ inläsning
    async def _read_entities(self) -> dict[str, dict | None]:
        s = self.settings.values
        keys = ["ent_soc", "ent_grid", "ent_grid_export", "ent_battery", "ent_battery_charge",
                "ent_pv", "ent_load", "ent_solar_today", "ent_solar_tomorrow", "ent_enable",
                "ent_charge_power", "ent_discharge_power", "ent_discharge_start",
                "ent_ev_power", "ent_ev_status", "ent_ev_current", "ent_ev_soc", "ent_ev_control"]
        ids = {k: s[k] for k in keys if s.get(k)}

        async def one(eid):
            try:
                return await self.ha.get_state(eid)
            except HAError as err:
                _LOG.debug("Kunde inte läsa %s: %s", eid, err)
                return None

        results = await asyncio.gather(*(one(e) for e in ids.values()))
        return dict(zip(ids.keys(), results))

    def _build_live(self, states: dict) -> st.Live:
        s = self.settings.values
        soc = _num_state(states.get("ent_soc"))

        def signed(primary_key, secondary_key, invert):
            p = _num_state(states.get(primary_key), "power")
            if p is None:
                return None
            if invert:
                p = -p
            if s.get(secondary_key):
                sec = _num_state(states.get(secondary_key), "power")
                if sec is None:
                    return None
                p -= sec
            return p

        grid = signed("ent_grid", "ent_grid_export", s["grid_invert"]) if s["ent_grid"] else None
        batt = signed("ent_battery", "ent_battery_charge", s["battery_invert"]) if s["ent_battery"] else None
        pv = _num_state(states.get("ent_pv"), "power") if s["ent_pv"] else None
        load = _num_state(states.get("ent_load"), "power") if s["ent_load"] else None
        if load is None and grid is not None and batt is not None:
            load = max(0.0, grid + batt + (pv or 0.0))
        ev = _num_state(states.get("ent_ev_power"), "power") if s["ent_ev_power"] else None
        ev_status = (states.get("ent_ev_status") or {}).get("state") if s["ent_ev_status"] else None
        if ev_status in UNAVAILABLE:
            ev_status = None
        return st.Live(soc=soc, grid_w=grid, battery_w=batt, pv_w=pv, load_w=load, ev_w=ev,
                       ev_status=str(ev_status) if ev_status is not None else None)

    async def _refresh_prices(self, now: datetime, force: bool = False) -> None:
        s = self.settings.values
        covered = any(x.start <= now < x.end for x in self._slots)
        if not force and covered and _time.monotonic() - self._price_fetched < PRICE_REFRESH_S:
            return
        self._price_fetched = _time.monotonic()
        if not s["ent_price"]:
            self._slots, self._price_error = [], "Ingen elpris-sensor vald"
            return
        try:
            state = await self.ha.get_state(s["ent_price"])
            if state is None:
                raise HAError(f"{s['ent_price']} finns inte")
            attrs = state.get("attributes") or {}
            self._price_unit = attrs.get("unit_of_measurement") or attrs.get("unit") or ""
            src = s["price_source"]
            note = ""
            slots = parse_price_attributes(attrs, now, self.tz) if src in ("auto", "attributes") else []
            if not slots and src in ("auto", "nordpool_official"):
                try:
                    slots = await self._nordpool_official(now)
                except HAError as err:
                    if src == "auto":
                        raise HAError(f"Sensorn {s['ent_price']} har ingen prislista i sina attribut och "
                                      f"Nord Pool-tjänsten svarade inte ({err}). Välj en Nordpool-sensor "
                                      "som har prislista (t.ex. Nordpool från HACS).") from err
                    slots = parse_price_attributes(attrs, now, self.tz)
                    if not slots:
                        raise HAError(
                            f"Nord Pool-tjänsten svarade med fel ({err}). Vanligaste orsaken: sensorn kommer från "
                            "Nordpool (HACS) och inte den officiella integrationen – välj källa 'Automatiskt' "
                            "under Enheter.") from err
                    note = ("Nord Pool-tjänsten svarade med fel, så prislistan i sensorns attribut används. "
                            "Välj källa 'Automatiskt' under Enheter så försvinner meddelandet.")
            if not slots:
                raise HAError("Hittade ingen prislista i sensorns attribut – kontrollera att rätt elpris-sensor är vald")
            self._slots, self._price_error = slots, note
        except HAError as err:
            self._price_error = str(err)
            if not covered:
                self._slots = []

    async def _nordpool_official(self, now: datetime) -> list[st.Slot]:
        eid = self.settings["ent_price"]
        if not self._nordpool_entry or self._nordpool_entry[0] != eid:
            entry = await self.ha.ws_command({"type": "config/entity_registry/get", "entity_id": eid})
            entry_id = (entry or {}).get("config_entry_id")
            if not entry_id:
                raise HAError("Kunde inte hitta Nord Pool-integrationen för vald sensor")
            self._nordpool_entry = (eid, entry_id)
        entry_id = self._nordpool_entry[1]
        today = now.astimezone(self.tz).date()
        slots: list[st.Slot] = []
        for offset in (0, 1):
            day = (today + timedelta(days=offset)).isoformat()
            try:
                resp = await self.ha.call_service("nordpool", "get_prices_for_date",
                                                  {"config_entry": entry_id, "date": day}, return_response=True)
                slots += parse_nordpool_official(resp or {})
            except HAError:
                if offset == 0:
                    raise  # Imorgon saknas före ~13:00 – det är normalt
        self._price_unit = self._price_unit or "kr/kWh"
        return slots

    # ------------------------------------------------------------ huvudcykel
    def _available_modes(self) -> set[str]:
        s = self.settings.values
        m = {st.SELF}
        if s["scene_charge"]:
            m.add(st.CHARGE)
        if s["scene_hold"]:
            m.add(st.HOLD)
        if s["scene_discharge"]:
            m.add(st.DISCHARGE)
        return m

    def _config_errors(self) -> list[str]:
        s = self.settings.values
        errs = []
        if not s["ent_soc"]:
            errs.append("Välj sensor för batteriets laddnivå (SOC) under Enheter.")
        if not self._self_scene():
            errs.append("Välj scen för självförbrukning under Enheter.")
        if s["peak_enabled"] and not s["ent_grid"] and not s["ent_load"]:
            errs.append("Effektgränsen kräver nätsensor eller förbrukningssensor.")
        return errs

    def _peak_shave(self) -> bool:
        s = self.settings.values
        return bool(s["peak_shave_enabled"] and s["scene_peak"])

    def _self_scene(self) -> str:
        s = self.settings.values
        return s["scene_peak"] if self._peak_shave() else s["scene_self_consumption"]

    async def cycle(self) -> None:
        s = self.settings.values
        now = datetime.now(timezone.utc)
        local = now.astimezone(self.tz)
        errors = self._config_errors()
        warnings = []

        states = await self._read_entities()

        # Extern på/av-brytare
        if s["ent_enable"]:
            ext = (states.get("ent_enable") or {}).get("state")
            if ext in ("on", "off") and (ext == "on") != self.enabled:
                await self._set_enabled_internal(ext == "on", source="Home Assistant")

        live = self._build_live(states)
        self._ev_soc_state = states.get("ent_ev_soc")
        self._ev_amp_state = states.get("ent_ev_current")
        self._start_state = states.get("ent_discharge_start")
        await self._refresh_prices(now)
        if self._price_error:
            warnings.append("Elpris: " + self._price_error)

        if s["peak_shave_enabled"] and not s["scene_peak"]:
            warnings.append("Toppkapning: välj scen för självförbrukning med toppkapning under Enheter "
                            "(mkaiser: scene.self_consumption_mode_max_battery_discharge).")
        elif s["peak_shave_enabled"] and not s["ent_discharge_start"]:
            warnings.append("Toppkapning: välj startgräns för urladdning under Enheter "
                            "(mkaiser: number.battery_discharging_start_power).")
        if s["ev_hold_battery"] and (s["ent_ev_power"] or s["ent_ev_status"]) and not s["scene_hold"]:
            warnings.append("Elbil: för att inte ladda bilen från hembatteriet behövs en scen för Håll batteri under Enheter.")
        if s["ent_soc"] and live.soc is None:
            errors.append(f"SOC-sensorn ({s['ent_soc']}) har inget värde.")
        for key, label in (("ent_grid", "Nät"), ("ent_battery", "Batteri"), ("ent_pv", "Sol")):
            if s[key] and states.get(key) is None:
                warnings.append(f"{label}-sensorn {s[key]} kunde inte läsas.")

        # Effektmätning (för visning – själva kapningen sköts av växelriktaren)
        window = int(s["peak_window"])
        self.tracker.add(local, live.grid_w, window or 60, "high" if st.is_highload(local, s) else "low")
        limit = st.peak_limit_at(local, s)
        net = live.net_demand
        ev_on = bool(s["ev_enabled"] and self._ev_current_writable())
        if ev_on and net is not None and live.ev_w is not None:
            # Bilen regleras själv – hembatteriet ska bara kapa husets toppar.
            net -= live.ev_w
            if live.ev_charging and not self._ev_can_pause():
                net += int(s["ev_min_current"]) * st.ev_watts_per_amp(s)  # kan inte gå under lägsta ström
        metric = net if window == 0 else self.tracker.projected_w(local, window, net)

        # Plan
        solar_today = read_forecast(states.get("ent_solar_today"), s["solar_source"], s["solcast_scenario"])
        solar_tomorrow = read_forecast(states.get("ent_solar_tomorrow"), s["solar_source"], s["solcast_scenario"])
        self._solar = {"today": solar_today, "tomorrow": solar_tomorrow, "source": s["solar_source"],
                       "scenario": s["solcast_scenario"], "enabled": bool(s["solar_enabled"])}
        target, target_note = st.effective_target(s, local, solar_today, solar_tomorrow)
        available = self._available_modes()
        plan = st.build_plan(self._slots, now, live.soc, target, s, self.tz, can_charge=st.CHARGE in available)

        # Manuellt läge som gått ut
        if self.override and self.override.get("until"):
            if datetime.fromisoformat(self.override["until"]) <= now:
                self.add_log("Manuellt läge avslutat – tillbaka till automatik")
                self.override = None
                self.save_state()
        override = self.override["mode"] if self.override else None

        decision = st.decide(now, plan, live, s, self.tz, override, available)
        self.decision = decision
        if plan.current is not None and decision is not None:
            plan.current.action = decision.mode

        if self.enabled and not errors and decision is not None:
            await self._apply(decision, now, states)
        elif not self.enabled:
            self.pending = None

        # Elbil
        self.ev = None
        if s["ev_enabled"]:
            if not self._ev_current_writable() or not s["ent_ev_power"]:
                warnings.append("Elbil: för att styra laddströmmen behövs laddboxens effekt och reglaget för laddström "
                                "(number.goe_…_amp) under Enheter.")
            else:
                self.ev = st.ev_decide(local, live, s, decision, was_paused=bool(self.ev_paused))
                if self.enabled and not errors:
                    await self._apply_ev(self.ev, states)

        await self._publish(now)
        if _time.monotonic() - self._last_save > 300:
            self.save_state()

        self.status = self._make_status(now, live, plan, target_note, limit, metric, window, errors, warnings)

    # ------------------------------------------------------------ utförande
    async def _activate(self, mode: str, reason: str) -> bool:
        s = self.settings.values
        eid = {st.CHARGE: s["scene_charge"], st.SELF: self._self_scene(),
               st.HOLD: s["scene_hold"], st.DISCHARGE: s["scene_discharge"]}.get(mode)
        if not eid:
            self.add_log(f"Ingen scen vald för {st.MODE_LABELS.get(mode, mode)}", "warning")
            return False
        if s["dry_run"]:
            return True
        try:
            await self.ha.call_service(eid.split(".")[0], "turn_on", {"entity_id": eid})
            return True
        except HAError as err:
            self.add_log(f"Kunde inte aktivera {eid}: {err}", "error")
            return False

    async def _set_number(self, eid: str, watts: int, state: dict | None) -> bool:
        if not eid:
            return False
        attrs = (state or {}).get("attributes") or {}
        unit = str(attrs.get("unit_of_measurement") or "").strip().lower()
        value: float = watts / 1000.0 if unit == "kw" else float(watts)
        try:
            if attrs.get("min") is not None:
                value = max(float(attrs["min"]), value)
            if attrs.get("max") is not None:
                value = min(float(attrs["max"]), value)
            step = float(attrs.get("step") or 0)
            if step > 0:
                value = round(round(value / step) * step, 6)
        except (TypeError, ValueError):
            pass
        if self.settings["dry_run"]:
            return True
        try:
            await self.ha.call_service(eid.split(".")[0], "set_value", {"entity_id": eid, "value": value})
            return True
        except HAError as err:
            self.add_log(f"Kunde inte sätta {eid}: {err}", "error")
            return False

    @staticmethod
    def _power_changed(last: int | None, new: int) -> bool:
        if last is None:
            return True
        return new < last - 50 or new > last + 200  # Sänk snabbt, höj lite trögare

    async def _apply(self, d: st.Decision, now: datetime, states: dict) -> None:
        s = self.settings.values
        prefix = "[Simulering] " if s["dry_run"] else ""
        mode_changed = d.mode != self.applied_mode

        if mode_changed and self.applied_mode is not None and not d.urgent and self.mode_since:
            if (now - self.mode_since).total_seconds() < float(s["min_mode_time_s"]):
                self.pending = d.mode
                await self._apply_start_power(states)
                return
        self.pending = None

        # Effektvärden sätts före scenen så att rätt effekt gäller direkt
        if d.mode == st.CHARGE and d.charge_w is not None and s["ent_charge_power"]:
            if mode_changed or self._power_changed(self.last_charge_w, d.charge_w):
                if await self._set_number(s["ent_charge_power"], d.charge_w, states.get("ent_charge_power")):
                    if not mode_changed and self.last_charge_w is not None:
                        self.add_log(f"{prefix}Laddeffekt {self.last_charge_w} → {d.charge_w} W")
                    self.last_charge_w = d.charge_w
        if d.mode == st.DISCHARGE and d.discharge_w is not None and s["ent_discharge_power"]:
            if mode_changed or self._power_changed(self.last_discharge_w, d.discharge_w):
                if await self._set_number(s["ent_discharge_power"], d.discharge_w,
                                          states.get("ent_discharge_power")):
                    self.last_discharge_w = d.discharge_w

        reassert = (not mode_changed and s["reassert_min"] > 0 and self.last_activation
                    and (now - self.last_activation).total_seconds() >= s["reassert_min"] * 60)
        if mode_changed or reassert:
            if await self._activate(d.mode, d.reason):
                if mode_changed:
                    extra = f" ({d.charge_w} W)" if d.mode == st.CHARGE and d.charge_w else ""
                    self.add_log(f"{prefix}{st.MODE_LABELS[d.mode]}{extra} – {d.reason}",
                                 "peak" if d.peak else "info")
                    self.applied_mode = d.mode
                    self.mode_since = now
                    if d.mode != st.CHARGE:
                        self.last_charge_w = None
                    if d.mode != st.DISCHARGE:
                        self.last_discharge_w = None
                    self.save_state()
                self.last_activation = now

        # Startgränsen skrivs efter scenen, så att scenen inte skriver över den
        await self._apply_start_power(states, force=d.mode == st.SELF and bool(mode_changed or reassert))

    async def _apply_start_power(self, states: dict, force: bool = False) -> None:
        """Startgränsen påverkar bara självförbrukning, så den kan skrivas direkt i alla lägen."""
        s = self.settings.values
        if not self._peak_shave() or not s["ent_discharge_start"]:
            return
        target = int(s["discharge_start_w"])
        if not force and self.last_start_w == target:
            return
        if await self._set_number(s["ent_discharge_start"], target, states.get("ent_discharge_start")):
            if self.last_start_w != target:
                prefix = "[Simulering] " if s["dry_run"] else ""
                self.add_log(f"{prefix}Toppkapning: batteriet tar över när huset drar mer än {target} W")
            self.last_start_w = target

    async def _apply_ev(self, d: st.EVDecision, states: dict) -> None:
        s = self.settings.values
        prefix = "[Simulering] " if s["dry_run"] else ""
        if d.paused != self.ev_paused:
            can = self._ev_can_pause()
            ok = True
            if can and not s["dry_run"]:
                try:
                    await self._ev_set_paused(d.paused)
                except HAError as err:
                    ok = False
                    self.add_log(f"Kunde inte {'pausa' if d.paused else 'starta'} laddboxen: {err}", "error")
            if ok:
                quiet = self.ev_paused is None and not d.paused  # Start efter omstart – ingen logg
                self.ev_paused = d.paused
                what = "pausad" if d.paused else "återupptagen"
                tail = "" if can or not d.paused else " (ingen start/stopp vald – laddar på lägsta ström)"
                if not quiet:
                    self.add_log(f"{prefix}Elbilsladdning {what} – {d.reason}{tail}", "peak" if d.paused else "info")
        now = _time.monotonic()
        last = self.ev_set_a
        lower = last is None or d.current_a < last
        raise_ok = last is not None and d.current_a > last and now - self._ev_last_write >= s["ev_min_interval_s"]
        if lower or raise_ok:
            if await self._set_number(s["ent_ev_current"], d.current_a, states.get("ent_ev_current")):
                if last is not None:
                    self.add_log(f"{prefix}Elbil: laddström {last} → {d.current_a} A – {d.reason}")
                self.ev_set_a = d.current_a
                self._ev_last_write = now

    def _ev_current_writable(self) -> bool:
        eid = self.settings["ent_ev_current"]
        return bool(eid) and eid.split(".")[0] in ("number", "input_number")

    def _ev_can_pause(self) -> bool:
        s = self.settings.values
        ctl = s["ent_ev_control"]
        if ctl:
            if ctl.split(".")[0] in ("select", "input_select"):
                return bool(s["ev_pause_option"] and s["ev_resume_option"])
            return True
        return bool(s["scene_ev_pause"] and s["scene_ev_resume"])

    async def _ev_set_paused(self, paused: bool) -> None:
        """Pausa/tillåt laddning: direkt via select/brytare, annars via scener."""
        s = self.settings.values
        ctl = s["ent_ev_control"]
        if ctl:
            domain = ctl.split(".")[0]
            if domain in ("select", "input_select"):
                option = s["ev_pause_option"] if paused else s["ev_resume_option"]
                await self.ha.call_service(domain, "select_option", {"entity_id": ctl, "option": option})
            else:
                await self.ha.call_service(domain, "turn_off" if paused else "turn_on", {"entity_id": ctl})
            return
        scene = s["scene_ev_pause"] if paused else s["scene_ev_resume"]
        await self.ha.call_service(scene.split(".")[0], "turn_on", {"entity_id": scene})

    async def _restore_ev(self) -> None:
        """När systemet stängs av får bilen ladda som vanligt igen."""
        s = self.settings.values
        if not s["ev_enabled"] or s["dry_run"] or not self._ev_current_writable():
            return
        try:
            if self.ev_paused and self._ev_can_pause():
                await self._ev_set_paused(False)
            state = await self.ha.get_state(s["ent_ev_current"])
            await self._set_number(s["ent_ev_current"], int(s["ev_max_current"]), state)
            self.add_log(f"Elbil: laddström återställd till {s['ev_max_current']} A")
        except HAError as err:
            self.add_log(f"Kunde inte återställa laddboxen: {err}", "error")
        self.ev_paused = None
        self.ev_set_a = None

    # ------------------------------------------------------------ kommandon från GUI
    async def _set_enabled_internal(self, enabled: bool, source: str) -> None:
        if enabled == self.enabled:
            return
        self.enabled = enabled
        s = self.settings.values
        self.applied_mode = None
        self.mode_since = None
        self.last_charge_w = None
        self.last_discharge_w = None
        self.last_start_w = None
        if enabled:
            self.add_log(f"Systemet aktiverat ({source})")
        else:
            self.add_log(f"Systemet inaktiverat ({source})")
            await self._restore_ev()
            if s["scene_disabled"] and not s["dry_run"]:
                eid = s["scene_disabled"]
                try:
                    await self.ha.call_service(eid.split(".")[0], "turn_on", {"entity_id": eid})
                    self.add_log(f"Aktiverade {eid}")
                except HAError as err:
                    self.add_log(f"Kunde inte aktivera {eid}: {err}", "error")
        self.save_state()

    async def set_enabled(self, enabled: bool) -> None:
        async with self.lock:
            await self._set_enabled_internal(enabled, "webbgränssnittet")
            eid = self.settings["ent_enable"]
            if eid:
                try:
                    await self.ha.call_service(eid.split(".")[0], "turn_on" if enabled else "turn_off",
                                               {"entity_id": eid})
                except HAError as err:
                    self.add_log(f"Kunde inte uppdatera {eid}: {err}", "warning")
        self.wake.set()

    async def set_override(self, mode: str | None, minutes: int) -> None:
        async with self.lock:
            if mode is None:
                if self.override:
                    self.add_log("Manuellt läge avslutat – tillbaka till automatik")
                self.override = None
            else:
                until = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat() if minutes > 0 else None
                self.override = {"mode": mode, "until": until}
                tail = f" i {minutes} min" if minutes > 0 else " tills vidare"
                self.add_log(f"Manuellt läge: {st.MODE_LABELS[mode]}{tail}")
            self.save_state()
        self.wake.set()

    async def settings_changed(self) -> None:
        self._price_fetched = 0.0
        self._nordpool_entry = None
        self.applied_mode = None if self.enabled else self.applied_mode
        self.add_log("Inställningar sparade")
        self.wake.set()

    async def test_scene(self, eid: str) -> None:
        await self.ha.call_service(eid.split(".")[0], "turn_on", {"entity_id": eid})
        self.add_log(f"Test: aktiverade {eid}")

    # ------------------------------------------------------------ publicering till HA
    async def _publish(self, now: datetime) -> None:
        d = self.decision
        mode = (self.applied_mode or "unknown") if self.enabled else st.OFF
        payload = (mode, d.reason if d else "", self.enabled, self.settings["dry_run"],
                   bool(self.settings["peak_shave_enabled"]))
        if payload == self._last_published and _time.monotonic() - self._last_publish < 300:
            return
        try:
            await self.ha.set_state("sensor.energistyrning_lage", mode, {
                "friendly_name": "Energistyrning läge",
                "icon": "mdi:home-battery",
                "label": st.MODE_LABELS.get(mode, mode),
                "reason": payload[1],
                "enabled": self.enabled,
                "dry_run": payload[3],
                "peak_shaving": payload[4],
            })
            self._last_published = payload
            self._last_publish = _time.monotonic()
        except HAError as err:
            _LOG.debug("Kunde inte publicera status: %s", err)

    # ------------------------------------------------------------ status till GUI
    def _make_status(self, now, live, plan, target_note, limit, metric, window, errors, warnings):
        s = self.settings.values
        local = now.astimezone(self.tz)
        d = self.decision
        price_info = st.price_threshold_info(plan.slots, s, self.tz, local.date()) if plan.slots else {}
        cur = plan.current
        nb = plan.next_block()
        shown_idx = [i for i, x in enumerate(plan.slots) if x.start.astimezone(self.tz).date() >= local.date()]
        soc_proj = st.project_soc(plan, now, live.soc, s, self.tz)
        return {
            "ready": True,
            "version": self.version,
            "now": local.isoformat(),
            "enabled": self.enabled,
            "dry_run": s["dry_run"],
            "mode": (self.applied_mode if self.enabled else st.OFF),
            "desired": d.mode if d else None,
            "reason": d.reason if d else "Väntar på SOC-värde",
            "pending": self.pending,
            "mode_labels": st.MODE_LABELS,
            "override": self.override,
            "charge_w": self.last_charge_w if self.applied_mode == st.CHARGE else (d.charge_w if d else None),
            "live": {"soc": live.soc, "grid": live.grid_w, "battery": live.battery_w,
                     "pv": live.pv_w, "load": live.load_w, "net": live.net_demand},
            "target_soc": plan.target_soc,
            "ev": None if not (s["ev_enabled"] or s["ent_ev_power"]) else {
                "enabled": bool(s["ev_enabled"]),
                "power": live.ev_w,
                "charging": live.ev_charging,
                "status": live.ev_status,
                "hold_battery": bool(s["ev_hold_battery"]),
                "set_a": self.ev_set_a,
                "desired_a": self.ev.current_a if self.ev else None,
                "paused": self.ev.paused if self.ev else False,
                "reason": self.ev.reason if self.ev else (
                    ("Laddboxen sköter laddningen" + (" – hembatteriet används inte till bilen"
                                                      if s["ev_hold_battery"] else "")) if not s["ev_enabled"]
                    else "Välj laddbox under Enheter"),
                "available_w": self.ev.available_w if self.ev else None,
                "min_a": s["ev_min_current"], "max_a": s["ev_max_current"],
                "soc": _num_state(self._ev_soc_state),
                "amps": _num_state(self._ev_amp_state),
            },
            "solar": self._solar,
            "target_note": target_note,
            "price": {
                "unit": self._price_unit,
                "current": cur.price if cur else None,
                "level": cur.level if cur else None,
                **price_info,
                "next_expensive": plan.slots[nb.start].start.astimezone(self.tz).isoformat() if nb else None,
            },
            "plan": [{"start": x.start.astimezone(self.tz).isoformat(), "end": x.end.astimezone(self.tz).isoformat(),
                      "price": round(x.price, 4), "level": x.level, "action": x.action, "soc": soc_proj.get(i)}
                     for i in shown_idx for x in (plan.slots[i],)],
            "soc_limits": {"reserve": s["reserve_soc"], "min": s["min_soc"]},
            "plan_notes": plan.notes,
            "thresholds": {d.isoformat(): info.get("expensive_from") for d in sorted(
                {x.start.astimezone(self.tz).date() for x in plan.slots})
                for info in (st.price_threshold_info(plan.slots, s, self.tz, d),) if info},
            "peak": {
                "enabled": bool(s["peak_enabled"]),
                "shave": self._peak_shave(),
                "start_w": int(s["discharge_start_w"]),
                "start_actual": _num_state(self._start_state, "power"),
                "active": bool(limit > 0 and metric is not None and metric > limit),
                "limit": limit,
                "metric": metric,
                "window": window,
                "period_avg": round(self.tracker.current_avg_w(local, window or 60)),
                "today_max": self.tracker.days.get(local.date().isoformat()),
                "month_top": self.tracker.month_top(local),
                "category": "high" if st.is_highload(local, s) else "low",
                "high_season": st.is_high_season(local, s),
                "tariff": self.tracker.month_tariff(local, s, {
                    self.tracker.period_cat: self.tracker.current_avg_w(local, window or 60)}),
            },
            "errors": errors,
            "warnings": warnings,
            "log": list(self.log)[-60:][::-1],
        }

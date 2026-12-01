"""Inställningar: schema, standardvärden, validering och lagring.

Hela GUI:t för inställningar byggs automatiskt från SECTIONS nedan.
Vill du lägga till en ny inställning räcker det att lägga till ett fält här –
den syns då direkt i webbgränssnittet och valideras automatiskt.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile

_LOG = logging.getLogger(__name__)

POWER_SENSOR = ["sensor"]
SCENE_DOMAINS = ["scene", "script"]
NUMBER_DOMAINS = ["number", "input_number"]
BOOL_DOMAINS = ["input_boolean"]
EV_CONTROL_DOMAINS = ["select", "input_select", "switch", "input_boolean"]


def _num(key, label, default, mn, mx, step=1, unit="", help=""):
    return {"key": key, "type": "number", "label": label, "default": default,
            "min": mn, "max": mx, "step": step, "unit": unit, "help": help}


def _bool(key, label, default, help=""):
    return {"key": key, "type": "bool", "label": label, "default": default, "help": help}


def _select(key, label, default, options, help=""):
    return {"key": key, "type": "select", "label": label, "default": default,
            "options": [{"value": v, "label": l} for v, l in options], "help": help}


def _entity(key, label, domains, help="", required=False):
    return {"key": key, "type": "entity", "label": label, "default": "",
            "domains": domains, "help": help, "required": required}


def _option(key, label, source, help=""):
    """Ett av alternativen hos en annan vald entitet (t.ex. en select)."""
    return {"key": key, "type": "option", "label": label, "default": "", "source": source, "help": help}


def _time(key, label, default, help=""):
    return {"key": key, "type": "time", "label": label, "default": default, "help": help}


def _show_if_select(field):
    """Visa bara när den valda källentiteten är en select/input_select (styrs i GUI:t)."""
    field["show_if_domain"] = {"key": field["source"], "domains": ["select", "input_select"]}
    return field


def _show(field, **cond):
    """Visa fältet bara när andra fält har vissa värden."""
    field["show_if"] = cond
    return field


# Enheten "price" ersätts i GUI:t med elpris-sensorns enhet (t.ex. öre/kWh).
SECTIONS = [
    {
        "id": "strategy", "title": "Elpris", "icon": "price", "group": "strategy",
        "description": "Hur systemet avgör när el är dyr och när det lönar sig att ladda från nätet.",
        "fields": [
            _select("price_mode", "Hur avgörs 'dyrt'?", "relative",
                    [("relative", "Relativt dagens snittpris"), ("absolute", "Fast prisgräns")]),
            _show(_num("expensive_pct", "Dyrt när priset är minst", 20, 0, 300, 1, "% över dagens snitt",
                       "Perioder med pris över denna nivå räknas som dyra – då används batteriet."),
                  price_mode="relative"),
            _show(_num("expensive_abs", "Dyrt när priset är minst", 1.5, -100, 1000, 0.01, "price"),
                  price_mode="absolute"),
            _num("min_spread", "Minsta prisskillnad för att ladda från nät", 0.3, 0, 1000, 0.01, "price",
                 "Laddning sker bara om (laddpris / verkningsgrad + denna marginal) är lägre än snittpriset under den dyra perioden."),
            _bool("hold_for_expensive", "Spara batteriet till dyra perioder", True,
                  "Under billiga/normala timmar hålls batteriet (används inte) om energin behövs till en kommande dyr period."),
            _bool("always_charge_enabled", "Ladda alltid vid mycket lågt pris", False),
            _show(_num("always_charge_below", "…när priset är under", 0.05, -100, 1000, 0.01, "price"),
                  always_charge_enabled=True),
            _bool("sell_enabled", "Urladda till nät vid extremt högt pris", False,
                  "Kräver att en urladdnings-scen är vald."),
            _show(_num("sell_price", "…när priset är minst", 4.0, -100, 1000, 0.01, "price"), sell_enabled=True),
            _show(_num("sell_min_soc", "…men aldrig under", 50, 0, 100, 1, "% SOC"), sell_enabled=True),
        ],
    },
    {
        "id": "peak", "title": "Effekttoppar", "icon": "peak", "group": "strategy",
        "description": "Växelriktaren kapar topparna själv: i självförbrukningsläget tar batteriet över först när "
                       "huset drar mer än startgränsen.",
        "fields": [
            _bool("peak_shave_enabled", "Kapa effekttoppar med batteriet", True,
                  "Självförbrukning körs då med scenen för toppkapning (max batteriurladdning) och startgränsen nedan. "
                  "Av = den vanliga självförbrukningsscenen används och startgränsen i växelriktaren lämnas orörd."),
            _show(_num("discharge_start_w", "Batteriet tar över när huset drar mer än", 500, 0, 1500, 50, "W",
                       "Skrivs till växelriktarens startgräns för urladdning (mkaiser: battery discharging start power)."),
                  peak_shave_enabled=True),
            _bool("peak_enabled", "Effektgräns vid laddning från nät", True,
                  "Laddning av hembatteriet från nät (och elbilen, om tillägget styr den) begränsas så att huset håller sig under gränsen."),
            _show(_num("peak_limit_day_w", "Effektgräns dagtid", 5000, 0, 50000, 100, "W"), peak_enabled=True),
            _show(_num("peak_limit_night_w", "Effektgräns nattetid", 8000, 0, 50000, 100, "W", "0 = ingen gräns nattetid."),
                  peak_enabled=True),
            _show(_num("charge_margin_w", "Säkerhetsmarginal", 300, 0, 5000, 50, "W",
                       "Laddeffekten sänks automatiskt så att husets förbrukning + laddning håller sig under gränsen minus denna marginal."),
                  peak_enabled=True),
            _select("peak_window", "Effekten mäts som", "60",
                    [("0", "Momentan effekt"), ("15", "Medel per kvart"), ("60", "Medel per timme")],
                    "Välj samma som ditt elnätsbolag använder. Används för effektkortet och månadens toppar."),
        ],
    },
    {
        "id": "battery", "title": "Batteri", "icon": "battery", "group": "strategy",
        "fields": [
            _num("battery_capacity_kwh", "Användbar kapacitet", 9.6, 0.5, 200, 0.1, "kWh"),
            _num("target_soc", "Ladda från nät upp till", 100, 10, 100, 1, "%"),
            _num("reserve_soc", "Effektreserv", 25, 0, 100, 1, "%",
                 "Under denna nivå hålls batteriet och sparas (används varken till prisplan eller toppkapning)."),
            _num("min_soc", "Lägsta nivå", 10, 0, 100, 1, "%", "Batteriet används aldrig under denna nivå."),
            _num("round_trip_eff", "Verkningsgrad tur och retur", 90, 50, 100, 1, "%"),
            _num("est_load_w", "Uppskattad förbrukning under dyra perioder", 1500, 0, 30000, 100, "W",
                 "Används för att räkna ut hur mycket energi som behövs till nästa dyra period."),
            _num("max_discharge_w", "Max urladdningseffekt", 5000, 0, 50000, 100, "W"),
        ],
    },
    {
        "id": "charging", "title": "Laddning", "icon": "clock", "group": "strategy",
        "fields": [
            _bool("grid_charge_enabled", "Tillåt laddning från nät", True),
            _num("charge_power_day_w", "Max laddeffekt dagtid", 3000, 0, 50000, 100, "W"),
            _num("charge_power_night_w", "Max laddeffekt nattetid", 5000, 0, 50000, 100, "W"),
            _num("min_charge_power_w", "Minsta meningsfulla laddeffekt", 500, 0, 10000, 50, "W",
                 "Om tillgänglig effekt under gränsen är lägre än detta pausas laddningen."),
        ],
    },
    {
        "id": "tariff", "title": "Effekttariff", "icon": "peak", "group": "strategy",
        "description": "Nätbolagets effektavgift. Standardvärdena är Dala Energis (2026). 'Dagtid' i övriga inställningar "
                       "betyder höglast under högsäsong – då gäller effektgränsen och laddeffekten för dagtid.",
        "fields": [
            _time("day_start", "Höglast börjar", "07:00"),
            _time("day_end", "Höglast slutar", "19:00"),
            _bool("weekend_as_night", "Helger är låglast", True),
            _bool("holidays_as_night", "Röda dagar är låglast", True,
                  "Svenska allmänna helgdagar (t.ex. trettondagen, långfredag, Kristi himmelsfärd, juldagen)."),
            _bool("high_season_only", "Dyr höglast bara under högsäsong", True,
                  "Utanför högsäsongen räknas all tid som 'nattetid' för effektgräns och laddeffekt."),
            _show(_num("high_season_start", "Högsäsong från månad", 11, 1, 12, 1, "", "11 = november"), high_season_only=True),
            _show(_num("high_season_end", "…till och med månad", 3, 1, 12, 1, "", "3 = mars"), high_season_only=True),
            _num("tariff_high_kr_kw", "Effektavgift höglast, högsäsong", 105, 0, 1000, 0.5, "kr/kW"),
            _show(_num("tariff_high_summer_kr_kw", "Effektavgift höglast, övrig tid", 35, 0, 1000, 0.5, "kr/kW"),
                  high_season_only=True),
            _num("tariff_low_kr_kw", "Effektavgift låglast", 35, 0, 1000, 0.5, "kr/kW"),
            _num("tariff_top_n", "Antal toppar som räknas", 3, 1, 10, 1, "dygn",
                 "Avgiften räknas på snittet av så många av månadens högsta toppar (en per dygn)."),
        ],
    },
    {
        "id": "solar", "title": "Solprognos", "icon": "sun", "group": "strategy",
        "description": "Ladda mindre från nätet när en solig dag väntas. Prognoskälla och sensorer väljs under Enheter.",
        "fields": [
            _bool("solar_enabled", "Använd solprognos", False),
            _show(_num("solar_threshold_kwh", "Solig dag när prognosen är minst", 15, 0, 500, 0.5, "kWh"),
                  solar_enabled=True),
            _show(_num("solar_target_soc", "Ladda då bara upp till", 50, 0, 100, 1, "%"), solar_enabled=True),
        ],
    },
    {
        "id": "ev", "title": "Elbil", "icon": "car", "group": "strategy",
        "description": "Laddboxen sköter själv när och hur bilen laddas. Bilen syns i energiflödet när laddboxens effekt är vald under Enheter.",
        "fields": [
            _bool("ev_hold_battery", "Använd inte hembatteriet till elbilen", True,
                  "Medan bilen laddar hålls hembatteriet (kräver scen för Håll batteri under Enheter). "
                  "Laddning avgörs av bilens status och laddboxens effekt."),
            _bool("ev_enabled", "Styr laddströmmen efter effektgränsen", False,
                  "Av = laddboxen sköter laddningen helt själv. På = tillägget sänker laddströmmen eller pausar så att "
                  "huset + bilen håller sig under effektgränsen. Kräver laddström under Enheter."),
            _show(_select("ev_phases", "Laddboxen laddar på", "3", [("3", "3 faser"), ("1", "1 fas")]), ev_enabled=True),
            _show(_num("ev_voltage", "Spänning", 230, 200, 250, 1, "V"), ev_enabled=True),
            _show(_num("ev_min_current", "Lägsta laddström", 6, 6, 16, 1, "A",
                       "Bilar kan inte ladda under 6 A. Räcker inte utrymmet pausas laddningen."), ev_enabled=True),
            _show(_num("ev_max_current", "Högsta laddström", 16, 6, 32, 1, "A",
                       "Laddboxens/säkringens gräns."), ev_enabled=True),
            _show(_select("ev_priority", "När både bil och hembatteri vill ladda från nät", "car",
                          [("car", "Bilen först"), ("battery", "Hembatteriet först")]), ev_enabled=True),
            _show(_num("ev_min_interval_s", "Minsta tid mellan höjningar av laddström", 30, 5, 600, 5, "s",
                       "Sänkningar sker direkt. Höjningar mer sällan för att inte slita på laddboxen."), ev_enabled=True),
        ],
    },
    {
        "id": "general", "title": "Allmänt", "icon": "cog", "group": "strategy",
        "fields": [
            _bool("dry_run", "Simuleringsläge", True,
                  "Allt räknas ut och visas, men inga scener aktiveras och inga värden skrivs till invertern. Stäng av när du har kontrollerat att besluten ser rätt ut."),
            _num("interval_s", "Uppdateringsintervall", 10, 5, 120, 1, "s"),
            _num("min_mode_time_s", "Minsta tid mellan lägesbyten", 120, 0, 3600, 10, "s",
                 "Skyddar mot fladder. Gäller inte manuella lägen eller när elbilen börjar ladda – de går alltid direkt."),
            _num("reassert_min", "Återaktivera aktuell scen var", 15, 0, 1440, 1, "min",
                 "Om läget ändrats utanför systemet (t.ex. i appen) sätts det tillbaka. 0 = av."),
        ],
    },
    {
        "id": "sensors", "title": "Sensorer", "icon": "sensor", "group": "entities",
        "description": "Välj sensorer från dina befintliga integrationer (t.ex. mkaiser Sungrow, Nord Pool, Forecast.Solar).",
        "fields": [
            _entity("ent_soc", "Batteriets laddnivå (SOC %)", POWER_SENSOR, required=True),
            _entity("ent_grid", "Nät – import eller nettoeffekt", POWER_SENSOR,
                    "Positivt värde ska betyda köp från nät. Har du separata sensorer för import och export väljer du import här."),
            _entity("ent_grid_export", "Nät – export (om separat sensor)", POWER_SENSOR),
            _bool("grid_invert", "Invertera tecken på nätsensorn", False, "Slå på om sensorn visar export som positivt."),
            _entity("ent_battery", "Batteri – urladdning eller nettoeffekt", POWER_SENSOR,
                    "Positivt värde ska betyda urladdning. Har du separata sensorer väljer du urladdning här."),
            _entity("ent_battery_charge", "Batteri – laddning (om separat sensor)", POWER_SENSOR),
            _bool("battery_invert", "Invertera tecken på batterisensorn", False, "Slå på om sensorn visar laddning som positivt."),
            _entity("ent_pv", "Solproduktion (effekt)", POWER_SENSOR),
            _entity("ent_load", "Husets förbrukning (effekt)", POWER_SENSOR, "Valfri – räknas annars ut från övriga sensorer."),
            _entity("ent_price", "Elpris", POWER_SENSOR, required=True),
            _select("price_source", "Elprisets källa", "auto",
                    [("auto", "Automatiskt (rekommenderas)"),
                     ("attributes", "Prislista i sensorns attribut (Nordpool HACS, Entso-e m.fl.)"),
                     ("nordpool_official", "Officiella Nord Pool-integrationen")]),
            _select("solar_source", "Solprognosens källa", "solcast",
                    [("solcast", "Solcast"), ("forecast_solar", "Forecast.Solar"), ("custom", "Egna sensorer (kWh)")],
                    "Används när 'Använd solprognos' är på under Strategi."),
            _show(_select("solcast_scenario", "Solcast-scenario", "estimate",
                          [("estimate", "Mest sannolikt (P50)"), ("estimate10", "Försiktigt (P10) – laddar mer från nät"),
                           ("estimate90", "Optimistiskt (P90) – litar mer på solen")],
                          "P10 betyder att det med 90 % sannolikhet blir minst så mycket sol."),
                  solar_source="solcast"),
            _entity("ent_solar_today", "Solprognos idag (kWh)", POWER_SENSOR,
                    "Solcast: sensor.solcast_pv_forecast_forecast_today · Forecast.Solar: sensor.energy_production_today"),
            _entity("ent_solar_tomorrow", "Solprognos imorgon (kWh)", POWER_SENSOR,
                    "Solcast: sensor.solcast_pv_forecast_forecast_tomorrow · Forecast.Solar: sensor.energy_production_tomorrow"),
        ],
    },
    {
        "id": "control", "title": "Styrning", "icon": "control", "group": "entities",
        "description": "Scener (eller skript) som systemet aktiverar för respektive läge, och reglage för effekt.",
        "fields": [
            _entity("scene_charge", "Ladda från nät", SCENE_DOMAINS, required=True),
            _entity("scene_peak", "Självförbrukning med toppkapning", SCENE_DOMAINS,
                    "Används för självförbrukning när 'Kapa effekttoppar med batteriet' är på. "
                    "mkaiser: scene.self_consumption_mode_max_battery_discharge"),
            _entity("ent_discharge_start", "Startgräns för urladdning", NUMBER_DOMAINS,
                    "Sätts till vald effekt under Strategi → Effekttoppar. mkaiser: number.battery_discharging_start_power"),
            _entity("scene_self_consumption", "Självförbrukning (utan toppkapning)", SCENE_DOMAINS,
                    "Används när toppkapningen är avstängd, och som reserv om scenen ovan saknas."),
            _entity("scene_hold", "Håll batteri (ingen urladdning)", SCENE_DOMAINS,
                    "Valfri – saknas den används självförbrukning istället."),
            _entity("scene_discharge", "Tvingad urladdning", SCENE_DOMAINS, "Valfri."),
            _entity("scene_disabled", "När systemet stängs av", SCENE_DOMAINS,
                    "Valfri – aktiveras en gång när du inaktiverar systemet, t.ex. självförbrukning."),
            _entity("ent_charge_power", "Reglage för laddeffekt", NUMBER_DOMAINS,
                    "Sätts automatiskt till rätt effekt (dag/natt, begränsad av effektgränsen)."),
            _entity("ent_discharge_power", "Reglage för urladdningseffekt", NUMBER_DOMAINS, "Valfri."),
            _entity("ent_enable", "På/av-brytare i Home Assistant", BOOL_DOMAINS,
                    "Valfri – en input_boolean som speglar systemets på/av, så du kan styra det från automationer och dashboards."),
        ],
    },
    {
        "id": "ev_entities", "title": "Elbil", "icon": "car", "group": "entities",
        "description": "go-e Charger (go-eCharger APIv2 Connect) och bilen (t.ex. Polestar).",
        "fields": [
            _entity("ent_ev_power", "Laddboxens effekt", POWER_SENSOR, "go-e: 'Power total' (sensor.goe_…_nrg_11)."),
            _entity("ent_ev_status", "Bilens status", POWER_SENSOR,
                    "go-e: 'Car state' (sensor.goe_…_car_value). Visar om bilen laddar."),
            _entity("ent_ev_current", "Laddström", NUMBER_DOMAINS + POWER_SENSOR,
                    "En sensor visar laddströmmen vid bilen. Ska tillägget styra laddströmmen krävs reglaget "
                    "number.goe_…_amp (Requested current)."),
            _entity("ent_ev_control", "Start/stopp av laddning", EV_CONTROL_DOMAINS,
                    "go-e: 'Force state' (select.goe_…_frc). Går även med en brytare (switch/input_boolean)."),
            _show_if_select(_option("ev_pause_option", "…värde för PAUSA", "ent_ev_control",
                                    "go-e: 1 = Off (stoppa laddning).")),
            _show_if_select(_option("ev_resume_option", "…värde för TILLÅT laddning", "ent_ev_control",
                                    "go-e: 0 = Neutral (laddboxen bestämmer själv). Välj inte 2 = On, då tvingas laddning.")),
            _entity("scene_ev_pause", "Alternativ: scen för att pausa", SCENE_DOMAINS,
                    "Behövs bara om du inte valt start/stopp ovan."),
            _entity("scene_ev_resume", "Alternativ: scen för att tillåta laddning", SCENE_DOMAINS),
            _entity("ent_ev_soc", "Bilens laddnivå", POWER_SENSOR, "Valfri – Polestar: sensor.polestar_…_battery_charge_level."),
        ],
    },
]

FIELDS = {f["key"]: f for s in SECTIONS for f in s["fields"]}
DEFAULTS = {k: f["default"] for k, f in FIELDS.items()}

_ENTITY_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# Kända namn från mkaiser/Sungrow, Nord Pool och Forecast.Solar – används av "Föreslå"-knappen.
SUGGESTIONS = {
    "ent_soc": ["sensor.battery_level", "sensor.battery_level_nominal", "sensor.battery_soc"],
    "ent_grid": ["sensor.import_power", "sensor.meter_active_power"],
    "ent_grid_export": ["sensor.export_power"],
    "ent_battery": ["sensor.battery_discharging_power"],
    "ent_battery_charge": ["sensor.battery_charging_power"],
    "ent_pv": ["sensor.total_dc_power", "sensor.pv_power"],
    "ent_load": ["sensor.load_power"],
    "ent_solar_today": ["sensor.solcast_pv_forecast_forecast_today", "sensor.energy_production_today"],
    "ent_solar_tomorrow": ["sensor.solcast_pv_forecast_forecast_tomorrow", "sensor.energy_production_tomorrow"],
    "ent_charge_power": ["input_number.set_sg_forced_charge_discharge_power",
                         "input_number.set_sg_battery_forced_charge_discharge_power",
                         "number.battery_forced_charge_discharge_power"],
    "ent_discharge_power": ["input_number.set_sg_battery_max_discharge_power"],
    "scene_peak": ["scene.self_consumption_mode_max_battery_discharge"],
    "ent_discharge_start": ["number.battery_discharging_start_power"],
}


# Mönster för entiteter vars namn innehåller ett serienummer (go-e, Polestar).
SUGGEST_PATTERNS = {
    "ent_ev_power": [r"^sensor\.goe_\w+_nrg_11$", r"^sensor\.goe_\w+_power\w*$"],
    "ent_ev_status": [r"^sensor\.goe_\w+_car_value$"],
    "ent_ev_current": [r"^sensor\.goe_\w+_amp$", r"^number\.goe_\w+_amp$"],
    "ent_ev_control": [r"^select\.goe_\w+_frc$"],
    "ent_ev_soc": [r"^sensor\.polestar_\w*battery_charge_level$", r"^sensor\.polestar_\w*_soc$"],
}


# go-e API v2: frc (Force state) 0 = Neutral (laddboxen bestämmer), 1 = Off (stopp), 2 = On (tvinga).
GOE_FRC_LABELS = {"0": "Neutral – laddboxen bestämmer", "1": "Off – stoppa laddning", "2": "On – tvinga laddning"}


def guess_ev_options(entity_id: str, options: list) -> dict:
    """Gissar värdena för paus/tillåt utifrån entitetens alternativ."""
    import re
    opts = [str(o) for o in options or []]
    if entity_id.endswith("_frc") and {"0", "1"} <= set(opts):
        return {"ev_pause_option": "1", "ev_resume_option": "0"}
    out = {}
    pause = next((o for o in opts if re.search(r"\b(off|aus|av|stop|don)", o, re.I)), None)
    resume = next((o for o in opts if re.search(r"neutral", o, re.I)), None)
    if pause:
        out["ev_pause_option"] = pause
    if resume:
        out["ev_resume_option"] = resume
    return out


def _visible(field: dict, values: dict) -> bool:
    cond = field.get("show_if") or {}
    return all(values.get(k) == v for k, v in cond.items())


def validate(raw: dict, base: dict | None = None) -> tuple[dict, dict]:
    """Returnerar (rensade värden, fel per fält). Okända nycklar ignoreras."""
    values = dict(base or DEFAULTS)
    errors: dict[str, str] = {}
    for key, field in FIELDS.items():
        if key not in raw:
            continue
        v = raw[key]
        t = field["type"]
        try:
            if t == "number":
                if v is None or (isinstance(v, str) and v.strip() == ""):
                    raise ValueError("Värde saknas")
                if isinstance(v, bool):
                    raise ValueError("Ogiltigt tal")
                num = float(str(v).replace(",", "."))
                if num != num or num in (float("inf"), float("-inf")):
                    raise ValueError("Ogiltigt tal")
                if num < field["min"] or num > field["max"]:
                    raise ValueError(f"Måste vara mellan {field['min']} och {field['max']}")
                if float(field["step"]).is_integer():
                    num = int(round(num))
                values[key] = num
            elif t == "bool":
                if isinstance(v, bool):
                    values[key] = v
                elif str(v).lower() in ("true", "1", "on", "yes"):
                    values[key] = True
                elif str(v).lower() in ("false", "0", "off", "no"):
                    values[key] = False
                else:
                    raise ValueError("Ogiltigt värde")
            elif t == "select":
                allowed = [o["value"] for o in field["options"]]
                if str(v) not in allowed:
                    raise ValueError("Ogiltigt val")
                values[key] = str(v)
            elif t == "entity":
                v = (v or "").strip()
                if v and not _ENTITY_RE.match(v):
                    raise ValueError("Ogiltigt entitets-id")
                if v and v.split(".")[0] not in field["domains"]:
                    raise ValueError("Fel typ av entitet – tillåtet: " + ", ".join(field["domains"]))
                values[key] = v
            elif t == "option":
                v = str(v or "").strip()
                if len(v) > 200:
                    raise ValueError("För långt värde")
                values[key] = v
            elif t == "time":
                v = str(v).strip()
                if not _TIME_RE.match(v):
                    raise ValueError("Ange tid som TT:MM")
                values[key] = v
        except (ValueError, TypeError) as err:
            errors[key] = str(err) or "Ogiltigt värde"

    # Logiska kontroller mellan fält
    if values["min_soc"] > values["reserve_soc"]:
        errors.setdefault("reserve_soc", "Effektreserven kan inte vara lägre än lägsta nivå")
    if values["reserve_soc"] > values["target_soc"]:
        errors.setdefault("target_soc", "Laddmålet måste vara minst lika högt som effektreserven")
    if values["solar_target_soc"] > values["target_soc"] and values["solar_enabled"]:
        errors.setdefault("solar_target_soc", "Bör vara lägre än ordinarie laddmål")
    if values["ev_min_current"] > values["ev_max_current"]:
        errors.setdefault("ev_max_current", "Högsta laddström måste vara minst lika hög som lägsta")
    if values["sell_enabled"] and values["sell_min_soc"] < values["min_soc"]:
        errors.setdefault("sell_min_soc", "Kan inte vara lägre än batteriets lägsta nivå")
    return values, errors


class SettingsStore:
    def __init__(self, path: str):
        self.path = path
        self.values = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                raw = json.load(fh)
        except (OSError, ValueError) as err:
            _LOG.error("Kunde inte läsa inställningar (%s) – använder standardvärden", err)
            return
        values, errors = validate(raw)
        for key in errors:  # Behåll standardvärde för fält som inte går att läsa
            if key in raw and key in FIELDS:
                _LOG.warning("Ignorerar ogiltig inställning %s=%r: %s", key, raw.get(key), errors[key])
        # Kontroller mellan fält ska inte kasta bort en annars giltig fil
        self.values = values

    def update(self, raw: dict) -> dict:
        values, errors = validate(raw, self.values)
        if errors:
            return errors
        self.values = values
        self._write()
        return {}

    def _write(self) -> None:
        directory = os.path.dirname(self.path) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".settings")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.values, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, self.path)

    def __getitem__(self, key):
        return self.values[key]

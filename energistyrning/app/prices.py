"""Läser elpriser från olika integrationer och gör om dem till en gemensam lista av perioder.

Nytt prisformat? Lägg till nycklarna i ATTRIBUTE_KEYS / START_KEYS / VALUE_KEYS,
eller en egen parser-funktion, så fungerar resten av systemet som vanligt.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone, tzinfo

from .strategy import Slot

# (nyckel för idag, nyckel för imorgon) – testas i ordning, första som finns används.
ATTRIBUTE_KEYS = [
    ("raw_today", "raw_tomorrow"),          # Nordpool (HACS), Energi Data Service
    ("prices_today", "prices_tomorrow"),    # Entso-e
    ("today", "tomorrow"),                  # Nordpool (HACS) – lista med tal
    ("prices", None),                       # Diverse
    ("data", None),
    ("forecast", None),
]
START_KEYS = ("start", "time", "hour", "startsAt", "start_time", "from", "datetime")
END_KEYS = ("end", "end_time", "to", "endsAt")
VALUE_KEYS = ("value", "price", "total", "price_per_kwh", "price_ct_per_kwh")


def _parse_dt(value, tz: tzinfo) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def _to_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _day_bounds(day: date, tz: tzinfo) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(timezone.utc)
    nxt = day + timedelta(days=1)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz).astimezone(timezone.utc)
    return start, end


def _parse_number_list(values: list, day: date, tz: tzinfo) -> list[Slot]:
    start, end = _day_bounds(day, tz)
    if not values:
        return []
    step = (end - start) / len(values)  # Hanterar 24/96 st och sommar-/vintertid (23/25 h)
    out = []
    for i, v in enumerate(values):
        p = _to_float(v)
        if p is None:
            continue
        out.append(Slot(start + step * i, start + step * (i + 1), p))
    return out


def _parse_dict_list(items: list, tz: tzinfo) -> list[Slot]:
    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = next((_parse_dt(item[k], tz) for k in START_KEYS if k in item), None)
        end = next((_parse_dt(item[k], tz) for k in END_KEYS if k in item), None)
        price = next((_to_float(item[k]) for k in VALUE_KEYS if k in item), None)
        if start is None or price is None:
            continue
        rows.append([start, end, price])
    rows.sort(key=lambda r: r[0])
    for i, row in enumerate(rows):
        if row[1] is None:
            if i + 1 < len(rows):
                row[1] = rows[i + 1][0]
            elif i > 0:
                row[1] = row[0] + (rows[i - 1][1] - rows[i - 1][0])
            else:
                row[1] = row[0] + timedelta(hours=1)
    return [Slot(s, e, p) for s, e, p in rows if e > s]


def _parse_any(value, day: date, tz: tzinfo) -> list[Slot]:
    if not isinstance(value, list) or not value:
        return []
    if any(isinstance(v, dict) for v in value):
        return _parse_dict_list(value, tz)
    return _parse_number_list(value, day, tz)


def _merge(slots: list[Slot]) -> list[Slot]:
    by_start: dict[datetime, Slot] = {}
    for s in slots:
        by_start[s.start] = s
    merged = sorted(by_start.values(), key=lambda s: s.start)
    # Ta bort överlappande perioder (behåll den tidigaste)
    out: list[Slot] = []
    for s in merged:
        if out and s.start < out[-1].end:
            continue
        out.append(s)
    return out


def parse_price_attributes(attrs: dict, now: datetime, tz: tzinfo) -> list[Slot]:
    """Hittar prislistan i en sensors attribut."""
    today = now.astimezone(tz).date()
    for key_today, key_tomorrow in ATTRIBUTE_KEYS:
        if key_today not in attrs:
            continue
        slots = _parse_any(attrs.get(key_today), today, tz)
        if not slots:
            continue
        if key_tomorrow:
            # Nordpool HACS: imorgon är ogiltig innan priserna publicerats
            if attrs.get("tomorrow_valid", True) is not False:
                slots += _parse_any(attrs.get(key_tomorrow), today + timedelta(days=1), tz)
        return _merge(slots)
    return []


def parse_nordpool_official(response: dict, divisor: float = 1000.0) -> list[Slot]:
    """Svar från nordpool.get_prices_for_date: {"SE3": [{"start","end","price"}]} i valuta/MWh."""
    if not isinstance(response, dict):
        return []
    data = response.get("service_response", response)
    if not isinstance(data, dict):
        return []
    slots: list[Slot] = []
    for _area, items in data.items():
        if isinstance(items, list):
            for s in _parse_dict_list(items, timezone.utc):
                s.price = s.price / divisor
                slots.append(s)
            break  # Första området räcker
    return _merge(slots)

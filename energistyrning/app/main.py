"""Webbserver (Ingress) + start av styrloopen."""
from __future__ import annotations

import asyncio
import logging
import os

from aiohttp import web

from . import strategy as st
from .controller import Controller
from .ha_client import HAClient, HAError
import re

from .settings import GOE_FRC_LABELS, SECTIONS, SUGGEST_PATTERNS, SUGGESTIONS, SettingsStore, guess_ev_options

VERSION = "1.5.1"
WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
INGRESS_IPS = {"172.30.32.2", "127.0.0.1", "::1"}

_LOG = logging.getLogger("energistyrning")


@web.middleware
async def only_ingress(request: web.Request, handler):
    if request.app["restrict"] and request.remote not in INGRESS_IPS:
        raise web.HTTPForbidden(text="Endast åtkomst via Home Assistant")
    resp = await handler(request)
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def _ctl(request) -> Controller:
    return request.app["controller"]


async def _body(request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise web.HTTPBadRequest(text="Ogiltig JSON")
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text="Ogiltig JSON")
    return body


async def index(request):
    with open(os.path.join(WEB_DIR, "index.html"), encoding="utf-8") as fh:
        html = fh.read().replace("{{VERSION}}", VERSION)
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-cache"})


async def get_status(request):
    return web.json_response(_ctl(request).status)


async def get_settings(request):
    return web.json_response({"sections": SECTIONS, "values": request.app["settings"].values,
                              "option_labels": {"_frc": GOE_FRC_LABELS}})


async def post_settings(request):
    body = await _body(request)
    ctl = _ctl(request)
    async with ctl.lock:
        errors = request.app["settings"].update(body)
    if errors:
        return web.json_response({"errors": errors}, status=400)
    await ctl.settings_changed()
    return web.json_response({"ok": True, "values": request.app["settings"].values})


async def post_start_power(request):
    """Snabbjustering av toppkapningens startgräns från översikten (utan att lägesbytet startas om)."""
    body = await _body(request)
    ctl = _ctl(request)
    async with ctl.lock:
        errors = request.app["settings"].update({"discharge_start_w": body.get("watts")})
        if not errors:
            ctl.add_log(f"Startgräns för toppkapning ändrad till {request.app['settings']['discharge_start_w']} W")
    if errors:
        return web.json_response({"errors": errors}, status=400)
    ctl.wake.set()
    return web.json_response({"ok": True, "watts": request.app["settings"]["discharge_start_w"]})


async def get_entities(request):
    try:
        states = await request.app["ha"].get_states()
    except HAError as err:
        return web.json_response({"error": str(err)}, status=502)
    out = []
    for s in states:
        eid = s.get("entity_id", "")
        attrs = s.get("attributes") or {}
        out.append({
            "id": eid,
            "name": attrs.get("friendly_name") or eid,
            "state": s.get("state"),
            "unit": attrs.get("unit_of_measurement") or "",
            "device_class": attrs.get("device_class") or "",
            "options": [str(o) for o in attrs["options"]] if isinstance(attrs.get("options"), list) else None,
        })
    out.sort(key=lambda e: e["id"])
    return web.json_response(out)


async def post_suggest(request):
    """Föreslår kända mkaiser/Nordpool/Forecast.Solar-entiteter som finns i din HA."""
    try:
        states = await request.app["ha"].get_states()
    except HAError as err:
        return web.json_response({"error": str(err)}, status=502)
    existing = {s.get("entity_id") for s in states}
    found = {}
    for key, candidates in SUGGESTIONS.items():
        hit = next((c for c in candidates if c in existing), None)
        if hit:
            found[key] = hit
    for key, patterns in SUGGEST_PATTERNS.items():
        for pat in patterns:
            hit = sorted(e for e in existing if e and re.match(pat, e))
            if hit:
                found[key] = hit[0]
                break
    ctl = found.get("ent_ev_control")
    if ctl:
        opts = next((s.get("attributes", {}).get("options") for s in states if s.get("entity_id") == ctl), None) or []
        found.update(guess_ev_options(ctl, opts))
    solar = found.get("ent_solar_tomorrow") or found.get("ent_solar_today") or ""
    if solar.startswith("sensor.solcast"):
        found["solar_source"] = "solcast"
    elif solar.startswith("sensor.energy_production"):
        found["solar_source"] = "forecast_solar"
    nordpool = sorted(e for e in existing if e and e.startswith("sensor.nordpool"))
    if nordpool:
        found["ent_price"] = nordpool[0]
    return web.json_response(found)


async def post_enabled(request):
    body = await _body(request)
    await _ctl(request).set_enabled(bool(body.get("enabled")))
    return web.json_response({"ok": True})


async def post_override(request):
    body = await _body(request)
    mode = body.get("mode")
    if mode is not None and mode not in st.MODES:
        return web.json_response({"error": "Okänt läge"}, status=400)
    try:
        minutes = max(0, min(7 * 24 * 60, int(body.get("minutes") or 0)))
    except (TypeError, ValueError):
        return web.json_response({"error": "Ogiltig tid"}, status=400)
    await _ctl(request).set_override(mode, minutes)
    return web.json_response({"ok": True})


async def post_test_scene(request):
    body = await _body(request)
    eid = str(body.get("entity_id") or "")
    if eid.split(".")[0] not in ("scene", "script"):
        return web.json_response({"error": "Endast scener och skript kan testas"}, status=400)
    try:
        await _ctl(request).test_scene(eid)
    except HAError as err:
        return web.json_response({"error": str(err)}, status=502)
    return web.json_response({"ok": True})


async def on_startup(app):
    app["task"] = asyncio.create_task(app["controller"].run())


async def on_cleanup(app):
    app["task"].cancel()
    app["controller"].save_state()
    await app["ha"].close()


def create_app() -> web.Application:
    demo = os.environ.get("DEMO") == "1"
    data_dir = os.environ.get("DATA_DIR", "/data")
    if demo:
        from .demo import FakeHA, write_demo_settings
        ha = FakeHA()
        write_demo_settings(os.path.join(data_dir, "settings.json"))
    else:
        ha = HAClient()
    settings = SettingsStore(os.path.join(data_dir, "settings.json"))
    controller = Controller(ha, settings, data_dir, VERSION)

    app = web.Application(middlewares=[only_ingress])
    app["restrict"] = bool(os.environ.get("SUPERVISOR_TOKEN")) and not demo
    app["ha"], app["settings"], app["controller"] = ha, settings, controller
    app.router.add_get("/", index)
    app.router.add_get("/api/status", get_status)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_post("/api/settings", post_settings)
    app.router.add_post("/api/start_power", post_start_power)
    app.router.add_get("/api/entities", get_entities)
    app.router.add_post("/api/suggest", post_suggest)
    app.router.add_post("/api/enabled", post_enabled)
    app.router.add_post("/api/override", post_override)
    app.router.add_post("/api/test_scene", post_test_scene)
    app.router.add_static("/static/", WEB_DIR)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    port = int(os.environ.get("PORT", "8099"))
    _LOG.info("Energistyrning %s startar på port %s", VERSION, port)
    web.run_app(create_app(), host="0.0.0.0", port=port, access_log=None, print=None)


if __name__ == "__main__":
    main()

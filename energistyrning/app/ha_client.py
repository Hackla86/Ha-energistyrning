"""Tunn klient mot Home Assistants REST/WebSocket-API.

Inuti ett tillägg används Supervisor-proxyn (SUPERVISOR_TOKEN).
För utveckling utanför HA kan HA_URL + HA_TOKEN (long-lived token) sättas.
"""
from __future__ import annotations

import asyncio
import logging
import os

import aiohttp

_LOG = logging.getLogger(__name__)


class HAError(Exception):
    pass


class HAClient:
    def __init__(self):
        token = os.environ.get("SUPERVISOR_TOKEN")
        if token:
            self.base = "http://supervisor/core/api"
            self.ws_url = "ws://supervisor/core/websocket"
        else:
            url = os.environ.get("HA_URL", "http://homeassistant.local:8123").rstrip("/")
            token = os.environ.get("HA_TOKEN", "")
            self.base = url + "/api"
            self.ws_url = url.replace("http", "ws", 1) + "/api/websocket"
        self.token = token
        self._session: aiohttp.ClientSession | None = None

    async def _sess(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
                timeout=aiohttp.ClientTimeout(total=20),
            )
        return self._session

    async def close(self):
        if self._session:
            await self._session.close()

    async def _request(self, method: str, path: str, **kw):
        sess = await self._sess()
        try:
            async with sess.request(method, self.base + path, **kw) as resp:
                if resp.status == 404:
                    return None
                if resp.status >= 400:
                    text = (await resp.text()).strip()
                    raise HAError(f"HTTP {resp.status} från {path.split('?')[0]}" + (f": {text[:200]}" if text else ""))
                if resp.content_type == "application/json":
                    return await resp.json()
                return await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise HAError(f"{method} {path}: {err!s}") from err

    async def get_config(self) -> dict:
        return await self._request("GET", "/config") or {}

    async def get_states(self) -> list[dict]:
        return await self._request("GET", "/states") or []

    async def get_state(self, entity_id: str) -> dict | None:
        if not entity_id:
            return None
        return await self._request("GET", f"/states/{entity_id}")

    async def call_service(self, domain: str, service: str, data: dict, return_response: bool = False):
        path = f"/services/{domain}/{service}" + ("?return_response" if return_response else "")
        return await self._request("POST", path, json=data)

    async def set_state(self, entity_id: str, state, attributes: dict) -> None:
        await self._request("POST", f"/states/{entity_id}", json={"state": state, "attributes": attributes})

    async def ws_command(self, payload: dict) -> dict | list | None:
        """Kör ett enstaka WebSocket-kommando (för saker som saknas i REST-API:t)."""
        sess = await self._sess()
        try:
            async with sess.ws_connect(self.ws_url, heartbeat=30) as ws:
                msg = await ws.receive_json(timeout=10)
                if msg.get("type") == "auth_required":
                    await ws.send_json({"type": "auth", "access_token": self.token})
                    msg = await ws.receive_json(timeout=10)
                if msg.get("type") != "auth_ok":
                    raise HAError("WebSocket-autentisering misslyckades")
                await ws.send_json({"id": 1, **payload})
                while True:
                    msg = await ws.receive_json(timeout=15)
                    if msg.get("id") == 1 and msg.get("type") == "result":
                        if not msg.get("success"):
                            raise HAError(str(msg.get("error")))
                        return msg.get("result")
        except (aiohttp.ClientError, asyncio.TimeoutError, TypeError, ValueError) as err:
            raise HAError(f"WebSocket: {err!s}") from err

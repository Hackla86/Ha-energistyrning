# Energistyrning – Home Assistant-tillägg

Smart styrning av hembatteri efter elpris, effekttariff och solprognos, med ett eget webbgränssnitt i Home Assistant.

## Installera

![Översikt](skarmdumpar/1-oversikt.png)

### Alternativ A – lokalt (snabbast)
1. Installera tillägget **Samba share** eller **Advanced SSH & Web Terminal** i Home Assistant.
2. Kopiera mappen `energistyrning/` till `/addons/` på Home Assistant-datorn (`\\homeassistant\addons\energistyrning`).
3. Gå till **Inställningar → Tillägg (Apps) → Tilläggsbutik**, klicka **⋮ → Sök efter uppdateringar**.
4. **Energistyrning** dyker upp under *Lokala tillägg*. Installera, starta och aktivera *Visa i sidomenyn*.

### Alternativ B – via GitHub
I tilläggsbutiken: **⋮ → Repositories**, klistra in `https://github.com/Hackla86/ha-energistyrning` och klicka **Lägg till**.

## Utveckling

```bash
cd energistyrning
python -m venv .venv && .venv/bin/pip install aiohttp tzdata pytest
.venv/bin/python -m pytest tests            # enhets- och integrationstester
DEMO=1 DATA_DIR=./demo_data .venv/bin/python -m app.main   # demo med simulerad HA på http://localhost:8099
HA_URL=http://homeassistant.local:8123 HA_TOKEN=<long-lived token> DATA_DIR=./dev_data .venv/bin/python -m app.main
```

### Struktur
| Fil | Innehåll |
|---|---|
| `app/settings.py` | Alla inställningar. **Lägg till ett fält här så syns det automatiskt i GUI:t.** |
| `app/strategy.py` | All beslutslogik (ren Python, enhetstestad). |
| `app/prices.py` | Läser prislistor från Nordpool (HACS), officiella Nord Pool, Entso-e m.fl. |
| `app/controller.py` | Styrloopen: läser HA, kör strategin, aktiverar scener och sätter effekt. |
| `app/ha_client.py` | REST/WebSocket mot Home Assistant. |
| `app/web/` | Webbgränssnittet (ingen byggprocess, inga externa beroenden). |
| `app/demo.py` | Simulerad HA för demo och tester. |

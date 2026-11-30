# Energistyrning – projektkontext

Home Assistant-tillägg (Python 3.12 + aiohttp, webbgränssnitt i ren JS via Ingress) som styr hembatteriet
efter elpris, effekttariff och solprognos. All text i GUI och loggar är på svenska.

## Användarens anläggning
- Sungrow-växelriktare, sensorer och styrning via **mkaiser**-integrationen (Modbus).
- Effekttariff → effekttoppar ska kapas. Elpris från Nordpool. Solprognos från **Solcast**.
- Laddning/urladdning/självförbrukning styrs via **scener som användaren väljer i GUI:t**. Laddeffekt sätts via ett number/input_number.
- HA står på en annan plats → installeras via GitHub-repot `Hackla86/ha-energistyrning` (tilläggsbutik → Repositories).

## Struktur
- `energistyrning/app/settings.py` – alla inställningar. Nytt fält här = syns automatiskt i GUI:t.
- `energistyrning/app/strategy.py` – all beslutslogik (ren, testbar). Prioritet: manuellt > effekttopp > prisplan.
- `energistyrning/app/prices.py` – prislistor (Nordpool HACS, officiella Nord Pool, Entso-e …).
- `energistyrning/app/forecast.py` – solprognos (Solcast P10/P50/P90, Forecast.Solar, egna sensorer).
- `energistyrning/app/controller.py` – styrloopen mot HA. `ha_client.py` – REST/WebSocket.
- `energistyrning/app/web/` – GUI. `app/demo.py` – simulerad HA (DEMO=1).

## Arbetssätt
- Kör tester: `cd energistyrning && python -m pytest tests` (kräver aiohttp, tzdata, pytest).
- Demo: `DEMO=1 DATA_DIR=./demo_data python -m app.main` → http://127.0.0.1:8099
  eller `podman build -t energistyrning-test energistyrning && podman run --rm -p 8099:8099 -e DEMO=1 -e DATA_DIR=/tmp/demo energistyrning-test`.
- Vid ändring: höj `version` i `energistyrning/config.yaml` **och** `VERSION` i `app/main.py`, uppdatera `CHANGELOG.md`, så kan användaren klicka Uppdatera i HA.
- Tillägget startar i simuleringsläge – säkerhet först, styr aldrig invertern utan att användaren bett om det.
- Ej verifierat ännu: mot riktig HA, mkaisers exakta entitetsnamn, Solcast-attributen hos användaren, aarch64-bygge.

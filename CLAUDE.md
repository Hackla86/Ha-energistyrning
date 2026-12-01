# Energistyrning – projektkontext

Home Assistant-tillägg (Python 3.12 + aiohttp, webbgränssnitt i ren JS via Ingress) som styr hembatteriet
efter elpris, effekttariff och solprognos. All text i GUI och loggar är på svenska.

## Användarens anläggning
- Sungrow-växelriktare, sensorer och styrning via **mkaiser**-integrationen (Modbus).
- Nätbolag: **Dala Energi** (prislista från 2026-01-01, inkl. moms): effekt 105 kr/kW höglast vinter
  (nov–mar, vardagar 07–19, röda dagar = låglast), 35 kr/kW låglast och höglast sommar. Månadsvärdet är snittet
  av de 3 högsta topparna på olika dygn, separat för hög- och låglast. Överföring 9,0 öre/kWh. Timme eller kvart är inte angivet.
- Effekttariff → effekttoppar ska kapas. Elpris från Nordpool. Solprognos från **Solcast**.
- Laddning/urladdning/självförbrukning styrs via **scener som användaren väljer i GUI:t**. Laddeffekt sätts via ett number/input_number.
- HA står på en annan plats → installeras via GitHub-repot `Hackla86/ha-energistyrning`
  (heter egentligen `Ha-energistyrning`; tilläggsbutik → ⋮ → Kodförråd). Inte via HACS.
- Elpris: Nordpool (troligen HACS-varianten) – källa "Automatiskt" läser prislistan ur sensorns attribut.

## Publicera en ändring
1. Höj version i `energistyrning/config.yaml` och `VERSION` i `energistyrning/app/main.py`, skriv i `CHANGELOG.md`.
2. Kör testerna, commit, `git push origin main`. Push kräver användarens GitHub-token (fine-grained,
   Contents: Read and write på repot). Be användaren skriva in den själv – spara den aldrig i filer eller git-config.
3. Användaren klickar Uppdatera på tillägget i HA.
4. Användaren laddar inte upp via GitHubs webb – det tappade mappar förut.

## Struktur
- `energistyrning/app/settings.py` – alla inställningar. Nytt fält här = syns automatiskt i GUI:t.
- `energistyrning/app/strategy.py` – all beslutslogik (ren, testbar). Prioritet: manuellt > elbil laddar (håll) > prisplan.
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
- Status 2026-12-01: version 1.5.0. Tariffmodellen: `is_highload`/`is_high_season`/`is_day`, `swedish_holidays`, `PeakTracker.cats` + `month_tariff`. Plan-förklaringar i `Plan.notes`. Version 1.4.0 lade till grafen Plan kommande dygn (`st.project_soc`).
  Öppet: användaren tyckte att grafen för nästa dygn 'såg konstig ut' och att ingen nätladdning planerades. Väntar på skärmdump och på förklaringarna från 1.5.0. Nordpool-sensorn har additional_costs 0.402 kr inkl. moms så att den matchar Greenely (verifierat vid ett tillfälle). Toppkapning via växelriktaren och elbil utan laddströmsstyrning.
  Ej verifierat mot användarens riktiga HA: mkaisers exakta entitetsnamn, Solcast-attribut, aarch64-bygge.

## Effekttoppar (från 1.3.0)
- Växelriktaren kapar själv. SELF-läget aktiverar `scene.self_consumption_mode_max_battery_discharge` (inställning `scene_peak`)
  och skriver sedan `number.battery_discharging_start_power` (0–1500 W, `discharge_start_w`). Ordningen är scen först, sedan värdet.
- Snabbjustering på översikten via POST /api/start_power. Den startar inte om läget, och värdet skrivs i alla lägen (`_apply_start_power`).
- Avstängd (`peak_shave_enabled`=false) → vanlig `scene_self_consumption`, startgränsen rörs inte (användarens val).
- Ingen egen toppdetektering längre. `peak_enabled` + gränser dag/natt begränsar bara nätladdning och elbilsström.

## Elbil (go-e Charger V4, 3 faser + Polestar 2)
- Användarens önskan: laddboxen sköter när och hur. Tillägget ska bara se till att bilen inte laddas från hembatteriet
  (`ev_hold_battery` → HOLD, urgent) och visa bilen i energiflödet. `ev_enabled` = valfri laddströmsstyrning, avstängd från början.
- Användarens laddström är en sensor (visning). `ent_ev_current` tar sensor eller number; bara number kan styras.
- Laddning känns igen på `sensor.goe_329756_car_value` ("Charging") eller effekten `sensor.goe_329756_nrg_11` > 500 W.
- Integration: go-eCharger APIv2 Connect (marq24, domän goecharger_api2).
- Entiteter: `sensor.goe_<sn>_nrg_11` (effekt W), `number.goe_<sn>_amp` (6–32 A), `select.goe_<sn>_frc`
  (Force state, råa värden "0"=Neutral/tillåt, "1"=Off/paus, "2"=On/tvinga – använd aldrig 2).
- Integrationens egen PV-överskottsfunktion (`switch.goe_…_fup`) ska vara av när vi styr.

## Idéer / nästa steg (användaren har inte beställt än)
- Automatisk 1/3-fasväxling via `select.goe_<sn>_psm` (options "0","1","2" – betydelse ej bekräftad) så bilen kan ladda vid lågt utrymme.
- Ladda bilen billigaste timmarna före avresetid utifrån Polestarns SOC.
- Solöverskottsladdning av bilen sommartid.

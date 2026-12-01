# Energistyrning

Styr hembatteriet automatiskt utifrån **elpris**, **effekttariff** och **solprognos**.
Systemet fungerar med alla växelriktare som kan styras via scener eller skript i Home Assistant.
Det är byggt och testat med tanke på Sungrow och mkaiser-integrationen.

## Kom igång

1. Öppna **Energistyrning** i sidomenyn (eller *Öppna webbgränssnitt* på tilläggssidan).
2. Gå till **Enheter** och klicka **Hitta Sungrow-/Nordpool-sensorer**. Kontrollera förslagen och komplettera:
   - **SOC**: batteriets laddnivå i %
   - **Nät**: import (+ export om du har separata sensorer, som i mkaiser)
   - **Batteri**: urladdning (+ laddning om de är separata)
   - **Elpris**: Nordpool-sensorn (HACS) eller den officiella Nord Pool-integrationen
   - **Scener** för *Ladda från nät*, *Självförbrukning* och gärna *Håll batteri*
   - **Solprognos**: välj källa (Solcast, Forecast.Solar eller egna sensorer). För Solcast kan du välja
     scenario: P50 (mest sannolikt), P10 (försiktigt) eller P90 (optimistiskt)
   - **Reglage för laddeffekt**, t.ex. `input_number.set_sg_forced_charge_discharge_power`
3. Gå till **Strategi** och ställ in effektgränser, laddeffekt dag/natt och batteriets kapacitet.
4. Slå på systemet med reglaget uppe till höger. Det startar i **simuleringsläge**: allt räknas ut och visas,
   men inga scener aktiveras. Kontrollera under ett dygn att besluten ser rätt ut.
   Stäng sedan av simuleringsläget under *Strategi → Allmänt*.

## Så fattas besluten (i prioritetsordning)

1. **Manuellt läge.** Du väljer Ladda, Självförbrukning, Håll eller Urladda en viss tid direkt i översikten.
2. **Elbilen laddar.** Bilen ska inte laddas från hembatteriet. Medan den laddar hålls batteriet direkt
   (kan stängas av under *Strategi → Elbil*).
3. **Prisplan:**
   - Sammanhängande perioder med pris över gränsen räknas som **dyra**. Då används batteriet.
   - Före varje dyr period väljs de **billigaste perioderna** för nätladdning. Det sker bara om
     `laddpris / verkningsgrad + minsta prisskillnad` är lägre än snittpriset under den dyra perioden.
   - Mellan perioderna **hålls batteriet** om energin behövs senare. Har batteriet mer än som behövs,
     eller laddas det billigare senare, används det direkt.
   - Under **effektreserven** hålls batteriet.
   - Vid **solöverskott** väljs alltid självförbrukning, så att solen laddar batteriet.

## Effekttoppar

Toppkapningen sköts av växelriktaren själv. När *Kapa effekttoppar med batteriet* är på körs
självförbrukningsläget med scenen `scene.self_consumption_mode_max_battery_discharge`, och tillägget sätter
`number.battery_discharging_start_power` till den effekt du väljer (0–1500 W). Batteriet tar då över först
när huset drar mer än startgränsen. Värdet skrivs efter att scenen har aktiverats.
Startgränsen kan också justeras direkt på effektkortet i översikten. Den skrivs till växelriktaren inom några
sekunder i alla lägen, men inte i simuleringsläge.
Stänger du av funktionen används den vanliga självförbrukningsscenen och startgränsen lämnas orörd.

Nätladdningen begränsas automatiskt: `laddeffekt ≤ effektgräns − husets förbrukning − marginal`.
Laddningen kan alltså aldrig själv skapa en ny effekttopp. Om nätsensorn saknas blockeras nätladdning helt.

## Effekttariff

Under **Strategi → Effekttariff** anger du nätbolagets modell. Standardvärdena är Dala Energis (2026):

- Höglast vardagar 07–19. Helger och svenska röda dagar är låglast.
- Högsäsong november–mars: 105 kr/kW för höglast. Övrig tid och låglast: 35 kr/kW.
- Månadsvärdet är snittet av de 3 högsta topparna (en per dygn), räknat separat för höglast och låglast.

"Dagtid" i övriga inställningar (effektgräns och laddeffekt) betyder höglast under högsäsong. Kortet **Effektavgift**
visar månadens toppar och beräknad kostnad.

## Scener med mkaiser (exempel)

```yaml
# Ladda från nät
scene:
  - name: Batteri – ladda från nät
    entities:
      input_select.set_sg_ems_mode: "Forced mode"
      input_select.set_sg_battery_forced_charge_discharge_cmd: "Forced charge"
  - name: Batteri – självförbrukning
    entities:
      input_select.set_sg_ems_mode: "Self-consumption mode (default)"
      input_select.set_sg_battery_forced_charge_discharge_cmd: "Stop (default)"
  - name: Batteri – vila
    entities:
      input_select.set_sg_ems_mode: "Forced mode"
      input_select.set_sg_battery_forced_charge_discharge_cmd: "Stop (default)"
```

Kontrollera de exakta namnen och alternativen i *din* mkaiser-version (Utvecklarverktyg → Tillstånd).

## Elbil (go-e Charger)

Laddboxen sköter själv när och hur bilen laddas. Välj entiteter under **Enheter → Elbil**
(knappen *Hitta …* hittar go-e och Polestar):

- **Laddboxens effekt**: `sensor.goe_<serienr>_nrg_11` (Power total). Visas i energiflödet.
- **Laddström** (valfri): en sensor med laddströmmen i A visas vid bilen.
- **Bilens status**: `sensor.goe_<serienr>_car_value` (Car state). Bilen räknas som laddande när statusen är
  *Charging* eller effekten är över 500 W. Då hålls hembatteriet (kräver scen för *Håll batteri*).

Vill du också att tillägget ska begränsa laddströmmen efter effektgränsen slår du på
*Styr laddströmmen efter effektgränsen* under **Strategi → Elbil** och väljer även:

- **Laddström**: `number.goe_<serienr>_amp` (Requested current)
- **Start/stopp av laddning**: `select.goe_<serienr>_frc` (Force state). Välj sedan värdet för
  *PAUSA* = `1` (Off) och *TILLÅT* = `0` (Neutral). Välj inte `2` (On), som tvingar laddning i listorna, som visar laddboxens egna alternativ.
  En brytare (switch/input_boolean) fungerar också. Scener går fortfarande att använda som alternativ.

Så fungerar det:
- Laddströmmen sätts till `(effektgräns − husets förbrukning utan bil − marginal) / (230 V × faser)`,
  avrundat nedåt och begränsat till lägsta och högsta ström. Sänkningar sker direkt, höjningar högst var 30:e sekund.
- Räcker utrymmet inte till 6 A pausas laddningen. Den startar igen när det finns minst 1 A extra marginal.
- När systemet stängs av återställs laddströmmen till max och laddningen återupptas.

## Status i Home Assistant

Tillägget publicerar `sensor.energistyrning_lage` med aktuellt läge och orsak (attribut `reason`).
Den kan visas på en dashboard eller användas i automationer.
Väljer du en `input_boolean` som på/av-brytare kan systemet även slås av och på från HA.

## Data

Inställningar och logg sparas i tilläggets `/data`-mapp och följer med i säkerhetskopior.

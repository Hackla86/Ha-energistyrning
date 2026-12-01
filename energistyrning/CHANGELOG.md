# Ändringslogg

## 1.5.0
- **Effekttariff enligt nätbolaget** (standardvärden från Dala Energi 2026): höglast vardagar 07–19, där helger och
  svenska röda dagar räknas som låglast. Högsäsong är november–mars. Utanför högsäsongen räknas all tid som "nattetid"
  för effektgräns och laddeffekt. Inställningarna finns under Strategi → Effekttariff.
- Nytt kort **Effektavgift** i översikten: månadens tre högsta dygnstoppar för höglast och låglast var för sig,
  deras snitt och beräknad kostnad i kronor.
- **Varför laddas inte batteriet från nätet?** Under grafen *Plan kommande dygn* förklaras vad som stoppar nätladdningen,
  till exempel att laddscen saknas, att prisskillnaden är för liten, att effektgränsen tar allt utrymme eller att alla
  perioder räknas som dyra. Det står också hur mycket som planeras laddas.
- Grafen *Elpris & plan* visar gränsen för "dyrt" för varje dygn, inte bara för idag.

## 1.4.0
- Ny graf **Plan kommande dygn** i översikten. Den visar de närmaste 24 timmarna som ett band med planerat läge
  (ladda, självförbrukning, håll, urladda) och en kurva med batteriets beräknade laddnivå.
  Håll muspekaren över grafen för att se tid, läge, pris och laddnivå. Beräkningen bygger på uppskattad förbrukning
  och tar inte med solproduktion.

## 1.3.1
- Startgränsen för toppkapning justeras direkt på effektkortet i översikten (knappar, reglage eller inmatning).
  Ändringen skrivs till växelriktaren inom några sekunder, oavsett läge. Kortet visar också växelriktarens nuvarande värde.
- Laddström kan nu vara en sensor (t.ex. `sensor.goe_…_amp`) och visas vid elbilen i energiflödet och på elbilskortet.
  För att tillägget ska styra laddströmmen krävs fortfarande reglaget `number.goe_…_amp`.

## 1.3.0
- **Effekttoppar kapas nu av växelriktaren.** Självförbrukning körs med en egen scen (mkaiser:
  `scene.self_consumption_mode_max_battery_discharge`), och startgränsen för urladdning
  (`number.battery_discharging_start_power`, 0–1500 W) ställs in i GUI:t. Funktionen kan stängas av, och då lämnas startgränsen orörd.
- Tilläggets egen toppdetektering (hysteres, minsta tid, åtgärd vid topp) är borttagen. Effektgränsen dag/natt
  finns kvar och begränsar nätladdning (och elbilen, om den styrs).
- **Elbil:** "Använd inte hembatteriet till elbilen" fungerar nu även när laddboxen sköter laddningen själv.
  Laddning känns igen på bilens status (go-e `car_value`) eller effekten. Batteriet hålls direkt när bilen börjar ladda.
- Styrning av laddströmmen är nu ett separat val, som är avstängt från början.
- Energiflödet visar "laddar" vid elbilen.

## 1.2.2
- go-e "Force state" använder koderna 0/1/2 i go-eCharger APIv2 Connect: listan visar nu 0 = Neutral, 1 = Off, 2 = On och "Hitta"-knappen väljer 1 (paus) och 0 (tillåt).

## 1.2.1
- Laddboxen kan pausas/startas direkt via go-e "Force state" (select) eller en brytare – scener behövs inte längre.
- Värdena för paus/tillåt väljs i en lista med laddboxens egna alternativ.
- Elbilen visas i energiflödet så fort laddboxens effekt-sensor är vald, även om styrningen är avstängd.

## 1.2.0
- Ny modul **Elbil** (go-e Charger): laddströmmen anpassas löpande så att huset + bilen håller sig under effektgränsen, med paus/återupptagning via scener.
- Hembatteriet hålls medan bilen laddar (valbart), så att det inte töms i bilen.
- Valbar prioritet mellan bil och hembatteri vid nätladdning.
- Bilens laddnivå (t.ex. Polestar) och laddboxen visas i översikten och energiflödet.

## 1.1.1
- Ny elpriskälla "Automatiskt" (standard): läser prislistan från sensorns attribut och använder Nord Pool-tjänsten bara om listan saknas.
- Om Nord Pool-tjänsten svarar med fel används prislistan i sensorns attribut när den finns.
- Tydligare felmeddelanden för elpriset.

## 1.1.0
- Val av solprognoskälla: Solcast (med scenario P10/P50/P90), Forecast.Solar eller egna sensorer.
- Solprognosen visas vid solen i energiflödet.

## 1.0.0
- Första versionen: prisplan, effektkapning, solprognos, manuellt läge, energiflöde och simuleringsläge.

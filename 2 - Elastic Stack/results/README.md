# Německá elektroenergetika 2023–2024

Dashboard spojuje celoněmeckou síťovou zátěž a výrobu se srovnáním počasí v šesti lokalitách. Nahoře jsou dva hlavní ukazatele. Následují dvě měsíční řady, četnost záporné zbytkové zátěže, skladba výroby a dva panely pro srovnání dnů, hodin a lokalit. [Bundesnetzagentur / SMARD](https://www.smard.de/en/downloadcenter/download-market-data/), [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api).

Uložené období pokrývá oba zdrojové roky od 1. ledna 2023 do 31. prosince 2024 v pásmu `Europe/Berlin`. V UTC jsou krajní hodnoty `2022-12-31T23:00:00.000Z` a `2024-12-31T22:59:59.999Z` včetně. Rozsah obsahuje 17 544 energetických hodin a 105 264 hodinových pozorování počasí. Hodinové hodnoty výroby a zátěže jsou energie v MWh, měsíční součty jsou v TWh.

![Dashboard v Kibaně 9.6.0 se všemi osmi panely](dashboard-images/dashboard.png)

| Č. | Název | Typ v Lens | Index | Obrázek |
|---|---|---|---|---|
| V1 | Pokrytí spotřeby obnovitelnými zdroji | Gauge | `energy-hourly` | [Snímek V1](dashboard-images/v1.png) |
| V2 | Maximální hodinová síťová zátěž | Metric | `energy-hourly` | [Snímek V2](dashboard-images/v2.png) |
| V3 | Vývoj spotřeby a výroby elektřiny | Spojnicový graf | `energy-hourly` | [Snímek V3](dashboard-images/v3.png) |
| V4 | Vývoj výroby z obnovitelných zdrojů | Skládaný plošný graf | `energy-hourly` | [Snímek V4](dashboard-images/v4.png) |
| V5 | Hodiny se zápornou zbytkovou zátěží | Sloupcový graf | `energy-hourly` | [Snímek V5](dashboard-images/v5.png) |
| V6 | Struktura výroby elektrické energie | Prstencový graf | `energy-hourly` | [Snímek V6](dashboard-images/v6.png) |
| V7 | Průměrná zátěž podle dne a hodiny | Heatmapa | `energy-hourly` | [Snímek V7](dashboard-images/v7.png) |
| V8 | Meteorologické podmínky podle lokalit | Datová tabulka | `energy-weather` | [Snímek V8](dashboard-images/v8.png) |

## Výsledky a interpretace

**V1 – Pokrytí.** Součet obnovitelné výroby představoval 54,96 % součtu síťové zátěže. Ukazatel proto dává větší váhu hodinám s vyšší spotřebou než prostý průměr hodinových poměrů. Nejvyšší pozorovaná hodinová hodnota byla 133,34 %, stupnice končí na 140 % a značka 100 % vyznačuje rovnost obou součtů za výběr.

**V2 – Špička zátěže.** Nejvyšší hodinová hodnota dosáhla 75 508,25 MWh a odpovídá ročnímu maximu roku 2024 z dotazu Q1. Panel sleduje jednotlivé hodinové záznamy, takže se při změně časového filtru mění na maximum nového výběru. [Q1 a jeho interpretace](../../docs/elk-queries.md#q1--špičky-síťové-zátěže).

**V3 – Spotřeba a výroba.** Měsíční součty obou řad dosáhly ve sledovaném období maxima v lednu 2024. Síťová zátěž tehdy činila 44,10 TWh a výroba 45,02 TWh. Rozdíl mezi křivkami srovnává součty sledovaných veličin. Úplná bilance dovozu, vývozu a ostatních toků by vyžadovala další data.

**V4 – Obnovitelné zdroje.** Skládané plochy ukazují složení a celkovou výši obnovitelné výroby za měsíc. V lednu 2024 vyrobil pevninský vítr 15,54 TWh, zatímco červencové maximum fotovoltaiky v roce 2024 bylo 9,31 TWh. Časové rozlišení odpovídá měsíčnímu srovnání v Q4. [Analytické dotazy a výsledky](../../docs/elk-queries.md).

**V5 – Záporná zbytková zátěž.** Filtr zahrnuje jen hodnoty menší než nula. V roce 2023 je takových hodin 51, v roce 2024 je jich 75, ve shodě s Q5. Nejvyšší měsíční četnost má červenec 2023 s 18 hodinami. Devět měsíců má nulu a zůstává na časové ose. Záporná hodnota znamená, že součet výroby pevninského větru, mořského větru a fotovoltaiky převýšil síťovou zátěž. [Datový model](../../docs/elk-data-model.md), [výsledky Q5](q5-negative-residual.json).

**V6 – Skladba výroby.** Osm vzájemně výlučných výsečí má dohromady 891,20 TWh, přesně 891 204 816,25 MWh před zaokrouhlením. Součet výsečí odpovídá součtu `total_generation_mwh`. Největší skupinu tvoří vítr s 280,75 TWh, za ním je uhlí s 215,92 TWh. Jádro používá analytickou řadu podle pravidel datového modelu. [Datový model a pravidla pro jadernou výrobu](../../docs/elk-data-model.md).

**V7 – Profil zátěže.** Všech 168 buněk zobrazuje průměr hodinové zátěže pro jednu kombinaci místní hodiny a dne v týdnu. Nejvyšší průměr je ve středu v 11:00 (63 995,53 MWh), nejnižší v neděli ve 03:00 (37 625,05 MWh). Dny jsou seskupené podle kalendáře včetně svátků. Při změnách času každé skutečné hodině odpovídá jeden zdrojový záznam.

**V8 – Počasí.** Každý řádek shrnuje 17 544 hodin u jednoho bodu. Nejvyšší hodinové maximum má Frankfurt nad Mohanem s 34,9 °C. Hamburk má mezi vybranými body nejvyšší průměrnou rychlost větru ve 100 m (23,5 km/h po zaokrouhlení) a průměrnou oblačnost (71,8 %). Údaje reprezentují šest vybraných lokalit. [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api).

## Ověření vizualizací v etapě A

Dashboard jsme po importu skutečně otevřeli v Microsoft Edge 159.0.4402.78 nad Kibanou 9.6.0. V plném období i po změně na jedinou hodinu prošlo všech osm požadavků Lens. Při výběru 1. května 2024 od 13:00 do 13:59:59.999 v místním čase zbývá jedna energetická hodina a po jednom měření v každé ze šesti lokalit. Pokrytí se změnilo na 133,02 %, maximální zátěž na 41 513,25 MWh a například v Berlíně se průměr i maximum teploty rovnaly 23,7 °C. Agregace z obou výběrů byly porovnány s nezávislým výpočtem ze všech šesti původních CSV a s dříve ověřenými výsledky Q1, Q4 a Q5.

[Export dashboardu a závislostí (NDJSON)](energy-dashboard.ndjson) · [Číselný protokol etapy A](dashboard-verification.json) · [Tvorba, automatické nasazení a údržba](HOWTO.md).

## Ověření automatického nasazení v etapě B

Po čistém startu vznikl prostor `energy-project` s jedním dashboardem, osmi vizualizacemi Lens a dvěma datovými pohledy. Rozhraní Kibany ověřilo uložený rozsah a 16 vazeb mezi objekty. Samostatný dotaz do Elasticsearch v tomto rozsahu napočítal 17 544 energetických hodin a 105 264 meteorologických pozorování ve 24 měsících.

V Microsoft Edge 159.0.4402.78 s pásmem `America/Los_Angeles` prošlo osm požadavků Lens pro celý rozsah a dalších osm po přepnutí na zkušební hodinu. Skutečné požadavky měsíčních grafů používaly kalendářní interval `1M` v pásmu `Europe/Berlin`. Plný rozsah znovu vykreslil 168 buněk heatmapy, 54,96 % obnovitelného pokrytí a špičku 75 508,25 MWh. Zkušební hodina vrátila 133,02 % a 41 513,25 MWh. [Snímek automaticky nasazeného dashboardu](dashboard-images/deployment.png), [běhový protokol etapy B](dashboard-deployment-verification.json), [měření startu](../HOWTO.md#ověření-automatického-nasazení-dashboardu).

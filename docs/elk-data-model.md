# Návrh datového modelu pro Elastic Stack

Německá síťová zátěž a výroba za roky 2023–2024 mají hodinové rozlišení. Historická meteorologická data obsahují šest lokalit, hodinová měření a samostatné denní úhrny záření. Návrh vychází z [ověření vstupních CSV v notebooku](../2%20-%20Elastic%20Stack/data/analyza_dat.ipynb) a slouží jako podklad pro další etapu. [Původ a licence dat](../2%20-%20Elastic%20Stack/data/sources.md).

## Granularita a identita dokumentů

| Index | Jeden dokument | Obchodní klíč | Návrh deterministického `_id` |
| --- | --- | --- | --- |
| `energy-consumption` | Hodina síťové zátěže v Německu | `region_code`, `timestamp_utc` | `DE|{utc}` |
| `energy-generation` | Hodina výroby v Německu, zdroje ve sloupcích | `region_code`, `timestamp_utc` | `DE|{utc}` |
| `energy-weather` | Hodinové pozorování jednoho bodu | `region_code`, `location_id`, `timestamp_utc` | `DE|{location_id}|{utc}` |
| `energy-weather-daily` | Úhrn záření jednoho bodu za zdrojový kalendářní den | `region_code`, `location_id`, `weather_date` | `DE|{location_id}|{date}` |
| `energy-hourly` | Integrovaná hodina Německa | `region_code`, `timestamp_utc` | `DE|{utc}` |

Pro `{utc}` použít jednotný tvar `YYYY-MM-DDTHH:mm:ssZ`, pro `{date}` tvar `YYYY-MM-DD`. Oddělovač je součástí identity a vstupní hodnoty oblasti a lokality ho neobsahují. `_id` je jedinečné v rámci indexu. Opakování importu stejného intervalu má zapsat stejný klíč. Duplicitu **uvnitř dávky** je přitom potřeba odhalit před zápisem, protože pouhé přepsání dokumentu by ji skrylo. Číselné ID lokality je stabilní v obou souborech až po kontrole metadat a do indexu vstupuje jako řetězec.

## Společná pole

| Vstup nebo odvození | Pole | Typ | Význam a prázdné hodnoty |
| --- | --- | --- | --- |
| Oblast deklarovaná pro sadu | `region_code` | `keyword` | `DE`, povinné |
| Název lokálního originálu | `source_file` | `keyword` | Relativní jméno CSV, povinné v indexech čtyř zdrojových typů |
| Provenience odvozeného hodinového dokumentu | `source_files` | více hodnot `keyword` | Relativní jména tří CSV, povinné v `energy-hourly` |
| Rok exportu, ověřený proti kalendáři | `source_year` | `short` | 2023 nebo 2024, povinné. První UTC hodina může spadat do předchozího kalendářního roku. |
| SMARD `Start date` | `source_start` | `keyword` | Původní text včetně AM/PM, povinné v obou zdrojových energetických indexech |
| SMARD `End date` | `source_end` | `keyword` | Původní text konce, povinné v obou zdrojových energetických indexech |
| Začátek energetické hodiny nebo hodinový Open-Meteo `time` po převodu | `timestamp_utc` | `date` | ISO 8601 s `Z`, povinné v hodinových indexech |
| Energetický `timestamp_utc` plus jedna fyzická hodina | `interval_end_utc` | `date` | Odvozená výlučná hranice, povinné v energetických indexech včetně integrovaného |

`Start date` interpretujeme v `Europe/Berlin`. Při podzimní změně první výskyt 02:00 patří letnímu a druhý standardnímu času. Chronologii ověřujeme po převodu na UTC. Při jarní změně může původní konec označovat neexistující místní hodinu a při podzimní změně mají dvě řádky stejnou zdrojovou dvojici hranic. Proto odvozujeme konec z UTC začátku a obě původní hodnoty uchováváme pro audit.

## `energy-consumption`

Každý zdrojový název energetické veličiny má v CSV příponu `[MWh] Calculated resolutions`. Všechna čtyři pole v tabulce mají typ `double`, jednotku MWh za fyzickou hodinu a jsou pro tyto vstupy povinná.

| Název v CSV bez uvedené přípony | Cílové pole | Význam a validace |
| --- | --- | --- |
| `grid load` | `grid_load_mwh` | Síťová zátěž bez připočtení odběru na čerpání, nezáporná |
| `Grid load incl. hydro pumped storage` | `grid_load_including_pumping_mwh` | Síťová zátěž včetně odběru na čerpání, nezáporná |
| `Hydro pumped storage` | `pumped_storage_consumption_mwh` | Odběr elektrické energie při čerpání, nezáporný |
| `Residual load` | `residual_load_mwh` | Síťová zátěž po odečtení onshore/offshore větru a fotovoltaiky. Záporné hodnoty ponechat. |

## `energy-generation`

Sloupce výroby mají stejnou zdrojovou příponu a jednotku jako spotřeba. Navrhujeme `double` pro desetinné MWh s přesností vhodnou pro průzkumné součty. Validní výrobní hodnota je nezáporná. Výjimkou z povinné dostupnosti je `nuclear_generation_mwh`.

| Název v CSV bez uvedené přípony | Cílové pole | Význam |
| --- | --- | --- |
| `Biomass` | `biomass_mwh` | Výroba z biomasy |
| `Hydropower` | `hydropower_mwh` | Výroba z vodních zdrojů bez samostatně vykázané přečerpávací výroby |
| `Wind offshore` | `wind_offshore_mwh` | Větrné elektrárny na moři |
| `Wind onshore` | `wind_onshore_mwh` | Větrné elektrárny na pevnině |
| `Photovoltaics` | `photovoltaics_mwh` | Fotovoltaika |
| `Other renewable` | `other_renewables_mwh` | Ostatní obnovitelné zdroje |
| `Nuclear` | `nuclear_generation_mwh` | Zdrojová číselná hodnota nebo `null` |
| `Lignite` | `lignite_mwh` | Hnědé uhlí |
| `Hard coal` | `hard_coal_mwh` | Černé uhlí |
| `Fossil gas` | `fossil_gas_mwh` | Fosilní plyn |
| `Hydro pumped storage` | `pumped_storage_generation_mwh` | Výroba přečerpávacích elektráren při dodávce do sítě |
| `Other conventional` | `other_conventional_mwh` | Ostatní konvenční zdroje |

| Odvození nebo zachování | Pole | Typ | Validace a prázdné hodnoty |
| --- | --- | --- | --- |
| Lexikální hodnota `Nuclear` z CSV | `nuclear_source_token` | `keyword` | Povinná u zdrojového dokumentu, uchová i přesnou pomlčku |
| Příznak chybějícího zdrojového měření | `nuclear_missing_in_source` | `boolean` | Povinný, souhlasí s nulovatelností zdrojového pole |
| Jádro pro analytické součty | `nuclear_generation_analytical_mwh` | `double` | Zachovat naměřené číslo. Pro ověřený soubor 2024 použít odvozené nuly podle pravidla v notebooku. Jiný nedoložený výpadek hodnoty ponechat prázdný. |

Obnovitelné zdroje jsou biomasa, voda bez přečerpávání, obě větrné kategorie, fotovoltaika a ostatní obnovitelné zdroje. Celková výroba zahrnuje dvanáct kategorií exportu a pro jádro používá označené analytické pole. Vstupy k těmto součtům se nikdy nesčítají přes různý počet dostupných složek bez evidence. Spotřeba na přečerpávání a výroba z přečerpávání zůstávají samostatné veličiny. [Metodika SMARD](https://www.smard.de/page/en/wiki-article/5884/208040/gross-and-net-figures).

## `energy-weather` a `energy-weather-daily`

Meteorologická pipeline připojí ke každému dokumentu metadata ze stejného zdrojového souboru podle `location_id`. Denní i hodinové indexy mohou používat stejnou sadu geografických polí.

| Vstup | Cílové pole | Typ | Jednotka nebo pravidlo |
| --- | --- | --- | --- |
| `location_id` | `location_id` | `keyword` | Povinné, kódy `0` až `5` |
| Slovník bodů podle zadání | `location_name` | `keyword` | Povinné, Hamburg, Berlin, Köln, Frankfurt am Main, München nebo Dresden |
| Metadata `latitude` a `longitude` | `location` | `geo_point` | Povinná dvojice `{lat, lon}` ve stupních, souřadnice souhlasí v obou letech |
| Metadata `elevation` | `elevation_m` | `double` | Metry nad mořem, povinné |
| Metadata `utc_offset_seconds` | `utc_offset_seconds` | `integer` | Sekundy, povinné. V archivech vždy 3 600. |
| Metadata `timezone` | `source_timezone` | `keyword` | Povinný popisek z exportu, `Europe/Berlin` |
| Metadata `timezone_abbreviation` | `source_timezone_abbreviation` | `keyword` | Povinný popisek z exportu, `GMT+1` |
| Hodinový `time` | `source_time` | `keyword` | Povinný původní čas bez posunu z CSV, jen v hodinovém indexu |
| Datum z původního hodinového `time` nebo přímo denní `time` | `weather_date` | `date`, formát `strict_date` | Povinné zdrojové datum dne. Pro zobrazení data bez posunu držet datum v ISO nebo zobrazovat v UTC. |

| Vstupní měření | Cílové pole | Typ | Jednotka a validace |
| --- | --- | --- | --- |
| `temperature_2m (°C)` | `temperature_2m_c` | `double` | °C, záporné hodnoty jsou platné |
| `relative_humidity_2m (%)` | `relative_humidity_2m_pct` | `short` | Celé % od 0 do 100 |
| `apparent_temperature (°C)` | `apparent_temperature_c` | `double` | °C, záporné hodnoty jsou platné |
| `precipitation (mm)` | `precipitation_mm` | `double` | mm za hodinu před časovou značkou, nezáporné |
| `cloud_cover (%)` | `cloud_cover_pct` | `short` | Celé % od 0 do 100 |
| `wind_speed_10m (km/h)` | `wind_speed_10m_kmh` | `double` | km/h, nezáporné |
| `wind_speed_100m (km/h)` | `wind_speed_100m_kmh` | `double` | km/h, nezáporné |
| `shortwave_radiation_sum (MJ/m²)` | `shortwave_radiation_sum_mj_m2` | `double` | MJ/m² za zdrojový den, nezáporné, pouze v denním indexu |

Pro dodaná data jsou příslušná měření povinná. Hodinové `timestamp_utc` vzniká odečtením posunu uvedeného v metadatech od zdrojového času. Popisek `Europe/Berlin` zde pouze evidujeme. Dvouletá řada má při tomto postupu přesně 24 meteorologických hodin na lokalitu a zdrojové datum. Denní hodnoty ponecháme v jejich původním kalendáři, který se v létě hodinovým posunem liší od hranic civilního dne SMARD. [Časové údaje Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api), [Elasticsearch date](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/date), [Elasticsearch geo_point](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/geo-point).

## `energy-hourly`

Spotřebu a výrobu lze spojit 1:1 podle oblasti a UTC začátku. Počasí má k energetické hodině vazbu 1:N. Před spojením vypočteme pro každou oblast a UTC hodinu aritmetický průměr z každého ze sedmi meteorologických měření, takže v součtech nevzniknou kopie národních hodnot. `energy-hourly` má mít **8 760 + 8 784 = 17 544** fyzických hodin. V denním indexu zůstává jedna hodnota záření na dvojici lokality a zdrojového data. Vazba z hodinového počasí používá `location_id` a `weather_date`.

| Odvození | Pole | Typ | Jednotka a nulovatelnost |
| --- | --- | --- | --- |
| Převzaté energetické veličiny | Stejné názvy jako ve zdrojových indexech, včetně analytického jádra a příznaku | `double` a `boolean` | Stejné jednotky a pravidla jako u zdroje |
| Počet validních zeměpisných bodů dané hodiny | `weather_location_count` | `short` | Povinné, v aktuálních vstupech 6 |
| Geografický průměr každé hodinové veličiny | `mean_temperature_2m_c`, `mean_relative_humidity_2m_pct`, `mean_apparent_temperature_c`, `mean_precipitation_mm`, `mean_cloud_cover_pct`, `mean_wind_speed_10m_kmh`, `mean_wind_speed_100m_kmh` | `double` | Jednotky jako výše. Rozsah pokrytí povinně validovat, případné neúplné hodiny zaznamenat. Průměr srážek není národní úhrn. |
| Součet obnovitelných kategorií | `renewable_generation_mwh` | `double` | MWh, povinné při úplných složkách |
| Součet všech analytických výrobních kategorií | `total_generation_mwh` | `double` | MWh, povinné při úplných složkách |
| Místní hodina začátku | `local_hour` | `byte` | 0–23, povinné |
| Místní den v týdnu podle ISO | `local_weekday` | `byte` | Pondělí = 1 až neděle = 7, povinné |
| Místní kalendářní měsíc | `local_month` | `byte` | 1–12, povinné |
| Místní sobota nebo neděle | `is_weekend` | `boolean` | `local_weekday` 6 nebo 7, povinné |
| Součet větrné výroby | `wind_generation_mwh` | `double` | `wind_onshore_mwh + wind_offshore_mwh`, MWh. Při chybějící složce evidovat chybějící výsledek. |
| Rozdíl výroby a síťové zátěže | `generation_load_difference_mwh` | `double` | `total_generation_mwh - grid_load_mwh`, MWh. Hodnota může být záporná a vyžaduje obě složky. |

Kalendářní pole vycházejí z převodu **UTC začátku** do zóny IANA `Europe/Berlin`. Při podzimní změně mohou dvě sousední fyzické hodiny mít stejná místní kalendářní pole. Jejich UTC klíče zůstávají odlišné. Rozdíl výroby a síťové zátěže srovnává ukazatele v definicích tohoto projektu. Pro výpočet přeshraničního obchodu by byl potřeba vlastní zdroj toků.

Podíl obnovitelné výroby či pokrytí zátěže za období vzniká jako **podíl agregovaných součtů**. Geografický hodinový průměr popisuje šest bodů. Jeho využití v analytice je aproximace, zejména u srážek nebo větru nad konkrétními elektrárnami. `mean_precipitation_mm` zachovává význam zdrojové časové značky jako konce srážkového intervalu. Pokud budoucí analýza má porovnat srážky s energií za stejný fyzický interval, musí explicitně zohlednit hodinový posun a znovu ověřit hraniční záznamy. [Open-Meteo – hodinové veličiny](https://open-meteo.com/en/docs/historical-weather-api#hourly_parameter_definition), [Elasticsearch – numerické typy](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/number), [Elasticsearch – typ keyword](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/keyword).

## Návrh předzpracování a rozdělení do pipeline

| Původní soubor | Samostatná pipeline | Možné směrování výstupu |
| --- | --- | --- |
| `consumption/consumption_2023.csv` | Spotřeba 2023 | `energy-consumption` |
| `consumption/consumption_2024.csv` | Spotřeba 2024 | `energy-consumption` |
| `generation/generation_2023.csv` | Výroba 2023 | `energy-generation` |
| `generation/generation_2024.csv` | Výroba 2024 | `energy-generation` |
| `weather/weather_2023.csv` | Počasí 2023 | `energy-weather` a `energy-weather-daily` podle typu řádku |
| `weather/weather_2024.csv` | Počasí 2024 | `energy-weather` a `energy-weather-daily` podle typu řádku |
| Odvozená celonárodní hodinová tabulka | Integrované hodiny 2023–2024 | `energy-hourly` |

Jednoduché operace po řádcích, jako deklarace sloupců CSV, přejmenování, převod doložených typů, validace jednoho dokumentu a směrování podle označeného typu záznamu, jsou vhodné pro Logstash. Práce s BOM, ověření skupin oddělovačů tisíců a rozlišení původní pomlčky musí proběhnout před obecnou typovou konverzí. Při deklaraci hlaviček je potřeba respektovat omezení pluginu na počet pracovníků při `skip_header`. [Logstash – filtr CSV](https://www.elastic.co/docs/reference/logstash/plugins/plugins-filters-csv).

Automatické předzpracování zajistí operace závislé na více řádcích nebo souborech. Určí pořadí opakované hodiny v SMARD, rozdělí meteorologický export podle hlaviček a prázdných řádků, připojí metadata a ověří spojení i geografickou agregaci. Každý z šesti zdrojů má vlastní mezivýstup a vlastní pipeline. Sedmá pipeline převezme ověřený integrovaný hodinový výstup. V Logstashi se u každého vstupu parsují předaná pole, převádějí číselné a časové typy, skládá identita dokumentu a směruje záznam podle datasetu a granularity. Každý aplikační dokument vstoupí do Elasticsearch přes některou ze sedmi pipeline.

Privilegovaný setup před zápisem připraví pět composable index templates a založí pět cílových indexů. Pro tuto velikost dat a jeden uzel navrhujeme jeden primární shard a nula replik na každý index. Výstupní plugin Logstashe bude mít vlastní účet a `manage_template => false`, `ilm_enabled => false`. V konfiguraci výstupu se dokumentují i `template`, `template_name` a `template_overwrite` podle zadání. Při vypnuté správě šablon plugin jejich instalaci ani přepis neprovádí. Pro `action => "create"` používáme deterministické `document_id` a oprávnění `create_doc`. Opakované zpracování stejných dat se řeší bez zdvojení ID a bez tichého přepisu jiného obsahu. Rozpor se záznamem dříve uloženým pod stejným ID bude při implementaci potřeba auditovat. [Logstash – výstup do Elasticsearch](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch).

Před importem musí kontrola doložit schéma, rozsahy a typy, úplnost obou let, shodu šesti metadatových bodů, unikátnost klíčů, nulový neočekávaný počet nespárovaných řádků a zachování energetických součtů po spojení. Při chybě má být záznam a důvod dohledatelný. Původních šest CSV zůstává místním vstupem. Výhledové spuštění přes Compose musí předzpracování a import provést automaticky, bez ručního spouštění notebooku.

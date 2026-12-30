# Původ dat a licence

Analýza používá šest původních souborů CSV uložených v repozitáři. Rok, sloupce, jednotky a u počasí metadata lokalit jsou ověřitelné přímo ze souborů. Datum stažení, úplné parametry původního exportu a přesný podkladový meteorologický model v souborech doloženy nejsou.

| Soubor | Obsah | Zdroj | Datové řádky |
| --- | --- | --- | ---: |
| [consumption_2023.csv](consumption/consumption_2023.csv) | Hodinová síťová zátěž a spotřeba na přečerpávání | SMARD | 8 760 |
| [consumption_2024.csv](consumption/consumption_2024.csv) | Hodinová síťová zátěž a spotřeba na přečerpávání | SMARD | 8 784 |
| [generation_2023.csv](generation/generation_2023.csv) | Hodinová výroba podle dvanácti zdrojů | SMARD | 8 760 |
| [generation_2024.csv](generation/generation_2024.csv) | Hodinová výroba podle dvanácti zdrojů | SMARD | 8 784 |
| [weather_2023.csv](weather/weather_2023.csv) | Metadata, hodinové počasí a denní záření | Open-Meteo | 6 / 52 560 / 2 190 |
| [weather_2024.csv](weather/weather_2024.csv) | Metadata, hodinové počasí a denní záření | Open-Meteo | 6 / 52 704 / 2 196 |

Přesné velikosti v bajtech a SHA-256 jednotlivých souborů jsou ve spuštěném notebooku. [Inventář a analýza](analyza_dat.ipynb).

## Spotřeba a výroba elektřiny

Vyžadovaná atribuce je **Bundesnetzagentur | SMARD.de**. Pro použitá data o skutečné výrobě a spotřebě se uplatní **CC BY 4.0**. Při dalším sdílení zachovejte uvedení autora, odkaz na zdroj a licenci a popis úprav. Zdroj jednotky MWh označuje přímo v záhlaví. Při hodinové agregaci vyjadřuje sloupec elektrickou energii za interval. [Stažení tržních dat SMARD](https://www.smard.de/en/downloadcenter/download-market-data/), [licenční podmínky SMARD](https://www.smard.de/en/datennutzung), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [příručka SMARD k časové agregaci](https://www.smard.de/resource/blob/220052/9d526adf4b948599da4a956dfae6dab9/smard-benutzerhandbuch-04-2026-data.pdf#page=9).

## Počasí

V této práci uvádíme **Meteorologická data poskytuje Open-Meteo.com**. Open-Meteo požaduje odkaz na svůj web přímo u místa, kde se jeho data zobrazují. Licenci dat API **CC BY 4.0** doprovází odkaz na licenci a označení úprav. Podmínky bezplatného přístupu k rozhraní omezují jeho využití na nekomerční účely a je třeba se jimi řídit při případném novém stažení. V této analýze se pracuje pouze s lokálním archivem. [Open-Meteo.com](https://open-meteo.com/), [Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api), [licenční podmínky a atribuce Open-Meteo](https://open-meteo.com/en/licence), [podmínky služby](https://open-meteo.com/en/terms), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Open-Meteo doporučuje citaci rozhraní a příslušného podkladového produktu. Rozhraní citujeme jako **Zippenfenig, P. (2023), Open-Meteo.com Weather API**. Dokumentace mezi možnými podklady uvádí mimo jiné ECMWF IFS, ERA5 a ERA5-Land. U konkrétního prokazatelně použitého produktu je nutné zachovat také jeho vlastní atribuci a uvést označení poskytovatele, které pro něj dokumentace předepisuje. CSV neobsahují identifikátor modelu, proto konkrétní podkladový dataset a jeho verzi nemůžeme připsat s jistotou. [Citace rozhraní](https://doi.org/10.5281/ZENODO.7970649), [podkladové produkty a citace](https://open-meteo.com/en/docs/historical-weather-api#data_sources).

Pokud se potvrdí podklad Copernicus, doplní se viditelné označení služby C3S, citace konkrétního produktu a příslušná poznámka k odpovědnosti Evropské komise a ECMWF podle licence produktu. Rok takové atribuce vychází z doloženého původu exportu. [Pokyny k citaci Climate Data Store](https://confluence.ecmwf.int/spaces/CKB/pages/197704114/How+to+acknowledge+and+cite+a+Climate+Data+Store+CDS+catalogue+entry+and+the+data+published+as+part+of+it).

## Provedené úpravy

Původní CSV jsou uložena beze změny. Git zachovává konce řádků CRLF u čtyř souborů SMARD a LF u obou souborů Open-Meteo. Odvozené tabulky, profilace a grafy v notebooku vznikly převodem typů, převodem hodinových časů na UTC a agregací podle období a lokality. Jaderné nuly použité pouze v označeném odvozeném výpočtu za rok 2024 jsou analytický předpoklad doložený v notebooku. Denní záření zůstává na úrovni kalendářního dne původního meteorologického exportu.

Automatický import ověřuje stejné otisky SHA-256. Šest archivních CSV čte v režimu jen pro čtení. Oddělené mezivýstupy zachovávají název zdrojového souboru, skutečný rok exportu, původní jaderný token a metadata meteorologického posunu. Integrovaný index odkazuje na tři zdrojové soubory daného roku. Počasí se před spojením průměruje ze šesti lokalit. [Datový model a přesná pravidla převodu](../../docs/elk-data-model.md).

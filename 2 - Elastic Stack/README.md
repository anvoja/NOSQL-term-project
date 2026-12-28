# 2. část – Elastic Stack

## Úvod

Práce zkoumá spotřebu a výrobu elektřiny a počasí v Německu v letech 2023 a 2024. Datová etapa ověřuje šest původních CSV, připravuje jejich časové propojení a navrhuje model pro budoucí analýzu v Elastic Stacku.

## Data

| Sada | Rok | Datové řádky | Velikost [B] |
| --- | ---: | --- | ---: |
| Spotřeba | 2023 | 8 760 hodin | 704 425 |
| Spotřeba | 2024 | 8 784 hodin | 705 552 |
| Výroba | 2023 | 8 760 hodin | 1 255 432 |
| Výroba | 2024 | 8 784 hodin | 1 222 035 |
| Počasí | 2023 | 6 lokalit, 52 560 hodinových a 2 190 denních řádků | 2 615 788 |
| Počasí | 2024 | 6 lokalit, 52 704 hodinových a 2 196 denních řádků | 2 619 087 |

[Spuštěný notebook s profily všech souborů a šesti grafy](data/analyza_dat.ipynb).

### Zdroje dat

Energie pochází ze zdroje **Bundesnetzagentur | SMARD.de**. Meteorologická data poskytuje **Open-Meteo.com**. Oba poskytovatelé u těchto dat uvádějí licenci CC BY 4.0. Datum stažení a model podkladové meteorologické reanalýzy se z CSV nepodařilo doložit. [SMARD](https://www.smard.de/en/datennutzung), [Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [inventář, licence a atribuce](data/sources.md).

### Formát dat

SMARD používá UTF‑8 s BOM, středníky, anglické názvy měsíců, AM/PM a MWh za hodinový interval. Spotřeba na přečerpávání a výroba přečerpávacích elektráren jsou samostatná měření. Meteorologický export má tři tabulky oddělené prázdnými řádky. Metadata popisují šest bodů. Hodinové tabulky obsahují teplotu, pocitovou teplotu, vlhkost, oblačnost, srážky a vítr v 10 a 100 m. Denní tabulky obsahují úhrn krátkovlnného záření v MJ/m². [Datový slovník](../docs/elk-data-model.md).

### Provedené úpravy dat

- Oba původní časy SMARD zachováváme při analýze. Při podzimní změně vzniknou z opakované hodiny 02:00 dva různé UTC začátky. Jarní mezera v místním čase nezpůsobí výpadek UTC. Normalizovaný konec je začátek v UTC plus jedna fyzická hodina.
- Hodinové počasí používá doložený pevný posun +01:00, denní záření původní kalendářní datum. Souřadnice všech šesti bodů jsou v obou souborech stejné. Historická data poskytuje [Open-Meteo.com](https://open-meteo.com/).
- Chybějící hodnoty jsou pouze v jaderné řadě 2024. V souvislém úseku od 30. ledna v 11:00 UTC do poslední hodiny roku je 8 076 pomlček. Všech 708 dostupných hodnot je 0 MWh. Zdrojovou pomlčku zachováváme. Nulu doplňujeme pouze v označeném analytickém odvození po ověření dat a kontextu odstavení posledních bloků. Záporné hodnoty zbytkové zátěže i teploty jsou platné. [Roční hodnocení SMARD](https://www.smard.de/page/home/topic-article/211784/215556).
- Spotřeba a výroba se spojily 1:1, hodinové počasí poskytlo šest shod na energetickou hodinu. Vazby na metadata a denní záření podle lokality a zdrojového dne měly 100% pokrytí. Průměr šesti bodů se počítá před připojením k energetice. Výstup má 17 544 unikátních hodin a energetické součty se při spojení nezměnily.

### Hlavní zjištění

| Ukazatel z CSV | 2023 | 2024 | Změna |
| --- | ---: | ---: | ---: |
| Síťová zátěž [TWh] | 458,382 | 465,503 | +1,554 % |
| Výroba celkem [TWh] | 453,550 | 437,654 | −3,505 % |
| Obnovitelná výroba [TWh] | 251,591 | 256,184 | +1,825 % |
| Obnovitelná výroba / celková výroba | 55,472 % | 58,536 % | +3,064 p. b. |
| Obnovitelná výroba / síťová zátěž | 54,887 % | 55,034 % | +0,147 p. b. |

Fotovoltaika vzrostla o 7,604 TWh, výroba z černého uhlí klesla o 12,414 TWh. Lokality měly medián denního záření 10,615 a 10,095 MJ/m² a průměr větru ve 100 m 21,55 a 20,22 km/h. Šest stejně vážených bodů slouží jako přibližný kontext pro celostátní data. [Meteorologická data poskytuje Open-Meteo.com](https://open-meteo.com/), [výpočty a definice ukazatelů](data/analyza_dat.ipynb).

### Spuštění notebooku

Z adresáře `2 - Elastic Stack/data` v aktivním virtuálním prostředí. Ověřená verze Pythonu je 3.14.4.

```text
python -m pip install -r requirements.txt
python -m nbconvert --to notebook --execute --inplace analyza_dat.ipynb
```

Jádro čte lokální CSV přes relativní cesty, ukládá výsledky do notebooku a porovnává velikosti a SHA‑256 vstupů před výpočtem a po něm.

## Konfigurace

[Návrh datového modelu](../docs/elk-data-model.md) popisuje čtyři zdrojové indexy `energy-consumption`, `energy-generation`, `energy-weather` a `energy-weather-daily` a integrovaný `energy-hourly`. Přípravu, import a způsob spuštění pokryje implementační etapa.

## Dotazy

Přehledy v notebooku slouží k průzkumu dat. Dotazy nad Elasticsearch budou vycházet z ověřených klíčů a jednotek.

## Vizualizace

Šest výchozích grafů v notebooku pokrývá každý původní soubor. Vizualizace pro dashboard budou zpracovány po indexování.

## Závěr

Souvislé UTC řady a úplné vazby umožňují spojit energetické ukazatele s vybranými meteorologickými body bez násobení národních hodnot. Při modelování je podstatné oddělit denní záření, neúplnou zdrojovou jadernou řadu a skutečnou nulu. Přesná konfigurace meteorologického exportu zůstává nedoložená a porovnání šesti bodů neurčuje celostátní meteorologický průměr.

## Prohlášení o použití AI

Codex (OpenAI) pomohl rozebrat zadání, vytvořit notebook, ověřit výsledky z původních CSV a připravit návrh datového modelu. Po kontrole definice Open-Meteo byl zpřesněn popis srážek. Značka hodiny u nich označuje konec předchozího srážkového intervalu. Součty srážek a záření se vykazují po lokalitách, aby měly jasný prostorový význam.

## Zdroje a nástroje

- [Bundesnetzagentur / SMARD – energetická data](https://www.smard.de/en/downloadcenter/download-market-data/)
- [Codex – OpenAI](https://openai.com/codex/)
- [Copernicus – pokyny k citaci Climate Data Store](https://confluence.ecmwf.int/spaces/CKB/pages/197704114/How+to+acknowledge+and+cite+a+Climate+Data+Store+CDS+catalogue+entry+and+the+data+published+as+part+of+it)
- [Creative Commons – CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- [Elastic – dokumentace mapování](https://www.elastic.co/docs/manage-data/data-store/mapping)
- [IPython](https://ipython.org/)
- [Jupyter – nbconvert](https://nbconvert.readthedocs.io/)
- [Matplotlib](https://matplotlib.org/)
- [NumPy](https://numpy.org/)
- [Open-Meteo – Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)
- [pandas](https://pandas.pydata.org/)
- [Python – zoneinfo](https://docs.python.org/3/library/zoneinfo.html)

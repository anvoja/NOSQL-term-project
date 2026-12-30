# Závěrečný technický audit

## Reprodukovatelnost Git archivu

Git dříve ukládal čtyři soubory SMARD s konci řádků LF, přestože jejich původní bajty v pracovní kopii používají CRLF. Archiv z takového indexu neprošel kontrolou SHA-256. Atribut `*.csv -text !eol` vypíná převod a do skutečného indexu byly cíleně znovu načteny čtyři soubory. Kontrola SHA-256 v aplikaci zůstala zachována. [Git – atributy](https://git-scm.com/docs/gitattributes#_text), [Git – export](https://git-scm.com/docs/git-archive).

V pracovní kopii, skutečném indexu, v ZIPu vytvořeném z dočasného Git stromu a po rozbalení vyšly stejné otisky:

| Soubor | SHA-256 |
|---|---|
| `consumption_2023.csv` | `8dc7830ac8bae84bae7aa2998c53c616ebf122769d1a306e4b418da58b05af75` |
| `consumption_2024.csv` | `ca773d58710a305d059c6c918be3453e7ecd7c9cd4a756540f6c0d98b6a74a8b` |
| `generation_2023.csv` | `8fb88656d48e8b31125862c592e959295e25022dc90dab71f763a783d346e336` |
| `generation_2024.csv` | `189a3fb24e889c5d23f9976d0bd0fe534802f214d3b6a239d70eabf9dccb28f4` |
| `weather_2023.csv` | `1b07dd8493c87a9e09cd739f5e014081762340f834d6d9b79cc00204e5d6f2b3` |
| `weather_2024.csv` | `9c5328785f3eff80f4d13fd362633064483a401bf2715cabac3d8c88f4b8c49d` |

Shodují se také všechny tři vstupní otisky MongoDB. Notebooky a export dashboardu používají LF v pracovní kopii i v indexu. Snímky jsou binární soubory. Největší soubor testovaného archivu byl `production_records.json` s 11 096 521 bajty. Kontejnerové shellové skripty v archivu používají LF.

## Běhové ověření

Každá část byla nasazena z Git archivu ve vlastním dosud nepoužitém Compose projektu. Po zkopírování `.env.example` do `.env` spustil `docker compose up -d` celý řetězec služeb. Nové názvy projektů zajistily prázdné volumes pro čistý start. Zkoušky výměny kontejnerů pak použily stejná volumes.

**MongoDB.** Kontrola potvrdila tři tříčlenné shardy, tříčlennou konfigurační sadu, router, oprávnění a nulový rozdíl mezi logickými a fyzicky vlastněnými počty. V každé kolekci je jeden chunk na shard.

| Kolekce | `shard01` | `shard02` | `shard03` | Celkem |
|---|---:|---:|---:|---:|
| `products` | 4 762 | 4 567 | 4 765 | 14 094 |
| `production_records` | 15 051 | 14 502 | 15 114 | 44 667 |
| `inspections` | 15 033 | 14 489 | 15 091 | 44 613 |

Po výměně všech 20 kontejnerů zůstalo 13 volumes a opakovaný import přeskočil 103 374 shodných dokumentů. Ověření přijalo tři platné příklady a deset neplatných odmítlo kódem 121. Prošly `analyzeShardKey` a nezávislá kontrola nových výstupů dotazů 1–12. Obě varianty dotazu 12 vrátily stejných 1 305 kontrol. Pro výpadkové experimenty 14 a 15 zůstává podkladem předchozí měření. [HOWTO MongoDB](../1%20-%20NoSQL%20technologie/HOWTO.md), [historické výpadkové experimenty](../1%20-%20NoSQL%20technologie/HOWTO.md#clusterové-experimenty-1315).

**Elastic Stack.** Předzpracování z rozbaleného archivu vytvořilo **162 282 záznamů v sedmi mezisouborech bez hlaviček**. Běželo všech sedm pipeline. Indexy `energy-consumption`, `energy-generation` a `energy-hourly` mají po 17 544 dokumentech, `energy-weather` má 105 264 a `energy-weather-daily` má 4 386. Automatické nasazení uložilo jeden dashboard, osm objektů Lens a dva datové pohledy se 16 referencemi. Skutečný Edge v pásmu `America/Los_Angeles` načetl osm panelů a měsíční grafy obsáhly 24 měsíců v `Europe/Berlin`. Prošlo všech sedm analytických požadavků včetně obou variant Q6. Po výměně všech osmi kontejnerů zůstalo šest volumes a identifikátory dashboardu se zachovaly. Při opakování i výměně se přeskočilo všech 162 282 dokumentů i opětovný import dashboardu. [HOWTO Elastic Stacku](../2%20-%20Elastic%20Stack/HOWTO.md#závěrečný-audit-z-git-archivu).

## Měření spuštění

| Měření | MongoDB | Elastic Stack |
|---|---:|---:|
| Čistý start s připravenými obrazy do konce inicializace | 246,18 s | 127,07 s |
| Opakovaný start s připravenými obrazy | 46,59 s | 23,16 s |
| Znovuvytvoření kontejnerů se zachovanými volumes | 76,27 s | 106,74 s |
| `docker compose pull` s již přítomnými obrazy | 1,83 s | 2,16 s |
| Přenos všech připnutých linux/amd64 blobů bez použití Docker cache | 7,47 s / 397 455 063 B | 32,85 s / 1 917 892 331 B |
| Odhad prvního startu včetně přenosu při měřené rychlosti | přibližně 4 min 14 s plus rozbalení | přibližně 2 min 40 s plus rozbalení |

U čistého startu MongoDB se interval měřil od nejstaršího Docker záznamu o vytvoření kontejneru do konce `data-init`. Ostatní časy startu jsou od vyvolání `docker compose up -d` do zjištěného úspěšného ukončení poslední iniciační služby. Přímý přenos do kontrolního čtení ověřil velikost i SHA-256 všech blobů a pokryl i připnutý Python. Odhad sečítá dva oddělené běhy. První start se skutečně prázdnou Docker cache včetně rozbalení se neměřil. Testovací Linux x86_64 Engine ve WSL 2 měl 15,47 GiB přidělené RAM. Hostitel měl více fyzické paměti. [Docker – Compose pull](https://docs.docker.com/reference/cli/docker/compose/pull/), [OCI Distribution Specification](https://github.com/opencontainers/distribution-spec/blob/main/spec.md).

## Úklid a otevřené body

Odstraněny byly čtyři šablony `POZNAMKA.md` z naplněných složek a `2 - Elastic Stack/results.zip`. ZIP obsahoval stejné strojové výstupy a obrázky jako `results/` a starší verze dvou dokumentů. Zachovaný adresář `results/` obsahuje i novější důkazy automatického nasazení.

Kontrola prošla 238 relativních odkazů a textové zdroje prohledala na typické formáty tokenů a soukromých klíčů. Ve stromu k odevzdání nejsou lokální soubory `.env`, keyfiles, přepisy diagnostiky ani export zadání. Popisy a výřezy výsledků byly doplněny také do souboru dotazů Dev Tools. Parser před a po doplnění komentářů vrátil stejných sedm analytických požadavků.

K doplnění autorkou zůstávají jméno a příjmení, kód studenta, studijní program, název a zkratka předmětu a akademický rok. Úplný místní export zadání uvádí termín **3. 1. 2027 ve 23:59:59**. Dříve uvedené datum 3. 12. 2026 se od něj liší. Rozhodující datum a způsob předání je potřeba ověřit v kurzu, stejně jako podmínky písemné obhajoby. [Kontrolní seznam](requirements.md#závěrečný-audit-obou-částí), [zadání v kurzu](https://kurzy.uhk.cz/mod/page/view.php?id=391355).

K dispozici je doložená licence API Open-Meteo. Pro určení přesného podkladového meteorologického produktu a jeho dodatečné atribuce chybí parametry nebo záznam původního exportu. Cílový test na fyzickém 16GB hostiteli zůstává otevřený. [Licence a původ dat](../2%20-%20Elastic%20Stack/data/sources.md).

[Strojově čitelné výsledky auditu](final-audit.json).

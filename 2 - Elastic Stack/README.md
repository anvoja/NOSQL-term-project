# 2. část – Elastic Stack

## Úvod

Práce zkoumá spotřebu a výrobu elektřiny a počasí v Německu v letech 2023 a 2024. Zabezpečený Elastic Stack automaticky připraví šest původních CSV, načte je sedmi pipeline Logstashe a ověří všech pět indexů. [Postup spuštění a ověření](HOWTO.md).

Průzkum vstupů a datový model vysvětlují časové propojování, následné dotazy a osm vizualizací ukazují, co lze z hodinových řad vyčíst. Predikce, kauzální odhad vlivu počasí a úplná bilance přeshraničních toků jsou mimo rozsah. Sada obsahuje provozní časové řady a počasí pro šest bodů. Pro tyto další úlohy by byly potřeba jiné vstupy a ověření modelu.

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

Používáme oficiální obrazy Elasticsearch, Kibany a Logstashe v jednotné verzi **9.6.0**. Zadání uvádí minimální verzi 9.2 a připouští aktuální minor verzi řady 9. Cluster má jeden uzel. [Architektura Elastic Stacku](../docs/elk-architecture.md), [Elastic – kompatibilita verzí](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/installing-elasticsearch).

### Popis docker-compose.yml

| Služba | Úloha | Interní API a výchozí přístup z hostitele |
| --- | --- | --- |
| `elasticsearch` · `elasticsearch/elasticsearch` | Jeden uzel, bezpečnost a uložení dat | 9200, `127.0.0.1:9200` |
| `setup` · `kibana/kibana` | Inicializace účtů, role, pěti composable šablon a indexů | Klient uvnitř projektové sítě |
| `kibana` · `kibana/kibana` | Přístup ke clusteru přes služební účet | 5601, `127.0.0.1:5601` |
| `logstash` · `logstash/logstash` | Parsování CSV, převod a kontrola typů, směrování a zápis | API 9600 uvnitř projektové sítě |
| `preprocess` · `python` | SHA-256, převod časů, kontrola vazeb, agregace a spojení | Jednorázový proces |
| `plan` · `python` | Porovnání dokumentů před importem a příprava chybějících řádků | Jednorázový proces |
| `verify` · `python` | Úplná kontrola obsahu Elasticsearch, šablon, shardů a chyb | Jednorázový proces |
| `dashboard-init` · `kibana/kibana` | Nastavení času projektového prostoru, import a kontrola uložených objektů | Klient Kibany uvnitř projektové sítě |

Compose vytváří vlastní bridge síť a používá DNS jména služeb. Elasticsearch, Kibana a Logstash mají vlastní pojmenovaná volumes. Sedm normalizovaných CSV a jejich manifest zůstávají v `normalized-data`. Logstash čte změnovou dávku z `pending-data`. Výsledky předběžné a závěrečné kontroly `import-plan.json` a `import-check.json` jsou ve `verification-data`. Aplikační vstupy a konfigurace jsou připojeny pro čtení.

V `.env` určuje `STACK_VERSION` tagy Elastic Stacku a `PYTHON_VERSION` tag a otisk pomocného obrazu. Python používá standardní knihovnu a časové zóny dodané přesným obrazem. Porty, účty, haldy a kontejnerové limity lze nastavit podle `.env.example`. Elasticsearch má výchozí haldu 2 GiB a limit 4 GiB, Logstash haldu 1 GiB a limit 2 GiB a Kibana limit 1,5 GiB.

Služby `setup` a `dashboard-init` používají stejný obraz Kibany 9.6.0 a jeho Node.js. Obraz `python:3.14.4-slim` je ve vzoru připnutý i otiskem pro `preprocess`, `plan` a `verify`. Kibana má výchozí limit Node.js old space 1 024 MiB. `setup` a `dashboard-init` mají každá limit 192 MiB, `preprocess` 512 MiB a `plan` i `verify` po 768 MiB. Haldu JVM Elasticsearch a Logstashe nastavují shodné dvojice hodnot `-Xms` a `-Xmx`. [Limity a úložiště](../docs/elk-architecture.md#navržené-prostředky).

Proměnné s koncovkou `_HOST_DIR` nastavují hostitelské cesty k CSV, skriptům a konfiguraci. `DASHBOARD_EXPORT_HOST_FILE` nastavuje cestu k souboru NDJSON. Výchozí hodnoty směřují do struktury repozitáře. Cesty uvnitř kontejnerů jsou součástí rozhraní mezi skripty a pipeline. [Přehled proměnných a cest](HOWTO.md#konfigurovatelné-cesty).

Po připravenosti Elasticsearch služba `setup` ověří účty a účinná mapování. Služba `plan` čeká na úspěch setupu i předzpracování. Před zápisem porovná existující dokumenty podle ID a všech hodnot `_source`. Logstash dostane pouze chybějící řádky. Pokud stejnému ID odpovídá jiný obsah, plánování skončí s chybou a uvede index, ID a rozdíl. Služba `verify` po importu nezávisle znovu čte a kontroluje kompletní data. Kibana čeká na její úspěch. [Pořadí startu a bezpečnostní nastavení](../docs/elk-architecture.md).

Vazby `service_completed_successfully` určují pořadí od `preprocess` a `setup` přes `plan` k Logstashi a od `verify` ke Kibaně. `setup`, `verify` a `dashboard-init` čekají přes `service_healthy` na Elasticsearch, Logstash a Kibanu v tomto pořadí. Všechny tři sondy mají interval 8 s, timeout 6 s a 20 pokusů. Počáteční tolerance je 60 s u Elasticsearch a 75 s u Logstashe i Kibany.

| Sonda | Co ověřuje |
| --- | --- |
| Elasticsearch | Autentizovaný `curl` na `/_cluster/health` s `wait_for_status=yellow` a limitem čekání 3 s. Vyžaduje `timed_out: false`. |
| Logstash | `healthy.sh` vyžaduje zelený `/_health_report` a všech sedm registrovaných pipeline. |
| Kibana | Přibalený Node.js načte `/api/status` s limitem 4,5 s a vyžaduje `status.overall.level: available`. |

`prepare.py` zkontroluje SHA-256 a připraví normalizované soubory. `security.mjs` ověřuje účty a přes `indexes.mjs` kontroluje šablony a indexy. `plan.py` připraví dávku, Logstash zapíše dokumenty pomocí `create` a `verify.py` porovná výsledky s celým očekávaným obsahem. `dashboard.mjs` následně ověří projektové nastavení času a podle obsahu uložených objektů importuje nebo přeskočí NDJSON.

Volumes `elasticsearch-data` a `kibana-data` uchovávají indexy a místní identitu Kibany. Saved Objects jsou v Elasticsearch. `logstash-data` ukládá stav pipeline a souborových vstupů. `normalized-data`, `pending-data` a `verification-data` uchovají předzpracované vstupy, stav chybějící dávky a kontrolní protokoly. CSV, šablony, konfigurace Logstashe, skripty a export dashboardu jsou read-only bind mounty. [Cesty, obnova a kontroly](HOWTO.md).

Zabezpečení Elasticsearch je zapnuté. V jednouzlové lokální konfiguraci používáme HTTP uvnitř projektové sítě a služby pro hostitele publikujeme na loopbacku. Zadání u jednoho uzlu HTTPS ponechává jako volbu. Logstash má `monitor` pro spojení pluginu a `create_doc` pro pět jmen projektu. [Role a volby správy šablon](../docs/elk-architecture.md#oprávnění-výstupu-logstashe).

### Volby šablon ve výstupu Logstashe

| Volba | Význam a účinek v projektu |
| --- | --- |
| `template` | Cesta k souboru JSON šablony určenému k instalaci pluginem. Například `/templates/energy-consumption.json`. Při vypnuté správě šablon plugin tento soubor k instalaci nepoužívá. |
| `template_name` | Jméno šablony v Elasticsearch, pod kterým by ji plugin spravoval. Odpovídá názvu projektové šablony. Při vypnuté správě je pro plugin neaktivní. Cíl udává samostatná volba `index`. |
| `template_overwrite` | Určuje, zda by plugin mohl přepsat šablonu téhož jména. Hodnota `false` by při zapnuté správě ponechala existující šablonu. V naší konfiguraci je volba neaktivní. |
| `manage_template` | Hodnota `false` vypíná instalaci a aktualizaci šablon pluginem. Tím může účet Logstashe zůstat omezený na zápis nových projektových dokumentů a monitoring. |

Privilegovaný `setup` čte stejné soubory JSON a porovná existující šablony i mapování a nastavení indexů. Chybějící composable šablonu založí přes `PUT /_index_template/{name}`. Přes `POST /_index_template/_simulate_index/{index}` ověří konfiguraci aplikovanou na název cílového indexu. Potom založí chybějící index a ověří účinné mapování a nastavení. Při nesouladu zastaví start a zachová existující index. [Výstupní plugin Logstashe](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch), [simulace šablony](https://www.elastic.co/docs/api/elasticsearch/operation/operation-indices-simulate-index-template).

### Indexy a tok importu

| Index | Granularita | Očekávaný počet |
| --- | --- | ---: |
| `energy-consumption` | Hodina spotřeby | 17 544 |
| `energy-generation` | Hodina výroby | 17 544 |
| `energy-weather` | Hodina a lokalita | 105 264 |
| `energy-weather-daily` | Den a lokalita | 4 386 |
| `energy-hourly` | Propojená hodina | 17 544 |
| **Celkem** | | **162 282** |

Každý index má vlastní přesnou šablonu, jeden primární shard a nula replik. Zápisy procházejí výhradně Logstashem. Šest pipeline odpovídá původním souborům, sedmá integrovanému hodinovému výstupu. Meteorologické pipeline směrují denní a hodinové řádky podle typu. [Datový model a příklady skutečných řádků](../docs/elk-data-model.md), [souborové pipeline](elk/logstash/pipeline/), [definice šablon](elk/logstash/template/).

Při ověřeném opakovaném startu s úplnými daty se přeskočilo všech 162 282 dokumentů a Logstash neprovedl žádný pokus o zápis. Totéž platilo po znovuvytvoření kontejnerů. [Výsledky zkoušek importu a obnovy](HOWTO.md#ověření-přeskakování-dokončených-zápisů).

### Kontrola rozložení dat

V izolovaném projektu se po obnově a ověření všech 162 282 dokumentů spustily `GET _cat/indices?v`, `GET _cat/shards?v` a `GET _cat/allocation?v`. Všech pět aplikačních indexů je `green`. Jejich primární shardy `0` jsou `STARTED` na `energy-node`. Výpis uváděl velikosti 3,2 MB pro spotřebu, 6,1 MB pro výrobu, 15,8 MB pro hodinové počasí, 255,9 KB pro denní počasí a 11,4 MB pro integrovaný index. `docs.deleted: 2` u spotřeby zachycuje dvě předchozí verze dokumentu při izolované zkoušce konfliktu a návratu původní hodnoty.

Na uzlu bylo 61 přidělených shardů včetně systémových a 46,5 MB v indexech. Celkový využitý prostor disku dle `_cat/allocation` byl 90,2 GB z 1 006,8 GB, tedy 8 %. Tři repliky systémových indexů `.kibana-threat-intel-sources`, `.kibana-threat-reports` a `.threat-intel-indicators` zůstaly `UNASSIGNED`. Elasticsearch nepřidělí repliku na stejný uzel jako její primární shard. Cluster proto hlásí `yellow`, při zachování dostupnosti všech primárních shardů. Stav `green` vyžaduje vhodný další uzel nebo nastavení nulového počtu replik u dotčených indexů. Nula replik znamená jedinou uloženou kopii. [Výpisy CAT a ověření oprávnění](results/import-diagnostics.json), [měření běhu](HOWTO.md#výsledky-izolované-zkoušky-importu).

## Dotazy

Šest analytických otázek pokrývá roční špičky, hodinový profil zátěže, červencové počasí, měsíční obnovitelné pokrytí, zápornou zbytkovou zátěž a vztah větru k výrobě. Soubor pro Dev Tools obsahuje pět primárních dotazů v Query DSL a dvě ekvivalentní varianty Q6 v ES|QL a Query DSL. Všech sedm požadavků prošlo na Elastic Stacku 9.6.0 a jejich výsledky byly ověřeny z původních CSV. [Spustitelné požadavky](elk/queries/queries.txt), [výřezy, výklad mapování a interpretace](../docs/elk-queries.md), [strojově čitelný protokol](results/analytical-verification.json).

Nejvyšší hodinová zátěž vzrostla z 73 747,50 MWh v roce 2023 na 75 508,25 MWh v roce 2024. Záporná zbytková zátěž nastala v 51 a 75 hodinách. Obě varianty Q6 vrátily stejných šest rychlostních skupin i shodné metriky. Souvislost větrné výroby s rychlostí v šesti vybraných lokalitách má popisný charakter.

## Vizualizace

Dashboard **Německá elektroenergetika 2023–2024** v Kibaně 9.6.0 obsahuje osm typů vizualizací Lens. Kombinuje výrobu a zátěž z `energy-hourly` s porovnáním šesti meteorologických lokalit z `energy-weather`. Uložený časový rozsah zahrnuje všech 17 544 zdrojových energetických hodin a 105 264 meteorologických pozorování.

Po `Copy-Item .env.example .env` a `docker compose up -d` zpřístupní `dashboard-init` ověřený dashboard v prostoru `energy-project` v pásmu `Europe/Berlin`. Při shodě uložených objektů import přeskočí. Přímý odkaz vychází ze skutečného cílového ID a z nastaveného portu. Je v poli `dashboardUrl` ve výstupu `docker compose logs --tail 10 dashboard-init`. [Postup startu](HOWTO.md#postup-nasazení), [dashboard, snímky a interpretace](results/README.md), [tvorba a údržba](results/HOWTO.md), [export NDJSON](results/energy-dashboard.ndjson).

## Závěr

Souvislé UTC řady a úplné vazby umožňují spojit energetické ukazatele s vybranými meteorologickými body bez násobení národních hodnot. Při modelování je podstatné oddělit denní záření, neúplnou zdrojovou jadernou řadu a skutečnou nulu. Přesná konfigurace meteorologického exportu zůstává nedoložená a porovnání šesti bodů neurčuje celostátní meteorologický průměr.

Obnovitelné zdroje poskytly 54,96 % síťové zátěže za celé období. Výsledky zároveň ukazují rozdílný sezónní průběh fotovoltaiky a větru a 126 hodin, kdy jejich součet překonal zátěž. Pro navazující práci mají smysl další roky a prostorově vážené meteorologické údaje. Srovnání by pak lépe oddělilo běžný sezónní průběh od rozdílů mezi roky. [Výsledky dashboardu](results/README.md).

## Prohlášení o použití AI

Codex (OpenAI) pomohl rozebrat zadání, vytvořit notebook, ověřit výsledky z původních CSV a připravit návrh datového modelu. Po kontrole definice Open-Meteo byl zpřesněn popis srážek. Značka hodiny u nich označuje konec předchozího srážkového intervalu. Součty srážek a záření se vykazují po lokalitách, aby měly jasný prostorový význam.

V infrastrukturní etapě jsem Codex využila k ověření dostupnosti image tagů, návrhu jediného uzlu, přípravě Compose a sekvence zabezpečení a k izolovanému měření a kontrole oprávnění. První běh odhalil chybnou cestu k přibalenému Node.js. Po kontrole obrazu Kibany byla cesta opravena v setupu i healthchecku. Sonda Logstashe původně očekávala `status` jako první klíč JSON. Podle skutečné odpovědi API byla upravena tak, aby přečetla celkový stav za metadaty odpovědi.

V etapě importu jsem Codex využila k přípravě reprodukovatelného předzpracování, mapování, pipeline, kontrole idempotence a k provedení izolovaných běhových zkoušek. První spuštění ukázalo chybu v shellové sondě připravenosti. Po opravě sondy měření API upřesnilo, že prázdná dead letter queue hlásí jeden bajt záhlaví. Při zkoušce obnovy se ukázalo, že plugin započítává odpovědi 409 do souhrnného čítače `non_retryable_failures`. Ověřovač proto posuzuje tento čítač spolu se stavem DLQ a ověřuje celý uložený obsah.

Při kontrole souladu jsem Codex využila k porovnání implementace s původním zadáním, doplnění předběžného porovnání dokumentů a přesunu hostitelských cest do `.env.example`. První izolovaný běh odhalil chybu při zpracování nedostupného API před startem Logstashe. Po opravě se název metody požadavku získává funkcí `get_method()`.

V analytické etapě jsem Codex využila k formulaci dotazů, přípravě ověřovače a dokumentaci skutečných výsledků. První běh ověřovače odhalil chybný předpoklad o hloubce cesty při připojení skriptů do kontejneru. Výchozí cesty byly upraveny a všech sedm odpovědí následně prošlo nezávislou kontrolou proti zdrojovým CSV.

Při tvorbě dashboardu jsem Codex využila k návrhu konfigurace Lens, ověření podporovaných rozhraní, automatizaci skutečného prohlížeče, porovnání agregací s CSV a dokumentaci exportu. Podle odpovědí Kibany se upřesnily hodnoty schématu pro velikost legendy prstencového grafu a paletu heatmapy. První vykreslení vedlo ke změně ukazatele pokrytí na vodorovnou stupnici s plně viditelnou mezí. Zkouška importu do jiného prostoru na stejné instanci ukázala, že Kibana přiděluje cílové identifikátory a při opakovaném importu je zachová.

Při automatizaci nasazení jsem Codex využila k ověření rozhraní Kibany, implementaci služby `dashboard-init`, přípravě izolovaných testů a porovnání požadavků prohlížeče s historickými výsledky. Instalovaná Kibana nepovolila přímou cestu `/api/kibana/settings`. Praktická zkouška ověřila export a import objektu `config` samostatného prostoru. Při zkoušce remapování se objekt objevil v exportním API s prodlevou, proto inicializace ověřuje jeho dostupnost opakovaně s časovým limitem. První ověřovací dotaz na počet hodin vyžadoval explicitní formát hranic časového filtru podle jejich přesnosti.

Při závěrečném auditu jsem Codex využila k porovnání bajtů v pracovní kopii, Git indexu a exportu, k opravě atributů CSV a k testům z čistého archivu. Běžné přidání po změně atributů nepřepsalo staré normalizované bloby. Cílené opětovné načtení čtyř souborů do indexu a kontrola původních SHA-256 nápravu ověřily.

## Zdroje a nástroje

- [Bundesnetzagentur / SMARD – energetická data](https://www.smard.de/en/downloadcenter/download-market-data/)
- [Codex – OpenAI](https://openai.com/codex/)
- [Copernicus – pokyny k citaci Climate Data Store](https://confluence.ecmwf.int/spaces/CKB/pages/197704114/How+to+acknowledge+and+cite+a+Climate+Data+Store+CDS+catalogue+entry+and+the+data+published+as+part+of+it)
- [Creative Commons – CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- [Docker – named volumes](https://docs.docker.com/engine/storage/volumes/)
- [Docker – pořadí při spuštění](https://docs.docker.com/compose/how-tos/startup-order/)
- [Docker – stažení obrazů služeb](https://docs.docker.com/reference/cli/docker/compose/pull/)
- [Elastic – agregace date_histogram](https://www.elastic.co/docs/reference/aggregations/search-aggregations-bucket-datehistogram-aggregation)
- [Elastic – agregace percentiles](https://www.elastic.co/docs/reference/aggregations/search-aggregations-metrics-percentile-aggregation)
- [Elastic – agregace range](https://www.elastic.co/docs/reference/aggregations/search-aggregations-bucket-range-aggregation)
- [Elastic – agregace top_hits](https://www.elastic.co/docs/reference/aggregations/search-aggregations-metrics-top-hits-aggregation)
- [Elastic – API dashboardů](https://www.elastic.co/docs/api/kibana/group/endpoint-dashboards)
- [Elastic – API datových pohledů](https://www.elastic.co/docs/api/kibana/group/endpoint-data-views)
- [Elastic – API vizualizací](https://www.elastic.co/docs/api/kibana/group/endpoint-visualizations)
- [Elastic – dead letter queue](https://www.elastic.co/docs/reference/logstash/dead-letter-queues)
- [Elastic – dokumentace mapování](https://www.elastic.co/docs/manage-data/data-store/mapping)
- [Elastic – Elasticsearch 9.6.0 v registru](https://www.docker.elastic.co/r/elasticsearch/elasticsearch:9.6.0)
- [Elastic – ES|QL REST API](https://www.elastic.co/docs/reference/query-languages/esql/esql-rest)
- [Elastic – export uložených objektů](https://www.elastic.co/docs/api/kibana/operation/operation-post-saved-objects-export)
- [Elastic – import uložených objektů](https://www.elastic.co/docs/api/kibana/operation/operation-post-saved-objects-import)
- [Elastic – Kibana 9.6.0 v registru](https://www.docker.elastic.co/r/kibana/kibana:9.6.0)
- [Elastic – kompatibilita verzí](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/installing-elasticsearch)
- [Elastic – Lens](https://www.elastic.co/docs/explore-analyze/visualize/lens)
- [Elastic – Logstash 9.6.0](https://www.elastic.co/downloads/logstash)
- [Elastic – Logstash CSV filtr](https://www.elastic.co/docs/reference/logstash/plugins/plugins-filters-csv)
- [Elastic – Logstash souborový vstup](https://www.elastic.co/docs/reference/logstash/plugins/plugins-inputs-file)
- [Elastic – nastavení rozhraní Kibany](https://www.elastic.co/docs/extend/kibana/tutorials/ui-settings)
- [Elastic – oprávnění](https://www.elastic.co/docs/reference/elasticsearch/security-privileges)
- [Elastic – pokročilá nastavení Kibany](https://www.elastic.co/docs/reference/kibana/advanced-settings)
- [Elastic – simulace indexové šablony](https://www.elastic.co/docs/api/elasticsearch/operation/operation-indices-simulate-index-template)
- [Elastic – správa uložených objektů a identita](https://www.elastic.co/docs/explore-analyze/find-and-organize/saved-objects)
- [Elastic – výstupní plugin Logstashe](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch)
- [Elastic – vytvoření prostoru](https://www.elastic.co/docs/api/kibana/operation/operation-post-spaces-space)
- [Elastic – wildcard dotaz](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-wildcard-query)
- [Git – atributy souborů](https://git-scm.com/docs/gitattributes)
- [Git – export Git stromu](https://git-scm.com/docs/git-archive)
- [IPython](https://ipython.org/)
- [Jupyter – nbconvert](https://nbconvert.readthedocs.io/)
- [Matplotlib](https://matplotlib.org/)
- [Microsoft Edge](https://www.microsoft.com/edge)
- [NumPy](https://numpy.org/)
- [OCI Distribution Specification](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)
- [Open-Meteo – Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)
- [pandas](https://pandas.pydata.org/)
- [PowerShell – Microsoft](https://learn.microsoft.com/en-us/powershell/)
- [Python – oficiální obraz](https://hub.docker.com/_/python)
- [Python – zoneinfo](https://docs.python.org/3/library/zoneinfo.html)
- [Rancher Desktop – rdctl](https://docs.rancherdesktop.io/references/rdctl-command-reference/)

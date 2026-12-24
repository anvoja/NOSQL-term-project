# 1. část – NoSQL databáze

## Úvod

Práce sleduje výrobní proces a kvalitu prefabrikovaných betonových prvků. Zabezpečený cluster běží lokálně v jednom projektu Docker Compose. Tři syntetické vstupní soubory jsou připravené a prošly lokální validací. Vytvoření aplikačních kolekcí, import, výběr shard key, analytické dotazy a Compass Web zůstávají plánované.

Použitý obraz je `mongo:9.0.9-resolute`. Konkrétní tag pro Linux amd64 je v seznamu Docker Official Images. Tentýž obraz dodává `mongod`, `mongos` a `mongosh` pro kontroly i inicializaci. [Docker Official Images](https://github.com/docker-library/official-images/blob/master/library/mongo), [MongoDB 9.0](https://www.mongodb.com/docs/manual/release-notes/9.0/).

## Architektura

### Schéma a popis architektury

![Schéma MongoDB s trvalými databázovými službami, jednorázovou inicializací a diagnostikou na vyžádání](../docs/diagrams/mongodb-topology.svg)

Tři repliky v každé sadě umožňují vyzkoušet volbu primáru při výpadku kontejneru. Jeden router stačí pro lokální práci a vlastní konfigurační sada odděluje metadata clusteru od datových shardů. [Úplný popis architektury](../docs/mongodb-architecture.md), [editovatelný zdroj schématu](../docs/diagrams/mongodb-topology.mjs).

### Specifika konfigurace

#### Cluster (minimálně 1)

Jeden shardovaný cluster s routerem `mongos`. Router je vstupním bodem pro všechny aplikační operace.

#### Uzly (minimálně 3)

Tři vyhrazené konfigurační uzly `cfg-1` až `cfg-3` a devět datových uzlů. Všechny nasazuje samostatná Compose služba.

#### Sharding (minimálně 3)

`init-cluster` registruje `shard01`, `shard02` a `shard03`. Návrh shardování konkrétních kolekcí patří do datové etapy.

#### Replikace (minimálně 3)

Každý datový shard je samostatná tříčlenná sada s datovými členy. Stejnou velikost má vyhrazená konfigurační sada `csrs`. Konečné priority jsou 1 a každý člen má jeden hlas.

#### Perzistence dat (minimálně 3)

Každý `mongod` ukládá data, lokální metadata a oplog do vlastního pojmenovaného volume. Konfigurační uzly ukládají metadata clusteru a globální uživatele.

#### Distribuce dat

V této etapě se ověřuje registrace a zdraví shardů. Pozdější ověření distribuce bude vycházet z importu a skutečných počtů vlastněných dokumentů.

#### Zabezpečení

Keyfile vzniká v izolovaném kontejneru, má režim `0400` a vlastnictví `mongodb:mongodb`. Všechny databázové procesy s ním startují a připojují jej pouze pro čtení. Bootstrap využívá výjimku pro localhost v síťovém prostoru příslušného procesu. Účty správce a monitora jsou oddělené globálně i po jednotlivých shardech. Aplikační účty `quality_writer` a `quality_reader` mají příslušné role pouze v `precast_quality`. [MongoDB – výjimka pro localhost](https://www.mongodb.com/docs/manual/core/localhost-exception/).

### Popis docker-compose.yml

#### Služby

| Služba | Obraz a verze | Účel v architektuře |
| --- | --- | --- |
| `cfg-1` až `cfg-3` | `mongo:9.0.9-resolute` | Konfigurační replikační sada |
| `shard01-1` až `shard03-3` | `mongo:9.0.9-resolute` | Tři datové replikační sady, každá po třech členech |
| `mongos` | `mongo:9.0.9-resolute` | Router |
| `key-init` | `mongo:9.0.9-resolute` | Vytvoří nebo ověří keyfile |
| `init-csrs`, `init-shard01` až `init-shard03` | `mongo:9.0.9-resolute` | Inicializují a ověří jednotlivé sady |
| `init-cluster` | `mongo:9.0.9-resolute` | Globální účty a registrace shardů |
| `check` | `mongo:9.0.9-resolute` | Kontrola clusteru z kontejneru na vyžádání |

#### Porty

Výchozí interní porty jsou 27019 pro config servery, 27018 pro datové členy a 27017 pro `mongos`. Žádný se nepublikuje na hostitele.

#### Volumes

`cfg-1-data` až `cfg-3-data` se připojují do `/data/configdb`, devět shardových volumes do `/data/db`. `mongo-keyfile` zachovává klíč při opakovaném startu. Skripty jsou relativní bind mount jen pro čtení. `key-init` má datové volumes připojené jen pro čtení kvůli detekci chybějícího klíče při existujícím stavu.

#### Proměnné prostředí

`MONGO_IMAGE` určuje obraz, `MONGO_CONFIG_PORT`, `MONGO_SHARD_PORT` a `MONGOS_PORT` interní porty. `MONGO_SCRIPTS_DIR` určuje adresář skriptů a `MONGO_APP_DB` aplikační databázi. Proměnné `MONGO_*_PASSWORD` předávají hesla pouze příslušným pomocným službám. `MONGO_WAIT_SECONDS` a `MONGO_INIT_TIMEOUT_SECONDS` upravují čekání. Proměnné `*_MEMORY` a `*_CACHE_GB` určují výchozí paměťovou konfiguraci. Lokální `.env` se vytvoří ze zkušebního vzoru a je ignorován.

#### Sítě

`mongo` je projektová interní bridge síť. Členové se navzájem adresují jmény služeb. Bootstrap sdílí loopback vybraného člena přes `network_mode: service:…`. Generátor klíče síť nepoužívá.

#### Závislosti a pořadí startu

`mongod` čekají na dokončený `key-init`. Inicializátory čekají na `service_healthy` tří členů. Po jejich dokončení startuje `mongos` a po jeho `service_healthy` startuje `init-cluster`. Healthchecky spouštějí lokální `mongosh` s `ping` každých 20 sekund, s timeoutem 8 sekund, počáteční tolerancí 30 sekund a až 12 pokusy. Připravenost replikační sady a autentizaci ověřují inicializátory samostatně.

#### Inicializační skripty

`generate-keyfile.sh` zachová existující použitelný klíč. Parametrizovaný `init-replica-set.js` před založením kontroluje stav všech členů. Po vytvoření lokálních účtů na shardech sjednotí priority. `init-cluster.js` kontroluje registr před přidáním shardu a uživatele zakládá jen v případě absence. Sdílený `create-users.js` ověřuje přihlášení a přesné role. Čekání je omezené a chyby se vypisují po fázích bez tajných hodnot.

#### Omezení prostředků

Výchozí limity jsou 512 MiB pro datový uzel, 448 MiB pro config server a 384 MiB pro router. WiredTiger cache je 0,30 GB, resp. 0,256 GB. Jde o výchozí hodnoty pro měření paměti, nikoli výsledek měření. Celý rozpočet včetně jednorázových služeb je v [popisu architektury](../docs/mongodb-architecture.md#4-diagnostika-a-paměť).

## Případ užití

Model zachycuje výrobky, výrobní operace a kontroly kvality v jednom fiktivním závodě. Umožňuje zkoumat dobu a pracnost výroby, odchylku od plánu, využití paralelních činností, výkonnost linek, vady, opravy a vyřazení.

## Výhody a nevýhody

Jednohostitelská topologie umožní provést experiment s volbou primáru při výpadku kontejneru. Všechny členy sdílejí paměť a další zdroje hostitele a jediný router je společný přístupový bod.

## CAP teorém a PACELC

Konkrétní pozorování a měření jsou plánována v další etapě.

## Další specifika

Kvůli výuce a opakovatelnému spuštění jsou všechny kontejnery umístěné na jednom hostiteli. Členové se autentizují pomocí keyfile v interní síti bez publikovaných portů. Produkční doporučení MongoDB pro autentizaci členů a klientů počítá s certifikáty X.509. [MongoDB – nasazení shardovaného clusteru](https://www.mongodb.com/docs/manual/tutorial/deploy-shard-cluster/).

Skript `check` ověřuje všech dvanáct členů, tři registrované shardy, konečné priority a použitá oprávnění. Oprávnění k aktualizaci ověřuje příkazem `explain`, takže při kontrole nevznikají aplikační kolekce.

## Dataset

Soubory obsahují stav fiktivního závodu ke konci roku 2025, jeden dokument MongoDB Extended JSON na řádek. Výroba je naplánovaná pro 261 pracovních dnů, 150 zakázek a 60 stolů ve třech halách. Simulované využití stolů v pracovní době vyšlo 81,686 %.

| Soubor | Dokumenty | Bajty |
| --- | ---: | ---: |
| [products.json](data/products.json) | 14 094 | 9 036 819 |
| [production_records.json](data/production_records.json) | 44 667 | 11 096 521 |
| [inspections.json](data/inspections.json) | 44 613 | 9 811 775 |

Příkazy z této složky používají Python. První příkaz instaluje připnuté knihovny pro notebook a data časových zón pro generátor i validátor. Ověřená verze Pythonu je 3.14.4.

```powershell
python -m pip install -r data/requirements.txt
python data/generator/generate_data.py
python data/generator/validate_data.py
```

Validátor finální soubory přijal a při dvou spuštěních generátoru se shodovaly jejich SHA-256. Datový model popisuje formát, pravidla integrity, kontrolní součty a postup ověření. [Datový model a reprodukce](../docs/mongodb-data-model.md).

### Průzkumná analýza v Jupyteru

V notebooku je profil polí každého souboru, šest grafů, kontroly integrity a porovnání kandidátních polí pro shard key. Všechny čtyři vazby mají 100% shodu a 2 385 neúspěšných kontrol má odpovídající opravu. Ke konci snímku 54 výrobků čekalo na odbednění a finální kontrolu. U 42 282 běžných operací je očekávaný prázdný odkaz na vyvolávající kontrolu. Průzkum nenašel neočekávané chybějící hodnoty ani nekladné délky operací. [Notebook s uloženými výsledky](data/analyza_dat.ipynb).

Ranní směna zahrnuje 86,80 % operací a 89,84 % člověkohodin. Z 44 613 kontrol vzešlo 3 080 jednotlivých vad u 2 248 výrobků. Pro návrh shard key je podstatných 14 094 různých hodnot `product_id` v každé ze dvou navazujících kolekcí. Naproti tomu `inspections.result` má tři hodnoty a na `PASSED` připadá 94,49 % kontrol.

Po instalaci závislostí výše lze z této složky zopakovat průzkum v čerstvém jádře příkazem níže. Ověření na Windows s Pythonem 3.14.4 a nbconvert 7.16.6 uložilo výstupy všech 25 kódových buněk. SHA-256 všech tří vstupů před a po běhu se shodovaly. Notebook čte lokální soubory a lze jej provozovat samostatně bez MongoDB i Dockeru.

```powershell
python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.record_timing=False data/analyza_dat.ipynb
```

## Dotazy

Plán obsahuje jedenáct analytických dotazů nad výrobou a kontrolami, porovnání indexu a tři experimenty s clusterem. Přesné příkazy a konzolové výsledky vzniknou po přípravě kolekcí a importu dat. [Plán 15 dotazů a experimentů](../docs/mongodb-query-plan.md).

## Závěr

Čistý a opakovaný start, restart uzlu s routerem i ověření účtů proběhly na MongoDB 9.0.9. Běhová kontrola potvrdila prázdnou aplikační databázi `precast_quality`. Datová etapa zatím ověřila soubory mimo cluster. Další kroky jsou tvorba databázové struktury, import, analýzy a experimenty. Cílový test na fyzickém 16GB počítači je otevřený. [Výsledky běhových zkoušek](HOWTO.md#výsledky-běhových-zkoušek).

## Prohlášení o použití AI

Při zpracování první části jsem využila nástroje OpenAI ChatGPT a Codex.

- ChatGPT jsem využila k rozboru zadání, sestavení kontrolního seznamu, upřesnění požadavků a výběru technologie. Využila jsem ho také při revizi architektury MongoDB, plánování implementace a kontrole vygenerované konfigurace a skriptů.
- Codex jsem využila při tvorbě konfigurace Docker Compose, skriptů pro automatickou inicializaci a kontrolu clusteru, při ladění běhových chyb a při přípravě dokumentace.
- Původní návrh datového modelu jsem upravila na kolekce `products`, `production_records` a `inspections`. Rozhodla jsem o použití MongoDB 9.0 a o odložení výběru konečného shard key do datové etapy.
- Při kontrole implementace byla opravena podmínka v shellovém ověření vlastnictví a módu keyfile. Nestačilo spoléhat na `set -e` uvnitř funkce volané z podmínky, proto musí úspěšně projít všechny jednotlivé kontroly.
- Běhová zkouška odhalila nepodporované `await` na nejvyšší úrovni souborů pro `mongosh`, pasivní členy v `hello.passives` a chybu při zpracování adresy z `listShards`. Oprávnění lokálních správců zůstala v databázi `admin` daného shardu. Globální `cluster_setup` používá `userAdminAnyDatabase`, protože musí přidělit role také v `precast_quality`.
- V datové etapě jsem využila Codex při rozpracování tříkolekčního modelu, tvorbě generátoru, nezávislého validátoru a plánu dotazů. Codex ověřil opakované generování a reakci validátoru na záměrné chyby v kopiích dat.
- První test generátoru vykázal 73,783 % využití stolů. Po zvýšení počtu plánovaných stolů ze 52 na 54, posílení ranního obsazení bednění a výztuže a úpravě časového rozvržení simulace dosáhla 81,686 %. Při ověřování na Windows se také projevila chyba přístupu k dočasnému adresáři. Generátor nyní připraví nové soubory v cílovém adresáři a poté jimi nahradí výstupy.
- Codex jsem využila k přípravě průzkumného notebooku, kontrole mezikolekčních vazeb a ověření výstupů v čerstvém jádře Jupyter. Při prohlídce vykreslených grafů Codex opravil překryv legendy se sloupci a zmenšil překrývající se značky odlehlých hodnot v krabicových grafech.

## Zdroje a nástroje

- [ChatGPT – OpenAI](https://chatgpt.com/)
- [Codex – OpenAI](https://openai.com/codex/)
- [Docker Official Images – manifest MongoDB](https://github.com/docker-library/official-images/blob/master/library/mongo)
- [Docker – omezení prostředků kontejnerů](https://docs.docker.com/engine/containers/resource_constraints/)
- [Docker – pořadí startu služeb](https://docs.docker.com/compose/how-tos/startup-order/)
- [IPython](https://ipython.org/)
- [Jupyter – nbconvert](https://nbconvert.readthedocs.io/)
- [Matplotlib](https://matplotlib.org/)
- [MongoDB – Extended JSON](https://www.mongodb.com/docs/manual/reference/mongodb-extended-json/)
- [MongoDB – nasazení shardovaného clusteru](https://www.mongodb.com/docs/manual/tutorial/deploy-shard-cluster/)
- [MongoDB – nasazení shardovaného clusteru s keyfile](https://www.mongodb.com/docs/manual/tutorial/deploy-sharded-cluster-with-keyfile-access-control/)
- [MongoDB – poznámky k vydání 9.0](https://www.mongodb.com/docs/manual/release-notes/9.0/)
- [NumPy](https://numpy.org/)
- [pandas](https://pandas.pydata.org/)
- [Python – zoneinfo](https://docs.python.org/3/library/zoneinfo.html)
- [tzdata – databáze časových zón](https://pypi.org/project/tzdata/2026.2/)
- [Zadání semestrální práce v kurzu](https://kurzy.uhk.cz/mod/page/view.php?id=391355)

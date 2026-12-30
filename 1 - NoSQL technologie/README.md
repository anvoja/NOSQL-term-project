# 1. část – NoSQL databáze

- [Architektura](#architektura)
- [Perzistence dat](#perzistence-dat-minimálně-3)
- [Případ užití](#případ-užití) a [výhody a nevýhody](#výhody-a-nevýhody)
- [CAP teorém a PACELC](#cap-teorém-a-pacelc)
- [Dataset](#dataset)
- [Dotazy](#dotazy) a [clusterové experimenty](#dotaz-13)
- [Prohlášení o použití AI](#prohlášení-o-použití-ai)
- [Zdroje a nástroje](#zdroje-a-nástroje)

## Úvod

Práce sleduje výrobní proces a kvalitu prefabrikovaných betonových prvků. Zabezpečený cluster běží lokálně v Docker Compose. Služba `data-init` automaticky připravuje a plní tři shardované aplikační kolekce. Jedenáct analytických dotazů sleduje výrobu a kvalitu, dvanáctý příklad porovnává dotaz s dočasným složeným indexem. Experimenty 13–15 měří distribuci a směrování, reakci klienta na změnu primáru a cenu většinového potvrzení. [Postup opakování experimentů](HOWTO.md#clusterové-experimenty-1315).

Použitý obraz je `mongo:9.0.9-resolute`. Konkrétní tag pro Linux amd64 je v seznamu Docker Official Images. Tentýž obraz dodává `mongod`, `mongos` a `mongosh` pro kontroly i inicializaci. [Docker Official Images](https://github.com/docker-library/official-images/blob/master/library/mongo), [MongoDB 9.0](https://www.mongodb.com/docs/manual/release-notes/9.0/).

Rozsah je lokální analytická demonstrace na syntetických datech. Více fyzických hostitelů, TLS a trvalý provozní monitoring patří do provozního nasazení. Zde se komunikace drží v interní síti Dockeru a stav sledují healthchecky, diagnostické příkazy a sondy při experimentech.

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

`init-cluster` registruje `shard01`, `shard02` a `shard03`. `data-init` sharduje prázdné `products` podle `{ _id: "hashed" }` a `production_records` i `inspections` podle `{ product_id: "hashed" }`. Hash distribuuje postupně generovaná ID. Rovnost klíče směruje dotaz na příslušný shard a záznamy jednoho výrobku končí společně v rámci jedné kolekce. Volba vychází z 14 094 různých hodnot klíče v každé kolekci a nízké četnosti jednotlivých hodnot. Rozsahový klíč by pomáhal výběru souvislého intervalu ID, ale nové zápisy rostoucích ID by mířily do posledního rozsahu. [Architektura a volba klíče](../docs/mongodb-architecture.md#5-datový-model-a-distribuce).

#### Replikace (minimálně 3)

Každý datový shard je samostatná tříčlenná sada s datovými členy. Stejnou velikost má vyhrazená konfigurační sada `csrs`. Konečné priority jsou 1 a každý člen má jeden hlas.

#### Perzistence dat (minimálně 3)

**Primární paměť.** Procesy `mongod` používají úložiště WiredTiger. Jeho interní cache drží stránky kolekcí a indexů pro zpracování v RAM. Stránky dat kolekcí se v této cache zpracovávají v nekomprimované podobě. Linux zároveň drží v souborové cache bloky ve formátu uloženém na disku, takže další čtení nemusí vyvolat fyzické I/O. Compose nastavuje interní cache parametrem `--wiredTigerCacheSizeGB` na `0.30` u každého členu shardu a `0.256` u config serveru. Limity celého kontejneru jsou 512 MiB a 448 MiB. Rozdíl mezi limitem a interní cache se využívá také na ostatní alokace procesu a stránky souborového systému. [MongoDB – WiredTiger a paměť](https://www.mongodb.com/docs/manual/core/wiredtiger/).

**Sekundární úložiště.** Každý z devíti členů datových shardů má vlastní volume `shardXX-N-data` pro `/data/db`, každý ze tří config serverů má vlastní `cfg-N-data` pro `/data/configdb`. V těchto adresářích ukládá WiredTiger datové soubory kolekcí, indexy, metadata enginu a místní žurnál. `mongos` směruje požadavky a trvalé úložiště aplikačních dat nepotřebuje. Třinácté volume `mongo-keyfile` uchovává klíč interní autentizace, který po znovuvytvoření kontejnerů využije stejný cluster. Pojmenovaná volumes spravuje Docker mimo zapisovatelnou vrstvu kontejneru. [Docker – volumes](https://docs.docker.com/engine/storage/volumes/).

**Načítání a zápis.** Při čtení `mongos` vybere podle filtru a metadat shardy. Jejich procesy `mongod` načítají potřebné stránky přes interní cache, souborovou cache a podle potřeby z disku. `data-init` čte tři lokální soubory NDJSON z připojení pouze pro čtení, kontroluje jejich integritu a přes `mongos` posílá dávky upsertů s `w: "majority"`. Router směruje dokument podle shard key na primár příslušného shardu. Primár provede změnu a zapíše operaci do `local.oplog.rs`. Sekundáry načítají a aplikují záznamy z oplogu a udržují vlastní kopie dat na vlastních volumes. Při dalším startu importér porovná existující dokumenty se zdrojem a shodné přeskočí. [MongoDB – oplog replikační sady](https://www.mongodb.com/docs/manual/core/replica-set-oplog/).

**Obnova.** Checkpoint představuje konzistentní obraz dat na sekundárním úložišti. Žurnál WiredTiger je místní zápisový log. Při nečistém ukončení umožňuje obnovu od posledního platného checkpointu. Člen replikační sady navíc při obnově použije vlastní oplog k opětovné aplikaci potřebných operací. Perzistence řeší uchování souborů jednoho uzlu, replikace udržuje samostatné kopie na dalších členech. V tomto nasazení volumes leží na úložišti jednoho hostitele a replikace sdílí riziko jeho ztráty. [MongoDB – žurnál a obnova](https://www.mongodb.com/docs/manual/core/journaling/).

**Ověření.** V samostatném Compose projektu bylo nahrazeno všech 20 kontejnerů a zachováno všech 13 pojmenovaných volumes. Po obnově ověřil `check` stejných 103 374 dokumentů. Importér všechny porovnal se zdrojovými soubory a přeskočil je. Na datovém i konfiguračním uzlu byl ověřen soubor `WiredTiger.wt`. Zkouška použila řádné ukončení. [Postup a podrobná evidence](HOWTO.md#ověření-perzistence-po-znovuvytvoření-kontejnerů).

#### Distribuce dat

Před importem musí mít každá kolekce rozsah na každém shardu. MongoDB 9.0.9 vytvořila v každé prázdné kolekci tři počáteční rozsahy, po jednom na shard. `check` vypisuje jejich hranice a vlastníky, logické počty, velikosti dat a osiřelé dokumenty. `check-analysis` měří kardinalitu, četnost a monotónnost samostatným účtem. [Běhové výsledky](HOWTO.md#běhové-ověření-aplikační-vrstvy).

#### Zabezpečení

Keyfile vzniká v izolovaném kontejneru, má režim `0400` a vlastnictví `mongodb:mongodb`. Všechny databázové procesy s ním startují a připojují jej pouze pro čtení. Bootstrap využívá výjimku pro localhost v síťovém prostoru příslušného procesu. Účty správce a monitora jsou oddělené globálně i po jednotlivých shardech. Aplikační účty `quality_writer` a `quality_reader` mají příslušné role v `precast_quality`. Import používá správce na změny shardování a zapisovatele na aplikační schémata, indexy a dokumenty. `quality_analyst` má pouze `find` a `analyzeShardKey` na třech konkrétních kolekcích. [MongoDB – výjimka pro localhost](https://www.mongodb.com/docs/manual/core/localhost-exception/), [MongoDB – oprávnění analyzeShardKey](https://www.mongodb.com/docs/manual/reference/command/analyzeshardkey/#access-control).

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
| `data-init` | `mongo:9.0.9-resolute` | Automatické vytvoření kolekcí, shardování, indexy a import |
| `check` | `mongo:9.0.9-resolute` | Kontrola clusteru, oprávnění a aplikačních dat na vyžádání |
| `check-analysis` | `mongo:9.0.9-resolute` | Analýza klíčů s omezeným účtem |
| `check-validation` | `mongo:9.0.9-resolute` | Zkouška odmítnutí neplatných dokumentů v dočasných kolekcích |

#### Porty

Výchozí interní porty jsou 27019 pro config servery, 27018 pro datové členy a 27017 pro `mongos`. Žádný se nepublikuje na hostitele.

#### Volumes

`cfg-1-data` až `cfg-3-data` se připojují do `/data/configdb`, devět shardových volumes do `/data/db`. `mongo-keyfile` zachovává klíč při opakovaném startu. Skripty a vstupní složka `MONGO_DATA_DIR` se připojují z hostitele pouze pro čtení. `key-init` má datové volumes připojené jen pro čtení kvůli detekci chybějícího klíče při existujícím stavu.

#### Proměnné prostředí

`MONGO_IMAGE` určuje obraz, `MONGO_CONFIG_PORT`, `MONGO_SHARD_PORT` a `MONGOS_PORT` interní porty. `MONGO_SCRIPTS_DIR` určuje adresář skriptů, `MONGO_DATA_DIR` složku vstupů a `MONGO_APP_DB` aplikační databázi. `MONGO_IMPORT_BATCH_SIZE` nastavuje velikost dávky. Proměnné `MONGO_*_PASSWORD` předávají hesla příslušným pomocným službám. `MONGO_WAIT_SECONDS`, `MONGO_INIT_TIMEOUT_SECONDS` a `MONGO_DATA_INIT_TIMEOUT_SECONDS` upravují čekání. Proměnné `*_MEMORY` a `*_CACHE_GB` určují výchozí paměťovou konfiguraci. Lokální `.env` se vytvoří ze zkušebního vzoru a je ignorován.

#### Sítě

`mongo` je projektová interní bridge síť. Členové se navzájem adresují jmény služeb. Bootstrap sdílí loopback vybraného člena přes `network_mode: service:…`. Generátor klíče síť nepoužívá.

#### Závislosti a pořadí startu

`mongod` čekají na `service_completed_successfully` služby `key-init`. Inicializátory čekají na `service_healthy` tří členů příslušné sady. Po úspěchu všech čtyř inicializátorů sad a `key-init` startuje `mongos` a po jeho `service_healthy` startuje `init-cluster`. Healthchecky spouštějí lokální `mongosh` s `ping` každých 20 sekund, s limitem výběru serveru 2 sekundy, timeoutem sondy 8 sekund, počáteční tolerancí 30 sekund a až 12 pokusy. U `mongod` se používá přímé spojení. Připravenost replikační sady a autentizaci ověřují inicializátory samostatně. `data-init` čeká na úspěch `init-cluster` a běžné kontroly následně čekají na úspěšný import.

#### Inicializační skripty

`generate-keyfile.sh` zachová existující použitelný klíč. Parametrizovaný `init-replica-set.js` před založením kontroluje stav všech členů. Po vytvoření lokálních účtů na shardech sjednotí priority. `init-cluster.js` kontroluje registr před přidáním shardu a uživatele zakládá jen v případě absence. Sdílený `create-users.js` ověřuje přihlášení a přesné role. `data-init.js` kontroluje schémata, indexy a uložení před i po dávkovém importu. Čekání je omezené a chyby se vypisují po fázích bez tajných hodnot.

#### Omezení prostředků

Výchozí limity jsou 512 MiB pro datový uzel, 448 MiB pro config server a 384 MiB pro router i samostatnou službu `data-init`. Limity pomocných služeb jsou 96 MiB pro `key-init`, 192 MiB pro každý ze čtyř inicializátorů sad, 320 MiB pro `init-cluster` a 256 MiB pro každou ze tří diagnostických služeb. Devět datových a tři konfigurační procesy mají v rámci limitu RAM navíc nastavenou WiredTiger cache. [Paměťový rozpočet](../docs/mongodb-architecture.md#4-diagnostika-a-paměť).

## Případ užití

Model zachycuje výrobky, výrobní operace a kontroly kvality v jednom fiktivním závodě. Umožňuje zkoumat dobu a pracnost výroby, odchylku od plánu, využití paralelních činností, výkonnost linek, vady, opravy a vyřazení.

Výrobek v `products` nese rozměry `dimensions.length_mm`, `width_mm` a `height_mm` spolu s třídou betonu, objemem a hmotností výztuže v objektu `material`. Výrobní krok patří do `production_records` a obsahuje pole identifikátorů pracovníků `workers`. Kontrolní protokol v `inspections` ukládá zjištěné vady přímo do pole `defects`. Velikost těchto polí závisí na konkrétní operaci nebo kontrole. Samostatné události odkazují na výrobek přes `product_id` a kontrola také na výrobní záznam přes `production_record_id`. Tím lze číst historii konkrétního dílce a současně agregovat výrobu či kvalitu napříč zakázkami. [Datový model](../docs/mongodb-data-model.md).

MongoDB spojuje tato data na serveru vícestupňovými pipelines. [Q03](#dotaz-03) přes `$lookup` propojí objem betonu jednotlivého výrobku s jeho odpracovaným časem a pak vyhodnotí produktivitu linek. [Q06](#dotaz-06) přes `$unwind` rozbalí vady a vyhodnotí jejich četnost podle typu výrobku. Hashování `products._id` a `product_id` v obou kolekcích událostí umožňuje rovnostní požadavky na konkrétní dílec směrovat cíleně v každé kolekci. Každá kolekce má vlastní mapu rozsahů, takže stejný identifikátor sám o sobě nezaručuje společné umístění všech dokumentů při spojení. [MongoDB – agregační spojení](https://www.mongodb.com/docs/manual/reference/operator/aggregation/lookup/), [Q13](#dotaz-13).

Redis umí uložit JSON, indexovat jeho vlastnosti a agregovat je pomocí `FT.AGGREGATE`. Hodil by se například pro vyhledání posledního stavu výrobku podle klíče. Přehledy, které kombinují jeho rozměry, operace a kontroly, by v tomto modelu vyžadovaly udržování společných indexovaných projekcí nebo skládání výsledků v klientovi. MongoDB umožňuje stejnou historii přímo zpracovat přes `$lookup` a potom měnit dimenze a metriky bez přípravy nové projekce pro každý report. [Redis – vyhledávání a agregace](https://redis.io/docs/latest/develop/interact/search-and-query/query/).

Apache Cassandra by dobře obsloužila historii známého výrobku s partition key `product_id` a časem jako clustering column. Pro pohled podle linky, týdne nebo příčiny vady by bylo potřeba navrhnout další tabulky podle přístupových vzorů nebo sestavovat výsledky mimo databázi, protože CQL neposkytuje JOIN mezi tabulkami. V této práci se analytické otázky mění nad stejnými třemi vstupy. Znovupoužití původních kolekcí v různých pipelines je konkrétním důvodem pro volbu MongoDB. [Apache Cassandra – modelování podle dotazů](https://cassandra.apache.org/doc/stable/cassandra/developing/data-modeling/intro.html).

## Výhody a nevýhody

**Přínosy MongoDB v tomto modelu.** Vnořené rozměry, materiál, pracovníci a vady se načtou spolu s dokumentem, kterému patří. Agregace kombinují rozbalení polí, spojení kolekcí a souhrny podle linek či typů výrobků. V [Q12](#dotaz-12) snížil dočasný složený index počet prohlédnutých dokumentů ze 44 613 na 1 305 a medián serverového času z 5 na 2 ms. Oba plány stále oslovily všechny tři shardy. [Q13](#dotaz-13) ověřil rozložení všech kolekcí mezi tři shardy s největší odchylkou 0,93 procentního bodu. Konkrétní filtr podle `product_id` oslovil jediný shard a využil hashovaný index.

**Náklady datového modelu a dotazování.** Filtr jen podle `inspection_type` v [Q13](#dotaz-13) použil scatter-gather a v měřené konfiguraci prošel 44 613 dokumentů. Přínos lokálního indexu a možnost cíleného směrování se musí hodnotit samostatně. `$jsonSchema` kontroluje strukturu a povolené hodnoty jednotlivého dokumentu. Vazbu mezi kolekcemi ověřuje generátor, nezávislý validátor a analýza vstupů. Samotné schéma při běžném zápisu nezaručuje existenci cílového výrobku ani příslušného výrobního kroku.

**Dostupnost a náklady tohoto nasazení.** [Q14](#dotaz-14) doložil novou volbu při řádném zastavení primáru a návrat původního člena jako sekundáru. Jediný timeout potvrzení nastal až po pozorování nového primáru. [Q15](#dotaz-15) naměřil u většinového potvrzení vyšší medián v obou fázích a nižší P95 ve zdravé fázi. Tento cluster používá 12 procesů `mongod`, jeden `mongos` a samostatnou inicializaci. Součet výchozích limitů 13 trvale běžících databázových služeb je 6 336 MiB. K tomu se přidávají dočasné služby a režie hostitelského prostředí. To je cena zvolené topologie, zatímco měřené časy a paměťové vzorky platí pro konkrétní běh. Všechny repliky zde sdílejí jediný fyzický host a klienti jediný router. Výpadek tohoto hostitele nebo routeru tedy přeruší přístup, i když databáze umí pracovat s dalšími směrovači a uzly na různých strojích. [Běhové zkoušky a paměť](HOWTO.md#běhové-ověření-aplikační-vrstvy).

## CAP teorém a PACELC

### Nastavení přístupů

| Operace | Read preference a read concern | Write concern |
| --- | --- | --- |
| Import a kontrola obsahu | `primary`, efektivní `local` při kontrolním čtení | Upsert `w: "majority"`, limit potvrzení 15 s. `j` se řídí konfigurací replikační sady. |
| Analytické dotazy 1–11 | `primary`, efektivní `local` | Čtecí operace |
| Diagnostika topologie a dat | Stav člena se zjišťuje přímým příkazem na konkrétní uzel. Čtení a agregace přes router využívají `primary` a efektivní `local`. `analyzeShardKey` při nezadané preferenci volí na routeru `secondaryPreferred` podle dokumentace. | Stavové a čtecí operace |
| Sondy při výpadku | Explicitní `primary` a `majority` pro čtení sondy. Po obnově ověření ID přes primár s `local` i `majority`. | Explicitní `w: "majority"`, `j: true`, `wtimeout: 350` ms |
| Indexový pokus 12 | Výsledky i `explain` přes `primary` s efektivním `local` | Vytvoření a odstranění indexu dědí výchozí write concern clusteru. |
| Pokus se zápisy 15 | Připojení má explicitní `primary`. Při ověření výsledků se porovná čtení `local` a `majority`. | `w: 1` nebo `w: "majority"`, v obou případech `j: true` a `wtimeout: 350` ms. |

Oprávnění a nastavení read/write concern řeší různé věci. Read preference určuje, odkud klient čte. Read concern určuje, které verze dat smí čtení použít. Write concern určuje rozsah potvrzení zápisu. Žurnál řeší trvanlivost zápisu na uzlech, které potvrzení poskytly. [MongoDB – read preference](https://www.mongodb.com/docs/manual/core/read-preference/), [MongoDB – write concern](https://www.mongodb.com/docs/manual/reference/write-concern/).

V měřeném clusteru vrátil `getDefaultRWConcern` implicitní `{level: "local"}` a implicitní `{w: "majority", wtimeout: 0}`. Klient Q13 hlásil `primary`. Sonda zaznamenala i efektivní hodnotu `writeConcernMajorityJournalDefault: true` pro testovaný shard. Experimenty nastavují čas potvrzení a žurnál výslovně. [Q13 JSON](results/mongodb-query-13.json), [Q15 JSON](results/mongodb-query-15.json), [MongoDB – getDefaultRWConcern](https://www.mongodb.com/docs/manual/reference/command/getdefaultrwconcern/).

### CAP při ztrátě uzlu a při rozdělení sítě

V tříčlenném shardu mohou dva dostupní hlasující členové zvolit primár a pokračovat ve většinově potvrzovaných zápisech. Během volby může klient mezitím obdržet chybu nebo vyčerpat čas operace. Člen oddělený od většiny nemůže dlouhodobě zůstat zapisovatelným primárem. Při ztrátě většiny shard nepotvrdí nové většinové zápisy. I `w: 1` potřebuje zapisovatelný primár a po jeho ztrátě se tím zápisová dostupnost neobnoví. Dostupná většina datového shardu sama nestačí, pokud klient nemůže komunikovat s routerem nebo se ztrácí potřebná dostupnost konfigurační sady. V tomto nasazení všechny procesy sdílejí jeden fyzický host a běží s jedním routerem. [MongoDB – volba primáru](https://www.mongodb.com/docs/manual/core/replica-set-elections/), [MongoDB – směrování v clusteru](https://www.mongodb.com/docs/manual/core/distributed-queries/).

`majority` při čtení zpřístupňuje většinou potvrzený snímek. Snímek může zaostávat za nejnovějším zápisem, zejména na sekundáru, kde se změny dále aplikují z oplogu. `local` dovoluje číst změny, které ještě nemusí být většinově potvrzené a mohou se vrátit při rollbacku. Potvrzení většinou samo neposkytuje lineárizovatelnost každého následného čtení. MongoDB pro lineárizovatelné čtení používá zvláštní úroveň a omezuje ji na čtení z primáru. Případná čtení ze sekundárů mohou při výpadku primáru rozšířit dostupnost čtení výměnou za možnou neaktuálnost. [MongoDB – většinové čtení](https://www.mongodb.com/docs/manual/reference/read-concern-majority/), [MongoDB – lineárizovatelné čtení](https://www.mongodb.com/docs/manual/reference/read-concern-linearizable/).

Ve výpadkovém pokusu jsme poslali signál k řádnému ukončení jednoho kontejneru. První pozorování nového primáru následovalo za 1,322 s od požadavku. Až později klient zaznamenal jediný timeout potvrzení. Dokument byl po obnově přítomen a potvrzené zápisy při kontrole nechyběly. Náhlý pád hostitele a rozdělení sítě mohou mít jiný průběh. Popis chování bez většiny vychází z dokumentovaného protokolu. [Q14 a časová osa sond](#dotaz-14).

### PACELC a volba pro kontrolu kvality

Pro zápisovou cestu s `w: "majority"` odpovídá projekt volbě **PC/EC** v praktickém smyslu PACELC. Při rozdělení má přednost potvrzení požadovanou většinou před možností zápisu v libovolné části. V běžném provozu čekání na replikační potvrzení zvyšuje náklady zápisu výměnou za menší riziko ztráty potvrzeného záznamu. Toto označení popisuje zápisovou strategii, úplnou lineárizovatelnost analytických čtení z ní nelze odvodit. Průzkum uzavřené datové sady používá primár a `local`, protože běží nad již naimportovanými daty. U živých rozhodnutí o kvalitě je rozumný primár s většinovým čtením a většinové potvrzení uložených rozhodnutí. Změna na `w: 1` s žurnálem může zkrátit čekání na repliku, ale potvrzený lokální zápis se při poruše může vrátit, pokud ještě nedosáhl většiny. Timeout potvrzení vyjadřuje neznámý výsledek pro klienta a sám nedokazuje, že zápis chybí. [Abadi – PACELC](https://www.cs.umd.edu/~abadi/papers/abadi-pacelc.pdf), [MongoDB – potvrzení zápisu a návrat změn](https://www.mongodb.com/docs/manual/reference/write-concern/).

Žurnál a potvrzení odpovídají na odlišné otázky. `j: true` požaduje zápis do žurnálu členů vyžadovaných zvoleným `w`. Potvrzení s `w: 1` tedy pokrývá místní trvanlivost na primáru. Potvrzení s `w: "majority"` pokrývá více hlasujících datových uzlů. Stáří čtených dat závisí také na výběru člena a aktuálnosti jeho aplikovaných operací. [MongoDB – write concern](https://www.mongodb.com/docs/manual/reference/write-concern/), [MongoDB – volba člena ke čtení](https://www.mongodb.com/docs/manual/core/read-preference/).

Ve zdravé fázi Q15 se potvrdilo 200 z 200 jednotlivých zápisů pro obě varianty. Přechod z `w: 1` na `w: "majority"` změnil medián z 7,968 na 9,177 ms a P95 ze 17,296 na 15,522 ms. V okně řízeného zastavení a opětovného startu měly varianty 104 potvrzení ze 104 a medián 17,318 a 24,539 ms, P95 40,435 a 51,266 ms. Obě operace v 97 ze 104 párů (93,2692 %) začaly až po pozorování nového primáru. Po obnově byly všechny potvrzené zápisy dostupné. Jde o výsledky jednoho srovnání na společném hostiteli. Změny mediánu a P95 mají v klidové fázi různý směr a měření samo neumožňuje přiřadit rozdíl P95 konkrétní příčině. [Q15 a jeho časování](#dotaz-15).

## Další specifika

Kvůli výuce a opakovatelnému spuštění jsou všechny kontejnery umístěné na jednom hostiteli. Členové se autentizují pomocí keyfile v interní síti bez publikovaných portů. Produkční doporučení MongoDB pro autentizaci členů a klientů počítá s certifikáty X.509. [MongoDB – nasazení shardovaného clusteru](https://www.mongodb.com/docs/manual/tutorial/deploy-shard-cluster/).

Skript `check` ověřuje všech dvanáct členů, tři registrované shardy, konečné priority a použitá oprávnění. Oprávnění k aktualizaci ověřuje příkazem `explain` bez zápisu do dat. Samostatný `check-validation` zapisuje do vlastních dočasných kolekcí a ověřuje kód odmítnutí 121.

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

### Schémata, import a indexy

Kolekce používají `$jsonSchema` s `strict` a `error`. Doplňující podmínky kontrolují chronologii a vazbu polí uvnitř dokumentu. Import explicitně zapisuje BSON `int` pro identifikátory a počty, `double` pro fyzikální měření včetně celých desetinných hodnot a `date` z obalu `$date`. Před upserty porovná záznamy s ověřeným vstupem a použije `$setOnInsert` s potvrzením většinou. Shodné dokumenty přeskočí, při konfliktním obsahu nebo duplicitním ID skončí chybou. Mezikolekční vztahy ověřuje samostatný validátor Pythonu. [Pravidla a algoritmus importu](../docs/mongodb-data-model.md#import-a-typy-bson).

| Kolekce | Index | Účel a použití |
| --- | --- | --- |
| Všechny | `_id_` na `{ _id: 1 }` | Výchozí klíč dokumentu pro dohledání výroby a kontrol přes ID, např. dotazy 1 a 8. U operací a kontrol je jedinečnost na každém shardu zvlášť. |
| `products` | `idx_products_id_hashed` na `{ _id: "hashed" }` | Podpůrný index shard key. Rovnost ID umožní cílený přístup k výrobku. |
| `production_records` | `idx_records_product_hashed` na `{ product_id: "hashed" }` | Podpora shard key a cílené historie výrobku, např. dotazy 1, 4 a 10. |
| `production_records` | `idx_records_product_operation` na `{ product_id: 1, operation: 1 }` | Výběr operací podle výrobku a druhu v dotazech 4, 5 a 10. |
| `production_records` | `idx_records_inspection` na `{ triggered_by_inspection_id: 1 }` | Částečný index pouze pro odkazy typu BSON `int`. Slouží pro hledání opravy podle kontroly, například při srovnání alternativního směru spojení v dotazu 8. Podmínka dotazu musí odpovídat filtru indexu. |
| `inspections` | `idx_inspections_product_hashed` na `{ product_id: "hashed" }` | Podpůrný index a cílený výběr kontrol výrobku, např. dotazy 5 a 7. |
| `inspections` | `idx_inspections_product_type_attempt` na `{ product_id: 1, inspection_type: 1, attempt: 1 }` | Historie typu kontroly určitého výrobku a pořadí jeho pokusů, např. dotazy 5 a 7 při cíleném výběru. |

Hashované indexy slouží pro rovnost klíče. Složené indexy podporují uvedené přístupové vzory. Dotaz 12 změří dočasný `idx_inspections_type_date` na `{ inspection_type: 1, inspected_at: -1 }` v odděleném projektu a obnoví stav indexů. [MongoDB – indexy shard key](https://www.mongodb.com/docs/manual/core/sharding-shard-key-indexes/), [MongoDB – částečné indexy](https://www.mongodb.com/docs/manual/core/index-partial/).

### Průzkumná analýza v Jupyteru

V notebooku je profil polí každého souboru, šest grafů, kontroly integrity a porovnání kandidátních polí pro shard key. Všechny čtyři vazby mají 100% shodu a 2 385 neúspěšných kontrol má odpovídající opravu. Ke konci snímku 54 výrobků čekalo na odbednění a finální kontrolu. U 42 282 běžných operací je očekávaný prázdný odkaz na vyvolávající kontrolu. Průzkum nenašel neočekávané chybějící hodnoty ani nekladné délky operací. [Notebook s uloženými výsledky](data/analyza_dat.ipynb).

Ranní směna zahrnuje 86,80 % operací a 89,84 % člověkohodin. Z 44 613 kontrol vzešlo 3 080 jednotlivých vad u 2 248 výrobků. Pro návrh shard key je podstatných 14 094 různých hodnot `product_id` v každé ze dvou navazujících kolekcí. Naproti tomu `inspections.result` má tři hodnoty a na `PASSED` připadá 94,49 % kontrol.

Po instalaci závislostí výše lze z této složky zopakovat průzkum v čerstvém jádře příkazem níže. Ověření na Windows s Pythonem 3.14.4 a nbconvert 7.16.6 uložilo výstupy všech 25 kódových buněk. SHA-256 všech tří vstupů před a po běhu se shodovaly. Notebook čte lokální soubory a lze jej provozovat samostatně bez MongoDB i Dockeru.

```powershell
python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.record_timing=False data/analyza_dat.ipynb
```

## Dotazy

[Kanónický soubor `queries.txt`](queries.txt) obsahuje samostatně spustitelné bloky a jejich dokumentaci. Následující oddíl se z něj generuje příkazem `python scripts/render-query-docs.py`. Výstupy pocházejí z MongoDB 9.0.9 přes `mongos`. Dotazy 1–12 proběhly v projektu `precast-data-20261228-e71b` a experimenty 13–15 v samostatném projektu `precast-cluster-20261228-f47a`. [Výsledky 1–11](results/mongodb-queries-01-11.jsonl), [výsledky 12](results/mongodb-query-12.json), [ověření 1–12](HOWTO.md#spuštění-dotazů-a-ověření), [spuštění experimentů 13–15](HOWTO.md#clusterové-experimenty-1315), [plán 15 příkladů](../docs/mongodb-query-plan.md).

<!-- BEGIN MONGODB QUERIES -->

### Dotaz 01

**Zadání.** Kolik hodin uplyne od první operace do úspěšného dokončení podle typu výrobku?
**Účel.** Srovnat kalendářní průběžnou dobu výroby mezi typy.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$match: {status: "COMPLETED"}},
        {$lookup: {
            from: "production_records", localField: "_id", foreignField: "product_id",
            pipeline: [{$group: {_id: null, firstStart: {$min: "$started_at"}}}],
            as: "work",
        }},
        {$unwind: "$work"},
        {$set: {elapsedHours: {$divide: [{$subtract: ["$completed_at", "$work.firstStart"]}, 3600000]}}},
        {$group: {
            _id: "$product_type", products: {$sum: 1},
            averageHours: {$avg: "$elapsedHours"},
            medianHours: {$median: {input: "$elapsedHours", method: "approximate"}},
            minHours: {$min: "$elapsedHours"}, maxHours: {$max: "$elapsedHours"},
        }},
        {$project: {_id: 0, productType: "$_id", products: 1, averageHours: 1, medianHours: 1, minHours: 1, maxHours: 1}},
        {$sort: {productType: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 1, rows}, {relaxed: true}));
}
```

**Výstup.** 6 řádků, jeden na typ dílce. Níže jsou nosníky a parkovací desky.

```json
[
  {
    "products": 2745,
    "averageHours": 36.47098360655738,
    "medianHours": 28.45,
    "minHours": 23.183333333333334,
    "maxHours": 80.51666666666667,
    "productType": "BEAM"
  },
  {
    "products": 1546,
    "averageHours": 38.88554333764554,
    "medianHours": 28.866666666666667,
    "minHours": 24.433333333333334,
    "maxHours": 80.95,
    "productType": "PARKING_SLAB"
  }
]
```

**Vysvětlení.** `$match` propouští jen úspěšně dokončené kusy. `$lookup` spojuje výrobek s operacemi podle ID a vnitřní `$group` s `$min` vrátí nejčasnější skutečný začátek. `$unwind` převede jednoprvkové pole na dokument a vyřadí kus bez operace. `$subtract` odečte data v milisekundách a `$divide` převede dobu na hodiny. Vnější `$group` počítá velikost kohorty, průměr, přibližný medián t-digest a rozpětí podle typu. `$project` pojmenuje sloupce a `$sort` určí pořadí. [MongoDB – medián](https://www.mongodb.com/docs/manual/reference/operator/aggregation/median/).

**Interpretace.** Zahrnuto bylo 13 969 kusů. Nosníky měly nejkratší průměr 36,47 h a parkovací desky nejdelší 38,89 h. Mediány kolem 28–29 h a maxima přes 80 h ukazují, že delší průchody zvyšují průměr.

**Netrivialita.** Začátek se hledá v jiné kolekci pro každý kus, teprve poté se srovnávají typy.

**Mezní případy.** Vyřazené kusy a rozpracovaná výroba jsou mimo kohortu. Hodiny zahrnují čekání a dobu mimo směnu. Přibližný medián se při opakování může nepatrně změnit.

### Dotaz 02

**Zadání.** Kolik práce vyžadují jednotlivé druhy výrobních operací?
**Účel.** Rozlišit dobu trvání operace od práce celého týmu a sestavit základ pro produktivitu linek.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.production_records.aggregate([
        {$set: {
            durationMinutes: {$divide: [{$subtract: ["$finished_at", "$started_at"]}, 60000]},
            teamSize: {$size: "$workers"},
        }},
        {$set: {laborMinutes: {$multiply: ["$durationMinutes", "$teamSize"]}}},
        {$group: {
            _id: "$operation", operations: {$sum: 1},
            unfinished: {$sum: {$cond: [{$eq: ["$finished_at", null]}, 1, 0]}},
            averageDurationMinutes: {$avg: "$durationMinutes"}, averageTeamSize: {$avg: "$teamSize"},
            totalLaborMinutes: {$sum: "$laborMinutes"}, averageLaborMinutes: {$avg: "$laborMinutes"},
        }},
        {$project: {
            _id: 0, operation: "$_id", operations: 1, unfinished: 1, averageDurationMinutes: 1,
            averageTeamSize: 1, totalLaborMinutes: 1, totalLaborHours: {$divide: ["$totalLaborMinutes", 60]},
            averageLaborHours: {$divide: ["$averageLaborMinutes", 60]},
        }},
        {$sort: {totalLaborHours: -1, operation: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 2, rows}, {relaxed: true}));
}
```

**Výstup.** 6 řádků. Ukázka bednění a betonáže.

```json
[
  {
    "operations": 14094,
    "unfinished": 0,
    "averageDurationMinutes": 96.01553852703277,
    "averageTeamSize": 1.4937562083155953,
    "totalLaborMinutes": 1904681,
    "operation": "FORMWORK",
    "totalLaborHours": 31744.683333333334,
    "averageLaborHours": 2.2523544297809943
  },
  {
    "operations": 14094,
    "unfinished": 0,
    "averageDurationMinutes": 38.16588619270612,
    "averageTeamSize": 2.5063856960408684,
    "totalLaborMinutes": 1321011,
    "operation": "CONCRETING",
    "totalLaborHours": 22016.85,
    "averageLaborHours": 1.5621434653043849
  }
]
```

**Vysvětlení.** `$set` přidá trvání z rozdílu časů a velikost týmu ze `$size`. Násobení obou veličin dává člověkominuty jedné operace. `$group` počítá operace a otevřené záznamy zvlášť a sčítá práci. `$avg` vynechá `null` u doby a práce rozpracovaných operací. Průměrná velikost týmu zahrnuje všechny operace. `$project` převede člověkominuty na člověkohodiny a `$sort` řadí podle součtu.

**Interpretace.** Otevřených operací bylo 0 a celková práce dosáhla 5 158 783 člověkominut. Nejvíce práce spotřebovalo bednění, 31 744,68 člověkohodiny. Betonáž byla kratší, ale zapojovala průměrně 2,51 pracovníka.

**Netrivialita.** Součet vzniká z časových intervalů vážených počtem členů týmu, nikoli prostým počtem operací.

**Mezní případy.** Překrývající se práce více pracovníků se sčítá. Čas inspektorů do výsledku nevstupuje.

### Dotaz 03

**Zadání.** Kolik m³ betonu připadá na jednu člověkohodinu na jednotlivých linkách?
**Účel.** Srovnat linky na společné kohortě dokončených a vyřazených výrobků, včetně práce vynaložené na opravy.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$match: {status: {$in: ["COMPLETED", "REJECTED"]}}},
        {$lookup: {
            from: "production_records", localField: "_id", foreignField: "product_id",
            pipeline: [
                {$match: {finished_at: {$ne: null}}},
                {$group: {
                    _id: null, concreting: {$sum: {$cond: [{$eq: ["$operation", "CONCRETING"]}, 1, 0]}},
                    laborMinutes: {$sum: {$multiply: [
                        {$divide: [{$subtract: ["$finished_at", "$started_at"]}, 60000]}, {$size: "$workers"},
                    ]}},
                }},
            ],
            as: "work",
        }},
        {$unwind: "$work"},
        {$match: {"work.concreting": 1}},
        {$group: {
            _id: "$production_location.line", products: {$sum: 1},
            rejectedProducts: {$sum: {$cond: [{$eq: ["$status", "REJECTED"]}, 1, 0]}},
            concreteM3: {$sum: "$material.concrete_volume_m3"}, laborMinutes: {$sum: "$work.laborMinutes"},
        }},
        {$set: {laborHours: {$divide: ["$laborMinutes", 60]}}},
        {$project: {
            _id: 0, line: "$_id", products: 1, rejectedProducts: 1, concreteM3: 1, laborHours: 1,
            concreteM3PerLaborHour: {$cond: [
                {$gt: ["$laborHours", 0]}, {$divide: ["$concreteM3", "$laborHours"]}, null,
            ]},
        }},
        {$sort: {concreteM3PerLaborHour: -1, line: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 3, rows}, {relaxed: true}));
}
```

**Výstup.** 6 řádků za výrobní linky. Ukázka nejvyššího a nejnižšího poměru.

```json
[
  {
    "products": 2340,
    "rejectedProducts": 8,
    "concreteM3": 4414.461,
    "laborHours": 12835.533333333333,
    "line": "L05",
    "concreteM3PerLaborHour": 0.3439250154518966
  },
  {
    "products": 2340,
    "rejectedProducts": 9,
    "concreteM3": 2791.977,
    "laborHours": 13706.316666666668,
    "line": "L01",
    "concreteM3PerLaborHour": 0.2037000215229231
  }
]
```

**Vysvětlení.** První `$match` vybírá ukončené kusy. `$lookup` spojuje operace podle ID kusu a v jeho pipeline `$group` sečte práci z hotových operací a zjistí, zda je mezi nimi betonáž. `$unwind` a `$match` ponechají kusy s právě jednou hotovou betonáží. Vnější `$group` přidá objem a práci po kusech na příslušnou linku. `$project` dělí až součty v m³ a člověkohodinách a `$sort` řadí podle poměru.

**Interpretace.** Každá linka má 2 340 kusů, celkem 14 040. L05 vyšla na 0,344 m³ na člověkohodinu, L01 na 0,204. Rozdíl odráží také skladbu výrobků, například větší objemy parkovacích desek linek haly H03.

**Netrivialita.** Mezisoučet práce na výrobek zabrání násobení jeho objemu počtem spojených operací.

**Mezní případy.** Kohorta zahrnuje vyřazené kusy i jejich beton. Opravy zvyšují jmenovatel. Poměr proto nevyjadřuje objem bezvadných výrobků ani izolovanou produktivitu lidí.

### Dotaz 04

**Zadání.** Jak často a jak dlouho se u jednoho kusu překrývá příprava bednění a výztuže?
**Účel.** Změřit skutečný souběh prací pro každý typ výrobku.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$lookup: {
            from: "production_records", localField: "_id", foreignField: "product_id",
            pipeline: [
                {$match: {operation: {$in: ["FORMWORK", "REINFORCEMENT"]}, finished_at: {$ne: null}}},
                {$project: {_id: 0, operation: 1, started_at: 1, finished_at: 1}},
            ],
            as: "preparations",
        }},
        {$set: {
            formwork: {$filter: {input: "$preparations", cond: {$eq: ["$$this.operation", "FORMWORK"]}}},
            reinforcement: {$filter: {input: "$preparations", cond: {$eq: ["$$this.operation", "REINFORCEMENT"]}}},
        }},
        {$match: {formwork: {$size: 1}, reinforcement: {$size: 1}}},
        {$set: {formwork: {$first: "$formwork"}, reinforcement: {$first: "$reinforcement"}}},
        {$set: {overlapMinutes: {$divide: [
            {$max: [0, {$subtract: [
                {$min: ["$formwork.finished_at", "$reinforcement.finished_at"]},
                {$max: ["$formwork.started_at", "$reinforcement.started_at"]},
            ]}]}, 60000,
        ]}}},
        {$group: {
            _id: "$product_type", eligibleProducts: {$sum: 1},
            productsWithOverlap: {$sum: {$cond: [{$gt: ["$overlapMinutes", 0]}, 1, 0]}},
            averageMinutesAll: {$avg: "$overlapMinutes"},
            averageMinutesPositive: {$avg: {$cond: [{$gt: ["$overlapMinutes", 0]}, "$overlapMinutes", null]}},
        }},
        {$project: {
            _id: 0, productType: "$_id", eligibleProducts: 1, productsWithOverlap: 1,
            overlapPct: {$multiply: [100, {$divide: ["$productsWithOverlap", "$eligibleProducts"]}]},
            averageMinutesAll: 1, averageMinutesPositive: 1,
        }},
        {$sort: {productType: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 4, rows}, {relaxed: true}));
}
```

**Výstup.** 6 řádků. Ukázka běžných desek a schodišť.

```json
[
  {
    "eligibleProducts": 3122,
    "productsWithOverlap": 2896,
    "averageMinutesAll": 37.033952594490714,
    "averageMinutesPositive": 39.92403314917127,
    "productType": "SLAB",
    "overlapPct": 92.76105060858424
  },
  {
    "eligibleProducts": 1213,
    "productsWithOverlap": 1208,
    "averageMinutesAll": 100.42951360263808,
    "averageMinutesPositive": 100.84519867549669,
    "productType": "STAIR",
    "overlapPct": 99.58779884583677
  }
]
```

**Vysvětlení.** `$lookup` vybírá z dokončených operací jen původní bednění a výztuž. `$filter` rozdělí pole na dvě, `$match` vyžaduje právě jeden interval od každého typu a `$first` získá samotné dokumenty. `$min` a `$max` určí dřívější konec a pozdější začátek. `$subtract` odečte hranice a `$max` s nulou omezí záporný rozdíl. `$group` počítá dva průměry a `$project` podíl kusů s překryvem.

**Interpretace.** Pozitivní průnik mělo 13 780 z 14 094 kusů. Způsobilá schodiště se překrývala v 99,59 % případů, běžné desky v 92,76 %. Mezi pozitivními průniky má `STAIR` průměr 100,85 min a `SLAB` 39,92 min.

**Netrivialita.** Výsledek vyžaduje spojení a průnik dvou různých časových intervalů ke stejnému výrobku.

**Mezní případy.** Dotyk hranic znamená nulu. `averageMinutesAll` dělí všemi kusy s oběma intervaly. `averageMinutesPositive` dělí jen pozitivními průniky a bez nich vrátí `null`.

### Dotaz 05

**Zadání.** Jak dlouho čekají připravené výrobky na betonáž po úspěchu obou kontrol?
**Účel.** Najít čekání po uvolnění dílce ke zpracování a ověřit správné pořadí výroby.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.inspections.aggregate([
        {$match: {result: "PASSED", inspection_type: {$in: ["FORMWORK_INSPECTION", "REINFORCEMENT_INSPECTION"]}}},
        {$group: {
            _id: "$product_id", passedTypes: {$addToSet: "$inspection_type"},
            readyAt: {$max: "$inspected_at"},
        }},
        {$match: {passedTypes: {$size: 2}}},
        {$lookup: {
            from: "production_records", localField: "_id", foreignField: "product_id",
            pipeline: [{$match: {operation: "CONCRETING"}}, {$project: {_id: 0, started_at: 1}}],
            as: "concreting",
        }},
        {$match: {concreting: {$size: 1}}},
        {$lookup: {from: "products", localField: "_id", foreignField: "_id", as: "product"}},
        {$unwind: "$product"},
        {$set: {waitingMinutes: {$divide: [
            {$subtract: [{$first: "$concreting.started_at"}, "$readyAt"]}, 60000,
        ]}}},
        {$group: {
            _id: "$product.production_location.line", products: {$sum: 1},
            averageMinutes: {$avg: "$waitingMinutes"},
            medianMinutes: {$median: {input: "$waitingMinutes", method: "approximate"}},
            maxMinutes: {$max: "$waitingMinutes"},
            negativeWaits: {$sum: {$cond: [{$lt: ["$waitingMinutes", 0]}, 1, 0]}},
        }},
        {$project: {_id: 0, line: "$_id", products: 1, averageMinutes: 1, medianMinutes: 1, maxMinutes: 1, negativeWaits: 1}},
        {$sort: {line: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 5, rows}, {relaxed: true}));
}
```

**Výstup.** 6 řádků. Ukázka prvního a posledního označení linky.

```json
[
  {
    "products": 2350,
    "averageMinutes": 2.382127659574468,
    "medianMinutes": 0,
    "maxMinutes": 68,
    "negativeWaits": 0,
    "line": "L01"
  },
  {
    "products": 2344,
    "averageMinutes": 2.9099829351535837,
    "medianMinutes": 0,
    "maxMinutes": 87,
    "negativeWaits": 0,
    "line": "L06"
  }
]
```

**Vysvětlení.** `$match` vybírá pouze úspěchy bednění a výztuže. `$group` přes `$addToSet` shromáždí typy a `$max` najde pozdější čas úspěchu. `$size: 2` vyžaduje obě fáze. První `$lookup` získá původní betonáž, druhý přiřadí výrobní linku. `$subtract` měří od pozdějšího úspěchu do startu betonáže. Poslední `$group` spočítá počet, průměr, přibližný medián, maximum a počet záporných čekání.

**Interpretace.** Dotaz zahrnul 14 094 betonovaných kusů a našel 0 záporných čekání. Medián vyšel 0 minut na všech linkách. Na L06 však průměr činil 2,91 min a maximum 87 min.

**Netrivialita.** Uvolnění k betonáži závisí na dvou nezávislých kontrolách. Úspěch může přijít až po opravě.

**Mezní případy.** Chybějící fázi nebo betonáž nelze započíst. Nula je platné okamžité navázání. Čekání může zahrnovat dobu mimo směnu.

### Dotaz 06

**Zadání.** Kde vznikají vady a jak často se vyskytují podle typu výrobku, fáze a závažnosti?
**Účel.** Rozlišit zatížení kontrol a počet jednotlivých vad při srovnání kvality.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$lookup: {
            from: "inspections", localField: "_id", foreignField: "product_id",
            pipeline: [{$project: {_id: 0, inspection_type: 1, defects: 1}}],
            as: "inspection",
        }},
        {$unwind: "$inspection"},
        {$project: {
            _id: 0, productId: "$_id", productType: "$product_type",
            inspectionType: "$inspection.inspection_type", defects: "$inspection.defects",
            defectCount: {$size: "$inspection.defects"},
        }},
        {$setWindowFields: {
            partitionBy: {productType: "$productType", inspectionType: "$inspectionType"},
            output: {eligibleInspections: {$count: {}, window: {documents: ["unbounded", "unbounded"]}}},
        }},
        {$facet: {
            groups: [
                {$group: {
                    _id: {productType: "$productType", inspectionType: "$inspectionType"},
                    eligibleInspections: {$sum: 1},
                    defectiveInspections: {$sum: {$cond: [{$gt: ["$defectCount", 0]}, 1, 0]}},
                    individualDefects: {$sum: "$defectCount"},
                    affected: {$addToSet: {$cond: [{$gt: ["$defectCount", 0]}, "$productId", null]}},
                }},
                {$project: {
                    _id: 0, productType: "$_id.productType", inspectionType: "$_id.inspectionType",
                    eligibleInspections: 1, defectiveInspections: 1, individualDefects: 1,
                    affectedProducts: {$size: {$setDifference: ["$affected", [null]]}},
                    defectiveInspectionPct: {$multiply: [100, {$divide: ["$defectiveInspections", "$eligibleInspections"]}]},
                }},
                {$sort: {productType: 1, inspectionType: 1}},
            ],
            defectDetails: [
                {$unwind: "$defects"},
                {$group: {
                    _id: {productType: "$productType", inspectionType: "$inspectionType", code: "$defects.code", severity: "$defects.severity"},
                    defects: {$sum: 1}, eligibleInspections: {$first: "$eligibleInspections"},
                }},
                {$project: {
                    _id: 0, productType: "$_id.productType", inspectionType: "$_id.inspectionType",
                    code: "$_id.code", severity: "$_id.severity", defects: 1,
                    defectsPer100Inspections: {$multiply: [100, {$divide: ["$defects", "$eligibleInspections"]}]},
                }},
                {$sort: {productType: 1, inspectionType: 1, defects: -1, code: 1, severity: 1}},
            ],
            severityTotals: [
                {$unwind: "$defects"},
                {$group: {_id: "$defects.severity", defects: {$sum: 1}}},
                {$project: {_id: 0, severity: "$_id", defects: 1}},
                {$sort: {severity: 1}},
            ],
            overall: [
                {$group: {
                    _id: null, eligibleInspections: {$sum: 1},
                    defectiveInspections: {$sum: {$cond: [{$gt: ["$defectCount", 0]}, 1, 0]}},
                    individualDefects: {$sum: "$defectCount"},
                    affected: {$addToSet: {$cond: [{$gt: ["$defectCount", 0]}, "$productId", null]}},
                }},
                {$project: {_id: 0, eligibleInspections: 1, defectiveInspections: 1, individualDefects: 1,
                    affectedProducts: {$size: {$setDifference: ["$affected", [null]]}}}},
            ],
        }},
    ]).toArray();
    print(EJSON.stringify({query: 6, rows}, {relaxed: true}));
}
```

**Výstup.** Jeden dokument se souhrnem, 18 skupinami typ–fáze, 264 kombinacemi kódu a závažnosti a třemi úrovněmi závažnosti. Níže je výřez.

```json
{
  "overall": {
    "eligibleInspections": 44613,
    "defectiveInspections": 2456,
    "individualDefects": 3080,
    "affectedProducts": 2248
  },
  "group": {
    "eligibleInspections": 1393,
    "defectiveInspections": 180,
    "individualDefects": 227,
    "productType": "STAIR",
    "inspectionType": "FORMWORK_INSPECTION",
    "affectedProducts": 175,
    "defectiveInspectionPct": 12.921751615218952
  },
  "severityTotals": [
    {
      "defects": 135,
      "severity": "CRITICAL"
    },
    {
      "defects": 544,
      "severity": "MAJOR"
    },
    {
      "defects": 2401,
      "severity": "MINOR"
    }
  ]
}
```

**Vysvětlení.** `$lookup` a první `$unwind` připojí ke kusu jeho kontroly. `$size` spočítá vady v jedné kontrole a `$setWindowFields` přidá počet všech kontrol dané skupiny ještě před rozbalením vad. `$facet` spustí samostatné větve. Větve `groups` a `overall` počítají kontroly a přes `$addToSet` s `$setDifference` různé dotčené kusy. Větev `defectDetails` rozbalí vady a seskupí kódy a závažnosti. `$first` zachová původní jmenovatel pro přepočet na 100 kontrol. `severityTotals` sečte vady podle závažnosti.

**Interpretace.** 44 613 kontrol obsahovalo 2 456 kontrol s vadou, 3 080 jednotlivých vad a 2 248 dotčených kusů. Nejvyšší pozorovaný podíl vadných kontrol mělo bednění schodišť, 180 z 1 393 kontrol neboli 12,92 %. Kritických vad bylo 135.

**Netrivialita.** Větve udržují různé jednotky pozorování. Jedna kontrola může vytvořit více řádků vad, ale jen jeden řádek kontroly.

**Mezní případy.** Dílec může mít vady v několika fázích. Součet skupinových počtů dotčených kusů proto může být vyšší než globální počet. Metrika vad na 100 kontrol může přesáhnout 100.

### Dotaz 07

**Zadání.** Jaká je úspěšnost napoprvé u jednotlivých typů výrobků a kontrol?
**Účel.** Oddělit kvalitu prvního průchodu od výsledků dosažených po opravě.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$lookup: {
            from: "inspections", localField: "_id", foreignField: "product_id",
            pipeline: [{$match: {attempt: 1}}, {$project: {_id: 0, inspection_type: 1, result: 1}}],
            as: "firstInspections",
        }},
        {$unwind: "$firstInspections"},
        {$group: {
            _id: {productType: "$product_type", inspectionType: "$firstInspections.inspection_type"},
            firstInspections: {$sum: 1},
            passed: {$sum: {$cond: [{$eq: ["$firstInspections.result", "PASSED"]}, 1, 0]}},
            failed: {$sum: {$cond: [{$eq: ["$firstInspections.result", "FAILED"]}, 1, 0]}},
            rejected: {$sum: {$cond: [{$eq: ["$firstInspections.result", "REJECTED"]}, 1, 0]}},
        }},
        {$project: {
            _id: 0, productType: "$_id.productType", inspectionType: "$_id.inspectionType",
            firstInspections: 1, passed: 1, failed: 1, rejected: 1,
            firstPassYieldPct: {$multiply: [100, {$divide: ["$passed", "$firstInspections"]}]},
        }},
        {$sort: {productType: 1, inspectionType: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 7, rows}, {relaxed: true}));
}
```

**Výstup.** 18 řádků. Ukázka nejnižší a nejvyšší úspěšnosti.

```json
[
  {
    "firstInspections": 1213,
    "passed": 1038,
    "failed": 175,
    "rejected": 0,
    "productType": "STAIR",
    "inspectionType": "FORMWORK_INSPECTION",
    "firstPassYieldPct": 85.5729596042869
  },
  {
    "firstInspections": 1559,
    "passed": 1519,
    "failed": 40,
    "rejected": 0,
    "productType": "PARKING_SLAB",
    "inspectionType": "FORMWORK_INSPECTION",
    "firstPassYieldPct": 97.43425272610648
  }
]
```

**Vysvětlení.** V `$lookup` vybírá vnitřní `$match` jen `attempt: 1` pro daný výrobek. `$unwind` vytvoří jeden řádek na nalezenou první kontrolu. `$group` přes podmíněné součty `$cond` oddělí výsledky podle typu výrobku a fáze. `$project` vydělí úspěchy všemi prvními pokusy a `$sort` uspořádá skupiny.

**Interpretace.** Z 42 228 prvních pokusů uspělo 39 820. Bednění schodišť prošlo napoprvé v 85,57 % případů, bednění parkovacích desek v 97,43 %.

**Netrivialita.** Pořadí pokusu se posuzuje uvnitř typu kontroly. Agregace sleduje stejnou definici úspěchu i při různých počtech oprav.

**Mezní případy.** Kusy bez dosažené kontroly nevstupují do jmenovatele příslušné fáze. `REJECTED` patří spolu s `FAILED` mezi neúspěchy.

### Dotaz 08

**Zadání.** Kterým kódům vad lze přiřadit nejvíce člověkohodin oprav?
**Účel.** Rozdělit práci oprav mezi zaznamenané vady bez násobení práce u vícečetných nálezů.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const unitsPerPersonMillisecond = 840;
    const unitsPerPersonMinute = unitsPerPersonMillisecond * 60000;
    const rows = app.production_records.aggregate([
        {$match: {
            operation: {$in: ["FORMWORK_REPAIR", "REINFORCEMENT_REPAIR", "PRODUCT_REPAIR"]},
            finished_at: {$ne: null},
        }},
        {$lookup: {
            from: "inspections", localField: "product_id", foreignField: "product_id",
            let: {triggerId: "$triggered_by_inspection_id"},
            pipeline: [
                {$match: {$expr: {$eq: ["$_id", "$$triggerId"]}}},
                {$project: {_id: 0, inspection_type: 1, defects: 1}},
            ],
            as: "trigger",
        }},
        {$match: {trigger: {$size: 1}}},
        {$unwind: "$trigger"},
        {$set: {
            defectCount: {$size: "$trigger.defects"},
            repairLaborMs: {$multiply: [{$toDecimal: {$subtract: ["$finished_at", "$started_at"]}}, {$size: "$workers"}]},
        }},
        {$match: {defectCount: {$gt: 0}}},
        {$facet: {
            byCode: [
                {$set: {allocatedUnits: {$divide: [
                    {$multiply: ["$repairLaborMs", unitsPerPersonMillisecond]}, "$defectCount",
                ]}}},
                {$unwind: "$trigger.defects"},
                {$group: {
                    _id: {code: "$trigger.defects.code", inspectionType: "$trigger.inspection_type"}, repairs: {$sum: 1},
                    allocatedUnits: {$sum: "$allocatedUnits"},
                }},
                {$sort: {"_id.code": 1, "_id.inspectionType": 1}},
                {$group: {
                    _id: "$_id.code", repairs: {$sum: "$repairs"}, allocatedUnits: {$sum: "$allocatedUnits"},
                    byInspectionType: {$push: {
                        inspectionType: "$_id.inspectionType", repairs: "$repairs", allocatedUnits: "$allocatedUnits",
                    }},
                }},
                {$project: {
                    _id: 0, defectCode: "$_id", repairs: 1, allocatedUnits: 1, byInspectionType: 1,
                    allocatedLaborHours: {$divide: ["$allocatedUnits", unitsPerPersonMinute * 60]},
                    averageAllocatedLaborHours: {$divide: ["$allocatedUnits", {$multiply: [unitsPerPersonMinute * 60, "$repairs"]}]},
                }},
                {$sort: {allocatedUnits: -1, defectCode: 1}},
            ],
            overall: [
                {$group: {
                    _id: null, repairs: {$sum: 1}, laborMsBeforeAllocation: {$sum: "$repairLaborMs"},
                    unsupportedDefectCounts: {$sum: {$cond: [
                        {$ne: [{$mod: [unitsPerPersonMillisecond, "$defectCount"]}, 0]}, 1, 0,
                    ]}},
                }},
                {$project: {_id: 0, repairs: 1, unsupportedDefectCounts: 1,
                    laborMinutesBeforeAllocation: {$divide: ["$laborMsBeforeAllocation", 60000]}}},
            ],
        }},
        {$set: {
            allocationUnitsPerPersonMinute: unitsPerPersonMinute,
            allocatedLaborMinutesTotal: {$divide: [{$sum: "$byCode.allocatedUnits"}, unitsPerPersonMinute]},
        }},
    ]).toArray();
    print(EJSON.stringify({query: 8, rows}, {relaxed: true}));
}
```

**Výstup.** Jeden dokument se souhrnem a 12 kódy vad, u každého i s rozpadem podle fáze. Níže je výřez.

```json
{
  "overall": {
    "repairs": 2385,
    "unsupportedDefectCounts": 0,
    "laborMinutesBeforeAllocation": {
      "$numberDecimal": "127749"
    }
  },
  "allocatedLaborMinutesTotal": {
    "$numberDecimal": "127749"
  },
  "byCode": {
    "repairs": 602,
    "allocatedUnits": {
      "$numberDecimal": "1237891200000"
    },
    "byInspectionType": [
      {
        "inspectionType": "FINAL_INSPECTION",
        "repairs": 111,
        "allocatedUnits": {
          "$numberDecimal": "326230800000"
        }
      },
      {
        "inspectionType": "FORMWORK_INSPECTION",
        "repairs": 198,
        "allocatedUnits": {
          "$numberDecimal": "335042400000"
        }
      },
      {
        "inspectionType": "REINFORCEMENT_INSPECTION",
        "repairs": 293,
        "allocatedUnits": {
          "$numberDecimal": "576618000000"
        }
      }
    ],
    "defectCode": "INCORRECT_POSITION",
    "allocatedLaborHours": {
      "$numberDecimal": "409.3555555555555555555555555555556"
    },
    "averageAllocatedLaborHours": {
      "$numberDecimal": "0.6799926172019195275009228497600591"
    }
  }
}
```

**Vysvětlení.** `$match` vybírá dokončené opravy. `$lookup` se rovností `product_id` a podmínkou `$expr` na `_id` připojí ke kontrole, která opravu vyvolala. `$size` zjistí počet vad před rozbalením a `$multiply` vynásobí milisekundy počtem pracovníků. `$facet` oddělí kontrolní součet od přidělení. Před `$unwind` se práce rozdělí rovným dílem v jednotkách 1/840 člověkomilisekundy. Číslo 840 je společný násobek 1–8, což pokrývá modelové množství různých kódů v jedné kontrole. Dvě `$group` sečtou fáze a poté kódy. `$project` převede celé jednotky na člověkohodiny a spočítá průměr na relevantní opravu.

**Interpretace.** Z 2 385 oprav bylo přiděleno přesně 127 749 člověkominut. Nejvíce práce připadlo kódu `INCORRECT_POSITION`, 409,36 člověkohodiny u 602 oprav.

**Netrivialita.** Rozdělení práce ještě před rozbalením zachová její součet. Přesné jednotky se sečtou před převodem na zlomkové hodiny.

**Mezní případy.** Rovné rozdělení odhaduje práci, která nebyla měřena po jednotlivých vadách. Chybějící či prázdná vyvolávající kontrola se nezahrne. `unsupportedDefectCounts` kontroluje, zda zvolená jednotka pokrývá velikosti polí. V tomto běhu vyšla 0.

### Dotaz 09

**Zadání.** Jak se mění týdenní podíl neúspěšných kontrol a jeho čtyřtýdenní průměr?
**Účel.** Srovnat fáze kontroly ve stejné časové mřížce a najít výkyvy.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const zone = "Europe/Prague";
    const snapshotStart = new Date("2024-12-31T23:00:00Z");
    const snapshotEnd = new Date("2025-12-31T23:00:00Z");
    const types = ["FORMWORK_INSPECTION", "REINFORCEMENT_INSPECTION", "FINAL_INSPECTION"];
    const rows = app.inspections.aggregate([
        {$match: {inspected_at: {$gte: snapshotStart, $lt: snapshotEnd}}},
        {$facet: {observed: [
            {$group: {
                _id: {inspectionType: "$inspection_type", week: {$dateTrunc: {
                    date: "$inspected_at", unit: "week", startOfWeek: "monday", timezone: zone,
                }}},
                inspections: {$sum: 1},
                unsuccessful: {$sum: {$cond: [{$in: ["$result", ["FAILED", "REJECTED"]]}, 1, 0]}},
            }},
        ]}},
        {$set: {
            firstWeek: {$dateTrunc: {date: snapshotStart, unit: "week", startOfWeek: "monday", timezone: zone}},
            lastInstant: {$dateSubtract: {startDate: snapshotEnd, unit: "millisecond", amount: 1}},
            inspectionType: types,
        }},
        {$set: {weekNumber: {$range: [0, {$add: [1, {$dateDiff: {
            startDate: "$firstWeek", endDate: "$lastInstant", unit: "week", startOfWeek: "monday", timezone: zone,
        }}]}]}}},
        {$unwind: "$weekNumber"},
        {$unwind: "$inspectionType"},
        {$set: {week: {$dateAdd: {startDate: "$firstWeek", unit: "week", amount: "$weekNumber", timezone: zone}}}},
        {$set: {
            observed: {$first: {$filter: {input: "$observed", cond: {$and: [
                {$eq: ["$$this._id.week", "$week"]}, {$eq: ["$$this._id.inspectionType", "$inspectionType"]},
            ]}}}},
            partialCalendarWeek: {$or: [
                {$lt: ["$week", snapshotStart]},
                {$gt: [{$dateAdd: {startDate: "$week", unit: "week", amount: 1, timezone: zone}}, snapshotEnd]},
            ]},
        }},
        {$set: {
            inspections: {$ifNull: ["$observed.inspections", 0]},
            unsuccessful: {$ifNull: ["$observed.unsuccessful", 0]},
        }},
        {$set: {weeklyFailurePct: {$cond: [
            {$gt: ["$inspections", 0]}, {$multiply: [100, {$divide: ["$unsuccessful", "$inspections"]}]}, null,
        ]}}},
        {$setWindowFields: {
            partitionBy: "$inspectionType", sortBy: {week: 1},
            output: {
                fourWeekAvgPct: {$avg: "$weeklyFailurePct", window: {documents: [-3, 0]}},
                windowWeeks: {$count: {}, window: {documents: [-3, 0]}},
                observedWeeks: {$sum: {$cond: [{$gt: ["$inspections", 0]}, 1, 0]}, window: {documents: [-3, 0]}},
            },
        }},
        {$project: {
            _id: 0, inspectionType: 1, weekStart: {$dateToString: {date: "$week", format: "%Y-%m-%d", timezone: zone}},
            inspections: 1, unsuccessful: 1, weeklyFailurePct: 1, fourWeekAvgPct: 1,
            windowWeeks: 1, observedWeeks: 1, partialCalendarWeek: 1,
        }},
        {$sort: {weekStart: 1, inspectionType: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 9, rows}, {relaxed: true}));
}
```

**Výstup.** 159 řádků za 53 místních kalendářních týdnů a tři fáze. Ukázka prvního týdne, nejvyššího výkyvu a posledního týdne.

```json
[
  {
    "inspectionType": "FINAL_INSPECTION",
    "partialCalendarWeek": true,
    "inspections": 114,
    "unsuccessful": 6,
    "weeklyFailurePct": 5.263157894736842,
    "fourWeekAvgPct": 5.263157894736842,
    "windowWeeks": 1,
    "observedWeeks": 1,
    "weekStart": "2024-12-30"
  },
  {
    "inspectionType": "REINFORCEMENT_INSPECTION",
    "partialCalendarWeek": false,
    "inspections": 301,
    "unsuccessful": 31,
    "weeklyFailurePct": 10.299003322259136,
    "fourWeekAvgPct": 8.452005761530076,
    "windowWeeks": 4,
    "observedWeeks": 4,
    "weekStart": "2025-06-30"
  },
  {
    "inspectionType": "FINAL_INSPECTION",
    "partialCalendarWeek": true,
    "inspections": 172,
    "unsuccessful": 10,
    "weeklyFailurePct": 5.813953488372093,
    "fourWeekAvgPct": 4.904730748257911,
    "windowWeeks": 4,
    "observedWeeks": 4,
    "weekStart": "2025-12-29"
  }
]
```

**Vysvětlení.** `$dateTrunc` přiřadí události k pondělí v `Europe/Prague`. `$group` sečte výsledky a `$facet` uchová pozorované kombinace v poli. `$dateDiff`, `$range`, `$unwind` a `$dateAdd` sestaví spojitou mřížku všech týdnů a fází. `$filter`, `$first` a `$ifNull` k ní připojí skutečné počty a doplní nuly. `$setWindowFields` s dokumentovým oknem `[-3, 0]` počítá nevážený průměr týdenních procent a vykazuje délku i počet pozorovaných týdnů. `$dateToString` a `$sort` vrátí chronologický místní přehled. [MongoDB – týdenní hranice](https://www.mongodb.com/docs/manual/reference/operator/aggregation/datetrunc/), [MongoDB – okenní agregace](https://www.mongodb.com/docs/manual/reference/operator/aggregation/setwindowfields/).

**Interpretace.** 44 613 kontrol obsahovalo 2 456 neúspěchů. Kontrola výztuže v týdnu od 30. 6. měla 31 neúspěchů z 301 kontrol, tedy 10,30 %, proti čtyřtýdennímu průměru 8,45 %. První a poslední týden jsou na hranici snímku označené.

**Netrivialita.** Čtyři sousední řádky reprezentují čtyři místní kalendářní týdny i při přechodu letního času nebo chybějícím týdnu.

**Mezní případy.** Týden bez kontrol má `null` a `$avg` ho vynechá. Každý týden s podílem má stejnou váhu bez ohledu na počet kontrol. Na začátku série je okno kratší a poslední kalendářní týden je částečný.

### Dotaz 10

**Zadání.** Jak souvisí počet dokončených oprav s odchylkou od plánu dokončení?
**Účel.** Srovnat zahrnuté skupiny včetně výroby bez oprav a oddělit zpoždění od předstihu.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$match: {status: "COMPLETED"}},
        {$lookup: {
            from: "production_records", localField: "_id", foreignField: "product_id",
            pipeline: [
                {$match: {operation: {$in: ["FORMWORK_REPAIR", "REINFORCEMENT_REPAIR", "PRODUCT_REPAIR"]}, finished_at: {$ne: null}}},
                {$count: "count"},
            ],
            as: "repairs",
        }},
        {$set: {
            repairCount: {$ifNull: [{$first: "$repairs.count"}, 0]},
            delayMs: {$subtract: ["$completed_at", "$schedule.planned_finish"]},
        }},
        {$set: {delayHours: {$divide: ["$delayMs", 3600000]}}},
        {$group: {
            _id: {productType: "$product_type", repairs: "$repairCount"}, products: {$sum: 1},
            averageDelayHours: {$avg: "$delayHours"},
            medianDelayHours: {$median: {input: "$delayHours", method: "approximate"}},
            delayed: {$sum: {$cond: [{$gt: ["$delayMs", 0]}, 1, 0]}},
            early: {$sum: {$cond: [{$lt: ["$delayMs", 0]}, 1, 0]}},
            onTime: {$sum: {$cond: [{$eq: ["$delayMs", 0]}, 1, 0]}},
        }},
        {$project: {
            _id: 0, productType: "$_id.productType", repairs: "$_id.repairs", products: 1,
            averageDelayHours: 1, medianDelayHours: 1, delayed: 1, early: 1, onTime: 1,
            delayedPct: {$multiply: [100, {$divide: ["$delayed", "$products"]}]},
        }},
        {$sort: {productType: 1, repairs: 1}},
    ]).toArray();
    print(EJSON.stringify({query: 10, rows}, {relaxed: true}));
}
```

**Výstup.** 21 řádků. Ukázka schodišť bez opravy a se třemi opravami.

```json
[
  {
    "products": 827,
    "averageDelayHours": 0.015074566706972988,
    "medianDelayHours": -0.03333333333333333,
    "delayed": 413,
    "early": 414,
    "onTime": 0,
    "productType": "STAIR",
    "repairs": 0,
    "delayedPct": 49.93954050785974
  },
  {
    "products": 3,
    "averageDelayHours": 3.783333333333333,
    "medianDelayHours": 5.5,
    "delayed": 2,
    "early": 1,
    "onTime": 0,
    "productType": "STAIR",
    "repairs": 3,
    "delayedPct": 66.66666666666666
  }
]
```

**Vysvětlení.** `$match` vybere dokončené výrobky. `$lookup` a `$count` určí počet dokončených oprav každého kusu. `$first` a `$ifNull` doplní nulu i kusům bez opravy. `$subtract` měří podepsanou odchylku v milisekundách. `$group` podle typu a počtu oprav klasifikuje předstih, zpoždění i přesný termín z nezkrácené hodnoty a počítá průměr a odhad mediánu v hodinách. `$project` přidá procento zpoždění a `$sort` uspořádá skupiny.

**Interpretace.** Z 13 969 kusů bylo 6 783 po termínu, 7 169 před termínem a 17 přesně v termínu. Schodiště bez oprav měla 49,94 % zpožděných. U tří oprav vyšly dvě zpožděná schodiště ze tří, takže odhad 66,67 % má malý vzorek.

**Netrivialita.** Je třeba zachovat nulové opravy, spojit plán se skutečností a odlišit předstih od zpoždění i při rozdílu kratším než hodina.

**Mezní případy.** Vyřazené a rozpracované kusy jsou mimo kohortu. Rozdíly mezi skupinami popisují souvislost a neposkytují důkaz příčiny.

### Dotaz 11

**Zadání.** Které zakázky mají nejvyšší podíl vyřazených kusů v ukončené výrobě?
**Účel.** Určit deset zakázek k bližšímu rozboru a ukázat vedle míry i hmotnost vyřazených kusů.

**Příkaz.**

```javascript
{
    const app = db.getSiblingDB("precast_quality");
    const rows = app.products.aggregate([
        {$group: {
            _id: "$order.id", plannedProducts: {$sum: 1},
            terminalProducts: {$sum: {$cond: [{$in: ["$status", ["COMPLETED", "REJECTED"]]}, 1, 0]}},
            rejectedProducts: {$sum: {$cond: [{$eq: ["$status", "REJECTED"]}, 1, 0]}},
            rejectedWeightKg: {$sum: {$cond: [{$eq: ["$status", "REJECTED"]}, {$toDecimal: "$weight_kg"}, 0]}},
        }},
        {$facet: {
            topOrders: [
                {$match: {terminalProducts: {$gt: 0}}},
                {$set: {rejectionPct: {$multiply: [100, {$divide: ["$rejectedProducts", "$terminalProducts"]}]}}},
                {$sort: {rejectionPct: -1, rejectedWeightKg: -1, _id: 1}},
                {$limit: 10},
                {$project: {_id: 0, orderId: "$_id", plannedProducts: 1, terminalProducts: 1,
                    rejectedProducts: 1, rejectionPct: 1, rejectedWeightKg: 1}},
            ],
            overall: [
                {$group: {
                    _id: null, orders: {$sum: 1}, terminalProducts: {$sum: "$terminalProducts"},
                    rejectedProducts: {$sum: "$rejectedProducts"}, rejectedWeightKg: {$sum: "$rejectedWeightKg"},
                    ordersWithRejection: {$sum: {$cond: [{$gt: ["$rejectedProducts", 0]}, 1, 0]}},
                }},
                {$project: {_id: 0, orders: 1, terminalProducts: 1, rejectedProducts: 1, rejectedWeightKg: 1, ordersWithRejection: 1}},
            ],
        }},
    ]).toArray();
    print(EJSON.stringify({query: 11, rows}, {relaxed: true}));
}
```

**Výstup.** Jeden dokument s 10 zakázkami a souhrnem všech 150 zakázek. Níže jsou první dvě a celkový souhrn.

```json
{
  "overall": {
    "orders": 150,
    "terminalProducts": 14040,
    "rejectedProducts": 71,
    "rejectedWeightKg": {
      "$numberDecimal": "293284.30000000000"
    },
    "ordersWithRejection": 59
  },
  "topOrders": [
    {
      "plannedProducts": 94,
      "terminalProducts": 94,
      "rejectedProducts": 4,
      "rejectedWeightKg": {
        "$numberDecimal": "18161.60000000000"
      },
      "rejectionPct": 4.25531914893617,
      "orderId": "O2025-0097"
    },
    {
      "plannedProducts": 94,
      "terminalProducts": 94,
      "rejectedProducts": 3,
      "rejectedWeightKg": {
        "$numberDecimal": "12610.20000000000"
      },
      "rejectionPct": 3.1914893617021276,
      "orderId": "O2025-0132"
    }
  ]
}
```

**Vysvětlení.** `$group` spojuje kusy podle zakázky. Podmíněné součty odliší plánované, ukončené a vyřazené kusy a přidají hmotnost vyřazených v Decimal128. `$facet` oddělí úplnou kontrolní větev od žebříčku. V žebříčku `$match` vybere zakázky s kladným jmenovatelem, `$set` spočítá procento, `$sort` řadí podle míry, hmotnosti a ID a `$limit` ponechá deset zakázek.

**Interpretace.** Nejvyšší míru měla `O2025-0097`, a to 4 z 94 kusů (4,26 %) a 18 161,6 kg vyřazeného materiálu. V celém souboru evidence zahrnuje 71 vyřazených kusů v 59 zakázkách o hmotnosti 293 284,3 kg.

**Netrivialita.** Jeden stupeň počítá několik podmíněných metrik na zakázku a dvě následné větve řeší odlišnou granularitu výstupu.

**Mezní případy.** Základem procenta je `COMPLETED + REJECTED`. Malá zakázka může mít vysoký podíl při malém absolutním dopadu, proto výstup uvádí počet i hmotnost.

### Dotaz 12

**Zadání.** Jak změní složený index plán a práci při výběru červencových finálních kontrol?
**Účel.** Oddělit lokální efekt indexu od směrování mezi shardy a ověřit stejný výsledek obou variant.

**Příkaz.**

```javascript
async function runIndexExperiment() {
    const app = db.getSiblingDB("precast_quality");
    const collection = app.inspections;
    const indexName = "idx_inspections_type_date";
    const indexKey = {inspection_type: 1, inspected_at: -1};
    const filter = {
        inspection_type: "FINAL_INSPECTION",
        inspected_at: {$gte: new Date("2025-06-30T22:00:00Z"), $lt: new Date("2025-07-31T22:00:00Z")},
    };
    const projection = {_id: 1, product_id: 1, inspection_type: 1, inspected_at: 1, result: 1};
    const sort = {inspected_at: -1};
    const read = () => collection.find(filter, projection).sort(sort);
    async function indexState() {
        return (await collection.getIndexes()).sort((a, b) => a.name.localeCompare(b.name));
    }
    const beforeIndexes = await indexState();
    if (beforeIndexes.some(index => index.name === indexName
        || EJSON.stringify(index.key) === EJSON.stringify(indexKey))) {
        throw new Error("Pokus vyžaduje izolovaný projekt bez existujícího experimentálního indexu.");
    }

    function planShape(plan, details) {
        if (plan === null || typeof plan !== "object") {
            return;
        }
        if (plan.stage) {
            details.stages.add(plan.stage);
        }
        if (plan.indexName) {
            details.indexes.add(plan.indexName);
        }
        Object.values(plan).forEach(child => planShape(child, details));
    }

    async function measure() {
        const measurements = [];
        for (let run = 1; run <= 5; run += 1) {
            const result = await read().explain("executionStats");
            const stats = result.executionStats;
            const winningPlan = result.queryPlanner.winningPlan;
            const shardPlans = winningPlan.shards ?? winningPlan.queryPlan?.shards;
            const shardStats = stats.executionStages.shards;
            if (!shardPlans?.length || !shardStats?.length) {
                throw new Error("Výpis explain neobsahuje samostatné plány a měření shardů.");
            }
            const shards = shardPlans.map(shard => {
                const details = {stages: new Set(), indexes: new Set()};
                planShape(shard.winningPlan, details);
                const execution = shardStats.find(candidate => candidate.shardName === shard.shardName);
                if (!execution) {
                    throw new Error("Chybí běhové statistiky pro " + shard.shardName);
                }
                return {
                    shard: shard.shardName, stages: [...details.stages], indexes: [...details.indexes],
                    nReturned: execution.nReturned, docsExamined: execution.totalDocsExamined,
                    keysExamined: execution.totalKeysExamined, executionTimeMillis: execution.executionTimeMillis ?? null,
                    executionTimeMillisEstimate: execution.executionStages?.executionTimeMillisEstimate ?? null,
                };
            }).sort((a, b) => a.shard.localeCompare(b.shard));
            measurements.push({
                run, nReturned: stats.nReturned, totalDocsExamined: stats.totalDocsExamined,
                totalKeysExamined: stats.totalKeysExamined, executionTimeMillis: stats.executionTimeMillis,
                routerStage: stats.executionStages.stage, targetedShards: shards.length, shards, winningPlan,
            });
        }
        return {measurements, medianExecutionTimeMillis: measurements.map(row => Number(row.executionTimeMillis)).sort((a, b) => a - b)[2]};
    }

    function comparableRows(rows) {
        return EJSON.stringify([...rows].sort((a, b) => Number(a._id) - Number(b._id)), {relaxed: false});
    }

    const baselineRows = await read().toArray();
    const baseline = await measure();
    let indexed;
    let installed = false;
    try {
        await collection.createIndex(indexKey, {name: indexName});
        installed = true;
        const indexedRows = await read().toArray();
        indexed = await measure();
        if (!baselineRows.length || comparableRows(baselineRows) !== comparableRows(indexedRows)
            || [...baseline.measurements, ...indexed.measurements].some(row => Number(row.nReturned) !== baselineRows.length)) {
            throw new Error("Varianty vrátily odlišné výsledky nebo počty záznamů.");
        }
    } finally {
        if (installed) {
            const current = (await indexState()).find(index => index.name === indexName);
            if (!current || EJSON.stringify(current.key) !== EJSON.stringify(indexKey)) {
                throw new Error("Experimentální index byl mezitím změněn.");
            }
            await collection.dropIndex(indexName);
        }
    }

    const afterIndexes = await indexState();
    if (EJSON.stringify(beforeIndexes) !== EJSON.stringify(afterIndexes)) {
        throw new Error("Stav indexů po pokusu se liší od výchozího stavu.");
    }
    print(EJSON.stringify({
        query: 12, resultCount: baselineRows.length, identicalResults: true,
        restoredIndexes: afterIndexes.map(index => index.name), sample: baselineRows.slice(0, 3),
        baseline, indexed,
    }, {relaxed: true}));
}
runIndexExperiment();
```

**Výstup.** Jeden protokol, 1 305 shodných nalezených dokumentů a pět měření v každé variantě. Níže je první měření po shardech a ukázkový dokument.

```json
{
  "resultCount": 1305,
  "identicalResults": true,
  "restoredIndexes": [
    "_id_",
    "idx_inspections_product_hashed",
    "idx_inspections_product_type_attempt"
  ],
  "sample": [
    {
      "_id": 25814,
      "product_id": 8154,
      "inspected_at": {
        "$date": "2025-07-31T15:30:00Z"
      },
      "inspection_type": "FINAL_INSPECTION",
      "result": "PASSED"
    }
  ],
  "baseline": {
    "routerStage": "SHARD_MERGE_SORT",
    "targetedShards": 3,
    "totalDocsExamined": 44613,
    "totalKeysExamined": 0,
    "shards": [
      {
        "shard": "shard01",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT",
          "SHARDING_FILTER",
          "COLLSCAN"
        ],
        "indexes": [],
        "nReturned": 428,
        "docsExamined": 15033,
        "keysExamined": 0,
        "executionTimeMillis": 4,
        "executionTimeMillisEstimate": 0
      },
      {
        "shard": "shard02",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT",
          "SHARDING_FILTER",
          "COLLSCAN"
        ],
        "indexes": [],
        "nReturned": 429,
        "docsExamined": 14489,
        "keysExamined": 0,
        "executionTimeMillis": 4,
        "executionTimeMillisEstimate": 0
      },
      {
        "shard": "shard03",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT",
          "SHARDING_FILTER",
          "COLLSCAN"
        ],
        "indexes": [],
        "nReturned": 448,
        "docsExamined": 15091,
        "keysExamined": 0,
        "executionTimeMillis": 4,
        "executionTimeMillisEstimate": 0
      }
    ]
  },
  "indexed": {
    "routerStage": "SHARD_MERGE_SORT",
    "targetedShards": 3,
    "totalDocsExamined": 1305,
    "totalKeysExamined": 1305,
    "shards": [
      {
        "shard": "shard01",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT_KEY_GENERATOR",
          "SHARDING_FILTER",
          "FETCH",
          "IXSCAN"
        ],
        "indexes": [
          "idx_inspections_type_date"
        ],
        "nReturned": 428,
        "docsExamined": 428,
        "keysExamined": 428,
        "executionTimeMillis": 1,
        "executionTimeMillisEstimate": 0
      },
      {
        "shard": "shard02",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT_KEY_GENERATOR",
          "SHARDING_FILTER",
          "FETCH",
          "IXSCAN"
        ],
        "indexes": [
          "idx_inspections_type_date"
        ],
        "nReturned": 429,
        "docsExamined": 429,
        "keysExamined": 429,
        "executionTimeMillis": 1,
        "executionTimeMillisEstimate": 1
      },
      {
        "shard": "shard03",
        "stages": [
          "PROJECTION_DEFAULT",
          "SORT_KEY_GENERATOR",
          "SHARDING_FILTER",
          "FETCH",
          "IXSCAN"
        ],
        "indexes": [
          "idx_inspections_type_date"
        ],
        "nReturned": 448,
        "docsExamined": 448,
        "keysExamined": 448,
        "executionTimeMillis": 1,
        "executionTimeMillisEstimate": 0
      }
    ]
  }
}
```

**Vysvětlení.** `find` omezuje typ a datum v polouzavřeném intervalu, stejná projekce a sestupné řazení platí v obou variantách. `explain("executionStats")` vykoná vítězný plán a vrátí skutečné počty dokumentů, klíčů a čas. `createIndex` řadí podle přesného typu a pak sestupně podle data. Bez indexu shardy provádějí `COLLSCAN` a lokální blokující `SORT`. S indexem použijí `IXSCAN` a `FETCH`. `SORT_KEY_GENERATOR` vytváří klíč pro sloučení, lokální `SORT` odpadl. `SHARD_MERGE_SORT` slučuje tři lokálně uspořádané proudy v obou variantách. Pokus porovná obsah podle `_id` kvůli shodným časům, v `finally` odstraní jen vlastní index a ověří úplný stav indexů. [MongoDB – výstup explain](https://www.mongodb.com/docs/manual/reference/explain-results/).

**Interpretace.** Časy bez indexu byly **5, 5, 4, 4, 5 ms** (medián 5 ms), s indexem **1, 2, 2, 2, 1 ms** (medián 2 ms). Každý běh vrátil 1 305 dokumentů. Běh bez indexu prohlédl 44 613 dokumentů a 0 klíčů, s indexem 1 305 dokumentů a 1 305 klíčů. Obě varianty oslovily všechny tři shardy, protože filtr neobsahuje jejich klíč `product_id`.

**Netrivialita.** Kontrolovaný pokus mění jedinou indexovou podmínku a porovnává serverové plány a měření na všech shardech při totožném dotazu.

**Mezní případy.** Jedno načtení výsledků před každou sérií zahřeje cache a slouží ke kontrole shody. Milisekundy z `explain` popisují jeden lokální test a kolísají s cache a zátěží. `FETCH` zůstává, protože projekce obsahuje i pole mimo index. Pokus vyžaduje izolovaný projekt bez existujícího experimentálního indexu.

### Dotaz 13

**Zadání.** Jak rovnoměrně leží výrobky, výrobní záznamy a kontroly na třech shardech a kolik shardů skutečně oslovují dva odlišné filtry nad kontrolami?
**Účel.** Ověřit použitelnost hashovaných klíčů pro malý dataset a oddělit rozložení dokumentů, směrování a práci lokálního indexu.
**Příprava.** Spusťte z této složky v odděleném projektu podle [postupu v HOWTO](HOWTO.md#clusterové-experimenty-1315).

**Příkaz.**

```text
python scripts/run-cluster-experiments.py 13 --project precast-cluster-review
```

**Výstup.** Reprezentativní výstup příkazu z MongoDB 9.0.9, přepsaný z JSON do tabulek. V každé buňce je počet vlastněných dokumentů, jejich velikost v bajtech, podíl a odchylka od jedné třetiny v procentních bodech.

| Kolekce, skutečný klíč | Logicky | `shard01` | `shard02` | `shard03` |
| --- | ---: | --- | --- | --- |
| `products`, `{_id: "hashed"}` | 14 094 | 4 762 · 2 419 096 B · 33,79 % · +0,45 | 4 567 · 2 320 036 B · 32,40 % · −0,93 | 4 765 · 2 420 620 B · 33,81 % · +0,48 |
| `production_records`, `{product_id: "hashed"}` | 44 667 | 15 051 · 2 889 792 B · 33,70 % · +0,36 | 14 502 · 2 784 384 B · 32,47 % · −0,87 | 15 114 · 2 901 888 B · 33,84 % · +0,50 |
| `inspections`, `{product_id: "hashed"}` | 44 613 | 15 033 · 2 826 204 B · 33,70 % · +0,36 | 14 489 · 2 723 932 B · 32,48 % · −0,86 | 15 091 · 2 837 108 B · 33,83 % · +0,49 |

Ve všech třech kolekcích byly tři chunky, po jednom na shard. Polouzavřené intervaly hashů měly stejné hranice i vlastníky.

| Shard | Dolní mez včetně | Horní mez bez této hodnoty |
| --- | --- | --- |
| `shard03` | `MinKey` | −3074457345618258602 |
| `shard01` | −3074457345618258602 | 3074457345618258602 |
| `shard02` | 3074457345618258602 | `MaxKey` |

| Kolekce | Kardinalita | Maximální četnost | Vzorek | Monotónnost |
| --- | ---: | ---: | ---: | --- |
| `products` | 14 094 | 1 | 14 094 | `not monotonic`, korelace 0 |
| `production_records` | 14 094 | 6 | 44 667 | `not monotonic`, korelace 0 |
| `inspections` | 14 094 | 6 | 44 613 | `not monotonic`, korelace 0 |

| Filtr | Router, počet shardů | Vítězný plán na shardu | Index | Dokumentů / klíčů zkoumáno | Vráceno |
| --- | --- | --- | --- | ---: | ---: |
| `{product_id: 1}` | `SINGLE_SHARD`, 1 (`shard02`) | `FETCH → IXSCAN` | `idx_inspections_product_hashed` | 3 / 3 | 3 |
| `{inspection_type: "FINAL_INSPECTION"}` | `SHARD_MERGE`, 3 | `SHARDING_FILTER → COLLSCAN` na všech třech | žádný | 44 613 / 0 | 14 687 |

Úplná data včetně výpisů shellu, jednotlivých plánů, mezí v Extended JSON a výchozího read/write concern jsou v [Q13 JSON](results/mongodb-query-13.json).

**Vysvětlení.** `$shardedDataDistribution` v `admin` přes `mongos` rozlišuje vlastněná a osiřelá data. `countDocuments({})` přes router počítá logické dokumenty. Každý vlastněný dokument se započítává jednou, zatímco replikace ukládá další kopie na sekundárech stejného shardu. Osiřelý dokument je místní kopie bez aktuálního vlastnického rozsahu. Statistiky všech devíti dvojic shard a kolekce ukázaly 0 osiřelých dokumentů a 0 osiřelých bajtů. Uvedené bajty vyjadřují objem vlastněných nekomprimovaných dokumentů. `sh.status(true)` a katalog dávají vlastníky i hranice chunků, `getShardDistribution()` výpis distribuce každé kolekce. `analyzeShardKey` při `sampleRate: 1` měří kardinalitu, opakování a monotónnost. Vítězný plán a skutečné náklady obou filtrů získá `explain("executionStats")`. [MongoDB – distribuce](https://www.mongodb.com/docs/manual/reference/operator/aggregation/shardeddatadistribution/), [analýza klíče](https://www.mongodb.com/docs/manual/reference/command/analyzeshardkey/), [směrování](https://www.mongodb.com/docs/manual/core/distributed-queries/).

**Interpretace.** Odchylka od rovnoměrného rozdělení byla nejvýše 0,93 procentního bodu. Šest požadovaných počátečních chunků vedlo v ověřeném běhu inicializace a po importu ke třem skutečným chunkům. Dokumentace MongoDB uvádí odstranění volby `numInitialChunks` pro `shardCollection` od verze 8.0. Pro 9.0.9 bereme za rozhodující pozorování katalogu a přítomnost dat na všech třech shardech. Rovnost podle shard key umožní routeru vybrat jeden shard a lokální hashovaný index vyhledá příslušné záznamy. Filtr typu potřebuje všechny shardy a v tomto stavu nemá použitelný index. Lokální index na typu může zrychlit práci každého shardu, zatímco router dál osloví všechny tři. Tento rozdíl ilustruje také [Q12](README.md#dotaz-12). [Pozorování při importu](HOWTO.md#rozsahy-a-počty), [MongoDB – odstranění volby](https://www.mongodb.com/docs/manual/release-notes/8.0/#numinitialchunks-option-removed).

**Netrivialita.** Pokus porovnává vlastnická metadata, fyzické statistiky, charakteristiky klíče a skutečné plány ze stejné topologie.

**Mezní případy.** Vlastníci intervalů se mohou mezi projekty lišit. Podíly a plány popisují tuto datovou sadu a tyto dva predikáty s různou selektivitou.

### Dotaz 14

**Zadání.** Co uvidí klient při řádném zastavení aktuálního primáru shardu a jak se člen vrátí do replikační sady?
**Účel.** Změřit skutečný průběh volby a dostupnosti čtení i většinově potvrzovaných zápisů.
**Příprava.** [Vytvořte samostatný Compose projekt](HOWTO.md#clusterové-experimenty-1315).

**Příkaz.**

```text
python scripts/run-cluster-experiments.py 14 --project precast-cluster-review
```

**Výstup.** Běh 28. 12. 2026, časy UTC.

| Čas | Pozorování |
| --- | --- |
| 15:53:51.684 | `docker stop` pro ověřený primár `shard01-1:27018` |
| 15:53:51.779 / 15:53:51.803 | První úspěšné čtení / zápis zahájené po požadavku na zastavení |
| 15:53:53.006 | Poprvé pozorován nový primár `shard01-2:27018`, tj. 1 322 ms od požadavku |
| 15:53:53.197 / 15:53:53.220 | První úspěšné čtení / zápis zahájené po pozorování volby |
| 15:54:07.204–15:54:07.570 | První neúspěšná sonda, zápis vrátil `WriteConcernTimeout` (64), doba 365,529 ms |
| 15:54:07.703 | Konec prvního dalšího úspěšného zápisu, 499 ms od začátku sondy s timeoutem |
| 15:54:07.937 | Dokončení zastavení s kódem kontejneru 0 |
| 15:54:08.278 / 15:54:14.357 | Požadavek na start / potvrzený návrat zdravé sady |

Ve sledovaném okně uspělo 107 ze 107 čtení a 106 ze 107 zápisů obdrželo potvrzení. V celém běhu bylo po obnově nalezeno všech 198 zápisů, včetně jednoho s neznámým výsledkem pro klienta. Původní primár se vrátil jako `SECONDARY`. Sada měla jeden primár a dva sekundáry se vzorkovaným zpožděním 0 ms podle `optimeDate`. Počty aplikačních dokumentů zůstaly 14 094 / 44 667 / 44 613. [Q14 JSON s časovými značkami, stavy a ID](results/mongodb-query-14.json).

**Vysvětlení.** Přímé `replSetGetStatus` a `hello` zjišťují stavy členů a aktuální primár. Sonda před zastavením ověří hashovanou hodnotu `route: 2` plánem `SINGLE_SHARD` pro `shard01`. Souběžné čtení a zápis přes `mongos` běží s rozestupem 125 ms po dokončení páru. Čtení sondy používá `primary` a `majority`, zápis `w: "majority"` a `j: true`. Limity v ms jsou 500 pro navázání spojení, 700 pro výběr serveru, 1 400 pro socket, 650 pro `maxTimeMS` a 350 pro potvrzení zápisu. Automatické opakování čtení i zápisu klientem je vypnuté. Skript v `finally` provede obnovu uvedeného kontejneru a připravenost zjistí z opakovaných stavových sond. [MongoDB – volba primáru](https://www.mongodb.com/docs/manual/core/replica-set-elections/), [řádné ukončení](https://www.mongodb.com/docs/manual/reference/command/shutdown/), [Docker stop](https://docs.docker.com/reference/cli/docker/container/stop/).

**Interpretace.** Interval 1,322 s začíná požadavkem na zastavení a končí prvním pozorováním nového primáru. Zahrnuje i časování stavových sond. Klient už před tímto pozorováním zaznamenal úspěšné čtení i potvrzený zápis. Timeout potvrzení nastal až po pozorování nového primáru a jeho dokument byl po obnově přítomen. Žádný potvrzený zápis při kontrole nechyběl. Hodnota 499 ms pokrývá dobu od zahájení jedné sondy s timeoutem do dokončení nejbližšího dalšího úspěšného zápisu. Všechny čtecí sondy uspěly, takže z tohoto intervalu nelze vyvodit úplnou nedostupnost databáze.

**Netrivialita.** Nezávislé časové řady klienta, Dockeru a replikační sady umožňují rozlišit volbu, ukončování kontejneru a požadavek bez potvrzení.

**Mezní případy.** Krátký výpadek mezi sondami mohl uniknout. Řádné zastavení jednoho uzlu ponechalo většinu. Chování při havárii hostitele nebo skutečném rozdělení sítě z tohoto pokusu nevyvozujeme.

### Dotaz 15

**Zadání.** Jak se liší latence a potvrzování stejných zápisů s `w: 1` a `w: "majority"` ve zdravém clusteru a během stejné volby primáru?
**Účel.** Změřit náklady většinového potvrzení a ověřit, které jednotlivé zápisy jsou po obnově skutečně dostupné.
**Příprava.** [Vytvořte samostatný Compose projekt](HOWTO.md#clusterové-experimenty-1315).

**Příkaz.**

```text
python scripts/run-cluster-experiments.py 15 --project precast-cluster-review
```

**Výstup.** Běh 28. 12. 2026. Latence v ms se počítá z potvrzených zápisů. P95 je 95. percentil podle pořadí `ceil(0,95 × n)`. Okno výpadku zahrnuje kompletní páry zahájené mezi požadavky na zastavení a opětovné spuštění.

| Fáze | `w` | Pokusy / potvrzeno / přítomno | Chyby / neznámé / timeouty | Min. | Max. | Průměr | Medián | P95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Zdravý cluster | `1` | 200 / 200 / 200 | 0 / 0 / 0 | 3,446 | 59,229 | 9,376 | 7,968 | 17,296 |
| Zdravý cluster | `"majority"` | 200 / 200 / 200 | 0 / 0 / 0 | 4,361 | 55,119 | 10,002 | 9,177 | 15,522 |
| Řízený výpadek | `1` | 104 / 104 / 104 | 0 / 0 / 0 | 4,807 | 132,360 | 21,430 | 17,318 | 40,435 |
| Řízený výpadek | `"majority"` | 104 / 104 / 104 | 0 / 0 / 0 | 6,026 | 133,603 | 27,760 | 24,539 | 51,266 |

Zastavení `shard01-2:27018` bylo vyžádáno v 15:55:30.308 UTC, `shard01-1:27018` byl poprvé pozorován jako primár v 15:55:31.461 UTC. Zastavení skončilo v 15:55:46.331 UTC s kódem 0. Start byl vyžádán v 15:55:46.699 UTC a zdravá tříčlenná sada byla potvrzena v 15:55:52.841 UTC. Ve všech fázích bylo nalezeno všech 816 zaznamenaných diagnostických zápisů včetně zahřívacích. [Q15 JSON s nastaveními, časy a ověřením ID](results/mongodb-query-15.json).

**Vysvětlení.** Každý zápis vkládá jeden dokument se stejně dlouhým identifikátorem, 128bajtovou hodnotou a stejným `route: 2`. `explain` ověřuje `SINGLE_SHARD` na `shard01`. Varianty sdílejí připojení přes `mongos` s poolem dvou spojení, režim `j: true`, limity 500 / 700 / 1 400 / 650 / 350 ms a vypnuté automatické opakování stejně jako Q14. Ve zdravé fázi po deseti zahřívacích párech, které se do měření nezahrnují, se pořadí variant střídá a po páru se čeká 5 ms. Během výpadku varianty běží souběžně v témže páru, s rozestupem 125 ms po páru. Trvání každého vkladu měří `process.hrtime.bigint()`. Po obnově se ID ověřují přes primár s `local` i `majority`. [MongoDB – write concern](https://www.mongodb.com/docs/manual/reference/write-concern/).

**Interpretace.** Varianta `w: "majority"` měla vyšší medián v obou fázích. Ve zdravé fázi měla zároveň nižší P95 než `w: 1`, v časovém okně výpadku vyšší. Z časových značek `start` v uložených událostech vychází, že obě operace v 97 ze 104 kompletních párů (93,2692 %) začaly až po prvním pozorování nového primáru v 15:55:31.461 UTC. V sedmi párech začaly obě operace dříve. Okno proto popisuje především zápisy při dostupném novém primáru, zatímco původní člen se ještě ukončoval nebo zůstával mimo provoz. Měření neurčuje příčinu rozdílu P95 ani dostupnost variant v době bez primáru. Obě varianty v měřeném okně potvrdily všechny pokusy a po obnově nechyběl žádný potvrzený dokument. `w: 1` stále potřebuje zapisovatelný primár. Potvrzený zápis se může vrátit, pokud jeho změna ještě nedosáhla většiny. Timeout potvrzení znamená neznámý výsledek, jak dokládá samostatný běh v Q14.

**Netrivialita.** Pokus měří stovky samostatných potvrzení, porovnává varianty ve stejné volbě primáru a odděleně ověřuje fyzický výsledek podle ID.

**Mezní případy.** Latence, počet vzorků v přechodové fázi a výsledek jednotlivé sondy závisí na zátěži hostitele a časování. Absolutní latence mezi fázemi ovlivňuje též rozdílná intenzita a souběh.

<!-- END MONGODB QUERIES -->

## Závěr

Syntetická data mají dokumentované schéma, nezávislou analýzu a automatický import. Výsledky lze využít k hledání čekání před betonáží, porovnání produktivity linek a vyčíslení zátěže oprav podle vad. Indexový pokus ukázal rozdíl mezi účinností lokálního indexu a směrováním přes shardy. Zkouška obnovy doložila zachování dat po výměně kontejnerů. Časy odezvy a dostupnost popisují lokální testovací topologii s jedním routerem. Pro zobecnění na skutečný provoz by bylo potřeba ověřit zátěž na reálných datech a chování na oddělených hostitelích. Otevřený je cílový test na fyzickém 16GB počítači a ověření proveditelnosti Compass Web. [Běhové zkoušky](HOWTO.md#výsledky-běhových-zkoušek).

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
- V aplikační etapě jsem využila Codex při návrhu schémat, vytváření indexů, importu a ověření distribuce na MongoDB 9.0.9. Běhová zkouška vrátila u prvního volání `analyzeShardKey` z aplikační databáze chybu `Unauthorized`. Codex přesunul příkaz do databáze `admin` a zopakoval ho se stejnou omezenou rolí. Zkouška předběžného rozdělení doložila tři chunky na kolekci i při požadavku na šest. Počet vlastníků a hranice se proto ověřují z katalogu.
- Codex jsem využila při implementaci dotazů 1–12, jejich spuštění přes `mongos`, nezávislé kontrole v Pythonu a dokumentaci. Při kontrole dotazu 8 se projevila odchylka způsobená dělením práce na třetiny v Decimal128. Codex přešel na celočíselné jednotky před závěrečným převodem na hodiny. První běh dotazu 12 v `mongosh` selhal kvůli rozsahu pomocné funkce. Codex uzavřel měření do jedné asynchronní funkce a ověřil celý pokus včetně obnovení původních indexů.
- Codex jsem využila při implementaci a provedení clusterových experimentů 13–15, kontrole evidence a zpracování CAP a PACELC. Při čtení distribuce v `mongosh` vznikla chyba v řetězení volitelných vlastností. Codex zavedl výslovnou kontrolu přítomnosti statistik před jejich čtením. První výpadkové sondy navíc zachytily timeout jako vyhozenou chybu. Codex doplnil jeho rozpoznávání mezi timeouty potvrzení a oba pokusy zopakoval.

- Při závěrečné revizi jsem využila Codex k porovnání dokumentace se zadáním, k ověření dat po znovuvytvoření kontejnerů a k nezávislému přepočtu metrik z uložených sond. Interpretace byla zpřesněna podle časových značek. Interval 499 ms popisuje jediný timeout a následující úspěšný zápis. Pro srovnání potvrzení byla navíc dopočítána část párů zahájených po prvním pozorování nového primáru.
- Při závěrečném auditu obou částí jsem využila Codex k ověření vstupních otisků a spuštění z Git archivu. První sběr časů selhal při zpracování výstupu Dockeru. Čas čistého startu MongoDB jsem proto doložila časovými značkami vytvoření kontejnerů a ukončení importu.

## Zdroje a nástroje

- [Abadi – PACELC](https://www.cs.umd.edu/~abadi/papers/abadi-pacelc.pdf)
- [Apache Cassandra – modelování podle dotazů](https://cassandra.apache.org/doc/stable/cassandra/developing/data-modeling/intro.html)
- [Codex – OpenAI](https://openai.com/codex/)
- [Docker – Compose down](https://docs.docker.com/reference/cli/docker/compose/down/)
- [Docker – oficiální manifest obrazu MongoDB](https://github.com/docker-library/official-images/blob/master/library/mongo)
- [Docker – omezení prostředků kontejnerů](https://docs.docker.com/engine/containers/resource_constraints/)
- [Docker – pořadí startu služeb](https://docs.docker.com/compose/how-tos/startup-order/)
- [Docker – řádné zastavení kontejneru](https://docs.docker.com/reference/cli/docker/container/stop/)
- [Docker – stažení obrazů služeb](https://docs.docker.com/reference/cli/docker/compose/pull/)
- [Docker – volumes](https://docs.docker.com/engine/storage/volumes/)
- [Git – atributy souborů](https://git-scm.com/docs/gitattributes)
- [Git – export Git stromu](https://git-scm.com/docs/git-archive)
- [ChatGPT – OpenAI](https://chatgpt.com/)
- [IPython](https://ipython.org/)
- [Jupyter – nbconvert](https://nbconvert.readthedocs.io/)
- [Matplotlib](https://matplotlib.org/)
- [MongoDB – agregační medián](https://www.mongodb.com/docs/manual/reference/operator/aggregation/median/)
- [MongoDB – agregační spojení](https://www.mongodb.com/docs/manual/reference/operator/aggregation/lookup/)
- [MongoDB – analýza shard key](https://www.mongodb.com/docs/manual/reference/command/analyzeshardkey/)
- [MongoDB – distribuce dat](https://www.mongodb.com/docs/manual/reference/operator/aggregation/shardeddatadistribution/)
- [MongoDB – Extended JSON](https://www.mongodb.com/docs/manual/reference/mongodb-extended-json/)
- [MongoDB – kalendářní agregace](https://www.mongodb.com/docs/manual/reference/operator/aggregation/datetrunc/)
- [MongoDB – lineárizovatelné čtení](https://www.mongodb.com/docs/manual/reference/read-concern-linearizable/)
- [MongoDB – nasazení shardovaného clusteru](https://www.mongodb.com/docs/manual/tutorial/deploy-shard-cluster/)
- [MongoDB – nasazení shardovaného clusteru s keyfile](https://www.mongodb.com/docs/manual/tutorial/deploy-sharded-cluster-with-keyfile-access-control/)
- [MongoDB – odstranění volby numInitialChunks](https://www.mongodb.com/docs/manual/release-notes/8.0/#numinitialchunks-option-removed)
- [MongoDB – okenní agregace](https://www.mongodb.com/docs/manual/reference/operator/aggregation/setwindowfields/)
- [MongoDB – oplog replikační sady](https://www.mongodb.com/docs/manual/core/replica-set-oplog/)
- [MongoDB – potvrzení zápisu](https://www.mongodb.com/docs/manual/reference/write-concern/)
- [MongoDB – poznámky k vydání 9.0](https://www.mongodb.com/docs/manual/release-notes/9.0/)
- [MongoDB – řádné ukončení uzlu](https://www.mongodb.com/docs/manual/reference/command/shutdown/)
- [MongoDB – směrování v clusteru](https://www.mongodb.com/docs/manual/core/distributed-queries/)
- [MongoDB – validace JSON Schema](https://www.mongodb.com/docs/manual/core/schema-validation/specify-json-schema/)
- [MongoDB – většinové čtení](https://www.mongodb.com/docs/manual/reference/read-concern-majority/)
- [MongoDB – volba člena ke čtení](https://www.mongodb.com/docs/manual/core/read-preference/)
- [MongoDB – volba primáru](https://www.mongodb.com/docs/manual/core/replica-set-elections/)
- [MongoDB – výchozí read a write concern](https://www.mongodb.com/docs/manual/reference/command/getdefaultrwconcern/)
- [MongoDB – výstup explain](https://www.mongodb.com/docs/manual/reference/explain-results/)
- [MongoDB – WiredTiger a paměť](https://www.mongodb.com/docs/manual/core/wiredtiger/)
- [MongoDB – žurnál a obnova](https://www.mongodb.com/docs/manual/core/journaling/)
- [mongosh – MongoDB Shell](https://www.mongodb.com/docs/mongodb-shell/)
- [Node.js](https://nodejs.org/en)
- [NumPy](https://numpy.org/)
- [OCI Distribution Specification](https://github.com/opencontainers/distribution-spec/blob/main/spec.md)
- [pandas](https://pandas.pydata.org/)
- [PowerShell – Microsoft](https://learn.microsoft.com/en-us/powershell/)
- [Python – zoneinfo](https://docs.python.org/3/library/zoneinfo.html)
- [Redis – vyhledávání a agregace](https://redis.io/docs/latest/develop/interact/search-and-query/query/)
- [tzdata – databáze časových zón](https://pypi.org/project/tzdata/2026.2/)
- [Zadání semestrální práce v kurzu](https://kurzy.uhk.cz/mod/page/view.php?id=391355)

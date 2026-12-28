# Architektura a nasazení MongoDB

První část semestrální práce sleduje výrobu a kvalitu prefabrikovaných betonových prvků. Zabezpečený cluster obsluhuje tři aplikační kolekce v databázi `precast_quality`. Po registraci shardů připraví služba `data-init` jejich schémata, indexy, rozdělení a import.

**Stav ověření.** Běhové zkoušky používají MongoDB 9.0.9 v oddělených projektech Docker Compose na Windows s Rancher Desktop a WSL 2. Fyzický host měl 31,7 GiB a Docker Engine přibližně 15,5 GiB. Samostatný test na fyzickém 16GB počítači zůstává otevřený. [Výsledky zkoušek](../1%20-%20NoSQL%20technologie/HOWTO.md#výsledky-běhových-zkoušek), [Zadání v kurzu](https://kurzy.uhk.cz/mod/page/view.php?id=391355), [AGENTS.md](../1%20-%20NoSQL%20technologie/AGENTS.md), [Požadavky](requirements.md).

## 1. Obraz a topologie

Export aktuální topologie je vložený přímo v README první části. Po úpravě editovatelného zdroje lze SVG znovu vytvořit příkazem `node docs/diagrams/mongodb-topology.mjs` z kořene repozitáře. [README první části](../1%20-%20NoSQL%20technologie/README.md#schéma-a-popis-architektury), [zdroj schématu](diagrams/mongodb-topology.mjs).

Na základě rozhodnutí pro řadu MongoDB 9.0 používají všechny služby `mongo:9.0.9-resolute` připnutý v `.env.example`. Oficiální seznam Docker obrazů potvrzuje tento linuxový tag pro `amd64`. Poznámky k MongoDB uvádějí i opravu 9.0.10, kterou ověřený seznam oficiálních obrazů zatím neobsahuje. Tabulka zadání k 1. 10. 2026 uvádí původní řadu 8.3. Compass Web je plánovaná volba po ověření základního clusteru. [Docker Official Images – manifest tagů](https://github.com/docker-library/official-images/blob/master/library/mongo), [Docker Hub – linux/amd64 tagy](https://hub.docker.com/r/amd64/mongo/tags), [MongoDB 9.0 – poznámky k vydání](https://www.mongodb.com/docs/manual/release-notes/9.0/).

```mermaid
flowchart LR
    subgraph Net["Interní síť mongo"]
        R["mongos :27017"]
        C["csrs · cfg-1, cfg-2, cfg-3"]
        S1["shard01 · členové 1–3"]
        S2["shard02 · členové 1–3"]
        S3["shard03 · členové 1–3"]
        A["data-init"]
        X["check · check-analysis · check-validation"]
    end
    K[("mongo-keyfile")]
    V[("12 samostatných datových volumes")]
    D[("NDJSON pouze ke čtení")]
    D --> A
    A --> R
    X --> R
    X -.-> C
    X -.-> S1
    X -.-> S2
    X -.-> S3
    R -->|metadata, 27019| C
    R -->|data, 27018| S1
    R --> S2
    R --> S3
    C --- V
    S1 --- V
    S2 --- V
    S3 --- V
    K -.-> R
    K -.-> C
    K -.-> S1
    K -.-> S2
    K -.-> S3
```

| Služby | Počet | Úloha a port |
| --- | ---: | --- |
| `cfg-1`, `cfg-2`, `cfg-3` | 3 | Dedikovaná sada `csrs` pro metadata a clusterové uživatele, TCP 27019 |
| `shard01-1`, `shard01-2`, `shard01-3` | 3 | Datová replikační sada `shard01`, TCP 27018 |
| `shard02-1`, `shard02-2`, `shard02-3` | 3 | Datová replikační sada `shard02`, TCP 27018 |
| `shard03-1`, `shard03-2`, `shard03-3` | 3 | Datová replikační sada `shard03`, TCP 27018 |
| `mongos` | 1 | Router pro klienty, TCP 27017 |
| `key-init` | 1 | Ověření nebo vytvoření jednoho společného keyfile, bez sítě |
| `init-csrs` | 1 | Parametrizovaná inicializace `csrs` v prostoru `cfg-1` |
| `init-shard01`, `init-shard02`, `init-shard03` | 3 | Stejný inicializátor pro shardy, jejich lokální účty a konečné priority |
| `init-cluster` | 1 | Přes loopback routeru zakládá globálního správce, registruje shardy a zakládá další účty |
| `data-init` | 1 | Přes router ověřuje soubory, vytváří a kontroluje strukturu a importuje data |
| `check`, `check-analysis`, `check-validation` | 3 | Samostatná diagnostika clusteru a dat, analytika shard key a zkouška schémat |

Služby komunikují na jedné projektové bridge síti `mongo` s `internal: true`. DNS jména služeb jsou adresami uzlů v konfiguraci čtyř sad. Členové mají ID 0, 1, 2, po jednom hlasu a v konečném stavu prioritu 1. Všichni nesou data. `mongos` používá `csrs/cfg-1:27019,cfg-2:27019,cfg-3:27019` při výchozích portech. Compose nepoužívá `container_name` ani mapování portů na hostitele. Ovládání probíhá přes kontejnerový `mongosh`. Jeden hostitel a jeden router umožňují demonstrovat failover člena, výpadek hostitele nebo routeru dočasně přeruší klientský přístup. [MongoDB – topologie](https://www.mongodb.com/docs/manual/tutorial/deploy-shard-cluster/), [Docker – sítě v Compose](https://docs.docker.com/compose/how-tos/networking/).

Každý člen má vlastní zapisovatelný named volume `<služba>-data` v `/data/configdb` nebo `/data/db`. Data, oplog a metadata sad zůstávají při obnovení služby. Třináct procesů čte `mongo-keyfile` z `/run/mongo-key`. Pouze `key-init` smí tento volume zapisovat a pro zjištění ztraceného klíče vidí datové volumes jen pro čtení. Nevyužité výchozí datové cesty obrazu mají dočasné `tmpfs`. Skripty připojuje Compose relativně a jen pro čtení. Shell skripty běží přes `bash` a nevyžadují spustitelný bit z hostitele. [Docker – volumes](https://docs.docker.com/engine/storage/volumes/), [Docker – WSL 2](https://docs.docker.com/desktop/features/wsl/).

## 2. Inicializace a zdravotní kontroly

```mermaid
sequenceDiagram
    participant D as Compose
    participant K as key-init
    participant M as 12 procesů mongod
    participant I as 4 inicializátory sad
    participant R as mongos
    participant C as init-cluster
    participant A as data-init
    participant X as check
    D->>K: Připrav nebo ověř klíč
    K-->>D: Exit 0
    D->>M: Start s autentizací od prvního spuštění
    M-->>D: Proces odpovídá na lokální ping
    D->>I: Start po healthy všech členů dané sady
    I->>M: Inicializace a ověření topologie
    I->>M: Na shardech lokální účty a poté konečné priority
    I-->>D: Všechny sady připravené
    D->>R: Start se známou csrs a klíčem
    R-->>D: Proces odpovídá na lokální ping
    D->>C: Start po healthy routeru
    C->>R: První správce, registrace shardů, další účty
    C-->>D: Ověření registru a účtů, exit 0
    D->>A: Start po úspěšném init-cluster
    A->>R: Ověření souborů a katalogu, příprava kolekcí a shardů
    A->>R: Dávkový upsert a kontrola výsledného obsahu
    A-->>D: Exit 0 po ověření tří kolekcí
    opt Ruční diagnostika v kontejneru
        D->>X: docker compose run --rm check
        X->>R: Topologie, autorizace a distribuce aplikace
        X->>M: Stav všech členů a replikace
    end
```

1. `key-init` ověří či vytvoří klíč. Všech 12 `mongod` čeká přes `service_completed_successfully`.
2. Healthcheck každého `mongod` používá neautentizovaný `ping` na loopback s `directConnection=true`, tedy kontrolu procesu před vytvořením sady. Interval je 20 sekund, timeout 8 sekund, `start_period` 30 sekund a až 12 pokusů. Inicializátory čekají na `service_healthy` tří členů a přes `hello` zvlášť ověřují členství, volbu primáru a oba sekundáry.
3. Po dokončení čtyř inicializátorů a klíče se spustí `mongos`. Jeho healthcheck používá lokální `ping` bez účtu. Po `service_healthy` spustí Compose `init-cluster`, který ověří odpověď `hello` typu `isdbgrid` a po autentizaci ověří registr shardů.
4. `data-init` čeká na úspěšný `init-cluster`. NDJSON připojuje z `MONGO_DATA_DIR` do `/application-data` pouze ke čtení. Přes router ověří katalog a provede import. Limit jednorázové služby určuje `MONGO_DATA_INIT_TIMEOUT_SECONDS` (výchozí hodnota 900 s).
5. Tři diagnostické služby patří do profilu `tools` a čekají na úspěšný `data-init`. Pro samostatnou kontrolu infrastruktury stávajícího projektu slouží `docker compose run --rm --no-deps -e MONGO_CHECK_INFRA_ONLY=1 check`.

Lokální ping sondy nezávisí na uživateli, kterého má teprve vytvořit inicializace. Inicializační skripty čekají podle zjištěného stavu, s výchozími 150 sekundami na fázi a 600 sekundami na celý proces. Přechodné chyby a neznámý výsledek zápisu vedou k dalšímu čtení stavu. [MongoDB – ping](https://www.mongodb.com/docs/manual/reference/command/ping/), [Docker – pořadí startu](https://docs.docker.com/compose/how-tos/startup-order/).

## 3. Autentizace, idempotence a obnova

`key-init` generuje ve svém Linux kontejneru 756 náhodných bajtů z `/dev/urandom`, tedy 1 008 znaků Base64. Klíč nastaví na vlastníka `mongodb:mongodb` z obrazu a režim `0400`. Zpřístupní až úplný soubor pomocí pevného odkazu v témže volume. Existující klíč pouze ověří a zachová. Pokud chybí a kterýkoli datový volume obsahuje existující stav, proces vyžaduje obnovení klíče a skončí chybou. Členové používají `--keyFile` od prvního startu. Interní autentizace klíčem zapíná i řízení přístupu uživatelů. Přenos dat je v místní demonstrační síti bez TLS. [MongoDB – keyfile pro sharded cluster](https://www.mongodb.com/docs/manual/tutorial/deploy-sharded-cluster-with-keyfile-access-control/).

Pět databázových inicializátorů sdílí síťový prostor s příslušným členem nebo routerem přes `network_mode: service:…`. Výjimka MongoDB pro localhost platí pouze před založením prvního uživatele či role v daném rozsahu. Před `replSetInitiate` skript zjišťuje identitu ze všech členů a na loopbacku vyžaduje stav `NotYetInitialized`. Žádná chyba přihlášení sama neznamená prázdný cluster. U shardů skript před bootstrapem ověřuje i neautentizovaný lokální `replSetGetStatus` a primár. Na routeru je jedinou zápisovou operací bez autentizace pokus o vytvoření prvního uživatele, jehož povolení posuzuje server. Odmítnutí serverem zastaví inicializaci. [MongoDB – výjimka pro localhost](https://www.mongodb.com/docs/manual/core/localhost-exception/).

Shardy startují s dočasnými prioritami `1, 0, 0`. Člen 0 je při prvním vytvoření uživatele jediným kandidátem na primár. Po přidání `shard_setup` a `shard_monitor` se ověří uzavření výjimky pro localhost a provede se běžná autentizovaná rekonfigurace na `1, 1, 1`. Skript ověří potvrzení konfigurace a při dalším běhu zachytí již změněné priority i primár na jiném členu. Globální správce vznikne přes `mongos`, registrace používá `listShards` před každým možným `addShard`. Další účty skript zakládá pouze při absenci a ověřuje jejich funkční přihlášení a role. Uživatelská hesla ani role se při opakovaném spuštění nepřepisují. [MongoDB – priority](https://www.mongodb.com/docs/manual/reference/replica-configuration/), [potvrzení konfigurace](https://www.mongodb.com/docs/manual/reference/command/replsetgetconfig/).

| Účet | Rozsah a role v této etapě |
| --- | --- |
| `cluster_setup` | `userAdminAnyDatabase` pro založení uživatelů a role analytika. `clusterManager` pro registraci shardů, čtení katalogu a shardování. |
| `cluster_monitor` | Vestavěný `clusterMonitor` pro registr, stav CSRS a diagnostiku rozložení přes router. |
| `quality_writer` | `readWrite` v `precast_quality` pro vytvoření kolekcí, indexů a upsert. |
| `quality_reader` | `read` v `precast_quality` pro logické počty, schémata a indexy při kontrole. |
| `quality_analyst` | Vlastní role `quality_shard_analysis` uděluje `analyzeShardKey` a `find` pro každou ze tří kolekcí jednotlivě. Používá ji samostatný `check-analysis`. |
| `shard_setup` | Na každém shardu samostatně `userAdmin` na `admin` a `clusterManager` pro lokální účty a změnu priorit. |
| `shard_monitor` | Na každém shardu samostatně `clusterMonitor` pro stav a konfiguraci sady. |

Účty jsou založeny v autentizační databázi `admin` s mechanismem `SCRAM-SHA-256`. Uživatelská jména jsou jednoznačné identifikátory. Zkušební hesla jsou ve vzoru, pro práci se načítají z lokálního `.env`. Skripty nesdělují hesla v argumentech ani ve výstupech a při chybě uvádějí fázi a kód. Běhová kontrola ověřuje oprávnění samostatně pro infrastrukturu, správu aplikačních dat a analýzu shard key. [MongoDB – vestavěné role](https://www.mongodb.com/docs/manual/reference/built-in-roles/?deployment-type=self), [MongoDB – přímé příkazy na shardovaných uzlech](https://www.mongodb.com/docs/manual/reference/supported-shard-direct-commands/).

Databázové procesy mají `restart: unless-stopped`. Návrat člena za zachovaných volumes použije existující metadata, účty a klíč. Při ztrátě primáru mohou dva členové stejné sady zvolit nový primár. Runbook vyžaduje ověřit čistý start v samostatném Compose projektu, opakovaný start, restart se zachovanými volumes a obnovení po přerušení mezi založením lokálního uživatele a změnou priorit. [MongoDB – volby replikační sady](https://www.mongodb.com/docs/manual/core/replica-set-elections/).

## 4. Diagnostika a paměť

`check` ověří `mongos`, registr tří datových shardů a `hello` všech dvanácti členů. Pro každou sadu se monitor autentizuje k primáru, načte `replSetGetConfig` a `replSetGetStatus` a vypíše roli, stav a rozdíl `optimeDate` sekundáru proti primáru. Při selhání některé kontroly nástroj pokračuje dostupnou diagnostikou, pak vrátí nenulový kód. Pod účty čtenáře a zapisovatele ověřuje role a oprávnění přes `find` a `explain` aktualizace. `explain` ověří oprávnění příkazu bez provedení zápisu. Ověřuje i odmítnutí přístupu bez autentizace a odmítnutí nepovolených operací. [MongoDB – monitoring](https://www.mongodb.com/docs/manual/administration/monitoring/), [MongoDB – explain](https://www.mongodb.com/docs/manual/reference/command/explain/).

| Skupina | Počet | Limit služby | WiredTiger cache |
| --- | ---: | ---: | ---: |
| Datové `mongod` | 9 | 512 MiB | 0,30 GB |
| Konfigurační `mongod` | 3 | 448 MiB | 0,256 GB |
| `mongos` | 1 | 384 MiB | — |
| `key-init` | 1 | 96 MiB | — |
| Inicializátory sad | 4 | 192 MiB | — |
| `init-cluster` | 1 | 320 MiB | — |
| `data-init` | 1 | 384 MiB | — |
| `check`, `check-analysis`, `check-validation` | 3 | 256 MiB na službu | — |

Limity jsou **výchozí experimentální konfigurace**. V klidu je součet limitů kontejnerů 6 336 MiB, se službou `check` 6 592 MiB, při importu 6 720 MiB. Stejný limit činí součet při souběhu členů a čtyř inicializátorů sad. Limity nezahrnují režii Docker Engine, linuxové VM a hostitele. WiredTiger cache je zahrnuta v limitu příslušného kontejneru a data uchovávají datové volumes. [MongoDB – paměť, WiredTiger a platformy](https://www.mongodb.com/docs/manual/administration/production-notes/), [Docker – limity prostředků](https://docs.docker.com/engine/containers/resource_constraints/).

Při dřívějším ověření infrastruktury činil nejvyšší odečtený součet `docker compose stats` **2 221 MiB**. Jednorázový odečet v klidu po restartu ukázal **1 745 MiB** pro 13 služeb. Při čistém běhu aplikační vrstvy byl nejvyšší záznam služby `data-init` **233,5 MiB** ze 103 vzorků. Docker na této platformě hlásil nedostupný samostatný limit swapu. Test fyzického 16GB hostitele a měření paměti finálních agregací zůstávají otevřené. [Běhové ověření](../1%20-%20NoSQL%20technologie/HOWTO.md#běhové-ověření-aplikační-vrstvy).

## 5. Datový model a distribuce

Ověřené soubory `products`, `production_records` a `inspections` zachycují výrobky, výrobní operace a kontroly kvality. [Datový model a diagram vazeb](mongodb-data-model.md#kolekce-a-vazby), [plán dotazů](mongodb-query-plan.md).

| Kolekce | Shard key |
| --- | --- |
| `products` | `{ _id: "hashed" }` |
| `production_records` | `{ product_id: "hashed" }` |
| `inspections` | `{ product_id: "hashed" }` |

Notebook zjistil 14 094 různých ID pro každý z klíčů a nanejvýš šest záznamů na výrobek v navazujících kolekcích. Hash rozkládá přírůstky sekvenčních identifikátorů do více rozsahů. U rovnosti celého klíče router cílí příslušný shard. Operace nebo kontroly s totožným `product_id` jsou spolu v rámci jedné kolekce. Umístění odpovídajících rozsahů různých kolekcí na konkrétní shardy se řídí jejich samostatnými metadaty. Rozsahové shardování je alternativou pro výběry spojitých intervalů ID, ale u rostoucího klíče soustředí nové zápisy do posledního rozsahu. [MongoDB – hashované shardování](https://www.mongodb.com/docs/manual/core/hashed-sharding/), [MongoDB – volba shard key](https://www.mongodb.com/docs/manual/core/sharding-choose-a-shard-key/).

Kolekce se shardují prázdné s výslovně pojmenovanými hashovanými indexy. Inicializace před importem vyžaduje pokrytí všech tří shardů. MongoDB odstranila parametr `numInitialChunks` příkazu `shardCollection` od verze 7.2. Server vytvoří počáteční rozsahy prázdné hashované kolekce automaticky. Vstupy mají přibližně 9–11 MB, takže pro tento postup není rozhodující dosažení prahu 128 MB. Balancer zůstává v běžném režimu. Při dalším spuštění se ověřuje klíč a pokrytí stávajících rozsahů. [MongoDB – odstranění parametru](https://www.mongodb.com/docs/manual/release-notes/8.0/#numinitialchunks-option-removed).

Zapisovatel posílá přes `mongos` jednoznačně směrované upserty s potvrzením `majority`. Primární uzel cílové sady zapíše změny a repliky je přebírají z oplogu. Čtení podle rovnosti klíče může router směrovat cíleně, přehled bez klíče se skládá z odpovědí příslušných shardů. Diagnostika rozlišuje logický počet, vlastněné a osiřelé dokumenty na shardech a replikační zdraví členů. Součet počtů vlastněných dokumentů se porovná s logickým počtem bez násobení replikami. [MongoDB – dotazy a směrování](https://www.mongodb.com/docs/manual/core/distributed-queries/), [MongoDB – distribuce dat](https://www.mongodb.com/docs/manual/reference/operator/aggregation/shardeddatadistribution/).

## 6. Organizace kódu

```text
1 - NoSQL technologie/
├── .env.example
├── docker-compose.yml
└── scripts/
    ├── mongo.js
    ├── application.js
    ├── check.sh
    ├── init/
    │   ├── generate-keyfile.sh
    │   ├── init-replica-set.js
    │   ├── create-users.js
    │   ├── init-cluster.js
    │   ├── data-init.js
    │   └── data-source.js
    └── checks/
        ├── check-cluster.js
        ├── check-security.js
        ├── check-data.js
        ├── check-analysis.js
        └── check-validation.js
```

Shell je určen pro klíč a spuštění kontroly. Databázové operace obsluhuje JavaScript v `mongosh`. Jeden parametrizovaný inicializátor pokrývá čtyři replikační sady a společné definice v `application.js` používají jak import, tak diagnostika. [MongoDB – skripty v mongosh](https://www.mongodb.com/docs/mongodb-shell/write-scripts/).

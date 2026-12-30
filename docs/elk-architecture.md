# Infrastruktura Elastic Stacku

Lokální Compose projekt tvoří jeden Elasticsearch, jedna Kibana, jeden Logstash a jednorázové služby `preprocess`, `setup`, `plan`, `verify` a `dashboard-init`. Elastic Stack používá jednotný tag **9.6.0** z registru Elastic. Řada 9.6 byla aktuální při ověření 29. 12. 2026 a vyhovuje pravidlu aktuální minor verze řady 9 i minimu 9.2 ze zadání. `setup` a `dashboard-init` znovu používají obraz Kibany kvůli přiloženému Node.js. Zbývající jednorázové služby používají standardní knihovnu Pythonu 3.14.4. Tag s otiskem obrazu připíná i přibalenou databázi časových pásem. Projekt má vlastní síť a volumes nezávislé na první části. [Kompatibilita verzí Elastic](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/installing-elasticsearch), [Python – oficiální obraz](https://hub.docker.com/_/python).

```mermaid
flowchart LR
    Host["Prohlížeč a klient na hostiteli"]
    Raw["Šest původních CSV"]
    Export["Export dashboardu NDJSON"]
    Normalized[("normalized-data")]
    Pending[("pending-data")]
    subgraph ELK["Vlastní síť Compose"]
        Prep["preprocess · kontrola a spojení"]
        Plan["plan · kontrola před zápisem"]
        ES["Elasticsearch · jeden uzel"]
        Setup["setup · role, účty, šablony a indexy"]
        Kibana["Kibana"]
        LS["Logstash · sedm pipeline"]
        Verify["verify · ověření obsahu"]
        DashboardInit["dashboard-init · nastavení prostoru a kontrola objektů"]
        ES -->|"zdravý uzel"| Setup
        Setup -->|"úspěšné dokončení"| Plan
        Prep -->|"úspěšné dokončení"| Plan
        Plan -->|"úspěšné dokončení"| LS
        LS -->|"zdravé pipeline"| Verify
        Verify -->|"úspěšný import"| Kibana
        Kibana -->|"status available"| DashboardInit
        DashboardInit -. "Saved Objects API" .-> Kibana
        Kibana -->|"kibana_system"| ES
        LS -->|"pouze create"| ES
        Plan -->|"čtení uložených dat"| ES
        Verify -->|"čtení uložených dat"| ES
    end
    Raw -->|"jen pro čtení"| Prep
    Export -->|"jen pro čtení"| DashboardInit
    Prep --> Normalized
    Normalized --> Plan
    Plan --> Pending
    Pending --> LS
    Normalized --> Verify
    Host -->|"127.0.0.1:5601"| Kibana
    Host -->|"127.0.0.1:9200"| ES
    ES --- EV[("elasticsearch-data")]
    Kibana --- KV[("kibana-data")]
    LS --- LV[("logstash-data")]
    Verify --- VV[("verification-data")]
```

## Spuštění a připravenost

1. Obraz Elasticsearch při prázdném datovém volume použije `ELASTIC_PASSWORD` pro bootstrap. Healthcheck s účtem `elastic` čeká na autentizovaný stav clusteru `yellow` nebo lepší. Po obnově se stejnou konfigurací autentizace pokračuje s trvale uloženým heslem.
2. Služba `setup` startuje po `service_healthy`. Při prvním průchodu uloží heslo `elastic` do bezpečnostního indexu, připraví zbývající účty a roli. Při shodě krok přeskočí. Porovná existující indexy a šablony, nainstaluje chybějící šablony, simuluje jejich účinek a založí chybějící indexy. Nekompatibilní konfigurace zastaví setup se zachováním uložených dat.
3. `preprocess` může běžet souběžně se startem Elasticsearch. Publikuje sedm normalizovaných CSV a manifest s otisky. Při shodě otisku zachová existující soubor.
4. `plan` čeká na úspěch `setup` i `preprocess`. Porovná všechna uložená ID a jejich `_source` s očekávanými dokumenty. Pokud najde konfliktní obsah, zastaví automatický import. Po úspěchu zveřejní dávku pouze s chybějícími řádky. Logstash čeká na úspěšný plán. Jeho healthcheck vyžaduje zelený `/_health_report` a přítomnost všech sedmi pipeline.
5. `verify` čeká na zdravý Logstash a sleduje zpracování naplánovaných řádků. Po obnovení viditelnosti indexů samostatně porovná každý uložený dokument s normalizovanými daty a ověří účinné šablony, typy, součty a shardy. Zapíše JSON výsledek a po úspěchu odstraní dočasné CSV dané dávky. Kibana při startu čeká na úspěšné ověření. Její `/api/status` musí hlásit `available`. Čekání na výstup Logstashe má výchozí limit 900 s. Jednotlivé HTTP požadavky mají vlastní limit.
6. `dashboard-init` čeká na zdravou Kibanu a ověří, že projektový export obsahuje jeden dashboard, osm panelů Lens a dva datové pohledy se správnými odkazy. Založí vyhrazený prostor `energy-project`, nastaví v něm časové pásmo a porovná uložené objekty s NDJSON. Při shodě import přeskočí. Po případném importu ověří každou položku i převázání závislostí a vypíše skutečnou URL dashboardu. [Provozní návod](../2%20-%20Elastic%20Stack/results/HOWTO.md#automatické-nasazení).

Healthchecky jsou opakované sondy s intervalem 8 s, limitem jednotlivé sondy 6 s a postupně posuzovanými chybami po počáteční toleranci 60 s u Elasticsearch a 75 s u Kibany a Logstashe. Po toleranci může následovat až 20 neúspěšných sond. Připravenost potvrzuje odpověď služby. [Docker – pořadí při spuštění](https://docs.docker.com/compose/how-tos/startup-order/), [Kibana – stav](https://www.elastic.co/docs/api/kibana/operation/operation-get-status), [Logstash – stav](https://www.elastic.co/docs/api/doc/logstash/operation/operation-healthreport).

## Účty, síť a úložiště

| Účet | Použití |
| --- | --- |
| `elastic` | Bootstrap, konfigurace zabezpečení a indexů, kontrola obsahu, založení prostoru a správa jeho Saved Objects, lokální administrace |
| `kibana_system` | Servisní spojení Kibany s Elasticsearch |
| `energy_logstash` | Výstupní plugin Logstashe s vlastní rolí `energy_logstash_writer` |

Elasticsearch vyžaduje autentizaci a autorizaci. HTTP služby přístupné z hostitele jsou vázané na `127.0.0.1`. Logstash nepublikuje hostitelský port. Pro jeden uzel zadání ponechává HTTPS jako volbu. Pro lokální demonstraci používáme HTTP na loopbacku hostitele a uvnitř projektové bridge sítě. Přihlašovací údaje putují po HTTP bez síťového šifrování. Rozšíření přístupu mimo jeden počítač vyžaduje nové posouzení s TLS.

Přihlašovací údaje jsou v řádně ignorovaném `.env`. `.env.example` obsahuje zkušební hodnoty pro lokální demonstraci. Setup používá hlavičku Basic a strukturované JSON tělo. V logu uvádí stav operace či kód HTTP. Platné přihlašovací údaje k persistentnímu účtu `elastic` jsou předpokladem při opakovaném spuštění. Změnu jeho hesla je třeba provést s dosavadním správcovským přístupem v Elasticsearch a synchronizovat s `.env`.

| Volume | Cesta a obsah |
| --- | --- |
| `elasticsearch-data` | `/usr/share/elasticsearch/data`, data uzlu i bezpečnostní a další systémové indexy |
| `kibana-data` | `/usr/share/kibana/data`, místní identita Kibany. Saved objects ukládá Kibana do Elasticsearch. |
| `logstash-data` | `/usr/share/logstash/data`, identita Logstashe, sedm souborů sincedb, stopy dočtení a záznamy o odmítnutí |
| `normalized-data` | `/normalized`, sedm normalizovaných CSV a manifest s SHA-256. Plánovač a ověřovač mají pouze přístup ke čtení. |
| `pending-data` | `/pending`, identita aktuální dávky, plán a dočasné CSV. Logstash je čte a po závěrečném ověření jsou zpracované CSV odstraněny. |
| `verification-data` | `/verification`, aktuální `import-plan.json` a poslední `import-check.json` bez přihlašovacích údajů |

Konfigurace a skripty se připojují pouze pro čtení. Běžné zastavení nebo znovuvytvoření kontejnerů může použít stejná volumes. [Docker – named volumes](https://docs.docker.com/engine/storage/volumes/).

Jednorázová služba dashboardu používá stejné heslo správce z `.env` jako dosavadní setup, protože vytváří prostor a spravuje jeho objekty a pokročilá nastavení. Operace zápisu směřují do vyhrazeného prostoru, jehož popis při existenci služba ověřuje. Log uvádí stav, kódy HTTP a identifikátory objektů. Role Logstashe a způsob zápisu aplikačních dat se nemění.

## Nastavení času a opakování importu dashboardu

Kibana poskytuje vlastní objekt pokročilých nastavení typu `config`. Při prvním přístupu do prostoru jej vytvoří sama. Vyhledávací index může změnu ukázat s prodlevou, proto má inicializace desetisekundový limit pro opakování kontrol jeho viditelnosti přes exportní API. Služba zachová ostatní atributy objektu i migrační metadata a při změně ho uloží přes Saved Objects API. Zápis nastaví `dateFormat:tz` na `Europe/Berlin` pro prostor `energy-project`. Měsíční grafy proto používají německý občanský čas bez ohledu na pásmo prohlížeče. Klíče dokumentů zůstávají UTC. Původní meteorologické časové značky s pevným posunem UTC+1 se interpretují při předzpracování. [Elastic – pokročilá nastavení](https://www.elastic.co/docs/reference/kibana/advanced-settings), [Elastic – nastavení UI](https://www.elastic.co/docs/extend/kibana/tutorials/ui-settings), [datový model](elk-data-model.md).

Před opakováním služba načte obsah objektů z Kibany. Ke zdrojovým identifikátorům přiřadí skutečné cíle přes `originId` nebo shodné ID. Porovnává celé atributy a všechny reference po překladu na cílová ID. Tím rozezná chybějící objekt, změněný export i ruční odchylku. Pokud je třeba importovat, Kibana obdrží původní NDJSON a případně přepíše projektové objekty se stejnou identitou. Opětovný export ověří shodu včetně vazeb. SHA-256 je součástí logu pro identifikaci verze souboru. Podmínkou přeskočení je aktuální shoda uložených objektů. [Elastic – import](https://www.elastic.co/docs/api/kibana/operation/operation-post-saved-objects-import), [Elastic – export](https://www.elastic.co/docs/api/kibana/operation/operation-post-saved-objects-export), [Elastic – identita uložených objektů](https://www.elastic.co/docs/explore-analyze/find-and-organize/saved-objects).

## Oprávnění výstupu Logstashe

Role uděluje clusterové `monitor` pro zjištění verze, licence a kontrolu spojení. Indexové `create_doc` se vztahuje pouze na pět přesných jmen `energy-consumption`, `energy-generation`, `energy-weather`, `energy-weather-daily` a `energy-hourly`. V konfiguraci pluginu odpovídá tomuto oprávnění akce `create`. Monitoring zpřístupňuje čtení některých metadat clusteru včetně výpisu šablon. Správa šablon, ILM a data streams jsou vypnuté. Účet nemá právo číst dokumenty, přepisovat je ani provádět změny šablon. [Elastic – výstupní plugin](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch), [Elastic – oprávnění](https://www.elastic.co/docs/reference/elasticsearch/security-privileges).

| Parametr výstupu Logstash | Konfigurace a účinek |
| --- | --- |
| `template` | Cesta k odpovídajícímu souboru JSON v `/templates`. Plugin ji při vypnuté správě šablon nepoužije k instalaci. |
| `template_name` | Přesné jméno šablony a cílového indexu. Setup podle tohoto jména šablonu kontroluje. |
| `template_overwrite` | `false`. Při zapnuté správě by plugin existující šablonu stejného jména nepřepisoval. |
| `manage_template` | `false`. Za instalaci a kontrolu odpovídá jedině privilegovaný setup. |

## Opakování a obnova importu

Povinná idempotence ze společných požadavků znamená ověřit, zda inicializační akce již proběhla, a splněnou akci přeskočit. Projekt ověřuje obsah po jednotlivých dokumentech, doplňuje chybějící ID a nesoulad hlásí ke kontrole správcem. Podrobnost až na úroveň hodnot a report počtů zápisů jsou zvolené postupy projektu.

Každý vstup používá file plugin v režimu `read`, vlastní trvalý `sincedb` a `file_completed_action => "log"`. `start.sh` vytvoří adresář pro checkpointy a spustí Logstash. Dávka má jedinečné názvy souborů a zveřejní se najednou v `/pending/current`. Samotný checkpoint pouze sleduje čtení. Po přerušení zopakujte `docker compose up -d`, aby vznikl nový plán z aktuálního obsahu indexů a znovu se zpřístupnily jen skutečně chybějící řádky. U úplného projektu je dávka prázdná i po znovuvytvoření kontejnerů.

Deterministické ID a akce `create` chrání uložený obsah i při souběhu. Pokud mezi kontrolou a zápisem stejné ID vznikne, plugin zaznamená HTTP 409. Úspěch potvrzuje až kontrola všech uložených dokumentů, samotná odpověď 409 toto potvrzení nenahrazuje. Ověření také kontroluje chyby zpracování. Chybný řádek ve filtru vede do `ingest-rejected.jsonl` a mapovací chyby do dead letter queue. [Elastic – souborový vstup](https://www.elastic.co/docs/reference/logstash/plugins/plugins-inputs-file), [Elastic – dead letter queue](https://www.elastic.co/docs/reference/logstash/dead-letter-queues), [Elastic – simulace šablony](https://www.elastic.co/docs/api/elasticsearch/operation/operation-indices-simulate-index-template).

## Navržené prostředky

| Služba | Limit RAM | Nastavení haldy |
| --- | ---: | --- |
| Elasticsearch | 4 GiB | JVM `Xms=Xmx=2g` |
| Kibana | 1,5 GiB | Node.js old space 1 024 MiB |
| Logstash | 2 GiB | JVM `Xms=Xmx=1g` |
| setup, dashboard-init | 192 MiB pro každou službu | Krátký proces Node.js |
| preprocess | 512 MiB | Python |
| plan, verify | 768 MiB pro každou službu | Python |

Součet limitů trvalých služeb je 7,5 GiB. Návrh pro x86_64 s 16 GB RAM počítá s vlastním backendem Docker a s další pamětí pro operační systém. Elasticsearch v místní demonstraci používá `node.store.allow_mmap=false`, aby k prvnímu spuštění stačil Docker a lokální `.env` bez úpravy globálního limitu mapování souborů. Tato volba mění způsob I/O indexu a výkon pod zátěží je potřeba posuzovat zvlášť. [Elastic – kontrola mapování souborů](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/bootstrap-checks), [Elastic – paměť JVM v Dockeru](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod).

Na každém aplikačním indexu je jeden primární shard a nula replik. Sedm pipeline má po jednom pracovníkovi a dávky po 125 událostech s čekáním na dávku 25 ms. Kibana začíná po ověření importu, čímž se při prvním spuštění snižuje souběh paměťových špiček. Při jediném uzlu zůstávají nenulové repliky `UNASSIGNED`, protože repliku nelze přidělit na stejný uzel jako primární shard. Pro globální `green` musí mít všechny požadované repliky vhodný další uzel nebo se jejich počet musí snížit. Nula replik neposkytuje redundantní kopii dat.

## Pozorovaný stav

Při infrastrukturní zkoušce měl jednouzlový cluster všechny primární shardy přidělené. Stav `yellow` pocházel ze tří replik vestavěných systémových indexů. Nastavení systémových indexů zůstává stejné i při importu. Zdraví pěti projektových indexů se vyhodnocuje samostatně. [Běhové výsledky a kontrolní příkazy](../2%20-%20Elastic%20Stack/HOWTO.md).

# Infrastruktura Elastic Stacku

Lokální Compose projekt tvoří jeden Elasticsearch, jedna Kibana, jeden Logstash a jednorázová služba `setup`. Všechny služby používají stejný tag **9.6.0** z registru Elastic. Řada 9.6 byla aktuální při ověření 29. 12. 2026 a vyhovuje pravidlu aktuální minor verze řady 9 i minimu 9.2 ze zadání. Služba setup znovu používá obraz Kibany kvůli přiloženému Node.js. Projekt má vlastní síť a volumes nezávislé na první části. [Kompatibilita verzí Elastic](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/installing-elasticsearch), [Logstash 9.6.0](https://www.elastic.co/downloads/logstash).

```mermaid
flowchart LR
    Host["Prohlížeč a klient na hostiteli"]
    subgraph ELK["Vlastní síť Compose"]
        ES["Elasticsearch · jeden uzel"]
        Setup["setup · role a účty"]
        Kibana["Kibana"]
        LS["Logstash · readiness"]
        ES -->|"zdravý uzel"| Setup
        Setup -->|"úspěšné dokončení"| Kibana
        Setup -->|"úspěšné dokončení"| LS
        Kibana -->|"kibana_system"| ES
        LS -->|"energy_logstash"| ES
    end
    Host -->|"127.0.0.1:5601"| Kibana
    Host -->|"127.0.0.1:9200"| ES
    ES --- EV[("elasticsearch-data")]
    Kibana --- KV[("kibana-data")]
    LS --- LV[("logstash-data")]
```

## Spuštění a připravenost

1. Obraz Elasticsearch při prázdném datovém volume použije `ELASTIC_PASSWORD` pro bootstrap. Healthcheck s účtem `elastic` čeká na autentizovaný stav clusteru `yellow` nebo lepší. Po obnově se stejnou konfigurací autentizace pokračuje s trvale uloženým heslem.
2. Služba `setup` startuje po `service_healthy`. Při prvním průchodu uloží heslo `elastic` do bezpečnostního indexu. Ověří, zda se `kibana_system` a `energy_logstash` přihlásí svými údaji, a porovná definici role. Při shodě krok přeskočí. Účet Logstashe se poprvé zakládá po uložení hesla Elasticsearch a přípravě role.
3. Kibana a Logstash čekají přes `service_completed_successfully`. Kibana hlásí `available` z `/api/status`. Logstash používá lokální `/_health_report` a stav `green`. Pipeline `readiness` otevře autentizovaný výstup do Elasticsearch. Její vstup HTTP běží jen na loopbacku kontejneru a filtr zahodí případnou událost.

Healthchecky jsou opakované sondy s intervalem 8 s, limitem jednotlivé sondy 6 s a postupně posuzovanými chybami po počáteční toleranci 60 s u Elasticsearch a 75 s u Kibany a Logstashe. Po toleranci může následovat až 20 neúspěšných sond. Připravenost potvrzuje odpověď služby. [Docker – pořadí při spuštění](https://docs.docker.com/compose/how-tos/startup-order/), [Kibana – stav](https://www.elastic.co/docs/api/kibana/operation/operation-get-status), [Logstash – stav](https://www.elastic.co/docs/api/doc/logstash/operation/operation-healthreport).

## Účty, síť a úložiště

| Účet | Použití |
| --- | --- |
| `elastic` | Bootstrap, konfigurace zabezpečení a administrace v lokální instanci |
| `kibana_system` | Servisní spojení Kibany s Elasticsearch |
| `energy_logstash` | Výstupní plugin Logstashe s vlastní rolí `energy_logstash_writer` |

Elasticsearch vyžaduje autentizaci a autorizaci. HTTP služby přístupné z hostitele jsou vázané na `127.0.0.1`. Logstash nepublikuje hostitelský port. Pro jeden uzel zadání ponechává HTTPS jako volbu. Pro lokální demonstraci používáme HTTP na loopbacku hostitele a uvnitř projektové bridge sítě. Přihlašovací údaje putují po HTTP bez síťového šifrování. Rozšíření přístupu mimo jeden počítač vyžaduje nové posouzení s TLS.

Přihlašovací údaje jsou v řádně ignorovaném `.env`. `.env.example` obsahuje zkušební hodnoty pro lokální demonstraci. Setup používá hlavičku Basic a strukturované JSON tělo. V logu uvádí stav operace či kód HTTP. Platné přihlašovací údaje k persistentnímu účtu `elastic` jsou předpokladem při opakovaném spuštění. Změnu jeho hesla je třeba provést s dosavadním správcovským přístupem v Elasticsearch a synchronizovat s `.env`.

| Volume | Cesta a obsah |
| --- | --- |
| `elasticsearch-data` | `/usr/share/elasticsearch/data`, data uzlu i bezpečnostní a další systémové indexy |
| `kibana-data` | `/usr/share/kibana/data`, místní identita Kibany. Saved objects ukládá Kibana do Elasticsearch. |
| `logstash-data` | `/usr/share/logstash/data`, trvalá identita a stav Logstashe |

Konfigurace a skripty se připojují pouze pro čtení. Běžné zastavení nebo znovuvytvoření kontejnerů může použít stejná volumes. [Docker – named volumes](https://docs.docker.com/engine/storage/volumes/).

## Oprávnění výstupu Logstashe

Role uděluje clusterové `monitor` pro zjištění verze, licence a kontrolu spojení. Indexové `create_doc` se vztahuje pouze na pět přesných jmen `energy-consumption`, `energy-generation`, `energy-weather`, `energy-weather-daily` a `energy-hourly`. V konfiguraci pluginu odpovídá tomuto oprávnění akce `create`. Správa šablon, ILM a data streams jsou vypnuté. Roli proto stačí monitorovací přístup a vytváření dokumentů do později předem založených indexů. Monitoring zpřístupňuje čtení některých metadat clusteru včetně výpisu šablon. Účet nemá právo číst dokumenty ani provádět změny šablon a rozsah zápisu nepokrývá obecný prefix `energy-*`. [Elastic – výstupní plugin](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch), [Elastic – oprávnění](https://www.elastic.co/docs/reference/elasticsearch/security-privileges).

Kontrola startu pluginu je samostatná od kontroly oprávnění `_has_privileges`. V této etapě se ověřuje připojení pluginu a rozhodnutí autorizace. Reálný zápis aplikačního dokumentu a účinná šablona patří do [etapy importu](elk-data-model.md#návrh-předzpracování-a-rozdělení-do-pipeline).

## Navržené prostředky

| Služba | Limit RAM | Nastavení haldy |
| --- | ---: | --- |
| Elasticsearch | 4 GiB | JVM `Xms=Xmx=2g` |
| Kibana | 1,5 GiB | Node.js old space 1 024 MiB |
| Logstash | 2 GiB | JVM `Xms=Xmx=1g` |
| setup | 192 MiB | Krátký proces Node.js |

Součet limitů trvalých služeb je 7,5 GiB. Návrh pro x86_64 s 16 GB RAM počítá s vlastním backendem Docker a s další pamětí pro operační systém. Elasticsearch v místní demonstraci používá `node.store.allow_mmap=false`, aby k prvnímu spuštění stačil Docker a lokální `.env` bez úpravy globálního limitu mapování souborů. Tato volba mění způsob I/O indexu a výkon pod zátěží je potřeba posuzovat zvlášť. [Elastic – kontrola mapování souborů](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/bootstrap-checks), [Elastic – paměť JVM v Dockeru](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod).

Pro plánované indexy volíme jeden primární shard a nula replik. Při jediném uzlu zůstávají nenulové repliky `UNASSIGNED`, protože repliku nelze přidělit na stejný uzel jako primární shard. Výsledkem je `yellow`. Pro `green` je nutný vhodný další uzel nebo nula replik. Druhá volba neposkytuje redundantní kopii dat.

## Pozorovaný stav

Ověřený jednouzlový cluster měl všechny primární shardy přidělené. Stav `yellow` pocházel ze tří replik vestavěných systémových indexů. Nastavení systémových indexů jsme zachovali. Budoucí nulový počet replik na projektových indexech se posuzuje odděleně od globálního stavu. [Měření a klidový stav](../2%20-%20Elastic%20Stack/HOWTO.md#výsledky-izolované-zkoušky).

# HOWTO – nasazení řešení (2. část)

## Postup nasazení

Po klonování nebo rozbalení repozitáře otevřete složku `2 - Elastic Stack`. Při prvním spuštění v PowerShellu proveďte následující příkazy. V Bash použijte `cp .env.example .env`.

```powershell
Copy-Item .env.example .env
docker compose up -d
```

Inicializace účtů a role proběhne automaticky. Stav sledujte pomocí `docker compose ps -a`. Compose může vrátit řízení, zatímco Kibana a Logstash dokončují vlastní start. Parametr `--wait` lze přidat při ověřování stavu ze skriptu.

Kibana je na [http://127.0.0.1:5601](http://127.0.0.1:5601). K přihlášení do rozhraní použijte účet `elastic` a jeho hodnotu z vlastního `.env`. Účet `kibana_system` slouží pro spojení procesu Kibany s Elasticsearch. Výchozí Elasticsearch API je na [http://127.0.0.1:9200](http://127.0.0.1:9200). Porty lze nastavit v `.env`.

Při běžném dalším spuštění použijte stejný soubor `.env` a `docker compose up -d`. Hodnota `ELASTIC_PASSWORD` musí souhlasit s účtem v již uloženém clusteru. Pokud nesouhlasí, ověřte přihlášení s dosavadním správcovským heslem a nakonfigurujte stejnou hodnotu pro test připravenosti. [Zabezpečení a volumes](../docs/elk-architecture.md#účty-síť-a-úložiště).

## Požadavky

- Docker Engine s Linux kontejnery a Docker Compose v2 nebo novější s podporou podmíněných závislostí.
- Cílová platforma x86_64 s 16 GB RAM. Výchozí součet limitů trvalých kontejnerů je 7,5 GiB, samostatný setup má limit 192 MiB. Haldy jsou 2 GiB pro Elasticsearch a 1 GiB pro Logstash.
- Registry Elastic je potřeba při prvním stažení obrazu. Běh infrastruktury používá lokální síť Compose. [Paměť a konfigurace](../docs/elk-architecture.md#navržené-prostředky).
- Izolovaný test proběhl na Windows s Rancher Desktop a Docker Engine 29.9.2 na Linuxu x86_64 ve WSL 2. Docker Compose měl verzi 5.7.0. Windows hlásil 31,69 GiB RAM a Docker Engine měl k dispozici 15,47 GiB. Běh na fyzickém 16GB hostiteli je stále potřeba ověřit.

## Naměřené časy

| Fáze zkoušky 29. 12. 2026 | Trvání |
| --- | ---: |
| Stažení tří obrazů amd64 postupnými příkazy `docker pull` | 129,40 s |
| Čistý start z prázdných volumes s připravenými obrazy a `--wait` | 65,40 s |
| Opakované `up -d --wait` při běžícím stacku | 2,58 s |
| Start po znovuvytvoření kontejnerů se zachovanými volumes | 62,52 s |

Stažení a připravenost služeb byly měřeny odděleně. Jejich orientační součet je 194,80 s pro postup, kdy se nejprve stáhnou obrazy a pak se čeká na čistý start. Samotné Compose může obrazy stahovat souběžně. [Podklady měření](results/infrastructure-check.json).

## Kontrolní seznam

Příkazy používají výchozí porty. `curl.exe` je název klienta pro Windows. V Bash použijte `curl` a u přesměrování do prázdného zařízení použijte `/dev/null` místo `NUL`. Přepínač `--user` s pouhým jménem vyvolá výzvu k zadání hesla.

| Kontrola | Příkaz | Očekávaný výsledek |
| --- | --- | --- |
| Služby | `docker compose ps -a` | Elasticsearch, Kibana a Logstash jsou `healthy`. Setup skončil s kódem 0. |
| Anonymní požadavek na Elasticsearch | `curl.exe --silent --output NUL --write-out "%{http_code}" http://127.0.0.1:9200/` | HTTP 401 |
| Správce a cluster | `curl.exe --fail --user elastic http://127.0.0.1:9200/_cluster/health` | Jeden uzel, všechny primární shardy přidělené. Aktuálně `yellow` kvůli replikám systémových indexů. |
| Kibana | `curl.exe --fail --user elastic http://127.0.0.1:5601/api/status` | `status.overall.level` i Elasticsearch mají hodnotu `available` |
| Logstash | `docker compose exec -T logstash curl --fail --silent http://127.0.0.1:9600/_health_report` | `status: green` |
| Testovací pipeline | `docker compose exec -T logstash curl --fail --silent http://127.0.0.1:9600/_node/stats/pipelines/readiness` | Pipeline má nula vstupních a výstupních událostí |
| Omezení účtu | `curl.exe --user energy_logstash http://127.0.0.1:9200/energy-hourly/_search` | HTTP 403 při autentizaci účtem Logstashe |
| Uložené indexy | `curl.exe --fail --user elastic http://127.0.0.1:9200/_cat/indices?v` | V infrastrukturní etapě jsou přítomny pouze případné systémové indexy |
| Paměť | `docker compose stats --no-stream` | Aktuální využití a limity pro běžící služby |

Při čekání na stav použijte `docker compose logs --tail 50 elasticsearch setup kibana logstash` a `docker compose ps -a`. U přetrvávající chyby přihlášení ověřte hodnotu v lokálním `.env` vůči existujícímu účtu. K výpisu konfigurace pro automatickou kontrolu použijte `docker compose config --quiet`.

## Ověření v odděleném projektu

Pro test perzistence použijte dosud nepoužité jméno projektu a volné porty. Příklady níže používají hodnoty z `.env.example`. Pokud běží běžný projekt, nastavte pro úkony v testovacím terminálu jiné hodnoty `ELASTICSEARCH_PORT` a `KIBANA_PORT`. Pro kontrolu jména použijte odpovídající filtr i před zastavením.

```text
docker ps -a -q --filter label=com.docker.compose.project=energy-infra-review
docker volume ls -q --filter label=com.docker.compose.project=energy-infra-review
docker compose --env-file .env.example -p energy-infra-review up -d --wait
docker compose --env-file .env.example -p energy-infra-review ps -a
docker compose --env-file .env.example -p energy-infra-review run --rm --no-deps -T setup
docker compose --env-file .env.example -p energy-infra-review down
docker compose --env-file .env.example -p energy-infra-review up -d --wait
```

Před `down` ověřte, že jde o samostatný test, a zaznamenejte ID kontejnerů, identitu služeb a názvy a čas vytvoření volumes. Příkaz `down` v ukázce odstraní kontejnery a síť projektu a ponechá pojmenovaná volumes. Po druhém startu mají kontejnery nová ID. Nikdo nemusí znovu ručně vytvářet role či účty. Uvolnění prostředků po zkoušce lze provést `docker compose --env-file .env.example -p energy-infra-review stop`. [Docker – Compose down](https://docs.docker.com/reference/cli/docker/compose/down/).

## Výsledky izolované zkoušky

V projektu `energy-infra-20261229-c40e` s dočasnými hostitelskými porty 19200 a 15601 prošla kontrola s novými a obnovenými kontejnery.

| Ověření | Pozorování |
| --- | --- |
| Efektivní verze | Elasticsearch, Kibana a Logstash 9.6.0. Přibalený výstupní plugin Logstashe 12.1.6 zjistil verzi Elasticsearch přes účet `energy_logstash`. |
| Zdraví clusteru | Jeden uzel, stav `yellow` a 0 nepřiřazených primárních shardů. Nepřiřazené byly tři repliky systémových indexů `.kibana-threat-intel-sources`, `.threat-intel-indicators` a `.kibana-threat-reports`. Allocation explain potvrdil pravidlo `same_shard`. |
| Přístup | Bez autentizace i s chybným heslem HTTP 401. `elastic`, `kibana_system` a `energy_logstash` se autentizovaly. Kibana i její spojení s Elasticsearch byly `available`. |
| Role | `_has_privileges` potvrdil clusterové `monitor` a indexové `create_doc` jen pro pět jmen. Účet přečetl výpis šablon jako metadata clusteru. Pokus odstranit záměrně neexistující šablonu a pokusy číst dokumenty a vypsat uživatele vrátily HTTP 403. |
| Opakované nastavení | Setup poprvé nakonfiguroval účty a roli. Při dalším spuštění a po obnově potvrdil připravenost bez změn a skončil s kódem 0. |
| Perzistence | Čtyři nové kontejnery použily stejná tři volumes. Zachovaly se identity clusteru a uzlu Elasticsearch, Kibany a Logstashe i konfigurace účtů a role. |
| Obsah | Pipeline `readiness` měla 0 vstupních a výstupních událostí. Počet aplikačních indexů a projektových šablon byl 0. |

Z 80 kladných odečtů `docker stats --no-stream` vycházejí následující maxima ve skupinách. Čísla popisují pozorované odečty při startu a v klidu.

| Služba | Čistý start [MiB] | Start po obnově [MiB] | Klid [MiB] | Limit [MiB] |
| --- | ---: | ---: | ---: | ---: |
| Elasticsearch | 2 932,74 | 2 964,48 | 3 193,86 | 4 096 |
| Kibana | 1 377,28 | 1 155,07 | 1 176,58 | 1 536 |
| Logstash | 804,80 | 840,20 | 999,80 | 2 048 |

Pro krátký běh setupu se nezískal kladný odečet. V obou ověřených stavech měl stejně jako trvalé služby `RestartCount=0` a `OOMKilled=false`. Běhová API potvrdila limity haldy 2 GiB u Elasticsearch a 1 GiB u Logstashe. Docker vypsal upozornění na nedostupnou samostatnou regulaci swapu. Paměťové limity RAM byly současně potvrzeny z metadat kontejnerů. Před testem a po něm zůstalo zdravých 26 kontejnerů mimo zkušební projekt. Úspěšný testovací projekt byl zastaven se zachováním volumes. [Strukturovaná evidence](results/infrastructure-check.json).

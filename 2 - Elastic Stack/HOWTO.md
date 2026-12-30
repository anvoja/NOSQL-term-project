# HOWTO – nasazení řešení (2. část)

## Postup nasazení

Repozitář získejte příkazem `git clone <URL-repozitáře>` nebo rozbalením odevzdaného archivu. V získané pracovní složce otevřete `2 - Elastic Stack`. Při prvním spuštění v PowerShellu proveďte následující příkazy. V Bash použijte `cp .env.example .env`.

```powershell
Copy-Item .env.example .env
docker compose up -d
```

Příkaz automaticky připraví vstupy, zřídí účty a indexy, importuje a ověří data. Po ověření spustí Kibanu. Jakmile je Kibana `healthy`, Compose spustí `dashboard-init`. Tato služba nastaví pásmo `Europe/Berlin` v projektovém prostoru, nasadí dashboard se všemi závislostmi a ověří uložené objekty. Úspěšný návrat `up -d` potvrzuje spuštění jednorázové služby. Dokončení potvrzuje její stav `Exited (0)` a zpráva `status: ready` v logu.

```powershell
docker compose ps -a
docker compose logs --tail 10 dashboard-init
```

K přihlášení do Kibany použijte účet `elastic` a jeho hodnotu z vlastního `.env`. Přesný odkaz poskytuje pole `dashboardUrl` z logu `dashboard-init`. Na čisté instanci s výchozím portem lze otevřít [Německou elektroenergetiku 2023–2024](http://127.0.0.1:5601/s/energy-project/app/dashboards#/view/de-energy-2023-2024). Účet `kibana_system` slouží pro spojení Kibany s Elasticsearch. Výchozí Elasticsearch API je na [http://127.0.0.1:9200](http://127.0.0.1:9200). Porty lze nastavit v `.env`.

Při běžném dalším spuštění použijte stejný soubor `.env` a `docker compose up -d`. Hodnota `ELASTIC_PASSWORD` musí souhlasit s účtem v již uloženém clusteru. Pokud nesouhlasí, ověřte přihlášení s dosavadním správcovským heslem a nakonfigurujte stejnou hodnotu pro test připravenosti. [Zabezpečení a volumes](../docs/elk-architecture.md#účty-síť-a-úložiště).

## Konfigurovatelné cesty

Výchozí hodnoty v `.env.example` odpovídají složkám projektu. Relativní cesty Compose vyhodnocuje vůči adresáři projektu. Lze zadat i absolutní cestu. Pro první start stačí výchozí hodnoty.

| Proměnná v `.env` | Výchozí cesta na hostiteli | Přípojný bod v kontejneru |
| --- | --- | --- |
| `CSV_HOST_DIR` | `./data` | `/raw` |
| `PREPROCESS_HOST_DIR` | `./elk/preprocess` | `/ingest` |
| `SETUP_HOST_DIR` | `./elk/setup` | `/setup` |
| `LOGSTASH_CONFIG_HOST_DIR` | `./elk/logstash/config` | Soubory `logstash.yml` a `pipelines.yml` v `/usr/share/logstash/config` |
| `LOGSTASH_PIPELINE_HOST_DIR` | `./elk/logstash/pipeline` | `/usr/share/logstash/pipeline` |
| `LOGSTASH_SCRIPT_HOST_DIR` | `./elk/logstash/bin` | `/ingest-bin` |
| `LOGSTASH_TEMPLATE_HOST_DIR` | `./elk/logstash/template` | `/templates` |
| `DASHBOARD_EXPORT_HOST_FILE` | `./results/energy-dashboard.ndjson` | `/dashboard/energy-dashboard.ndjson` |

Přípojné body jsou pevnou součástí rozhraní mezi kontejnery a skripty. Všechna tato připojení slouží pouze ke čtení a chybějící hostitelská cesta zastaví spuštění příslušného kontejneru. [Docker Compose – proměnné a interpolace](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).

Předzpracování porovnává šest původních SHA-256 ještě před načtením dat. Čtyři soubory SMARD mají CRLF, oba soubory Open-Meteo mají LF. Při chybě použijte odpovídající archivní soubor z repozitáře. Atribut Git `*.csv -text !eol` zachovává bajty i při klonování nebo exportu. [Git – atribut text](https://git-scm.com/docs/gitattributes#_text).

## Požadavky

- Docker Engine s Linux kontejnery a Docker Compose v2 nebo novější s podporou podmíněných závislostí.
- Cílová platforma x86_64 s 16 GB RAM. Výchozí součet limitů trvalých kontejnerů je 7,5 GiB. Jednorázové limity jsou 192 MiB pro každou ze služeb `setup` a `dashboard-init`, 512 MiB pro `preprocess` a 768 MiB pro každou ze služeb `plan` a `verify`. Haldy jsou 2 GiB pro Elasticsearch a 1 GiB pro Logstash.
- Registry Elastic a Docker Hub jsou potřeba při prvním stažení obrazů. Další běh používá původních šest CSV, lokální obrazy a síť Compose. Python používá standardní knihovnu a přibalená pravidla časových pásem. [Paměť a konfigurace](../docs/elk-architecture.md#navržené-prostředky).
- Izolovaný test proběhl na Windows s Rancher Desktop a Docker Engine 29.9.2 na Linuxu x86_64 ve WSL 2. Docker Compose měl verzi 5.7.0. Windows hlásil 31,69 GiB RAM a Docker Engine měl k dispozici 15,47 GiB. Běh na fyzickém 16GB hostiteli je stále potřeba ověřit.

## Předchozí infrastrukturní zkouška

| Fáze zkoušky 29. 12. 2026 | Trvání |
| --- | ---: |
| Stažení tří obrazů amd64 postupnými příkazy `docker pull` | 129,40 s |
| Čistý start z prázdných volumes s připravenými obrazy a `--wait` | 65,40 s |
| Opakované `up -d --wait` při běžícím stacku | 2,58 s |
| Start po znovuvytvoření kontejnerů se zachovanými volumes | 62,52 s |

Stažení a připravenost služeb byly měřeny odděleně. Jejich orientační součet je 194,80 s pro postup, kdy se nejprve stáhnou obrazy a pak se čeká na čistý start. Samotné Compose může obrazy stahovat souběžně. [Podklady měření](results/infrastructure-check.json).

## Ověření automatického nasazení dashboardu

Etapa B byla měřena 30. 12. 2026 v oddělených Compose projektech s připravenými obrazy. Finální čistý start a zkouška v prohlížeči proběhly v `energy-dashboard-stage-b-final-v2` s novými volumes. Série opakování, obnovy a chybných vstupů proběhla v `energy-dashboard-stage-b-final`. Čas do připravenosti se měřil od spuštění `docker compose up -d` do zjištění, že `dashboard-init` úspěšně skončil. Ověření v prohlížeči následovalo samostatně.

| Zkouška | Návrat Compose | Konec `dashboard-init` | Výsledek importu |
| --- | ---: | ---: | --- |
| Finální čistý start z prázdných volumes | 109,62 s | 114,15 s | 11 objektů |
| Opakování finálního nasazení | 25,23 s | 25,87 s | 0 importovaných objektů |
| Opakovaný start s hotovým dashboardem | 22,90 s | 23,75 s | 0 importovaných objektů |
| Znovuvytvoření všech osmi kontejnerů se zachovanými šesti volumes | 95,17 s | 95,93 s | 0 importovaných objektů |
| Obnova smazaného dashboardu v testovacím prostoru | 22,26 s | 24,25 s | 11 objektů bez duplicit |
| Soubor s neplatným NDJSON | 24,31 s | 24,93 s | Kód 1, uložené objekty beze změny |
| Změněný popis v dočasném exportu | 21,08 s | 23,49 s | 11 objektů, stejná cílová ID |
| Návrat k původnímu exportu | 22,23 s | 24,05 s | 11 objektů, stejná cílová ID |
| Ruční odchylka v jednom testovacím panelu | 21,87 s | 23,76 s | 11 objektů, obnoven stav z exportu |

Při zkoušce neplatného souboru se Compose úspěšně vrátil, protože kontejner spustil. Chybu oznámil až kód ukončení `dashboard-init`. Při nezměněném opakování a znovuvytvoření zůstaly stejné i verze uložených objektů.

V dalším izolovaném projektu už zdrojová ID využíval prostor z etapy A. Kibana při automatickém importu přiřadila všech 11 nových cílových ID. Opakování použilo stejná cílová ID a přeskočilo import. Výstupní odkaz obsahoval cílové ID dashboardu i ve zkoušce nastavený port 15631. Původní prostor z etapy A zůstal shodný podle kontrolního exportu před zkouškou a po ní.

Bezprostředně po finálním čistém nasazení ukázal `docker stats` 3,068 GiB u Elasticsearch, 1,159 GiB u Kibany a 1,456 GiB u Logstashe. Limitům odpovídají 4 GiB, 1,5 GiB a 2 GiB. Jde o jednorázový odečet běžících služeb. Při opakovaném startu a výměně kontejnerů byly nejvyšší zachycené hodnoty 3 355,65 MiB u Elasticsearch, 1 233,92 MiB u Kibany a 1 448,96 MiB u Logstashe. Vzorkování může minout krátké špičky. Kódy ukončení, restarty, stav `OOMKilled` a podrobnosti zkoušek obsahuje strojový protokol. [Běhový protokol etapy B](results/dashboard-deployment-verification.json).

Samostatné zopakování jednorázových služeb nad připraveným projektem zaznamenalo pomocí cgroup maximum 39,85 MiB pro `setup` a 40,60 MiB pro `dashboard-init` při přeskočení importu. Obě skončily s kódem 0. Tato měření patří pouze k opakování nad hotovou konfigurací.

Prohlížeč Edge byl nastaven na `America/Los_Angeles`. Všech osm panelů se vykreslilo a měsíční grafy požadovaly `Europe/Berlin`. Plný výběr obsahoval 17 544 energetických hodin a 105 264 meteorologických pozorování ve 24 měsících. [Snímek a výsledky](results/README.md#ověření-automatického-nasazení-v-etapě-b).

## Závěrečný audit z Git archivu

Čistý start z nového Git archivu s připravenými obrazy vrátil `docker compose up -d` za 123,10 s a `dashboard-init` úspěšně skončil za **127,07 s** od vyvolání příkazu. Předzpracování ověřilo všech šest původních SHA-256 a vytvořilo 162 282 záznamů v sedmi mezisouborech. Logstash zapsal 162 282 dokumentů do pěti indexů a dashboard se nasadil automaticky.

Opakovaný start trval **23,16 s** do potvrzení připravenosti. Znovuvytvoření osmi kontejnerů se šesti zachovanými volumes trvalo **106,74 s**. V obou případech se přeskočily všechny existující aplikační dokumenty i uložené objekty dashboardu. Prohlížeč ve zkoušce čistého startu vykreslil osm panelů.

Pro odhad prvního startu byl zvlášť změřen přenos všech čtyř obrazů pro linux/amd64 včetně připnutého Pythonu. Celkem šlo o **1 917 892 331 bajtů** unikátních blobů za **32,85 s**. Orientační součet dává **přibližně 2 min 40 s plus rozbalení vrstev**. Docker se studenou cache se netestoval. `docker compose pull` nad čtyřmi připravenými obrazy trval 2,16 s. [Metoda a společné výsledky auditu](../docs/final-audit.md#měření-spuštění).

## Kontrolní seznam

Příkazy používají výchozí porty. `curl.exe` je název klienta pro Windows. V Bash použijte `curl` a u přesměrování do prázdného zařízení použijte `/dev/null` místo `NUL`. Přepínač `--user` s pouhým jménem vyvolá výzvu k zadání hesla.

| Kontrola | Příkaz | Očekávaný výsledek |
| --- | --- | --- |
| Služby | `docker compose ps -a` | Elasticsearch, Kibana a Logstash jsou `healthy`. `preprocess`, `setup`, `plan`, `verify` a `dashboard-init` skončily s kódem 0. |
| Anonymní požadavek na Elasticsearch | `curl.exe --silent --output NUL --write-out "%{http_code}" http://127.0.0.1:9200/` | HTTP 401 |
| Správce a cluster | `curl.exe --fail --user elastic http://127.0.0.1:9200/_cluster/health` | Jeden uzel, všechny primární shardy přidělené. Aktuálně `yellow` kvůli replikám systémových indexů. |
| Kibana | `curl.exe --fail --user elastic http://127.0.0.1:5601/api/status` | `status.overall.level` i Elasticsearch mají hodnotu `available` |
| Logstash | `docker compose exec -T logstash curl --fail --silent http://127.0.0.1:9600/_health_report` | `status: green` |
| Pipeline | `docker compose exec -T logstash curl --fail --silent http://127.0.0.1:9600/_node/stats/pipelines` | Sedm pipeline s kumulativními čítači aktuálního procesu. Čítače za jedno spuštění obsahuje `import-check.json`. |
| Omezení účtu | `curl.exe --user energy_logstash http://127.0.0.1:9200/energy-hourly/_search` | HTTP 403 při autentizaci účtem Logstashe |
| Uložené indexy | `curl.exe --fail --user elastic "http://127.0.0.1:9200/_cat/indices?v"` | Pět zelených aplikačních indexů plus systémové indexy |
| Výsledek importu | `docker compose logs --tail 15 verify` | Stav `passed` a počty ověřených dokumentů v každém indexu |
| Dashboard | `docker compose logs --tail 10 dashboard-init` | `status: ready`, `action: imported` nebo `skipped`, počty 1 dashboard, 8 Lens a 2 datové pohledy, URL a pásmo `Europe/Berlin`. |
| Paměť | `docker compose stats --no-stream` | Aktuální využití a limity pro běžící služby |

Při čekání na stav použijte `docker compose logs --tail 50 preprocess elasticsearch setup plan logstash verify kibana dashboard-init` a `docker compose ps -a`. U přetrvávající chyby přihlášení ověřte hodnotu v lokálním `.env` vůči existujícímu účtu. Konfiguraci bez výpisu přihlašovacích údajů ověří `docker compose config --quiet`. Strojové výsledky poskytují ukončené kontejnery `plan` a `verify`. Pokud plán zablokoval import, je rozhodující nový `import-plan.json`. `import-check.json` v takovém případě může pocházet z předchozího ověření. [Obnova a údržba dashboardu](results/HOWTO.md#automatické-nasazení).

```powershell
docker compose cp plan:/verification/import-plan.json "$env:TEMP/import-plan.local.json"
docker compose cp verify:/verification/import-check.json "$env:TEMP/import-check.local.json"
```

### Obnova importu

Po přerušení zkontrolujte `docker compose ps -a` a logy. Použijte `docker compose up -d`, aby se z aktuálního obsahu Elasticsearch sestavil nový plán. Z plánu se vynechají dokumenty se shodným ID a obsahem. Počty ani pozice souborového vstupu samy o sobě úspěšný zápis nedokládají. Funkce `create` doplní chybějící ID a zachová existující dokumenty. Při nesouladu obsahu služba `plan` uvede první neshodu včetně indexu a ID. Oprava vyžaduje kontrolu zdroje a cílený zásah správce. Závěrečné `verify` znovu ověří všechny dokumenty včetně přeskočených.

Při nesouhlasu SHA-256 použijte odpovídající archivní CSV z repozitáře. Při záměrné změně zdrojových dat je nutné znovu ověřit model, otisky, očekávané počty a pravidla. Při chybě mapování zkontrolujte log `setup` a rozdíl mezi účinnou a projektovou šablonou. Logstash ukládá odmítnuté řádky a dead letter queue do `logstash-data`. Po diagnostice se staré záznamy o selhání archivují a řeší správcem, protože i po restartu brání úspěšnému ověření. Běžná obnova používá existující pojmenovaná volumes.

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

## Historické výsledky infrastrukturní zkoušky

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

## Výsledky izolované zkoušky importu

Tato měření zachycují původní implementaci importu, která po spuštění Logstashe znovu nabízela všechny řádky. Import byl ověřen 29. 12. 2026 na Docker Engine 29.9.2 a Compose 5.7.0. Linuxový Docker Engine na x86_64 měl 15,47 GiB dostupné RAM. Při zkoušce byly obrazy stažené. Projekt `energy-import-2912b` použil porty 19222 a 15622. Závěrečný čistý běh této etapy `energy-final-2912d` použil porty 19224 a 15624.

| Zkouška | Naměřený výsledek |
| --- | --- |
| Čistý start z prázdných volumes | `up -d` skončilo úspěšně za přibližně 80,0 s. Stav Kibany byl ověřen za 109,0 s od startu. Python strávil 7,16 s předzpracováním. Ověřovač běžel 28,72 s, z toho 21,91 s do kontroly dokončeného toku a počtů. |
| Čistý start finální verze | `up -d` v čerstvém projektu skončilo za pozorovaných 77,25 s. Kibana byla `healthy` za 104,24 s. Python předzpracovával 5,92 s. Ověřovač běžel 27,14 s, z toho 20,68 s do kontroly dokončeného toku a počtů. Plugin zaznamenal 162 282 nových zápisů. |
| Opakované `up -d` | 18,62 s do úspěšného návratu. Trvalé kontejnery zachovaly ID, předzpracování všech sedm souborů označilo `unchanged` a ověření znovu prošlo. |
| `up -d --force-recreate --wait` | 104,19 s včetně připravenosti Kibany. Změnila se ID všech šesti kontejnerů, zůstalo stejných všech pět volumes. U dvou kontrolovaných CSV zůstaly stejné inode a čas úpravy. Plugin při přehrání vykázal 162 282 odpovědí 409, úplné porovnání obsahu prošlo. |
| Kontrola obsahu | Pět indexů `green`, 162 282 dokumentů, včetně 17 544 integrovaných hodin se šesti lokalitami na hodinu. Součty zátěže, celkové a obnovitelné výroby souhlasily s výsledky notebooku za oba roky. Ověřeno přesně 8 076 chybějících jaderných hodnot v roce 2024 a odpovídající analytické nuly. |
| Rozdílný obsah stejného ID | Ověřovač skončil s kódem 1 a označil index `energy-consumption`, ID `DE|2022-12-31T23:00:00Z` a pole `grid_load_mwh`. V izolovaném projektu se po zkoušce vrátila původní hodnota a kontrola opět prošla. |
| Zabezpečení a verze | Elasticsearch, Logstash a Kibana hlásily 9.6.0. Anonymní požadavek vrátil 401. Logstash zapsal všech pět indexů. Čtení, přepis dokumentu, zápis mimo projekt a změna šablony byly účtu Logstashe odepřeny stavem 403. Kibana i její spojení s Elasticsearch byly `available`. |
| Přerušení importu | V projektu `energy-recovery-2912c` byl Logstash ukončen signálem `SIGKILL` při 3 250 uložených hodinových dokumentech počasí. Kód 137 vznikl řízeným ukončením, `OOMKilled=false`. Při obnově se vytvořilo 150 782 chybějících dokumentů a 11 500 dříve zapsaných ID vrátilo 409. Od startu předzpracování po úspěšný konec ověření uplynulo 48,08 s. |
| Nekompatibilní index | U zkušebního indexu `energy-consumption` byla nastavena jedna replika. Setup skončil s kódem 1 se zprávou o neshodném `number_of_replicas`. Zachoval parametr i všech 17 544 dokumentů. Po návratu na nula replik setup znovu prošel. |
| Neplatný vstup | Do dočasné kopie prvního souboru spotřeby byl vložen neplatný počet MWh. Předzpracování kopii odmítlo kvůli SHA-256. Samostatná zkouška parseru odmítla tentýž řádek jako `invalid decimal`. Obě kontroly skončily s kódem 1. |

Přerušení se zkoušelo pomocí `up -d logstash` v čerstvém projektu. Po pozorování částečného zápisu v `GET /energy-weather/_stats/indexing` byl ukončen pouze jeho Logstash pomocí `kill -s SIGKILL logstash`. Stejný projekt se stejnými volumes se obnovil příkazem `up -d --wait`. Při kontrole neplatného vstupu bylo dočasné umístění připojeno jen pro čtení a předáno v `RAW_DIR`. [Strukturovaná evidence obnovy a odmítnutého vstupu](results/import-recovery.json).

Odezvy `GET _cat/indices?v`, `GET _cat/shards?v` a `GET _cat/allocation?v` byly zaznamenány po startu Kibany. Pět primárních aplikačních shardů je na jediném uzlu. Globální stav `yellow` tvoří tři nepřiřazené systémové repliky. [Interpretace výpisů](README.md#kontrola-rozložení-dat), [strukturovaný výsledek importu](results/import-check.json), [diagnostika a ověření oprávnění](results/import-diagnostics.json).

### Paměť při importu

| Služba | Čistý start a import, maximum odečtů | Po dosažení připravenosti Kibany | Limit |
| --- | ---: | ---: | ---: |
| Elasticsearch | 2,89 GiB | 3,00 GiB | 4 GiB |
| Logstash se sedmi pipeline | 1,43 GiB | 1,39 GiB | 2 GiB |
| Kibana | Spouští se po ověření | 1,13 GiB | 1,5 GiB |
| `preprocess` | 120,0 MiB | Ukončeno | 512 MiB |
| `verify` | 191,0 MiB | Ukončeno | 768 MiB |
| `setup` | 30,45 MiB | Ukončeno | 192 MiB |

Vzorky `docker stats --no-stream` popisují pozorované hodnoty. Procesové maximum RSS uvnitř Linuxu bylo 158,6 MiB pro `preprocess` a 201,9 MiB pro `verify`. Po opakovaném startu byla Kibana naměřena na 1,12 GiB. Při čistém startu měla v odečtu po připravenosti přibližně 0,37 GiB pod kontejnerovým limitem. Šest kontejnerů mělo při čistém startu, opakování a znovuvytvoření `RestartCount=0` a `OOMKilled=false`. Docker znovu hlásil nedostupný samostatný limit swapu. Provoz na fyzickém hostiteli s 16 GB RAM zůstává k ověření. [Vzorky a stav kontejnerů](results/import-runtime.json).

V závěrečném čistém běhu se měřilo i během startu Kibany. Z 94 kladných odečtů byla maxima 3,07 GiB pro Elasticsearch, 1,41 GiB pro Logstash, 1,20 GiB pro Kibanu, 136,3 MiB pro `preprocess` a 186,6 MiB pro `verify`. Nejvyšší pozorovaná hodnota Kibany byla 0,30 GiB pod limitem 1,5 GiB. Všech šest kontejnerů mělo `RestartCount=0` a `OOMKilled=false`. Po zastavení izolovaných projektů zůstalo zdravých všech 26 kontejnerů MongoDB pozorovaných před zkouškou. Pojmenovaná volumes zůstala zachována.

## Ověření přeskakování dokončených zápisů

Zkoušky 29. 12. 2026 proběhly v oddělených projektech s již staženými obrazy. Nové názvy projektů při čistém startu vytvořily prázdná úložiště. Doba startu v tabulce počítá od spuštění `up -d --wait` do připravenosti všech služeb. Počty zápisů pocházejí z čítačů výsledků dokumentů v Logstashi a z plánu sestaveného po porovnání uložených dat. Pokus zahrnuje vytvoření, odpověď 409 nebo zaznamenané opakování zápisu. Obsahový konflikt je neshoda nalezená před zápisem, kterou plán hlásí samostatně.

| Zkouška | Pokusy o zápis | Vytvořeno | Přeskočeno po kontrole | HTTP 409 | Obsahové konflikty | Doba |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Čistý start | 162 282 | 162 282 | 0 | 0 | 0 | 112,56 s |
| `up -d --wait` po zastavení Logstashe a Kibany, úplné indexy | 0 | 0 | 162 282 | 0 | 0 | 68,40 s |
| `up -d --wait` za běhu, úplné indexy | 0 | 0 | 162 282 | 0 | 0 | 24,37 s |
| `up -d --wait --force-recreate`, stejná volumes | 0 | 0 | 162 282 | 0 | 0 | 119,99 s |
| Obnova po přerušení zápisu | 150 532 | 150 532 | 11 750 | 0 | 0 | 80,55 s |
| Záměrně změněné `grid_load_mwh` pod existujícím ID | 0 | 0 | 162 281 | 0 | 1 | Import zastaven |
| Start po návratu původní hodnoty | 0 | 0 | 162 282 | 0 | 0 | 23,19 s |

Při znovuvytvoření mělo všech sedm kontejnerů nová ID. Všech šest pojmenovaných volumes zůstalo stejných. Při zkoušce konfliktu zůstal počet dokumentů v indexech stejný. Změnu našla kontrola hodnoty v `_source` před předáním dávky Logstashi.

Při testu obnovy skončil pouze Logstash izolovaného projektu po `docker compose kill -s SIGKILL logstash` s kódem 137 a `OOMKilled=false`. Před obnovou bylo v pěti indexech ověřeno 11 750 již uložených dokumentů, po obnově všech 162 282. Při této zkoušce byla také vyzkoušena absolutní hostitelská cesta k CSV se složkou obsahující mezery. Po zkouškách se izolované projekty zastavily se zachovanými volumes. [Strojově čitelné výsledky kontroly souladu](results/ingestion-compliance.json).

## Spuštění a ověření analytických dotazů

Po importu otevřete Kibanu v prohlížeči a zvolte **Dev Tools → Console**. Do editoru vložte [sedm požadavků](elk/queries/queries.txt) a spusťte každý blok zvlášť. Q1 až Q5 jsou v Query DSL. Q6 má jednu variantu ES|QL a jeden ekvivalent v Query DSL. [Interpretace a odkazy na úplné odpovědi](../docs/elk-queries.md).

Stejné požadavky lze ověřit ze složky `2 - Elastic Stack` pomocí obrazu Pythonu služby `verify`. Přepínač `--capture` odešle přes Kibana Console obsah souboru `queries.txt`, porovná odpovědi s nezávislým výpočtem ze šesti CSV a po úspěchu uloží sedm úplných odpovědí a protokol do `results/`. Skript používá přihlašovací údaje služby nastavené z lokálního `.env`.

```powershell
$queries = (Resolve-Path -LiteralPath 'elk/queries').Path
$data = (Resolve-Path -LiteralPath 'data').Path
$resultsDir = (Resolve-Path -LiteralPath 'results').Path
docker compose run --rm --no-deps -T `
  --volume "${queries}:/queries:ro" --volume "${data}:/raw:ro" `
  --volume "${resultsDir}:/analytics" verify `
  python -B /queries/verify_queries.py --data-dir /raw --results-dir /analytics --capture
```

Bez `--capture` skript kontroluje již uložené odpovědi proti zdrojovým CSV bez připojení ke službám. Při ověřování izolovaného projektu použijte u `docker compose run` stejný název projektu a konfigurační soubor jako při spuštění. Úspěch hlásí `"status": "passed"` pro Q1 až Q5 a obě varianty Q6. [Protokol s verzemi, otisky vstupů a tolerancemi](results/analytical-verification.json).

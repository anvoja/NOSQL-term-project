# HOWTO – nasazení řešení (1. část)

## Postup nasazení

Repozitář získejte příkazem `git clone <URL-repozitáře>` nebo rozbalením odevzdaného archivu. V získané pracovní složce otevřete `1 - NoSQL technologie`. Při prvním spuštění vytvořte `.env` ze vzoru. Compose po registraci shardů automaticky spustí `data-init`. Příkazy `check` slouží k následnému ověření. Při aktualizaci dřívějšího lokálního `.env` případně doplňte `MONGO_QUALITY_ANALYST_PASSWORD` podle vzoru a zachovejte přihlašovací údaje k existujícím účtům.

```powershell
Copy-Item .env.example .env
docker compose up -d
```

Po dokončení `data-init` ověřte provoz následujícími příkazy.

```powershell
docker compose run --rm check
docker compose run --rm check-analysis
docker compose run --rm check-validation
```

V Linuxu použijte `cp .env.example .env`. Zbývající příkazy jsou stejné. Pro interaktivní `mongosh` lze po inicializaci spustit příkaz níže a zadat heslo čtenáře ze svého `.env` na výzvu programu.

```text
docker compose exec mongos mongosh --host 127.0.0.1 --port 27017 --username quality_reader --authenticationDatabase admin
```

## Požadavky

- Docker Engine s Linux kontejnery a aktuální Docker Compose s podporou podmíněných závislostí. Na Windows odpovídá Linux backend Docker Desktop nebo jiný funkční Linux Docker Engine.
- Cílová platforma je x86_64 s AVX a 16 GB RAM. Výchozí součet limitů běžících databázových kontejnerů je 6 336 MiB. Další paměť potřebují souběžné jednorázové služby, Docker Engine a operační systém.
- Skutečný běh ověřen na Windows s Rancher Desktop a Docker Engine 29.9.2 na Linuxu x86_64 ve WSL 2 (`6.6.87.2-microsoft-standard-WSL2`). Compose měl verzi v5.7.0. Při testu perzistence Windows hlásil 34 029 125 632 bajtů RAM (31,69 GiB), Docker Engine 16 605 446 144 bajtů (15,47 GiB). Test na fyzickém 16GB počítači zůstává otevřený.

## Orientační čas nastartování

| Běh 28. 12. 2026 | Konec `up -d` | Od začátku `up -d` do úspěšného konce `data-init` |
| --- | ---: | ---: |
| První start z prázdných volumes s lokálním obrazem | 46,153 s | 326,043 s |
| Opakovaný start po vytvoření nových kontejnerů se zachovanými volumes | 58,513 s | 157,999 s |

Oba historické běhy použily `--pull never`. V dřívějším ověření s připraveným obrazem skončilo samotné `up -d` po 36,91 s a od jeho začátku do konce `data-init` uběhlo 245,77 s. Samostatný opakovaný běh služby `data-init` nad úplným stavem tehdy trval 39,95 s a přeskočil všech 103 374 dokumentů. [Měření obou startů při testu perzistence](results/mongodb-persistence.json).

Při závěrečném auditu šel poprvé izolovaný projekt z čistého Git archivu. Od vytvoření prvního kontejneru do konce `data-init` uběhlo **246,18 s**. Opakované `up -d` dosáhlo připravenosti za **46,59 s** od vyvolání a znovuvytvoření všech 20 kontejnerů se zachovanými 13 volumes za **76,27 s**. Po obnově prošly kontroly clusteru, validace i dotazy 1–12.

Samostatný přenos všech linux/amd64 vrstev z registru trval **7,47 s** pro 397 455 063 bajtů. Orientační první start na stejném připojení je tedy **přibližně 4 min 14 s plus rozbalení vrstev**. Je to součet zvlášť měřeného přenosu a čistého běhu s připraveným obrazem. Docker se studenou cache se netestoval. `docker compose pull` nad připraveným obrazem trval 1,83 s. [Metoda a společné výsledky auditu](../docs/final-audit.md#měření-spuštění).

## Kontrolní seznam

| Kontrola | Příkaz | Očekávaný výsledek |
| --- | --- | --- |
| Stav běžících služeb i inicializátorů | `docker compose ps -a` | Dvanáct `mongod` a `mongos` běží a jsou `healthy`. Sedm inicializátorů až po `data-init` má `Exited (0)`. |
| Stav clusteru, přístupů a dat | `docker compose run --rm check` | Tři shardy, zdravé repliky, 103 374 logických dokumentů, ověřené indexy, validace, rozsahy a nenulové počty na každém shardu. Kontrola července očekává 1 305 finálních kontrol. |
| Diagnostika infrastruktury | `docker compose run --rm --no-deps -e MONGO_CHECK_INFRA_ONLY=1 check` | Ověří stav běžícího clusteru a oprávnění samostatně. |
| Metriky zvolených klíčů | `docker compose run --rm check-analysis` | Samostatný autentizovaný výpis `analyzeShardKey` pro všechny tři klíče. |
| Přijetí a odmítnutí dokumentů | `docker compose run --rm check-validation` | Platné dokumenty projdou, neplatné skončí výhradně kódem 121. Služba používá dočasné testovací kolekce a odstraňuje jen kolekce vytvořené v daném běhu. |
| Logy importu | `docker compose logs data-init` | Stav kontrolních součtů, hranice a vlastníci počátečních rozsahů, počty vložených, nalezených a přeskočených řádků a čas. |

## Spuštění dotazů a ověření

Z této složky lze na inicializovaném clusteru spustit dotazy 1–11 následujícím příkazem v PowerShellu 7. Služba `check` poskytne připnutý obraz a interní přístup k routeru. Skript spouští pouze čtecí bloky přes účet `quality_reader` a načítá `queries.txt` z připojení pouze pro čtení.

```powershell
$mount = (Resolve-Path -LiteralPath 'queries.txt').ProviderPath + ':/queries.txt:ro'
docker compose run --rm --no-deps -T --volume $mount --entrypoint mongosh check --quiet --norc --nodb --file /scripts/run-queries.js
```

V Bash se cesta nastaví jako `mount="$(pwd)/queries.txt:/queries.txt:ro"` a Dockeru se předá přes `--volume "$mount"`. Výstup má jeden dokument Extended JSON na příklad. Jednotlivý blok z `queries.txt` lze také vložit do přihlášeného `mongosh` přes `mongos`. [Kanónické dotazy](queries.txt), [uložené úplné výsledky dotazů 1–11](results/mongodb-queries-01-11.jsonl).

### Oddělený pokus s indexem

Pro dotaz 12 použijte samostatný naplněný Compose projekt. Následující příkazy vytvoří nový testovací projekt při dosud volném názvu `nosql-mongo-query-test`. Pokud už máte vyhrazený projekt s aktuálním importem, použijte jeho název.

```powershell
docker compose --env-file .env.example -p nosql-mongo-query-test up -d
docker compose --env-file .env.example -p nosql-mongo-query-test run --rm check
$mount = (Resolve-Path -LiteralPath 'queries.txt').ProviderPath + ':/queries.txt:ro'
docker compose --env-file .env.example -p nosql-mongo-query-test run --rm --no-deps -T --volume $mount -e MONGO_QUERY_MODE=index -e MONGO_QUERY_ISOLATED=1 --entrypoint mongosh check --quiet --norc --nodb --file /scripts/run-queries.js
docker compose --env-file .env.example -p nosql-mongo-query-test stop
```

Režim `index` použije účet `quality_writer`. Na začátku vyžaduje absenci cílového názvu i stejného klíče. Po měření v `finally` odstraní jen dočasný `idx_inspections_type_date`, který v probíhajícím pokusu vytvořil. Porovná i úplný stav indexů před a po pokusu. V případě nuceného ukončení procesu nejprve zkontrolujte `db.getSiblingDB("precast_quality").inspections.getIndexes()`. Pokud index zůstal z tohoto pokusu, lze v tomtéž testovacím projektu odstranit konkrétně `db.getSiblingDB("precast_quality").inspections.dropIndex("idx_inspections_type_date")`. Zastavení projektu zachová volumes. [Uložená měření, plány a kontrola obnovených indexů](results/mongodb-query-12.json).

### Kontrolní hodnoty

Uložené výsledky porovná samostatný skript s původními NDJSON soubory. Bere v úvahu místní týdny včetně změn letního času a práci oprav dělí nezávisle přes přesné zlomky. Vyžaduje Python s daty časových zón z `data/requirements.txt`.

Oba vstupní soubory ověřovače jsou součástí repozitáře. Při obnově z běžícího clusteru a z již naplněného izolovaného projektu je vytvořte těmito příkazy z PowerShellu 7. Předem musí být volný experimentální index v izolovaném projektu.

```powershell
New-Item -ItemType Directory -Force results | Out-Null
$mount = (Resolve-Path -LiteralPath 'queries.txt').ProviderPath + ':/queries.txt:ro'
docker compose run --rm --no-deps -T --volume $mount --entrypoint mongosh check --quiet --norc --nodb --file /scripts/run-queries.js > results/mongodb-queries-01-11.jsonl
docker compose --env-file .env.example -p nosql-mongo-query-test run --rm --no-deps -T --volume $mount -e MONGO_QUERY_MODE=index -e MONGO_QUERY_ISOLATED=1 --entrypoint mongosh check --quiet --norc --nodb --file /scripts/run-queries.js > results/mongodb-query-12.json
```

V Bash použijte `mkdir -p results`, `mount="$(pwd)/queries.txt:/queries.txt:ro"` a citované `--volume "$mount"`. Přesměrování zachytává standardní výstup s daty. Až po úspěchu obou příkazů spusťte ověřovač.

```powershell
python scripts/checks/verify-query-results.py
python scripts/render-query-docs.py --check
```

| Dotaz | Kontrola shodná ve vstupu a v MongoDB |
| --- | --- |
| 1 | 13 969 úspěšně dokončených výrobků |
| 2 | 5 158 783 člověkominut |
| 3 | 14 040 ukončených výrobků s betonáží |
| 4 | 13 780 kladných překryvů |
| 5 | 14 094 zahájených betonáží a 0 záporných čekání |
| 6 | 3 080 vad u 2 248 různých výrobků |
| 7 | 39 820 prvních úspěšných kontrol |
| 8 | 127 749 člověkominut před rozdělením i po něm |
| 9 | 44 613 kontrol a 2 456 neúspěšných výsledků |
| 10 | 13 969 kusů, 6 783 po termínu, 7 169 před termínem, 17 přesně |
| 11 | 71 vyřazených kusů v 59 zakázkách, 293 284,3 kg |
| 12 | 1 305 shodných červencových kontrol v obou variantách |

Při běhu na MongoDB 9.0.9 přes `mongos` v již naplněném izolovaném projektu `precast-data-20261228-e71b` prošly oba režimy. Pět uložených časů `executionStats` bez indexu bylo 5, 5, 4, 4, 5 ms, s indexem 1, 2, 2, 2, 1 ms. Opakování celého pokusu vrátilo 4, 4, 4, 4, 4 ms bez indexu a 2, 1, 2, 1, 2 ms s indexem. V obou pokusech byly výsledky shodné a v kolekci `inspections` nakonec zůstaly tři původní indexy. Následný `check` potvrdil 103 374 dokumentů, ověřená oprávnění a očekávanou distribuci.

## Clusterové experimenty 13–15

Z této složky spusťte následující příkazy v PowerShellu nebo Bash. V Bash můžete podle instalace použít `python3`. Zvolte dosud nepoužité jméno s předponou `precast-cluster-`. Hostitelský skript potřebuje příkaz `docker` a Python 3.11 nebo novější. Databázové operace spouští kontejnerový `mongosh`, bez připojení Docker socketu do kontejneru.

```text
python scripts/run-cluster-experiments.py prepare --project precast-cluster-review
python scripts/run-cluster-experiments.py 13 --project precast-cluster-review
python scripts/run-cluster-experiments.py 14 --project precast-cluster-review
python scripts/run-cluster-experiments.py 15 --project precast-cluster-review
python scripts/run-cluster-experiments.py verify --project precast-cluster-review
python scripts/run-cluster-experiments.py stop --project precast-cluster-review
```

`prepare` odmítne existující kontejnery i volumes zadaného jména, použije `.env.example` a uloží seznam plných ID vytvořených služeb. Před výpadkem skript kontroluje skutečný primár, shodu ID, jmenovku Compose projektu, jmenovku služby a název datového volume. Po kontrolovaném zastavení znovu nastartuje právě tento kontejner a vyčká na pozorovaný stav primáru a dvou zdravých sekundárů. Obnova je také v bloku `finally`. `verify` kontroluje stav testovacího projektu i původně zdravých kontejnerů. `stop` zastaví ověřené služby pouze v testovacím projektu a zachová jejich volumes.

Samostatné běhy 14 a 15 mají výlučný zámek téhož projektu. Pokus používá vlastní identifikátory v `precast_quality.cluster_diagnostics`. Ověření konečné přítomnosti testovacích ID porovná čtení `local` a `majority` po obnově. Záznamy zůstávají pro audit v izolovaném projektu. Pokud hostitelský Python skončí násilně v době zastaveného uzlu, použijte v tomto vyhrazeném projektu `docker compose --env-file .env.example -p precast-cluster-review start` a zopakujte `verify`. Až po obnově lze odstranit prázdný lokální zámek `.tmp/precast-cluster-review/active-experiment`.

Souhrny a jednotlivé sondy s UTC časem jsou ve [výsledku 13](results/mongodb-query-13.json), [výsledku 14](results/mongodb-query-14.json) a [výsledku 15](results/mongodb-query-15.json). Pro nový záznam vedle odevzdávané evidence lze přidat `--output-dir .tmp/novy-beh`. Dobu sondy měří monotónní hodiny klienta uvnitř `mongosh`. Časová osa mezi hostitelem a kontejnerem má rozlišení vzorkování a závisí na synchronizaci jejich UTC hodin.

Výňatky z konzole při běhu 28. 12. 2026 a následném ověření.

```text
Q14: requesting graceful stop of precast-cluster-20261228-f47a/shard01-1
Q15: requesting graceful stop of precast-cluster-20261228-f47a/shard01-2
```

```json
{
  "confirmation": "Cluster infrastructure verified.",
  "projectHealthy": 13,
  "originalHealthy": 26,
  "applicationSummary": [
    "products: expected=14094, logical=14094",
    "production_records: expected=44667, logical=44667",
    "inspections: expected=44613, logical=44613"
  ]
}
```

Závěrečné `check-analysis` a `check-validation` vrátily kód 0. Všechny tři kladné případy validace prošly a neplatné dokumenty byly odmítnuty kódem 121. Nezávislé ověření dotazů 1–12 také vrátilo kód 0 včetně kontroly 1 305 červencových kontrol v obou plánech Q12.

## Ověření v odděleném projektu

Zvolte dosud nepoužité jméno Compose projektu (níže `nosql-mongo-test`). Stávající volumes se při tomto ověření zachovávají. Pro test lze použít hodnoty přímo z `.env.example`.

```text
docker compose --env-file .env.example -p nosql-mongo-test config --quiet
docker compose --env-file .env.example -p nosql-mongo-test up -d
docker compose --env-file .env.example -p nosql-mongo-test wait data-init
docker compose --env-file .env.example -p nosql-mongo-test run --rm check
docker compose --env-file .env.example -p nosql-mongo-test run --rm check-analysis
docker compose --env-file .env.example -p nosql-mongo-test run --rm check-validation
docker compose --env-file .env.example -p nosql-mongo-test ps -a
docker compose --env-file .env.example -p nosql-mongo-test up -d
docker compose --env-file .env.example -p nosql-mongo-test run --rm --no-deps data-init
docker compose --env-file .env.example -p nosql-mongo-test restart mongos
docker compose --env-file .env.example -p nosql-mongo-test run --rm --no-deps check
```

Pro samostatnou zkoušku idempotence je potřeba skutečně znovu spustit inicializátory nad stejnými volumes. Ověřte opětovné spuštění i stav, kdy byl proces přerušen po založení `shard_setup` a před sjednocením priorit. Zkontrolujte také opakovaný start s primárem zvoleným mimo člena `-1`. Ověřte, že při chybě konfigurace skript nic neobnovuje nuceně.

Paměť během importu vzorkujte přes `docker stats --no-stream` nad kontejnerem `data-init` ze druhého terminálu. `docker inspect` nad konkrétními kontejnery ukazuje `.State.OOMKilled` a `.RestartCount`. Pro test obnovy v dalším odděleném projektu lze nastavit menší dávku, počkat na potvrzené vložení části dat, ukončit pouze `data-init` a znovu jej spustit. Z logu se mají dát oddělit již shodné dokumenty od doplněných. Při běžném provozu je dávka 1 000 dokumentů. Měření paměti finálních agregací zůstává otevřené.

## Výsledky běhových zkoušek

Autorka projektu potvrdila, že na svém počítači spustila infrastrukturu příkazem `docker compose up -d` a že tehdejší příkaz `docker compose run --rm --no-deps check` skončil s návratovým kódem `0`. Toto historické ověření pokrývalo cluster a oprávnění.

Dne 22. 12. 2026 proběhlo následující ověření s připnutým obrazem `mongo:9.0.9-resolute`, hodnotami z `.env.example` a samostatnými volumes v projektu `nosql-mongo-verified-20261222-7d41`. Tento projekt zůstal běžet.

| Příkaz nebo postup | Skutečný výsledek |
| --- | --- |
| `docker compose --env-file .env.example config --quiet` | Compose konfigurace prošla validací. Graf má 20 služeb včetně `check`, 13 named volumes a žádný publikovaný port. |
| `up -d` a `run --rm check` v novém projektu | Návratový kód `0`. Tři registrované shardy, čtyři sady, po jednom primáru a dvou sekundárech, priority `1/1/1`. Kontrola ověřila přihlášení, čtení, oprávnění k aktualizaci přes `explain` a odmítnutí zakázaných operací. |
| Druhé `up -d` a `run --rm --no-deps check` | Návratový kód `0`, stejný registr shardů, stejné účty a stejná verze konfigurace `csrs` (1) i shardů (2). Keyfile zůstal zachovaný. |
| `restart shard01-1 mongos` a `run --rm check` | Návratový kód `0`. Novým primárem `shard01` byl `shard01-2`, `shard01-1` se vrátil jako sekundár. Verze konfigurace zůstaly `1/2/2/2`. |
| `ps -a` a `docker inspect` | Všech 13 databázových služeb bylo `healthy`, všech 6 inicializátorů skončilo s kódem `0`. Všech 19 sledovaných kontejnerů mělo `OOMKilled=false` a `RestartCount=0`. Explicitní restart provedený příkazem se od automatického počítadla liší. |
| `stat` na config serveru a `listCollections` čtecím účtem | Klíč měl vlastníka `mongodb:mongodb` a režim `0400`. Aplikační databáze vykázala 0 kolekcí. |
| `docker compose stats --no-stream` a vzorkování sondy | Nejvyšší odečtený součet při inicializaci a ověřování 2 221 MiB, jednorázový odečet v klidu 1 745 MiB. Jedna sonda `mongosh` měla vzorkovanou špičku RSS 272 748 KiB. |

Při vývoji infrastruktury se také ověřilo pokračování nad existujícími sadami s dočasnými prioritami a opakování bootstrapu routeru po zamítnutí vytvoření účtu. Starší dvakrát použitá testovací prostředí byla zastavena se zachovanými volumes. Otevřený zůstává test na fyzickém 16GB hostu a měření finálních agregačních dotazů.

### Pozorování k prostředí Dockeru

Docker při ověření vypsal upozornění `Your kernel does not support swap limit capabilities or the cgroup is not mounted. Memory limited without swap.` Hláška se týká podpory samostatného limitu swapu v hostitelském prostředí. Limity RAM `mem_limit` v konfiguraci Compose zůstávají nastavené. [Docker – omezení prostředků kontejnerů](https://docs.docker.com/engine/containers/resource_constraints/).

## Běhové ověření aplikační vrstvy

Dne 28. 12. 2026 proběhly zkoušky na Windows, Rancher Desktop a WSL 2. Docker Engine 29.9.2 měl přibližně 15,47 GiB paměti. Testy použily připnutý `mongo:9.0.9-resolute`, Compose v5.7.0 a samostatné pojmenované volumes projektů `precast-data-20261228-e71b` a `precast-recovery-20261228-a9f2`.

| Zkouška | Pozorovaný výsledek |
| --- | --- |
| `config --quiet`, čisté `up -d`, `docker wait` na `data-init` | Kódy 0, všech 13 databázových služeb zdravých a všech 7 inicializátorů skončilo s kódem 0. Import vložil 14 094, 44 667 a 44 613 dokumentů. |
| `run --rm check` | Kód 0. Logické počty a součty vlastněných dokumentů se shodují. `FINAL_INSPECTION` v intervalu `[2025-06-30T22:00:00Z, 2025-07-31T22:00:00Z)` má 1 305 dokumentů. Přístup kontrolovanými účty odpovídal rolím. |
| `run --rm --no-deps check-validation` | Kód 0. Tři platné příklady prošly a deset neplatných skončilo kódem `DocumentValidationFailure` 121. Ověřený vzorek měl `_id` typu `int`, celé desetinné měření i objem typu `double` a čas typu `date`. |
| `run --rm --no-deps check-analysis` | Kód 0 při provedení příkazu v `admin`. Příkaz má v MongoDB 9.0.9 také požadavek na oprávnění `find` pro analyzovaný jmenný prostor. Výsledky jsou níže. |
| Druhé `up -d` a výslovné `run --rm --no-deps data-init` | Kód 0, celkem 0 vložených, 0 nalezených při upsertu a 103 374 přeskočených po porovnání obsahu. |
| `stop shard01-1 shard01-2 shard01-3 mongos`, `up -d`, `run --rm --no-deps check` | Kontrola s kódem 0 potvrdila zdravou replikaci a stejný součet dokumentů, rozložení a počet červencových kontrol. Služby použily zachované volumes. |
| Přerušení po potvrzení první kolekce v samostatném projektu | `stop -t 0 data-init` skončil pro kontejner kódem 143. Další `up -d data-init` dokončil import s kódem 0. Přeskočil 14 094 výrobků a 1 000 operací, vložil zbývajících 43 667 operací a všech 44 613 kontrol. Úplná následná kontrola vrátila kód 0. |
| Konflikt již uložených dat v projektu obnovy | Změnu hmotnosti výrobku `_id=1` importér rozpoznal jako odlišný obsah a skončil kódem 1. Testovací změna byla vrácena. |
| Paměť a restarty kontejnerů | Na jednom čistém běhu mělo 20 kontejnerů při kontrole `OOMKilled=false` a `RestartCount=0`. Ze 103 odečtů `docker stats --no-stream` pro `data-init` během jeho běhu vyšlo **193,6–233,5 MiB** při limitu 384 MiB. Upserty včetně čtení vstupů trvaly **182,36 s** a celá služba **207,96 s**. |

### Rozsahy a počty

MongoDB 9.0.9 přijala požadavek s `numInitialChunks: 6`, ale použila vestavěné rozdělení prázdné hashované kolekce. Před importem i po něm byly **3 chunky v každé kolekci**, po jednom na každém shardu. Pro všechny tři kolekce byly pozorované hranice polouzavřených intervalů v hashovaném prostoru následující. Hranice mohou mít při jiném nasazení jiné vlastníky.

| Vlastník | Dolní mez včetně | Horní mez bez této hodnoty |
| --- | --- | --- |
| `shard03` | `MinKey` | −3074457345618258602 |
| `shard01` | −3074457345618258602 | 3074457345618258602 |
| `shard02` | 3074457345618258602 | `MaxKey` |

Výstup níže je z `$shardedDataDistribution`. Bajty vyjadřují velikost nekomprimovaných dat vlastněných jednotlivým shardem podle statistik serveru. V tomto běhu vlastnil každý shard jediný chunk dané kolekce, takže hodnota zároveň vyjadřuje objem dat v tomto chunku. Údaje počítají jen vlastněné dokumenty bez replik a indexů. `sh.status(true)` potvrdil hranice, vlastníky a zapnuté vyrovnávání kolekcí. `getShardDistribution()` zobrazil distribuci a velikost pro každou kolekci.

| Kolekce | `shard01` dokumenty / B | `shard02` dokumenty / B | `shard03` dokumenty / B |
| --- | ---: | ---: | ---: |
| `products` | 4 762 / 2 419 096 | 4 567 / 2 320 036 | 4 765 / 2 420 620 |
| `production_records` | 15 051 / 2 889 792 | 14 502 / 2 784 384 | 15 114 / 2 901 888 |
| `inspections` | 15 033 / 2 826 204 | 14 489 / 2 723 932 | 15 091 / 2 837 108 |

Ve všech devíti dvojicích kolekce a shard bylo 0 osiřelých dokumentů a 0 osiřelých bajtů. Při kontrole zdraví měl každý shard jeden primár a dva zdravé sekundáry. Vzorkované zpoždění sekundárů podle `optimeDate` bylo 0 s pro datové shardy a 1 s pro dva sekundáry CSRS. Jde o okamžik kontroly.

### Výsledky analyzeShardKey

Měřeno přes `mongos` v databázi `admin` voláním `keyCharacteristics: true`, `sampleRate: 1` a `readWriteDistribution: false`. Metriky popisují hodnoty klíče a jejich vztah k pořadí uložených záznamů. Směrování dvou konkrétních dotazů samostatně měří [Q13](README.md#dotaz-13).

| Kolekce | Klíč | Vzorek | Kardinalita | Maximální četnost | Monotónnost |
| --- | --- | ---: | ---: | ---: | --- |
| `products` | `_id: "hashed"` | 14 094 | 14 094 | 1 | `not monotonic`, korelace 0 |
| `production_records` | `product_id: "hashed"` | 44 667 | 14 094 | 6 | `not monotonic`, korelace 0 |
| `inspections` | `product_id: "hashed"` | 44 613 | 14 094 | 6 | `not monotonic`, korelace 0 |

## Ověření perzistence po znovuvytvoření kontejnerů

Zvolte dosud nepoužité jméno vyhrazeného projektu. Ověřte, že následující dva příkazy vrátí prázdné výsledky, případně zvolte jiné jméno. Příklady se spouštějí ze složky první části v PowerShellu nebo Bash.

```text
docker ps -a --filter label=com.docker.compose.project=nosql-mongo-persistence -q
docker volume ls --filter label=com.docker.compose.project=nosql-mongo-persistence -q
```

```text
docker compose --env-file .env.example -p nosql-mongo-persistence up -d
docker compose --env-file .env.example -p nosql-mongo-persistence wait data-init
docker compose --env-file .env.example -p nosql-mongo-persistence run --rm --no-deps -T check
docker compose --env-file .env.example -p nosql-mongo-persistence ps -a -q
docker volume ls --filter label=com.docker.compose.project=nosql-mongo-persistence -q
docker compose --env-file .env.example -p nosql-mongo-persistence down
docker volume ls --filter label=com.docker.compose.project=nosql-mongo-persistence -q
docker compose --env-file .env.example -p nosql-mongo-persistence up -d
docker compose --env-file .env.example -p nosql-mongo-persistence wait data-init
docker compose --env-file .env.example -p nosql-mongo-persistence ps -a -q
docker compose --env-file .env.example -p nosql-mongo-persistence logs --no-log-prefix data-init
docker compose --env-file .env.example -p nosql-mongo-persistence run --rm --no-deps -T check
```

Po prvním startu zaznamenejte ID kontejnerů a názvy a čas vytvoření volumes, který ukáže `docker volume inspect --format '{{.Name}} {{.CreatedAt}} {{.Driver}}' NAZEV_VOLUME`. Po příkazu `down` ověřte, že všechny tyto volumes zůstaly zachované. Po druhém startu mají mít kontejnery nová ID, volumes shodné názvy i časy vytvoření a kontrola stejné počty dokumentů. V logu druhého `data-init` mají být všechny shodné dokumenty ve sloupci `skipped`. Příkaz `down` bez přepínače pro odstranění volumes odstraňuje kontejnery a síť vybraného projektu. [Docker – Compose down](https://docs.docker.com/reference/cli/docker/compose/down/).

V projektu `precast-persistence-20261228-c3a7` dostalo všech 20 kontejnerů po znovuvytvoření nová ID. Všech 13 volumes mělo před odstraněním kontejnerů, po něm i po novém startu stejný název, čas vytvoření a ovladač `local`. Devět datových volumes bylo znovu připojeno do `/data/db`, tři konfigurační do `/data/configdb` a třinácté se zachovaným keyfile do `/run/mongo-key`. Příklad skutečného názvu je `precast-persistence-20261228-c3a7_shard01-1-data`.

| Kolekce | Logický počet před | Logický počet po | Vloženo při opakování | Přeskočeno po kontrole obsahu |
| --- | ---: | ---: | ---: | ---: |
| `products` | 14 094 | 14 094 | 0 | 14 094 |
| `production_records` | 44 667 | 44 667 | 0 | 44 667 |
| `inspections` | 44 613 | 44 613 | 0 | 44 613 |

Před i po znovuvytvoření prošel `check` s kódem 0. Znovu ověřil infrastrukturu, oprávnění, indexy, schémata a distribuci všech tří kolekcí. Po opakovaném startu skončilo 7 inicializátorů s kódem 0 a všech 13 databázových služeb bylo zdravých. Obě doplňkové kontroly `check-analysis` a `check-validation` prošly také. Stav 39 dříve zdravých databázových kontejnerů mimo testovaný projekt se zachoval. Před závěrečným zastavením testu byly ověřeny soubory `WiredTiger.wt` na službách `cfg-1` a `shard01-1`. Závěrečný `stop` zastavil služby tohoto testu a ponechal všech 13 volumes. [Evidence identit, připojení, počtů a časů](results/mongodb-persistence.json).

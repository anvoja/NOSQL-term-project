# HOWTO – nasazení řešení (1. část)

## Postup nasazení

Po získání repozitáře (`git clone` nebo rozbalení) otevřete složku `NoSQL_technologie`. Při prvním spuštění vytvořte `.env` ze vzoru. Inicializace se provede automaticky. `up -d` startuje služby na pozadí, stav ověřte příkazem `check`.

```powershell
Copy-Item .env.example .env
docker compose up -d
docker compose run --rm check
```

V Linuxu použijte `cp .env.example .env`. Zbývající příkazy jsou stejné. Pro interaktivní `mongosh` lze po inicializaci spustit příkaz níže a zadat heslo čtenáře ze svého `.env` na výzvu programu.

```text
docker compose exec mongos mongosh --host 127.0.0.1 --port 27017 --username quality_reader --authenticationDatabase admin
```

## Požadavky

- Docker Engine s Linux kontejnery a aktuální Docker Compose s podporou podmíněných závislostí. Na Windows odpovídá Linux backend Docker Desktop nebo jiný funkční Linux Docker Engine.
- Cílová platforma je x86_64 s AVX a 16 GB RAM. Výchozí součet limitů běžících databázových kontejnerů je 6 336 MiB. Skutečné minimum se změří při běhu.
- Skutečný běh ověřen na Windows s Rancher Desktop, Linux/x86_64 a WSL 2 (`6.6.87.2-microsoft-standard-WSL2`). Compose měl verzi v5.7.0. Host měl 31,7 GiB RAM a Docker Engine přibližně 15,5 GiB. Fyzická konfigurace 16 GB zatím nebyla otestována.

## Orientační čas nastartování

- Stažení obrazu proběhlo, jeho čas se samostatně neměřil. Čistý start z připraveného obrazu včetně `check` trval **39,8 s**.
- Opakovaný start a ověření nad zachovanými volumes trvaly **7,4 s**.

## Kontrolní seznam

| Kontrola | Příkaz | Očekávaný výsledek |
| --- | --- | --- |
| Stav běžících služeb i inicializátorů | `docker compose ps -a` | Dvanáct `mongod` a `mongos` běží a jsou `healthy`. `key-init`, čtyři `init-*` sad a `init-cluster` mají `Exited (0)`. |
| Stav clusteru a přístupů | `docker compose run --rm check` | Tři registrované shardy, jedna primární a dvě sekundární instance na sadu, replikace, konečné priority, oprávnění a návratový kód `0`. |
| Diagnostika už běžícího projektu | `docker compose run --rm --no-deps check` | Vypíše dostupné části clusteru, aniž by spustil závislosti. Při neshodě vrací nenulový kód. |
| Logy inicializace | `docker compose logs key-init init-csrs init-shard01 init-shard02 init-shard03 init-cluster` | Dokončené fáze nebo název a bezpečný kód chybové fáze. |

## Ověření v odděleném projektu

Zvolte dosud nepoužité jméno Compose projektu (níže `nosql-mongo-test`). Stávající volumes se při tomto ověření zachovávají. Pro test lze použít hodnoty přímo z `.env.example`.

```text
docker compose --env-file .env.example -p nosql-mongo-test config --quiet
docker compose --env-file .env.example -p nosql-mongo-test up -d
docker compose --env-file .env.example -p nosql-mongo-test run --rm check
docker compose --env-file .env.example -p nosql-mongo-test ps -a
docker compose --env-file .env.example -p nosql-mongo-test up -d
docker compose --env-file .env.example -p nosql-mongo-test run --rm check
docker compose --env-file .env.example -p nosql-mongo-test restart shard01-1 mongos
docker compose --env-file .env.example -p nosql-mongo-test run --rm check
```

Pro samostatnou zkoušku idempotence je potřeba skutečně znovu spustit inicializátory nad stejnými volumes. Ověřte opětovné spuštění i stav, kdy byl proces přerušen po založení `shard_setup` a před sjednocením priorit. Zkontrolujte také opakovaný start s primárem zvoleným mimo člena `-1`. Ověřte, že při chybě konfigurace skript nic neobnovuje nuceně.

Paměť se měří při startu a v klidu přes `docker compose stats --no-stream`. `docker inspect` nad konkrétními kontejnery ukazuje `.State.OOMKilled` a `.RestartCount`. Později změřte i import a agregace.

## Výsledky běhových zkoušek

Autorka projektu potvrdila, že na svém počítači spustila infrastrukturu příkazem `docker compose up -d` a že následný příkaz `docker compose run --rm --no-deps check` skončil s návratovým kódem `0`. Toto ověření pokrývá cluster a oprávnění. Generování, import a distribuce aplikačních dat patří do další etapy.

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

Při vývoji se také ověřilo pokračování nad existujícími sadami s dočasnými prioritami a opakování bootstrapu routeru po zamítnutí vytvoření účtu. Starší dvakrát použitá testovací prostředí byla zastavena se zachovanými volumes. Nebyl použit `docker compose down -v`. Fyzický 16GB host, produkční zátěž a praktické měření při importu a agregacích zbývají.

### Pozorování k prostředí Dockeru

Docker při ověření vypsal upozornění `Your kernel does not support swap limit capabilities or the cgroup is not mounted. Memory limited without swap.` Hláška se týká podpory samostatného limitu swapu v hostitelském prostředí. Limity RAM `mem_limit` v konfiguraci Compose zůstávají nastavené. [Docker – omezení prostředků kontejnerů](https://docs.docker.com/engine/containers/resource_constraints/).

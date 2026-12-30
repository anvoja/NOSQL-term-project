# Semestrální práce – NoSQL databáze a Elastic Stack

> V první části běží zabezpečený cluster MongoDB s automatickým importem tří syntetických datových sad o výrobě prefabrikátů. Dokumentace obsahuje 15 ověřených příkladů a zkoušku perzistence po znovuvytvoření kontejnerů. [Popis první části](1%20-%20NoSQL%20technologie/README.md).

> Druhá část používá Elastic Stack k analýze německé elektroenergetiky a počasí v letech 2023–2024. Compose automaticky připraví data a nasadí dashboard s osmi vizualizacemi Lens. [Popis druhé části](2%20-%20Elastic%20Stack/README.md), [postup spuštění](2%20-%20Elastic%20Stack/HOWTO.md), [dashboard a jeho výsledky](2%20-%20Elastic%20Stack/results/README.md).

## Identifikace práce

Jméno a příjmení:

Kód studenta: STxxxxx

Studijní program:

Předmět (název a zkratka):

Akademický rok:

Zvolená NoSQL databáze: MongoDB

Téma 1. části: Sledování výrobního procesu a analýza kvality prefabrikovaných betonových prvků na syntetických datech.

Téma 2. části: Analýza spotřeby elektřiny, výroby a počasí v Německu v letech 2023–2024 na datech SMARD a Open-Meteo.

## Společná příprava

Tento seznam sleduje kroky, které ovlivňují obě části. Požadavky na jednotlivé databáze a Elastic Stack jsou rozepsány v jejich README a HOWTO.

| Krok | Stav | Poznámka |
|---|---|---|
| Vyplnit identifikační údaje a zvolit témata obou částí | ☐ | Témata a databáze jsou vyplněny. Zbývají osobní a akademické údaje. |
| Vybrat datové zdroje, ověřit licence a zaznamenat původ dat | ☐ | SMARD a Open-Meteo jsou uvedeny. Zbývá doložit přesný podkladový meteorologický produkt. |
| Ověřit strukturu, formát a velikost každého souboru | ☑ | Největší soubor má 11 096 521 bajtů. |
| Naplánovat analýzu obou sad dat a zaznamenat hlavní zjištění | ☑ | Analýzy jsou v samostatných spuštěných noteboocích. |
| Zaznamenat použité zdroje a nástroje včetně AI | ☑ | Prohlášení a známé zdroje jsou v README obou částí. |
| Ověřit, že obě části lze provozovat nezávisle | ☑ | Obě části prošly čistým startem z Git archivu. |

### Požadavky na data

- **1. část – NoSQL:** 3 datové soubory; alespoň jeden musí obsahovat nejméně 5 000 záznamů.
- **2. část – Elastic Stack:** nejméně 6 datových souborů rozdělených do 3 kolekcí; alespoň dva soubory musí obsahovat nejméně 5 000 záznamů.
- Data, jejich zdroje a licence patří do repozitáře nebo musí být reprodukovatelně získána podle zadání. Jednotlivý soubor nesmí přesáhnout 100 MB.
- V každé části ponechte samostatný notebook `data/analyza_dat.ipynb` s vykreslenými výstupy a seznam použitých knihoven s konkrétními verzemi v `data/requirements.txt`.

## Struktura repozitáře

| Cesta | Obsah | Hotovo |
|---|---|---|
| `1 - NoSQL technologie/data/` | datové soubory, Jupyter notebook s analýzou dat a `requirements.txt` | ☑ |
| `1 - NoSQL technologie/docker-compose.yml` | spuštění celého řešení 1. části jedním příkazem | ☑ |
| `1 - NoSQL technologie/.env.example` | vzor konfigurace a přihlašovacích údajů | ☑ |
| `1 - NoSQL technologie/HOWTO.md` | postup nasazení řešení | ☑ |
| `1 - NoSQL technologie/queries.txt` | 15 netriviálních dotazů do databáze (zároveň popsaných v `README.md`) | ☑ |
| `1 - NoSQL technologie/scripts/` | inicializační skripty a kontrolní skript (např. `check.sh`) | ☑ |
| `1 - NoSQL technologie/README.md` | popis řešení 1. části | ☑ |
| `2 - Elastic Stack/data/` | datové soubory, Jupyter notebook s analýzou dat a `requirements.txt` | ☑ |
| `2 - Elastic Stack/docker-compose.yml` | spuštění celého řešení 2. části jedním příkazem | ☑ |
| `2 - Elastic Stack/.env.example` | vzor konfigurace a přihlašovacích údajů | ☑ |
| `2 - Elastic Stack/elk/` | konfigurační a doplňkové soubory řešení Elastic Stack | ☑ |
| `2 - Elastic Stack/HOWTO.md` | postup nasazení řešení | ☑ |
| `2 - Elastic Stack/README.md` | popis řešení 2. části | ☑ |
| `2 - Elastic Stack/results/` | exportované saved objects (NDJSON) a obrázky vizualizací | ☑ |
| `2 - Elastic Stack/results/HOWTO.md` | popis tvorby vizualizací | ☑ |
| `2 - Elastic Stack/results/README.md` | popis jednotlivých vizualizací a jejich výsledků | ☑ |
| `.gitignore` | obsahuje minimálně `.env` | ☑ |

## Spuštění

Každá část se připravuje a spouští samostatně ze své složky. Před prvním spuštěním vytvořte lokální `.env` z dodaného vzoru a potom spusťte Compose:

```powershell
Set-Location "1 - NoSQL technologie"
Copy-Item .env.example .env
docker compose up -d
```

Pro druhou část použijte stejný postup ve složce `2 - Elastic Stack`. Soubor `.env` neodevzdávejte; do Gitu patří pouze `.env.example` s neprodukčními hodnotami. Detailní kroky a ověřovací příkazy jsou v `HOWTO.md` každé části.

Čistý start před odevzdáním ověřte v nové kopii repozitáře a se samostatným názvem Compose projektu. Pro každý test tak Compose založí prázdné svazky. Postup a ověřovací příkazy jsou v [HOWTO MongoDB](1%20-%20NoSQL%20technologie/HOWTO.md) a [HOWTO Elastic Stacku](2%20-%20Elastic%20Stack/HOWTO.md).

## Pravidla práce s repozitářem

- Soubor `.env` do repozitáře nepatří, odevzdává se pouze `.env.example` se zkušebními hodnotami.
- Jednotlivý soubor nesmí přesáhnout 100 MB.
- Skripty spouštěné v kontejnerech (`*.sh`) musí mít konce řádků LF; nastavení je v `.gitattributes`.
- Zdrojové CSV ukládá Git bajtově beze změny. Předzpracování Elastic Stacku ověřuje původní SHA-256 všech šesti vstupů.
- Obrazy Dockeru musí mít explicitní verze; tag `latest` je zakázán.
- Inicializace musí být automatická, opakovatelná a idempotentní. Nepoužívejte pevné čekání pomocí `sleep` jako náhradu za healthchecky a podmíněné závislosti.
- Obě části ověřte po čistém spuštění podle jejich HOWTO.

Čtyři poznámky šablony nahradil obsah příslušných složek. Podklady k výsledné kontrole a známým omezením shrnuje [závěrečný technický audit](docs/final-audit.md).

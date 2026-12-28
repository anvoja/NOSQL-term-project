# Datový model výroby prefabrikátů

Datový model zachycuje výrobu a kontroly kvality fyzických dílců v jednom fiktivním závodě. Stav odpovídá konci roku 2025 v zóně `Europe/Prague` a veškeré údaje jsou syntetické. Pracovníci a inspektoři mají pouze celočíselné identifikátory. Připravené soubory lze generovat a ověřovat bez MongoDB. Služba `data-init` z nich plní tři shardované kolekce v databázi `precast_quality`. [Architektura MongoDB](mongodb-architecture.md), [plán dotazů](mongodb-query-plan.md).

## Závod a průběh výroby

| Hala | Linky | Povolené typy |
| --- | --- | --- |
| `H01` | `L01`, `L02` | `COLUMN`, `BEAM`, `SLAB` |
| `H02` | `L03`, `L04` | `COLUMN`, `BEAM`, `WALL`, `STAIR` |
| `H03` | `L05`, `L06` | `WALL`, `SLAB`, `PARKING_SLAB` |

Každá linka má deset stolů `Lxx-T01` až `Lxx-T10`, deset samostatných pracovišť pro výztuž `Lxx-R01` až `Lxx-R10` a jedno opravárenské pracoviště `Lxx-P01`. Všechna tato označení jsou jedinečná v závodě. Provoz má 261 pracovních dnů od pondělí do pátku, včetně svátků. Směna `MORNING` trvá 06:00–14:00, `AFTERNOON` 14:00–22:00 místního času. Hranice se převádějí do UTC podle pravidel příslušného dne včetně změn letního času.

| Specializace | Celkem | Ranní | Odpolední | Činnost |
| --- | ---: | ---: | ---: | --- |
| Bednění | 40 | 26 | 14 | Příprava a oprava bednění |
| Výztuž | 40 | 24 | 16 | Příprava a oprava výztuže |
| Betonáž | 30 | 15 | 15 | Betonáž |
| Opravy dílců | 10 | 5 | 5 | Oprava odbedněného dílce |
| Kontrola bednění | 4 | 2 | 2 | Kontrola bednění |
| Kontrola výztuže | 4 | 2 | 2 | Kontrola výztuže |
| Finální kontrola | 4 | 2 | 2 | Finální kontrola |

```mermaid
flowchart TD
    P[Plán dílce] --> F[Příprava bednění]
    P --> V[Příprava výztuže]
    F --> FK{Kontrola bednění}
    V --> VK{Kontrola výztuže}
    FK -->|FAILED| FO[Oprava bednění]
    VK -->|FAILED| VO[Oprava výztuže]
    FO --> FK
    VO --> VK
    FK -->|PASSED| B[Betonáž po obou úspěšných kontrolách]
    VK -->|PASSED| B
    B --> D[Zrání a odbednění následující pracovní den]
    D --> K{Finální kontrola po odbednění}
    K -->|FAILED| O[Oprava dílce mimo stůl]
    O --> K
    K -->|PASSED| C[Dokončeno]
    K -->|REJECTED| R[Vyřazeno]
```

Stůl je obsazen od začátku bednění do odbednění a pak se ihned uvolní. Výztuž může vznikat současně s bedněním. Vedle stolu jsou výlučné i rezervace samostatných pracovišť a lidí. Ruční operace a kontroly se celé vejdou do příslušné směny. Doby kontrol 16, 18 a 21 minut (bednění, výztuž, finální) jsou parametry simulace. Export zachycuje pouze jejich konec. Zrání a odbednění nevytvářejí operaci. Odbednění a první finální kontrola proběhnou ve stejný pracovní den, který následuje po betonáži. Finální kontrola začíná až po odbednění.

## Kolekce a vazby

```mermaid
erDiagram
    PRODUCTS ||..o{ PRODUCTION_RECORDS : "product_id"
    PRODUCTS ||..o{ INSPECTIONS : "product_id"
    PRODUCTION_RECORDS ||..o| INSPECTIONS : "production_record_id"
    INSPECTIONS o|..o| PRODUCTION_RECORDS : "triggered_by_inspection_id"
```

Výrobek vkládá zakázkovou pozici, rozměry, materiál, umístění a plán do vlastního dokumentu, protože jde o krátké údaje se stejnou životností jako u výrobku. Údaje z pozice se opakují pro snadné čtení jednotlivého kusu. Vady jsou malé pole pod jednou kontrolou a mají společný kontext. Operace a kontroly mají vlastní dokumenty a nezávislé časové řady. Reference umožňují analyzovat celou linku, konkrétní kontrolu i opravy bez růstu polí v dokumentu výrobku. `product_id` v kontrole dovoluje spojení s výrobkem přímo a validátor kontroluje jeho shodu s vlastníkem odkazované operace. Číselník pracovníků je odvozený z konfigurace pro oba skripty. V samostatných kolekcích se neukládají ani zaměstnanci, ani zakázky, pracoviště a číselníky vad. Budoucí uložení číselníku dává smysl při evidenci samostatných atributů nebo historie těchto entit.

## Datový slovník

Všechna uvedená pole jsou povinná včetně uvedených vnořených polí. Hodnotu `null` mohou mít pouze pole s typem `| null`. Identifikátory a počty v této sadě se vejdou do BSON `int` (32 bitů). `date` značí BSON Date uložené v souboru jako Extended JSON, např. `{"$date":"2025-01-02T06:00:00.000Z"}`.

### `products`

| Pole | BSON typ | Význam |
| --- | --- | --- |
| `_id` | `int` | Jedinečné ID fyzického kusu |
| `order` | `object` | Příslušnost k zakázce |
| `order.id` | `string` | ID zakázky, například `O2025-0001` |
| `order.position` | `string` | Pozice v zakázce se společnou technickou specifikací |
| `order.quantity_index` | `int` | Pořadí kusu na pozici od 1 |
| `product_type` | `string` | Jeden z typů povolených pro halu |
| `dimensions` | `object` | Vnější obalové rozměry |
| `dimensions.length_mm` | `int` | Délka v mm |
| `dimensions.width_mm` | `int` | Šířka v mm |
| `dimensions.height_mm` | `int` | Výška v mm |
| `material` | `object` | Materiálová specifikace |
| `material.concrete_grade` | `string` | Třída betonu `C30/37`, `C35/45` nebo `C40/50` dle typu |
| `material.concrete_volume_m3` | `double` | Objem betonu v m³ |
| `material.reinforcement_kg` | `double` | Hmotnost výztuže v kg |
| `weight_kg` | `double` | Celková hmotnost v kg |
| `production_location` | `object` | Umístění příslušného stolu |
| `production_location.hall` | `string` | Hala `H01` až `H03` |
| `production_location.line` | `string` | Linka `L01` až `L06` dle haly |
| `production_location.table` | `string` | ID stolu v lince |
| `schedule` | `object` | Výrobní plán vytvořený před simulací událostí |
| `schedule.planned_start` | `date` | Plánovaný začátek |
| `schedule.planned_finish` | `date` | Plánované dokončení |
| `schedule.planned_dispatch` | `date` | Plánovaná expedice |
| `demolded_at` | `date \| null` | Skutečné odbednění, prázdné před odbedněním |
| `completed_at` | `date \| null` | Čas úspěchu nebo vyřazení při finální kontrole, jinak prázdný |
| `status` | `string` | Stav ve snímku |

Význam stavů v pořadí vyhodnocení je `COMPLETED` po úspěšné finální kontrole, `REJECTED` při vyřazení, `PLANNED` před první operací, `UNDER_REPAIR` při nevyřešeném výsledku `FAILED` s nedokončenou opravou, `AWAITING_INSPECTION` po dokončené betonáži před finálním rozhodnutím a `IN_PROGRESS` pro zbývající rozpracovanou výrobu.

### `production_records`

| Pole | BSON typ | Význam |
| --- | --- | --- |
| `_id` | `int` | Jedinečné ID provedení operace |
| `product_id` | `int` | Odkaz na `products._id` |
| `operation` | `string` | `FORMWORK`, `REINFORCEMENT`, `CONCRETING`, `FORMWORK_REPAIR`, `REINFORCEMENT_REPAIR` nebo `PRODUCT_REPAIR` |
| `station` | `string` | ID stolu, pracoviště výztuže nebo opravárenského pracoviště |
| `shift` | `string` | `MORNING` nebo `AFTERNOON` |
| `started_at` | `date` | Skutečný začátek |
| `finished_at` | `date \| null` | Skutečný konec, prázdný u operace otevřené ve snímku |
| `workers` | `array<int>` | Neprázdný seznam jedinečných ID pracovníků |
| `triggered_by_inspection_id` | `int \| null` | ID neúspěšné kontroly u opravy, prázdné u běžné operace |

Délku operace a člověkohodiny lze dopočítat z hranic a velikosti týmu. Ve zdrojových dokumentech se neukládají.

### `inspections`

| Pole | BSON typ | Význam |
| --- | --- | --- |
| `_id` | `int` | Jedinečné ID kontroly |
| `product_id` | `int` | Odkaz na `products._id` |
| `production_record_id` | `int` | ID dokončené operace téhož výrobku |
| `inspection_type` | `string` | `FORMWORK_INSPECTION`, `REINFORCEMENT_INSPECTION` nebo `FINAL_INSPECTION` |
| `inspected_at` | `date` | Skutečný konec kontroly |
| `inspector_id` | `int` | ID inspektora se specializací pro daný typ |
| `result` | `string` | `PASSED`, `FAILED` nebo `REJECTED` |
| `attempt` | `int` | Číslo pokusu od 1 pro dvojici výrobek a typ kontroly |
| `defects` | `array<object>` | Nesouhlasné nálezy, nejvýše jeden výskyt každého kódu |
| `defects[].code` | `string` | Kód platný pro daný typ kontroly |
| `defects[].severity` | `string` | `MINOR` (1 bod), `MAJOR` (3 body) nebo `CRITICAL` (10 bodů) |
| `defects[].repairable` | `bool` | Opravitelnost vady |

| Typ kontroly | Kódy vad |
| --- | --- |
| `FORMWORK_INSPECTION` | `INCORRECT_DIMENSIONS`, `INCORRECT_POSITION`, `MISSING_INSERT`, `DAMAGED_FORMWORK`, `DIRTY_FORMWORK` |
| `REINFORCEMENT_INSPECTION` | `INCORRECT_POSITION`, `MISSING_REINFORCEMENT`, `INCORRECT_REINFORCEMENT`, `INSUFFICIENT_COVER` |
| `FINAL_INSPECTION` | `INCORRECT_DIMENSIONS`, `INCORRECT_POSITION`, `MISSING_INSERT`, `INSUFFICIENT_COVER`, `SURFACE_DEFECT`, `CRACK`, `EDGE_DAMAGE`, `HONEYCOMBING` |

## Integrita a časová pravidla

- Kombinace `order.id`, `order.position` a `order.quantity_index` je jedinečná. Typ, rozměry, materiál a hmotnost se pro všechny kusy dané pozice shodují.
- První kontrola odkazuje na dokončené bednění, přípravu výztuže či betonáž podle typu kontroly. Opakovaná kontrola odkazuje na příslušnou dokončenou opravu téhož výrobku. Oprava odkazuje na předcházející `FAILED` a může začít nejdříve po jeho ukončení. Pokusy pokračují bez vynechání čísla, dokud nepřijde úspěch, vyřazení nebo konec snímku. Provoz před betonáží má nejvýše dvě opravy na typ kontroly, třetí pokus je při dosažení záměrně úspěšný.
- Výsledek `PASSED` znamená prázdné pole vad. Vady před betonáží jsou vždy opravitelné a vedou k `FAILED`. Finální kontrola vyhodnocuje v pořadí prázdné vady → `PASSED`, neopravitelná vada → `REJECTED`, součet bodů nejméně 10 → `REJECTED`, třetí neúspěšný pokus → `REJECTED`, jinak `FAILED`. Vyřazení ukončuje všechny další činnosti.
- Intervaly obsazení mají tvar `[od, do)`, takže činnosti mohou bez kolize bezprostředně navazovat. Betonáž začíná nejdříve v okamžiku pozdějšího z úspěchů kontrol bednění a výztuže. U kontrol se začátek dopočítá z času ukončení a konfigurované délky. Skutečné události musí předcházet 1. lednu 2026 00:00 místního času (`2025-12-31T23:00:00.000Z`). Nedokončený interval se posuzuje do konce snímku. Plán má pořadí začátek → dokončení → expedice a může přesahovat do roku 2026.

Databázový validátor zahrnuje povinná pole, výčty, striktní typy včetně `null`, kladné rozměry a hmotnosti i tvar vnořených objektů a polí. `uniqueItems` vynucuje jedinečné členy neprázdného týmu. Doplňující výrazy kontrolují pořadí plánu a skutečných časů, referenci na kontrolu podle druhu operace, přítomnost vad podle výsledku a platnost kódů pro typ kontroly. `validationLevel: strict` a `validationAction: error` kontrolují všechny vkládané a měněné dokumenty. [MongoDB – validace JSON Schema](https://www.mongodb.com/docs/manual/core/schema-validation/specify-json-schema/), [MongoDB – validační operátory](https://www.mongodb.com/docs/manual/core/schema-validation/specify-query-expression-rules/).

Nezávislý validátor Pythonu a aplikační logika pokrývají vazby mezi kolekcemi, shodu technických specifikací zakázky, návaznost pokusů, kolize zdrojů, dostupnost specializací i platnost místního kalendáře. Importér navíc ověřuje jedinečnost ID napříč shardy a shodu celého obsahu s ověřeným vstupem. Výchozí index `_id_` u operací a kontrol vynucuje jedinečnost na každém shardu zvlášť, protože jejich shard key je `product_id`. [MongoDB – jedinečnost na shardech](https://www.mongodb.com/docs/manual/tutorial/maintain-uniqueness-in-sharded-clusters/).

## Import a typy BSON

Import před zápisem načte všechny tři soubory po částech a ověří jejich SHA-256 proti níže zaznamenané sadě, která prošla nezávislou validací. Při zpracování jednotlivých řádků ze schématu odvodí typ číselných polí. Pro celočíselné identifikátory, rozměry a počty zapíše `$numberInt`, pro objem betonu, hmotnost výztuže a hmotnost výrobku `$numberDouble`. Pak použije `EJSON.deserialize` v kanonickém režimu. Tím zůstane například hmotnost zapsaná ve vstupu jako `1500.0` typem BSON `double`. Formát `$date` se převede na BSON `date` a přípustné prázdné údaje zůstanou `null`. [MongoDB – EJSON v mongosh](https://www.mongodb.com/docs/mongodb-shell/reference/ejson/).

Před upserty importér projde uložený obsah souběžně se vzestupně očíslovanými vstupy. Podle `_id` zjistí chybějící, nadbytečné i duplicitní záznamy. Porovná obsah a vedle toho ověří přesné typy BSON databázovým validátorem. Přítomné shodné dokumenty přeskočí, chybějící vloží po dávkách s `$setOnInsert` a potvrzením `w: "majority"` s čekáním nejvýše 15 sekund. Řádek s odlišným obsahem nebo shard key způsobí chybu. U operací a kontrol upsert vybírá podle `_id` i `product_id`. Po importu se provede úplná opakovaná kontrola. Při přerušení zůstanou potvrzené dávky na datových volumes a nový běh doplní zbývající dokumenty.

V logu `imported` znamená skutečně vložené dokumenty, `skipped` dokumenty shodné už při předchozí kontrole a `matched` dokumenty nalezené až při upsertu bez změny. Inicializace předpokládá ustálenou dávkovou sadu v době, kdy běžná aplikace do kolekcí nezapisuje. Jde o výukový snímek s pevnými kontrolními součty. Případná obměna zdrojů vyžaduje znovu provést nezávislou validaci a aktualizovat počty i kontrolní součty v definici importu.

## Plánování a generativní model

1. Plán vzniká ze 54 z 60 stolů na pracovní den. Šest nezaplánovaných stolů se střídá po blocích. Počet kusů vychází jako 261 × 54 = 14 094. Pořadí je podle plánovaného začátku a ID stolu. Plán rozděluje kusy do 150 zakázek s jednou pozicí pro každý jejich použitý typ. Technická specifikace se vylosuje jednou pro danou pozici. Plánovaný začátek je místně 06:15–07:15, dokončení následující pracovní den 08:45–15:40 a expedice o 1–3 pracovní dny později v 16:00.
2. Skutečné přidělování začíná na přidělený den nejdříve v náhodném čase 06:00–06:35. Generátor pro každou činnost hledá první vyhovující čas se společně dostupným týmem, pracovištěm a směnou. Předešlý dílec musí stůl uvolnit, než začne nové bednění. Odbednění je od 06:40 další pracovní den s odstupem tří minut podle čísla stolu. Při výběru prvního termínu betonáže se zároveň prověří dostupnost finální kontroly po tomto odbednění. Kalendář pracuje s rezervacemi, které vznikají postupně podle pevného pořadí plánu. Plánované termíny zůstávají pevné, skutečné události mohou být dříve nebo později.
3. Rozměry se čerpají z mezí pro daný typ. Obalový objem v m³ je `délka × šířka × výška / 10⁹`. Po vynásobení náhodným podílem výplně vznikne objem betonu zaokrouhlený na 0,001 m³. Například schodišťový prvek má podíl výplně 0,14–0,30, sloup 0,92–0,99. Hmotnost výztuže vychází jako objem betonu × typově specifické náhodné kg/m³. Hmotnost dílce je `objem betonu × 2 400 + hmotnost výztuže`. Obě hmotnosti se zaokrouhlují na 0,1 kg. Vzorky mimo konfigurované meze objemu a hmotnosti se losují znovu.
4. Délka běžné operace v minutách je základ daného typu × `(0,6 + 0,4 × √(pozorovaná / typická hodnota))` × složitost × `√(2 / počet pracovníků)` × náhodný faktor z rozsahu 0,8–1,2. Pozorovanou hodnotou je obalový objem u bednění, hmotnost výztuže u přípravy výztuže a objem betonu u betonáže. Typická hodnota vychází ze středů konfigurovaných mezí. Složitost bednění a výztuže se losuje po pozicích a u betonáže je 1. Obdobně se délka opravy odvozuje od základu podle typu dílce navýšeného o 4, 5 nebo 7 minut za bod závažnosti podle fáze, s vlivem týmu a šumu. Délky se zaokrouhlují na minuty s minimem 12 minut. Čas oprav, opakované kontroly a čekání na zdroje posouvají skutečné dokončení. Vztah počtu oprav a zpoždění zároveň ovlivňuje plánovaný termín a typ výrobku.
5. Základní pravděpodobnosti vady v prvním pokusu jsou níže. Násobí se faktorem linky zvlášť pro každý typ kontroly a po opravě dalším faktorem 0,25. Pokud vada vznikne, losuje se jeden až tři různé kódy bez opakování s vahami 78, 18 a 4. Stejné váhy mají po řadě závažnosti `MINOR`, `MAJOR`, `CRITICAL`. Neopravitelnost se u finální kontroly losuje s pravděpodobností 2,5 %, 12 % nebo 45 % dle závažnosti. Tím vznikají rozdíly mezi typy a linkami i rozptyl výsledků v rámci stejné specifikace.

| Typ | Bednění | Výztuž | Finální |
| --- | ---: | ---: | ---: |
| `COLUMN` | 0,04 | 0,08 | 0,04 |
| `BEAM` | 0,05 | 0,09 | 0,05 |
| `WALL` | 0,08 | 0,06 | 0,07 |
| `SLAB` | 0,03 | 0,04 | 0,03 |
| `STAIR` | 0,12 | 0,10 | 0,09 |
| `PARKING_SLAB` | 0,03 | 0,05 | 0,04 |

Hodnoty v [konfiguraci](../1%20-%20NoSQL%20technologie/data/generator/config.json) jsou zjednodušené předpoklady simulace. Model používá denní rytmus odbednění bez fyzikálního výpočtu zrání, pevné směny bez přestávek a absencí, stálé pracoviště a žádné přeplánování. Využití zahrnuje jen průnik času obsazení stolu s pracovní dobou v roce 2025. Statistika hodin práce zahrnuje ruční operace v exportu. Údaje nevypovídají o konkrétním závodě a rozhodovací pravidla ke kvalitě nejsou technickou normou.

## Reprodukce a ověření

Příkazy se spouštějí z kořene repozitáře. Použijí Python 3.11 nebo novější. Ověřená kombinace je Python 3.14.4 a `tzdata==2026.2`. Generátor i validátor volí kalendář z této připnuté databáze IANA bez závislosti na nastavení hostitele. Vstupy pro plánování a skutečnou simulaci mají samostatné generátory náhodných čísel se seedy 42 a 43. Soubory mají stabilní celočíselná ID a pořadí, kódování UTF-8 bez BOM, konce řádků LF a jeden dokument MongoDB Extended JSON na řádek.

```powershell
python -m pip install -r "1 - NoSQL technologie/data/requirements.txt"
python "1 - NoSQL technologie/data/generator/generate_data.py"
Get-FileHash -Algorithm SHA256 "1 - NoSQL technologie/data/products.json", "1 - NoSQL technologie/data/production_records.json", "1 - NoSQL technologie/data/inspections.json"
python "1 - NoSQL technologie/data/generator/generate_data.py"
Get-FileHash -Algorithm SHA256 "1 - NoSQL technologie/data/products.json", "1 - NoSQL technologie/data/production_records.json", "1 - NoSQL technologie/data/inspections.json"
python "1 - NoSQL technologie/data/generator/validate_data.py"
```

Oba skripty umožňují `--config` a `--data-dir`. Validátor čte hotové soubory a s generátorem sdílí pouze konfiguraci, kalendář a číselníky. Při porušení integrity vrací nenulový kód a hlásí identifikátory či řádky. Finální soubory prošly a dvě spuštění dala shodné SHA-256. Na oddělených kopiích validátor odmítl duplicitní ID, neexistující výrobek v odkazu operace, překryv práce zaměstnance a změnu výsledku kontroly v rozporu s polem vad.

## Skutečné výsledky

| Soubor | Dokumenty | Bajty | SHA-256 |
| --- | ---: | ---: | --- |
| `products.json` | 14 094 | 9 036 819 | `af363b7d8c2e96df6fa45e18c33526e60dc71d23be6be00184cf4d081d879795` |
| `production_records.json` | 44 667 | 11 096 521 | `07d13ec03d6527a6414aa43edd616c4be9b9fad95264abcdb3e4d01d3271d1e7` |
| `inspections.json` | 44 613 | 9 811 775 | `7c3add60f95699856b2dbc9963579e2806e17285f56687fda81c51765bd32914` |

| Typ | Kusy | Stav | Kusy |
| --- | ---: | --- | ---: |
| `BEAM` | 2 775 | `PLANNED` | 0 |
| `COLUMN` | 2 737 | `IN_PROGRESS` | 0 |
| `PARKING_SLAB` | 1 559 | `AWAITING_INSPECTION` | 54 |
| `SLAB` | 3 122 | `UNDER_REPAIR` | 0 |
| `STAIR` | 1 213 | `COMPLETED` | 13 969 |
| `WALL` | 2 688 | `REJECTED` | 71 |

| Kontrola | `PASSED` | `FAILED` | `REJECTED` | Opravy |
| --- | ---: | ---: | ---: | ---: |
| Bednění | 14 094 | 791 | 0 | 791 |
| Výztuže | 14 094 | 947 | 0 | 947 |
| Finální | 13 969 | 647 | 71 | 647 |
| Celkem | 42 157 | 2 385 | 71 | 2 385 |

Výsledek `FAILED` má 5,346 % kontrol, `REJECTED` 0,159 % kontrol (0,483 % finálních). Vyřazeno bylo 0,504 % všech výrobků. Z prvních pokusů uspělo 39 820, opakovaných kontrol bylo 2 385 a 526 kontrol odhalilo více různých vad. Z dokončených kusů jich 7 169 skončilo před plánovaným termínem, 6 783 po něm a 17 přesně v termínu. U 13 780 kusů se intervaly bednění a výztuže překrývaly. Využití stolů vyšlo **81,686 %** jako podíl 12 280 415 obsazených minut z 15 033 600 dostupných pracovních minut.

Kontrolní výpočet nad soubory v Pythonu ověřil, že Pearsonova korelace délky je 0,497 s obalovým objemem u bednění, 0,352 s hmotností výztuže u její přípravy a 0,462 s objemem betonu u betonáže. Korelace délky oprav se součtem bodů závažnosti je 0,605. Průměrná odchylka skutečného dokončení od plánu je −0,16 hodiny u kusů bez oprav (11 796 kusů), +0,09 hodiny u jedné opravy (1 981), +0,40 hodiny u dvou (185) a +2,55 hodiny u tří (7). Výsledky popisují simulaci a poslední skupina má malý vzorek.

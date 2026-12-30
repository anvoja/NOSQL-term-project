# Analytické dotazy v Elastic Stacku

Šest otázek používá sedm požadavků v [Kibana Dev Tools Console](../2%20-%20Elastic%20Stack/elk/queries/queries.txt). Dotazy běžely přes Console na Elastic Stacku **9.6.0** dne 30. 12. 2026. Energetické veličiny vyjadřují MWh za fyzickou hodinu. Časové měsíce a denní profil používají německý občanský čas `Europe/Berlin`. Zdrojový čas meteorologického exportu má vlastní pevný posun, který je podstatný pro Q3. [Datový model](elk-data-model.md).

## Q1 – Špičky síťové zátěže

**Otázka.** Kterých deset hodin mělo v každém roce nejvyšší síťovou zátěž a jaké počasí a výroba je doprovázely? [Přesný dotaz](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L13), [úplný výstup s 20 hodinami](../2%20-%20Elastic%20Stack/results/q1-peak-demand.json).

Výřez ukazuje nejvyšší hodinu každého roku. Výroba je v MWh a teplota ve °C.

| Rok | Začátek UTC | Začátek v Německu | Zátěž | Průměrná teplota | Vítr | Fotovoltaika | Obnovitelná výroba |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2023 | 04. 12. 16:00 | 04. 12. 17:00 CET | 73 747,50 | −2,13 | 22 030,25 | 7,00 | 28 721,25 |
| 2024 | 15. 01. 10:00 | 15. 01. 11:00 CET | 75 508,25 | 1,05 | 29 294,25 | 4 731,25 | 40 426,75 |

`bool/filter` vymezí stejné území a roky. `terms` nad celočíselným polem `source_year` vytvoří po jednom koši pro každý rok. `top_hits` vybírá deset dokumentů v každém koši sestupně podle `grid_load_mwh` (`double`). Shody rozřeší vzestupně podle `timestamp_utc` (`date`), který je pro toto území a hodinový index jednoznačný. `script_fields` odvodí místní čas z data a přidá jeho platný UTC offset. Kombinace filtru, skupin, dvou třídicích klíčů a vypočteného pole dává samostatný žebříček pro každý rok. [Elastic – top hits](https://www.elastic.co/docs/reference/aggregations/search-aggregations-metrics-top-hits-aggregation).

Špička roku 2024 byla o 1 760,75 MWh vyšší, přibližně o 2,39 %. Nastala dopoledne, zatímco špička roku 2023 nastala navečer s téměř nulovou fotovoltaickou výrobou. Teplota je průměr šesti meteorologických bodů. Výběr extrémních hodin dovoluje popsat jejich souběh s počasím a výrobou, kauzální závěr z něj neplyne.

## Q2 – Hodinový profil všedních dnů a víkendů

**Otázka.** Ve kterých místních hodinách se nejvíce liší síťová zátěž od pondělí do pátku a o víkendu? [Přesný dotaz](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L55), [úplný výstup pro 24 hodin](../2%20-%20Elastic%20Stack/results/q2-demand-profiles.json).

Výřez společného profilu let 2023 a 2024 v MWh. `P95` je 95. percentil. Rozdíl je průměr pondělí až pátku minus průměr víkendu.

| Místní hodina | Po–Pá průměr | Po–Pá medián | Po–Pá P95 | So–Ne průměr | So–Ne medián | So–Ne P95 | Rozdíl průměrů |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 02 | 42 975,44 | 42 445,63 | 49 874,70 | 39 605,06 | 38 920,75 | 47 345,40 | 3 370,37 |
| 07 | 58 702,95 | 58 644,38 | 67 152,45 | 42 792,91 | 42 469,00 | 50 830,86 | 15 910,04 |
| 12 | 62 814,56 | 62 525,25 | 70 549,15 | 51 367,93 | 50 856,00 | 59 534,41 | 11 446,63 |
| 18 | 60 785,91 | 59 502,38 | 70 601,75 | 51 429,65 | 49 624,50 | 60 946,30 | 9 356,26 |

`terms` nad `local_hour` (`byte`) seřadí 24 hodin. Uvnitř každé hodiny mají `filter` agregace nad `is_weekend` (`boolean`) vlastní počet, `avg` a percentily `double` zátěže. `bucket_script` odečte dva průměry stejné hodiny. Percentily používají T-Digest s kompresí 300 a režimem `high_accuracy`. Netriviální částí je porovnání dvou skupin uvnitř každého koše pomocí metrik a odvozené pipeline metriky. [Elastic – percentily](https://www.elastic.co/docs/reference/aggregations/search-aggregations-metrics-percentile-aggregation).

Největší rozdíl nastává v 07:00, bezprostředně po něm v 08:00 s rozdílem 15 522,59 MWh. V 02:00 je rozdíl menší. Každá fyzická hodina se počítá jednou, včetně obou podzimních výskytů 02:00. Jarní výskyt 02:00 chybí, takže zejména víkendový počet nemusí být stejný u všech hodin v jiném období. Klasifikace je podle dne týdne. Svátky, dovolené a skutečně odpracované dny se nerozlišují.

## Q3 – Červencové počasí v šesti lokalitách

**Otázka.** Jak se lišily teplota, oblačnost a vítr mezi šesti body v červencových pozorováních ve 12:00 zdrojového času? [Přesný dotaz](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L105), [úplný výstup s 12 skupinami](../2%20-%20Elastic%20Stack/results/q3-july-weather.json).

Každá skupina má 31 pozorování. Hodnoty jsou v pořadí **2023 / 2024**. Meteorologická data poskytuje [Open-Meteo.com](https://open-meteo.com/).

| Lokalita | Průměr T [°C] | Maximum T [°C] | Průměrná oblačnost [%] | Průměr větru ve 100 m [km/h] |
| --- | ---: | ---: | ---: | ---: |
| Hamburg | 20,58 / 21,33 | 29,40 / 28,50 | 60,52 / 72,58 | 24,64 / 20,73 |
| Berlin | 23,82 / 24,22 | 32,80 / 31,40 | 55,71 / 65,06 | 23,40 / 19,55 |
| Köln | 22,35 / 22,03 | 33,40 / 28,90 | 73,65 / 68,03 | 23,15 / 15,15 |
| Frankfurt am Main | 23,90 / 23,44 | 33,20 / 29,80 | 73,26 / 61,55 | 22,63 / 16,60 |
| München | 23,76 / 23,18 | 32,20 / 29,60 | 65,68 / 69,19 | 16,92 / 11,47 |
| Dresden | 24,85 / 25,15 | 32,00 / 31,90 | 68,13 / 62,42 | 19,98 / 16,82 |

`wildcard` `202?-07-??T12:00` využívá ověřený formát `YYYY-MM-DDTHH:mm` pole `source_time` typu `keyword`. Každé `?` zastupuje jeden znak. Dovolené roky omezuje další filtr. `terms` seskupuje podle `source_year` (`short`) a `location_id` (`keyword`), přidává název lokality a počítá pozorování. `avg` a `max` pracují nad teplotou a větrem typu `double` a oblačností typu `short`. Netriviální výsledek vzniká spojením výběru jedné časové značky každého dne, vnořeného seskupení a čtyř různých metrik. [Elastic – wildcard](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-wildcard-query).

Zdrojové **12:00 v pevném UTC+1** odpovídá 11:00 UTC a v červenci 13:00 německého letního času CEST. Wildcard porovnává textový vzor a nevyhodnocuje kalendář ani časová pásma. Pro časový rozsah se používá `range` nad datem. Pro opakovaný občanský čas by bylo vhodné databázově vyjádřit hodinu ve zvolené zóně. U rozsáhlých dat může být wildcard výpočetně náročnější.

Dresden měl v obou letech nejvyšší průměrnou teplotu této skupiny. Nejvyšší jednotlivá hodnota roku 2023 byla v Kölnu (33,4 °C), v roce 2024 v Dresdenu (31,9 °C). Hamburg měl v obou výběrech nejvyšší průměrný vítr ve 100 m a v roce 2024 klesl proti roku 2023 průměr ve všech šesti bodech. Všechna tato srovnání platí pro jedno zvolené pozorování za červencový den.

## Q4 – Měsíční pokrytí zátěže obnovitelnou výrobou

**Otázka.** Jak se mezi stejnými měsíci let 2023 a 2024 měnil poměr obnovitelné výroby k síťové zátěži? [Přesný dotaz](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L140), [úplný výstup s 24 měsíci a součty v MWh](../2%20-%20Elastic%20Stack/results/q4-monthly-renewables.json).

| Měsíc | 2023 [%] | 2024 [%] | Změna [p. b.] |
| --- | ---: | ---: | ---: |
| Leden | 53,88 | 56,33 | +2,45 |
| Únor | 48,14 | 59,05 | +10,92 |
| Březen | 55,55 | 54,02 | −1,53 |
| Duben | 55,15 | 60,94 | +5,79 |
| Květen | 58,33 | 58,85 | +0,52 |
| Červen | 54,88 | 57,82 | +2,94 |
| Červenec | 61,66 | 57,41 | −4,25 |
| Srpen | 49,85 | 53,92 | +4,07 |
| Září | 48,94 | 57,60 | +8,66 |
| Říjen | 56,53 | 49,01 | −7,53 |
| Listopad | 55,13 | 44,31 | −10,82 |
| Prosinec | 60,12 | 52,59 | −7,53 |

`date_histogram` tvoří kalendářní měsíce z pole `timestamp_utc` typu `date` v zóně `Europe/Berlin`. Každá z obou agregací `sum` sečte příslušnou veličinu typu `double`. `bucket_script` vypočítá `100 × součet obnovitelné výroby / součet zátěže` a vydá výsledek při kladném jmenovateli. Výpočet ze součtů dává hodinám váhu podle objemu zátěže a zohledňuje různý počet hodin v jednotlivých měsících. [Elastic – kalendářní histogram](https://www.elastic.co/docs/reference/aggregations/search-aggregations-bucket-datehistogram-aggregation).

V sedmi měsících byl podíl v roce 2024 vyšší. V únoru vzrostl nejvíce z 48,14 na 59,05 %. Výroba zde stoupla z 18 358 493,25 na 23 595 476,00 MWh a současně zátěž z 38 138 075,50 na 39 956 911,00 MWh. Největší pokles byl v listopadu o 10,82 procentního bodu. Měsíční energetický poměr popisuje objemy za období. Přímé současné zásobování zátěže obnovitelnou výrobou by vyžadovalo sledovat souběh výroby a odběru po jednotlivých hodinách.

## Q5 – Záporná zbytková zátěž

**Otázka.** Ve kterých měsících a hodinách převýšila výroba z větru a fotovoltaiky síťovou zátěž a jak velký byl tento přebytek? [Přesný dotaz](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L176), [úplný výstup s 24 měsíci a 126 hodinami](../2%20-%20Elastic%20Stack/results/q5-negative-residual.json).

| Měsíc | Všechny hodiny | Záporné hodiny | Minimum zbytkové zátěže [MWh] | Přebytek [MWh] | Podíl hodin [%] |
| --- | ---: | ---: | ---: | ---: | ---: |
| Červenec 2023 | 744 | 18 | −5 647,00 | 41 859,50 | 2,42 |
| Květen 2024 | 744 | 17 | −8 323,75 | 47 456,00 | 2,28 |
| Srpen 2024 | 744 | 17 | −6 772,00 | 53 195,00 | 2,28 |

Místní `date_histogram` nejprve rozdělí **všechny hodiny** po měsících. Nad celým košem se počítá `min` pole `residual_load_mwh` typu `double`. Vnořená agregace `filter` ponechá pouze hodnoty menší než nula. Uvnitř je `sum` záporných hodnot a chronologický `top_hits` s detailem hodin. Vnější `bucket_script` obrátí znaménko součtu pro výpočet přebytku a druhý dělí záporné hodiny počtem všech hodin měsíce. Jmenovatelem zůstává celý koš, tedy například 743 hodin v březnu a 745 v říjnu. Jde o vnořené úrovně agregací nad plochým hodinovým dokumentem. Limit detailu 100 na měsíc stačí pro zdejších nejvýše 18 hodin za měsíc. Ověřovač kontroluje úplnost seznamů.

Za rok 2023 vyšlo **51 hodin** a **109 526,00 MWh** přebytku, za rok 2024 **75 hodin** a **182 595,25 MWh**. Minimum **−8 323,75 MWh** nastalo **1. 5. 2024 v 11:00 UTC**, tedy ve 13:00 CEST. Vítr (9 344,00 MWh) a fotovoltaika (40 493,00 MWh) tehdy dohromady převýšily zátěž 41 513,25 MWh. Zbytková zátěž sleduje rozdíl vůči těmto dvěma zdrojům. Skutečné saldo vývozu vyžaduje údaje o přeshraničních tocích a bilanci dalších zdrojů, čerpání, ukládání a spotřeby. [SMARD – definice energetických veličin](https://www.smard.de/page/en/wiki-article/5884/208040/gross-and-net-figures).

## Q6 – Větrná výroba podle rychlosti větru

**Otázka.** Jak se mezi intervaly průměrné rychlosti větru ve 100 m liší celková, pevninská a mořská větrná výroba a její podíl na veškeré výrobě? [Dotaz ES|QL](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L231), [ekvivalent Query DSL](../2%20-%20Elastic%20Stack/elk/queries/queries.txt#L261), [úplný výstup ES|QL](../2%20-%20Elastic%20Stack/results/q6-wind-esql.json), [úplný výstup DSL](../2%20-%20Elastic%20Stack/results/q6-wind-dsl.json).

| Interval [km/h] | Hodiny | Průměrná rychlost [km/h] | Průměr vítr [MWh] | Průměr pevnina [MWh] | Průměr moře [MWh] | Podíl na výrobě [%] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [0, 10) | 1 028 | 8,38 | 2 774,79 | 1 631,60 | 1 143,19 | 5,86 |
| [10, 20) | 8 062 | 15,53 | 8 529,13 | 6 420,89 | 2 108,24 | 18,23 |
| [20, 30) | 6 090 | 24,17 | 20 474,52 | 16 929,60 | 3 544,92 | 39,24 |
| [30, 40) | 1 880 | 33,99 | 33 770,66 | 29 811,02 | 3 959,65 | 55,47 |
| [40, 50) | 447 | 43,40 | 42 959,92 | 38 827,29 | 4 132,64 | 62,95 |
| [50, ∞) | 37 | 53,37 | 47 536,90 | 43 870,72 | 3 666,18 | 65,90 |

Obě verze vybírají dokumenty se všemi potřebnými hodnotami. `WHERE` v ES|QL odpovídá `bool/filter` s `exists` a neprázdným rozsahem nezáporné rychlosti v Query DSL. Meteorologický průměr i energetická pole mají mapování `double`. V ES|QL vytváří `EVAL CASE` dolní mez intervalu. `STATS … BY` počítá `COUNT`, `AVG` i oba `SUM` v jednom kroku. Další `EVAL` počítá podíl z agregovaných součtů, `KEEP` vybírá výstupní sloupce a `SORT` seřadí dolní meze. Query DSL dělá stejné rozdělení pomocí `range` košů a počítá průměry, dva součty a `bucket_script` se stejným poměrem. `bucket_selector` vynechá prázdné koše, které v ES|QL přirozeně nevzniknou. [Elastic – ES|QL REST API](https://www.elastic.co/docs/reference/query-languages/esql/esql-rest), [Elastic – intervalová agregace](https://www.elastic.co/docs/reference/aggregations/search-aggregations-bucket-range-aggregation).

Dolní mez je zahrnutá a horní vyloučená. Například devět skutečných hodin s přesně 20 km/h patří do `[20, 30)`. Nula je platná rychlost. Neúplný řádek se vynechá celý, aby všechny metriky použily totožnou množinu hodin. Při nulovém součtu výroby je podíl chybějící hodnota, v ES|QL vyjádřená `null` a v DSL případně vynechanou metrikou. Na těchto datech mělo všech šest neprázdných skupin kladný jmenovatel. Při doplňkové zkoušce přes Console se vybralo přesně 20 km/h a pouze pro výpočet se nastavila celková výroba na nulu. Obě varianty vrátily jedinou skupinu s devíti hodinami a chybějícím podílem. Při výpočtu s chybějící mořskou výrobou pro všechny řádky vrátily obě varianty nula skupin. Netrivialita spočívá ve spojení kontroly vstupů, intervalové kategorizace, více metrik a poměru jejich součtů.

ES|QL podává kroky jako transformace jedné tabulky a snadno se čte v pořadí zpracování. Query DSL výslovně ukazuje hierarchii koše a závislosti metrik přes `buckets_path`. Stejnou strukturu lze rozšířit třeba o podkoše podle roku, zatímco ES|QL je pro tuto plochou tabulku úspornější. Obě verze vrátily shodné počty i sedm číselných metrik ve všech šesti skupinách. Největší zaznamenaný numerický rozdíl mezi odpověďmi byl **0** při absolutní toleranci `1e-8` a relativní `1e-10`. [Protokol ověření](../2%20-%20Elastic%20Stack/results/analytical-verification.json).

Podíl větru se v tomto výběru zvýšil z 5,86 % v prvním intervalu na 65,90 % v nejvyšším. V posledním intervalu je však pouze 37 hodin a průměr mořské výroby tam klesl proti předchozímu intervalu. Rychlost pochází ze stejně váženého průměru šesti bodů. Lokality nejsou vážené instalovaným výkonem a nezastupují přímo farmy na pevnině ani na moři. Výrobu ovlivňuje i řízení a dostupnost zdrojů. Výsledek dokládá vztah v pozorovaných skupinách, příčinu neurčuje. Meteorologická data poskytuje [Open-Meteo.com](https://open-meteo.com/).

## Pokrytí zadání a ověření

| Požadavek | Doklad |
| --- | --- |
| Pět různých netriviálních dotazů v Query DSL | Q1 až Q5 řeší pět rozdílných otázek. Q6-DSL slouží ke srovnání s ES\|QL. |
| Nejméně jeden netriviální ES\|QL | Q6 využívá `WHERE`, `EVAL CASE`, `STATS … BY` a `SORT`. |
| `bool/filter` a explicitní třídění | Filtry jsou v Q1 až Q5 i v Q6-DSL. Q1 řadí dokumenty podle zátěže a UTC, Q5 hodinové detaily podle UTC a Q6-ESQL výstup podle dolní meze intervalu. |
| Wildcard | Q3 vybírá zdrojové červencové hodiny a seskupuje je po letech a lokalitách. |
| Alespoň dvě různé pokročilé konstrukce | Q2 počítá percentily ve filtrovaných skupinách a rozdíl průměrů. Q4 počítá měsíční podíl ze dvou součtů. Q5 kombinuje filtr záporných hodin s měsíčním jmenovatelem. |
| Srovnání jazyků | Q6-ESQL a Q6-DSL používají společné intervaly a stejné metriky. |

[Ověřovací skript](../2%20-%20Elastic%20Stack/elk/queries/verify_queries.py) samostatně znovu přečte původních šest CSV, rozliší obě opakované hodiny SMARD, použije doložený pevný offset počasí a sestaví geografické průměry i spojení podle UTC. U chybějících jaderných hodnot 2024 používá doložené analytické nuly. Kontroluje všechny skupiny, přesné počty a identifikátory vypsaných hodin, součty, průměry a podíly. Číselné metriky mimo percentily srovnává s relativní tolerancí `1e-10` a absolutní `1e-8`.

U přibližných percentilů Q2 používá referenci z lineární interpolace seřazených hodnot. Přijímá odchylku do 200 MWh a zároveň hodnotu uvnitř referenčního pásma ±1 procentní bod percentilového pořadí. V běhu byl rozdíl mediánů nulový a největší rozdíl u P95 byl 179,74 MWh. Porovnání zahrnulo 96 hodnot percentilů pro 24 hodin a oba druhy dní. [Postup opakování zkoušky](../2%20-%20Elastic%20Stack/HOWTO.md#spuštění-a-ověření-analytických-dotazů), [strojově čitelný protokol](../2%20-%20Elastic%20Stack/results/analytical-verification.json).

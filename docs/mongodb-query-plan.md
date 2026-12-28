# Plán analytických dotazů a clusterových experimentů

Dotazy 1–11, indexový experiment 12 i clusterové experimenty 13–15 byly provedeny na MongoDB 9.0.9. Kanónické příkazy a skutečné výstupy jsou v [queries.txt](../1%20-%20NoSQL%20technologie/queries.txt) a [README první části](../1%20-%20NoSQL%20technologie/README.md#dotazy). Postup měření je v [HOWTO](../1%20-%20NoSQL%20technologie/HOWTO.md#clusterové-experimenty-1315) a typy a vztahy v [datovém modelu](mongodb-data-model.md).

## 1. Průměrná a mediánová doba výroby podle typu

- **Otázka.** Kolik hodin uplyne od první výrobní operace do úspěšné finální kontroly podle typu dílce?
- **Vstupy.** `products._id`, `product_type`, `status`, `completed_at` a `production_records.product_id`, `started_at`.
- **Postup.** Výběr `COMPLETED`, spojení přes `$lookup`, minimum začátků pro každý kus, rozdíl časů a seskupení podle typu s `$avg` a přibližným `$median`. [MongoDB – medián](https://www.mongodb.com/docs/manual/reference/operator/aggregation/median/).
- **Výstup.** Typ, počet dokončených kusů, průměr a medián hodin.
- **Netrivialita.** Počátek je minimum přes více operací, takže výpočet funguje i při dřívějším začátku výztuže. Rozdíl měří kalendářní dobu včetně čekání.
- **Okraje.** Nedokončené a vyřazené kusy vypadnou. U menších skupin se uvede velikost vzorku a aproximační metoda mediánu.

## 2. Člověkohodiny podle operace

- **Otázka.** Které operace včetně oprav představují největší spotřebu práce?
- **Vstupy.** `production_records.operation`, `started_at`, `finished_at`, `workers`.
- **Postup.** `$subtract` vypočte délku v milisekundách. `$size` určí velikost týmu, součin po převodu do hodin se sčítá pomocí `$group`. Vedle součtu se uvede průměr člověkohodin na provedení.
- **Výstup.** Operace, počet provedení, součet a průměr člověkohodin, průměrná velikost týmu.
- **Netrivialita.** Stejná doba operace představuje odlišný objem práce podle velikosti týmu.
- **Okraje.** Rozpracované operace se vykážou stranou. Čas inspektorů má jiné zdrojové údaje a do součtu ručních operací nevstupuje.

## 3. Produktivita linky v m³ betonu na člověkohodinu

- **Otázka.** Kolik m³ vybetonovaných dílců připadá na hodinu ruční práce jednotlivých linek?
- **Vstupy.** `products._id`, `production_location.line`, `material.concrete_volume_m3`, `status` a `production_records.product_id`, `operation`, `started_at`, `finished_at`, `workers`.
- **Postup.** Přes `$lookup` spočítat záznamy a člověkohodiny každého dokončeného či vyřazeného kusu s dokončenou betonáží. Po `$group` podle linek vydělit součet jednou započtených objemů součtem člověkohodin všech dokončených operací včetně oprav.
- **Výstup.** Linka, počet zpracovaných kusů, objem m³, člověkohodiny a m³ na člověkohodinu.
- **Netrivialita.** Společná kohorta pro čitatele i jmenovatele a agregace po výrobcích brání násobení objemu počtem operací.
- **Okraje.** Nulový jmenovatel znamená chybějící hodnotu. Poměr zahrnuje i vyřazenou produkci a závisí na sortimentu linky. Dílce čekající na kontrolu jsou mimo tuto koncovou kohortu.

## 4. Překryv přípravy bednění a výztuže

- **Otázka.** U kolika kusů jednotlivých typů se přípravy překrývají a jak dlouho?
- **Vstupy.** `products._id`, `product_type` a `production_records.product_id`, `operation`, `started_at`, `finished_at`.
- **Postup.** Ze dvou běžných operací na kus vybrat pozdější začátek a dřívější konec. `$max` s nulou omezí záporný rozdíl. Agregovat počet nenulových překryvů, podíl a průměrnou délku podle typu.
- **Výstup.** Typ, počet kusů s oběma intervaly, počet a podíl překryvů, průměr minut mezi překrývajícími se kusy.
- **Netrivialita.** Výsledek závisí na průniku intervalů dvou záznamů, včetně jejich částečného překryvu nebo vnoření.
- **Okraje.** Dotyk hranic znamená nulový překryv. Opravy a intervaly bez konce se do výpočtu nezahrnou.

## 5. Čekání na betonáž

- **Otázka.** Jak dlouho čeká dílec na betonáž, když už finálně prošel oběma kontrolami přípravy?
- **Vstupy.** `inspections.product_id`, `inspection_type`, `result`, `inspected_at`, `attempt`, `production_records.product_id`, `operation`, `started_at` a `products._id`, `production_location.line`.
- **Postup.** `$match` omezí kontroly na úspěšné bednění a výztuž, `$group` ověří přítomnost obou a vybere pozdější z časů úspěchu. Poté `$lookup` připojí betonáž a linku. Rozdíl časů se agreguje podle linky.
- **Výstup.** Linka, počet měřených dílců, průměrná a mediánová čekací doba v minutách.
- **Netrivialita.** Přípravy jsou nezávislé a úspěšné kontroly mohou následovat až po opravě. Použití začátku betonáže proti pozdějšímu úspěchu odděluje čekání od práce v přípravě.
- **Okraje.** Dílce bez betonáže nebo bez obou úspěchů nejsou v metrice. Nula je platná, záporná hodnota je chyba integrity. Kalendářní čekání zahrnuje i dobu mimo směnu.

## 6. Četnost a závažnost vad podle typu výrobku

- **Otázka.** Které vady se vyskytují u jednotlivých typů a s jakou závažností?
- **Vstupy.** `products._id`, `product_type` a `inspections._id`, `product_id`, `inspection_type`, `defects.code`, `defects.severity`.
- **Postup.** Připojit typ výrobku. Samostatnou větví agregovat počty všech kontrol pro daný typ a fázi, ve větvi s `$unwind` agregovat výskyty podle kódu a závažnosti. Připojit odpovídající jmenovatel.
- **Výstup.** Typ výrobku, typ kontroly, kód, závažnost, počet a výskytů na 100 kontrol.
- **Netrivialita.** Jedna kontrola může obsahovat více vad, ale do jmenovatele se započítá jen jednou. Kód se může opakovat v různých fázích.
- **Okraje.** Úspěšné kontroly patří do jmenovatele. Vzácné kombinace s nulou lze v zobrazení doplnit z číselníku. Součet výskytů na 100 kontrol může přesáhnout 100.

## 7. Úspěšnost napoprvé

- **Otázka.** Jaký podíl dílců projde první kontrolou v každé fázi podle typu výrobku?
- **Vstupy.** `inspections.product_id`, `inspection_type`, `attempt`, `result` a `products._id`, `product_type`.
- **Postup.** Omezit na `attempt = 1`, připojit typ výrobku, podmíněně sčítat výsledek `PASSED` v `$group` a vydělit počtem prvních pokusů.
- **Výstup.** Typ výrobku, typ kontroly, první pokusy, úspěšné první pokusy a jejich procento.
- **Netrivialita.** Každý typ kontroly má vlastní pořadí pokusů. Úspěch po opravě nemůže zlepšit tuto metriku.
- **Okraje.** `REJECTED` se počítá jako neúspěšný pokus. Dílce, které ještě nedospěly ke konkrétní kontrole, nejsou v jejím jmenovateli.

## 8. Člověkohodiny oprav podle kódu vady

- **Otázka.** Které vadě připadá největší podíl z celkového času stráveného opravami?
- **Vstupy.** `production_records.operation`, `triggered_by_inspection_id`, `started_at`, `finished_at`, `workers` a `inspections._id`, `inspection_type`, `defects.code`.
- **Postup.** Vybrat dokončené opravy a vypočítat člověkohodiny. Pomocí `$lookup` připojit vyvolávající kontrolu, před `$unwind` počet vad použít k rozdělení člověkohodin rovným dílem. Nakonec sečíst podle kódu a fáze.
- **Výstup.** Kód vady, počet relevantních oprav, alokované člověkohodiny, průměr na opravu a rozpad podle typu kontroly. Kontrolní součet vychází z přesných jednotek před převodem na hodiny.
- **Netrivialita.** Dělení před rozbalením pole zachovává celkový objem práce. Rovnoměrná alokace je analytický předpoklad.
- **Okraje.** Rozpracované opravy se odliší. Nepřipojitelný doklad nebo prázdné pole vad znamená chybu integrity. Neopravitelné vady se bez odpovídající opravy neobjeví ve výsledku.

## 9. Týdenní neúspěšnost kontrol a čtyřtýdenní průměr

- **Otázka.** Jak se vyvíjí podíl neúspěšných kontrol po týdnech a jak vypadá vyhlazený trend?
- **Vstupy.** `inspections.inspected_at`, `inspection_type`, `result`.
- **Postup.** `$dateTrunc` vymezí týdny od pondělí v `Europe/Prague`. `$group` spočítá všechny kontroly a neúspěšné `FAILED` nebo `REJECTED` podle týdne a typu. Po doplnění spojité řady týdnů použít `$setWindowFields` s aktuálním a třemi předcházejícími týdny na nevážený průměr týdenních podílů. [MongoDB – okenní agregace](https://www.mongodb.com/docs/manual/reference/operator/aggregation/setwindowfields/).
- **Výstup.** Typ kontroly, začátek týdne, počty, týdenní podíl, klouzavý průměr a počet týdnů se známým podílem.
- **Netrivialita.** Řazení musí reprezentovat skutečné kalendářní týdny včetně změn času, protože čtyři řádky s událostmi nemusí znamenat čtyři po sobě jdoucí týdny.
- **Okraje.** Týden bez kontrol má podíl `null`. Kratší či neúplná okna, první a poslední částečný týden roku se označí.

## 10. Počet oprav a odchylka od plánovaného dokončení

- **Otázka.** Souvisí více oprav u dokončeného dílce s delším zpožděním oproti plánu?
- **Vstupy.** `products._id`, `product_type`, `status`, `completed_at`, `schedule.planned_finish` a `production_records.product_id`, `operation`, `finished_at`.
- **Postup.** Pro každý `COMPLETED` použít `$lookup` s počtem dokončených oprav a doplnit nulu při prázdném výsledku. Vypočítat podepsanou odchylku v hodinách a seskupit podle typu a počtu oprav. Podmíněně spočítat včasné, předčasné a zpožděné kusy.
- **Výstup.** Typ, počet oprav na kus, velikost skupiny, průměrná a mediánová odchylka, podíl zpožděných.
- **Netrivialita.** Je třeba zachovat kusy bez oprav a oddělit efekt sortimentu. Odchylka využívá plán vzniklý před výrobou.
- **Okraje.** Vyřazení není úspěšné dokončení. Vzácné skupiny s více opravami mohou být malé. Výsledek vyjadřuje souvislost a sám neurčuje příčinný efekt.

## 11. Zakázky s nejvyšším podílem vyřazených dílců

- **Otázka.** Které zakázky mají nejvyšší podíl vyřazených v uzavřených kusech a jak těžké jsou vyřazené dílce?
- **Vstupy.** `products.order.id`, `status`, `weight_kg`.
- **Postup.** `$group` podmíněně sečte ukončené a vyřazené kusy a hmotnost vyřazených. Vypočítat poměr `REJECTED` ku `COMPLETED + REJECTED`. Seřadit sestupně podle poměru, hmotnosti a stabilně podle ID.
- **Výstup.** Zakázka, všechny plánované kusy, uzavřené a vyřazené kusy, podíl, vyřazené kg.
- **Netrivialita.** Současné vykázání počtu, míry a hmotnosti rozliší dopad různých dávek a neúplné zakázky.
- **Okraje.** Zakázky bez uzavřených kusů mají poměr `null`. Malá zakázka může mít vysoké procento při malém absolutním dopadu, proto se zobrazí jmenovatel.

## 12. Porovnání složeného indexu

- **Otázka.** Zlepší složený index vyhledávání finálních kontrol v daném časovém období se sestupným časovým pořadím?
- **Vstupy.** `inspections.inspection_type`, `inspected_at` a stabilní interval s výsledky, například červenec 2025.
- **Postup.** Vyhodnotit stejný výběr s řazením před vytvořením indexu a po něm pomocí `explain("executionStats")`. Použitý index `idx_inspections_type_date` obsahuje typ kontroly a sestupný čas. Udržet stejný rozsah, data, topologii a projekci. Porovnat pět měření v každé variantě a poté obnovit původní stav indexů. [MongoDB – výstup explain](https://www.mongodb.com/docs/manual/reference/explain-results/).
- **Výstup.** Varianta, plán a použité indexy, počet shardů, `nReturned`, `totalKeysExamined`, `totalDocsExamined`, čas vykonání.
- **Netrivialita.** Ověřuje vliv indexu na vyhledávání a řazení uvnitř shardů i případné slučování výsledků na routeru.
- **Okraje.** Čas ovlivňuje cache a malá sada, proto je důležitý počet prohlédnutých klíčů a dokumentů. Index může plánovač odmítnout. Obě varianty musí vrátit stejný počet výsledků.

## 13. Skutečné rozložení dat a vlastnosti shard key

- **Otázka.** Nosí data všechny tři shardy a odpovídá rozložení charakteru zvoleného klíče a dotazů?
- **Vstupy.** Tři importované kolekce, používané klíče a skutečný identifikátor dílce s kontrolou.
- **Postup.** `$shardedDataDistribution`, `sh.status(true)` a `getShardDistribution()` přes `mongos` zjišťují fyzické rozložení. `analyzeShardKey` se stávajícím indexem měří vlastnosti použitého klíče při `sampleRate: 1`. Dvě `explain("executionStats")` nad `inspections` srovnávají rovnost `product_id` a filtr samotného `inspection_type`. [MongoDB – distribuce dat](https://www.mongodb.com/docs/manual/reference/operator/aggregation/shardeddatadistribution/), [analýza shard key](https://www.mongodb.com/docs/manual/reference/command/analyzeshardkey/).
- **Výstup.** Počty, velikosti, hranice, procenta vlastněných dokumentů, osiřelé dokumenty, metriky klíče a skutečný plán i statistiky každé varianty. [Q13 JSON](../1%20-%20NoSQL%20technologie/results/mongodb-query-13.json).
- **Netrivialita.** Fyzická distribuce klíčů a směrování konkrétních dotazů jsou dvě samostatné metriky. Pro malou sadu se před importem výslovně připraví rozložení rozsahů podle zvolené strategie.
- **Okraje.** Součet vlastněných dokumentů se musí rovnat logickému počtu. Výsledky směrování platí pro dva zvolené predikáty a konkrétní indexy.

## 14. Výpadek a návrat primáru shardu

- **Otázka.** Jak dlouho je cílený přístup omezený a v jakém stavu se uzel vrátí?
- **Vstupy.** Stav tříčlenného testovaného shardu, známý dílec nebo diagnostický dokument směrovaný právě na tento shard, stav kontejneru a čas klientských požadavků.
- **Postup.** V samostatném Compose projektu ověřit výchozí replikační stav a zjistit aktuální primár. S průběžnými cílenými sondami přes `mongos` zastavit právě tento kontejner. Zaznamenat volbu nového primáru a obnovení provozu. Původní uzel znovu spustit se zachovaným volume, počkat na návrat do zdravého stavu a ověřit replikaci a údaje.
- **Výstup.** Časová osa stavů a chyb, původní a zvolený primár, doba do prvního pozorování nového primáru, interval od timeoutu zápisu k dalšímu úspěchu, konečný stav a replikační zpoždění. [Q14 JSON](../1%20-%20NoSQL%20technologie/results/mongodb-query-14.json).
- **Netrivialita.** Stav kontejneru, volba primáru a viditelný stav klienta mají odlišné časování. Směrování ověřuje, že sonda sleduje postižený shard.
- **Okraje.** Dva zdravé hlasující členy jsou předpokladem volby. Automatické opakování požadavků se zaznamená. Navrácený člen nemusí být primárem. Konfigurační sada a router zůstávají během tohoto experimentu dostupné.

## 15. Latence a dostupnost zápisů pro `w: 1` a `w: "majority"`

- **Otázka.** Jak se liší klientská latence a podíl potvrzených zápisů v běžném provozu a při výpadku primáru?
- **Vstupy.** Izolovaná testovací kolekce směrovaná na stejný shard, stejné velikosti dokumentů, jedinečná ID pokusů, časy, výsledky požadavků a dostupnost členů.
- **Postup.** Přes `mongos` se po zahřátí střídá pořadí 200 jednotlivých zápisů na variantu. Druhý pokus vysílá páry souběžně při jedné společné volbě primáru. Varianty mají stejný žurnál, limity, klienta a režim opakování. Přítomnost každého ID se ověřuje po obnovení. [MongoDB – write concern](https://www.mongodb.com/docs/manual/reference/write-concern/).
- **Výstup.** Počty pokusů, potvrzení, výsledky neznámé klientovi, ověření všech ID a minimum, maximum, průměr, medián a 95. percentil potvrzených zápisů. [Q15 JSON](../1%20-%20NoSQL%20technologie/results/mongodb-query-15.json).
- **Netrivialita.** Potvrzení zápisu, odezva klientovi a jeho pozdější přítomnost jsou oddělená pozorování. Tři datoví hlasující členové umožní potvrzení většinou i po ztrátě jednoho člena, jakmile je primár dostupný.
- **Okraje.** V měřeném přechodovém okně začalo 97 ze 104 kompletních párů až po pozorování nového primáru. Vypršení limitu potvrzení neprokazuje, že se zápis neprovedl. Při ztrátě kvóra se nemůže spoléhat na existenci dostupného primáru ani pro `w: 1`. Zápis potvrzený pouze primárem může při změně primáru zmizet, ale tento jev není při každém opakování zaručen.

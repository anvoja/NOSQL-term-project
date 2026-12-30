# Tvorba a import dashboardu v Kibaně

Všechny panely jsou vizualizace **Lens** v Kibaně 9.6.0. Vznikly přes podporovaná API Data Views, Visualizations a Dashboards. Výsledné panely lze otevřít a upravovat v editoru Lens. Výpočty využívají stávající indexy, agregace a formátování v Kibaně. [Dokumentace Lens](https://www.elastic.co/docs/explore-analyze/visualize/lens), [API vizualizací](https://www.elastic.co/docs/api/kibana/group/endpoint-visualizations), [API dashboardů](https://www.elastic.co/docs/api/kibana/group/endpoint-dashboards).

## Datové pohledy a období

1. Ve vyhrazeném prostoru `energy-stage-a` jsme přes `POST /api/data_views/data_view` vytvořili dva pohledy. `de-energy-hourly` odkazuje přesně na `energy-hourly` a `de-energy-weather` přesně na `energy-weather`. Oba používají časové pole `timestamp_utc`. V prostoru odlišném od výchozího se k cestě API přidává předpona `/s/{space_id}`. [API datových pohledů](https://www.elastic.co/docs/api/kibana/group/endpoint-data-views).
2. Na poli `local_weekday` v energetickém pohledu jsme nastavili formát `static_lookup`. Hodnoty 1 až 7 se zobrazují jako Po, Út, St, Čt, Pá, So, Ne. Hodnoty pro agregace a jejich řazení zůstávají číselné.
3. Dashboard má uložený absolutní rozsah od `2022-12-31T23:00:00.000Z` do `2024-12-31T22:59:59.999Z` včetně. V `Europe/Berlin` jde o interval od začátku 1. ledna 2023 do konce 31. prosince 2024. Další UTC hodina `2024-12-31T23:00:00.000Z` už spadá do roku 2025.
4. V etapě A převzal ověřovací prostor časové pásmo z prohlížeče nastaveného na `Europe/Berlin`. V automatickém nasazení jej služba `dashboard-init` nastavuje v prostoru `energy-project` jako `dateFormat:tz`. Pro V3–V5 tak rozhodují měsíční hranice v Německu i v prohlížeči s jinou časovou zónou. Absolutní rozsah pochází z exportu. Uložené klíče zůstávají v UTC, původní meteorologické časové značky mají pevný posun UTC+1. [Pokročilá nastavení Kibany](https://www.elastic.co/docs/reference/kibana/advanced-settings), [datový model](../../docs/elk-data-model.md).

## Vytvoření panelů v Lens

Panely jsme uložili přes `PUT /api/visualizations/{id}` s odkazem na konkrétní datový pohled. U V3–V5 je na ose X **Date histogram** z `timestamp_utc` s měsíčním intervalem `1M` a s ponecháním prázdných řádků. Vzorce pro přepočet součtu z MWh na TWh dělí hodnotu milionem, případné zaokrouhlení je ve formátu zobrazení.

| Panel a typ | Nastavení v Lens | Formát a účel |
|---|---|---|
| V1 Gauge | **Formula** `sum(renewable_generation_mwh) / sum(grid_load_mwh)`. Vodorovná stupnice typu Bullet, statické meze `0` a `1.4`, referenční značka `1`. | Procenta na dvě desetinná místa. Mez 140 % vychází z ověřeného hodinového maxima 133,34 % a kladných hodinových zátěží. Podíl součtů za libovolný výběr těchto hodin je jejich zátěží vážený průměr. |
| V2 Metric | **Maximum** z `grid_load_mwh`. | Dvě desetinná místa a přípona MWh. Ukazuje nejvyšší hodinovou zátěž v aktuálním výběru. |
| V3 Line | Dvě metriky **Formula** `sum(grid_load_mwh) / 1000000` a `sum(total_generation_mwh) / 1000000`. | Měsíční TWh na dvě desetinná místa. Modrá označuje zátěž, oranžová výrobu, osa energie začíná nulou. |
| V4 Stacked area | **Formula** `sum(pole) / 1000000` samostatně pro `wind_onshore_mwh`, `wind_offshore_mwh`, `photovoltaics_mwh`, `biomass_mwh`, `hydropower_mwh` a `other_renewables_mwh`. | Dvě desetinná místa v TWh. Stálé barvy odlišují pevninský vítr, mořský vítr, fotovoltaiku, biomasu, vodní a ostatní obnovitelné zdroje, v tomto pořadí tyrkysová, modrá, jantarová, zelená, fialová a hnědá. |
| V5 Bar | **Count** s filtrem metriky KQL `residual_load_mwh < 0`. Filtr je uvnitř měsíční agregace, takže měsíce bez shody mají hodnotu 0. | Celé hodiny. Rozliší měsíce s výskytem záporné zbytkové zátěže a měsíce bez výskytu. |
| V6 Donut | Osm samostatných metrik **Formula**, jejichž složení je uvedené pod tabulkou. Každý čitatel se dělí `1000000`. | Velikost výseče odpovídá podílu na součtu. V detailu se zobrazuje TWh na dvě desetinná místa. |
| V7 Heatmap | Osa X **Top values** z `local_hour` s limitem 24, osa Y **Top values** z `local_weekday` s limitem 7. Obě agregace terms se řadí vzestupně podle klíče a osa X je kategoriální. Barvu určuje **Average** z `grid_load_mwh`. | MWh, popisky hodin 0–23 a dnů Po–Ne, legenda pod grafem. Číselné řazení polí lze ověřit v požadavku Lens podle `_key: asc`. |
| V8 Data table | **Top values** z `location_name` s limitem 6. **Average** a **Maximum** z `temperature_2m_c`, **Average** z `wind_speed_100m_kmh` a **Formula** `average(cloud_cover_pct) / 100`. | Jedno desetinné místo, °C, km/h a procenta. Dělení oblačnosti stem převádí hodnotu z intervalu 0–100 na podíl pro procentní formát Lens. |

Výseče V6 skládají následující součty.

| Výseč | Čitatel vzorce |
|---|---|
| Vítr | `sum(wind_onshore_mwh) + sum(wind_offshore_mwh)` |
| Fotovoltaika | `sum(photovoltaics_mwh)` |
| Ostatní obnovitelné | `sum(biomass_mwh) + sum(hydropower_mwh) + sum(other_renewables_mwh)` |
| Uhlí | `sum(lignite_mwh) + sum(hard_coal_mwh)` |
| Fosilní plyn | `sum(fossil_gas_mwh)` |
| Jádro | `sum(nuclear_generation_analytical_mwh)` |
| Přečerpávací výroba | `sum(pumped_storage_generation_mwh)` |
| Ostatní konvenční | `sum(other_conventional_mwh)` |

Dashboard jsme uložili přes `PUT /api/dashboards/de-energy-2023-2024` s odkazy na všech osm vizualizací a s uloženým časovým rozsahem. V1 a V2 jsou v první řadě, V3 a V4 ve druhé, V5 a V6 ve třetí. Heatmapa a tabulka dostaly každá vlastní řadu přes celou šířku, aby se vešly všechny hodiny a lokality. Vlastní titulky, legendy a popisky os jsou české. Automatické zkratky měsíců a oddělovače čísel na snímcích odpovídají anglickému rozhraní ověřovací instance.

## Automatické nasazení

Z adresáře druhé části po zkopírování `.env.example` do `.env` spusťte `docker compose up -d`. Po dokončení `dashboard-init` otevřete odkaz z pole `dashboardUrl` ve výstupu `docker compose logs --tail 10 dashboard-init`. [Postup startu a kontroly](../HOWTO.md#postup-nasazení).

Po nalezení shodného obsahu vrátí služba `action: skipped`. Pokud objekt chybí nebo se od exportu liší, provede import s přepsáním projektových objektů a znovu ověří všech 11 položek. Návratový kód 1 znamená, že nasazení nebylo potvrzeno. Při opravě chybného souboru znovu použijte `docker compose up -d`. Sledujte konkrétní důvod v logu služby. Při nesouladu popisu prostoru `energy-project` služba zastaví operaci kvůli možné kolizi s cizím prostorem.

Ruční úprava projektového panelu uvnitř `energy-project` bude při dalším spuštění s aktuálním exportem vrácena. Trvalou změnu vytvořte v prostoru určeném k editaci. Zachovejte původní zdrojová ID a typy vizualizací. Použijte níže uvedený API export se závislostmi a s `excludeExportDetails: true`, pak soubor uložte na cestu `DASHBOARD_EXPORT_HOST_FILE`. Při startu se porovnají hodnoty a reference. Pořadí objektů v souboru ani časové značky zapsané exportérem nemění výsledek porovnání. SHA-256 v logu umožňuje přiřadit výsledek ke konkrétním bajtům souboru. Vyhrazený prostor je určen pro obsah spravovaný projektem. Vlastní dashboardy lze udržovat v jiných prostorech.

## Export a volitelný ruční import

Export vznikl ve zdrojovém prostoru voláním `POST /s/energy-stage-a/api/saved_objects/_export` s hlavičkou `kbn-xsrf: true` a následujícím tělem. Souborem NDJSON je přímo odpověď Kibany. [Oficiální API exportu](https://www.elastic.co/docs/api/kibana/operation/operation-post-saved-objects-export).

```json
{
  "objects": [{ "type": "dashboard", "id": "de-energy-2023-2024" }],
  "includeReferencesDeep": true,
  "excludeExportDetails": true
}
```

Následující ruční postup slouží pro diagnostiku nebo editaci ve vlastním pracovním prostoru.

1. Spusťte Elastic Stack a vyčkejte na vytvoření a naplnění obou indexů. Použijte [návod pro druhou část](../HOWTO.md).
2. V pracovním prostoru otevřete **Stack Management → Saved Objects → Import** a vyberte [energy-dashboard.ndjson](energy-dashboard.ndjson). Při opakovaném ručním importu zvolte přepsání existujících objektů. Pro stejná kalendářní období jako v projektovém prostoru použijte v pracovním prostoru stejné `dateFormat:tz`.
3. V **Dashboards** otevřete **Německá elektroenergetika 2023–2024** a zkontrolujte osm panelů a uložený rozsah. Při zkoušce kratšího intervalu zadejte 1. května 2024 od 13:00 do 13:59:59.999 v pásmu `Europe/Berlin`. Po kontrole obnovte celý zdrojový rozsah. [Výsledky a snímky](README.md).

V izolované zkoušce jsme importovali export přes `POST /s/energy-stage-a-check/api/saved_objects/_import?overwrite=true` jako formulář se souborem. Import vrátil 11 objektů (dashboard, osm Lens a dva datové pohledy) a Kibana při souběhu se zdrojovým prostorem na téže instanci přidělila nové cílové identifikátory. Opakování importu vrátilo stejných 11 cílových identifikátorů. Pro přímý odkaz na importovaný dashboard je rozhodující identifikátor z odpovědi importu. Snímky jsme pořídili v Edge přímo z importovaného dashboardu. [Správa uložených objektů](https://www.elastic.co/docs/explore-analyze/find-and-organize/saved-objects), [číselný protokol](dashboard-verification.json).

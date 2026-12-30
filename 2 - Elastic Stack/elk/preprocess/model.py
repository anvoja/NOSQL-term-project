"""Normalized CSV layout, source contracts and document identities."""

import csv
import json
from pathlib import Path

TEMPLATES = Path("/templates")
YEARS = (2023, 2024)
DIGESTS = {
    "consumption_2023.csv": "8dc7830ac8bae84bae7aa2998c53c616ebf122769d1a306e4b418da58b05af75",
    "consumption_2024.csv": "ca773d58710a305d059c6c918be3453e7ecd7c9cd4a756540f6c0d98b6a74a8b",
    "generation_2023.csv": "8fb88656d48e8b31125862c592e959295e25022dc90dab71f763a783d346e336",
    "generation_2024.csv": "189a3fb24e889c5d23f9976d0bd0fe534802f214d3b6a239d70eabf9dccb28f4",
    "weather_2023.csv": "1b07dd8493c87a9e09cd739f5e014081762340f834d6d9b79cc00204e5d6f2b3",
    "weather_2024.csv": "9c5328785f3eff80f4d13fd362633064483a401bf2715cabac3d8c88f4b8c49d",
}
CONSUMPTION = {
    "grid load": "grid_load_mwh",
    "Grid load incl. hydro pumped storage": "grid_load_including_pumping_mwh",
    "Hydro pumped storage": "pumped_storage_consumption_mwh",
    "Residual load": "residual_load_mwh",
}
GENERATION = {
    "Biomass": "biomass_mwh",
    "Hydropower": "hydropower_mwh",
    "Wind offshore": "wind_offshore_mwh",
    "Wind onshore": "wind_onshore_mwh",
    "Photovoltaics": "photovoltaics_mwh",
    "Other renewable": "other_renewables_mwh",
    "Nuclear": "nuclear_generation_mwh",
    "Lignite": "lignite_mwh",
    "Hard coal": "hard_coal_mwh",
    "Fossil gas": "fossil_gas_mwh",
    "Hydro pumped storage": "pumped_storage_generation_mwh",
    "Other conventional": "other_conventional_mwh",
}
RENEWABLE = tuple(GENERATION.values())[:6]
ANALYTICAL = tuple(
    "nuclear_generation_analytical_mwh" if field == "nuclear_generation_mwh" else field
    for field in GENERATION.values()
)
WEATHER = {
    "temperature_2m (°C)": "temperature_2m_c",
    "relative_humidity_2m (%)": "relative_humidity_2m_pct",
    "apparent_temperature (°C)": "apparent_temperature_c",
    "precipitation (mm)": "precipitation_mm",
    "cloud_cover (%)": "cloud_cover_pct",
    "wind_speed_10m (km/h)": "wind_speed_10m_kmh",
    "wind_speed_100m (km/h)": "wind_speed_100m_kmh",
}
RADIATION = "shortwave_radiation_sum_mj_m2"
LOCATIONS = dict(zip("012345", ("Hamburg", "Berlin", "Köln", "Frankfurt am Main", "München", "Dresden")))
INDEXES = {
    "consumption": "energy-consumption",
    "generation": "energy-generation",
    "weather": "energy-weather",
    "weather-daily": "energy-weather-daily",
    "hourly": "energy-hourly",
}
COUNTS = dict(zip(INDEXES.values(), (17544, 17544, 105264, 4386, 17544)))
INPUTS = {
    f"{kind}-{year}": (kind,) if kind != "weather" else ("weather", "weather-daily")
    for kind in ("consumption", "generation", "weather") for year in YEARS
} | {"energy-hourly": ("hourly",)}


def template(index):
    with (TEMPLATES / f"{index}.json").open(encoding="utf-8") as file:
        return json.load(file)


def mappings(index):
    return template(index)["template"]["mappings"]["properties"]


def columns(kinds):
    fields = {}
    for kind in kinds:
        fields.update(mappings(INDEXES[kind]))
    result = ["record_type", *fields]
    if "location" in fields:
        result[result.index("location"):result.index("location") + 1] = ["latitude", "longitude"]
    return result


def document_id(doc):
    return "|".join([doc["region_code"], *([doc["location_id"]] if "location_id" in doc else []),
                     doc.get("timestamp_utc", doc.get("weather_date"))])


def key_value(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False) if isinstance(value, list) else (
        str(value).lower() if isinstance(value, bool) else value
    )


def write_rows(file, kinds, records):
    fields = columns(kinds)
    writer = csv.DictWriter(file, fields, lineterminator="\n")
    for kind, doc in records:
        row = dict(doc, record_type=kind)
        if "location" in row:
            location = row.pop("location")
            row.update(latitude=location["lat"], longitude=location["lon"])
        writer.writerow({key: key_value(value) for key, value in row.items()})


def read_rows(file, kinds):
    for row in csv.DictReader(file, fieldnames=columns(kinds)):
        kind = row.pop("record_type")
        if kind not in kinds or None in row:
            raise ValueError(f"Unexpected normalized CSV layout for {kinds}")
        yield INDEXES[kind], row

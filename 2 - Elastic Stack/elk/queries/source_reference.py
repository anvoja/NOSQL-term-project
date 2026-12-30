"""Rebuild the analytical inputs directly from the six archived CSV files."""

import csv
import hashlib
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from itertools import groupby
from statistics import fmean
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
YEARS = {2023: 8760, 2024: 8784}
LOCATIONS = dict(enumerate(("Hamburg", "Berlin", "Köln", "Frankfurt am Main", "München", "Dresden")))
RENEWABLES = ("Biomass", "Hydropower", "Wind offshore", "Wind onshore", "Photovoltaics", "Other renewable")
GENERATION = (*RENEWABLES, "Nuclear", "Lignite", "Hard coal", "Fossil gas", "Hydro pumped storage",
              "Other conventional")
ENERGY_SUFFIX = " [MWh] Calculated resolutions"


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Hour:
    timestamp: datetime
    local: datetime
    grid_load_mwh: float
    residual_load_mwh: float
    wind_onshore_mwh: float
    wind_offshore_mwh: float
    photovoltaics_mwh: float
    renewable_generation_mwh: float
    total_generation_mwh: float
    mean_temperature_2m_c: float
    mean_wind_speed_100m_kmh: float

    @property
    def wind_generation_mwh(self):
        return self.wind_onshore_mwh + self.wind_offshore_mwh


def read_energy(path, year, columns):
    values = {}
    previous = datetime(year, 1, 1, tzinfo=BERLIN).astimezone(UTC) - timedelta(hours=1)
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter=";"):
            local = datetime.strptime(row["Start date"], "%b %d, %Y %I:%M %p")
            possible_starts = {local.replace(tzinfo=BERLIN, fold=fold).astimezone(UTC) for fold in (0, 1)}
            stamp = previous + timedelta(hours=1)
            require(local.year == year and stamp in possible_starts
                    and stamp.astimezone(BERLIN).replace(tzinfo=None) == local,
                    f"{path.name}: unexpected SMARD hour {local}")
            previous = stamp
            measures = {}
            for name in columns:
                token = row[name + ENERGY_SUFFIX]
                if token == "-" and name == "Nuclear":
                    require(year == 2024 and stamp >= datetime(2024, 1, 30, 11, tzinfo=UTC),
                            f"{path.name}: unexpected missing nuclear generation")
                    measures[name] = None
                else:
                    value = float(token.replace(",", ""))
                    require(math.isfinite(value), f"{path.name}: invalid measure {name}")
                    measures[name] = value
            values[stamp] = measures
    require(len(values) == YEARS[year], f"{path.name}: incomplete coverage")
    return values


def read_weather(path, year):
    with path.open(encoding="utf-8-sig", newline="") as file:
        blocks = [list(lines) for filled, lines in groupby(file, key=lambda line: bool(line.strip())) if filled]
    require(len(blocks) == 3, f"{path.name}: expected metadata, hourly and daily blocks")
    locations = {}
    for row in csv.DictReader(blocks[0]):
        location = int(row["location_id"])
        offset_seconds = int(row["utc_offset_seconds"])
        require(location in LOCATIONS and location not in locations and offset_seconds == 3600,
                f"{path.name}: unexpected weather metadata")
        locations[location] = timezone(timedelta(seconds=offset_seconds))
    require(locations.keys() == LOCATIONS.keys(), f"{path.name}: missing location metadata")

    by_hour = defaultdict(dict)
    july_midday = defaultdict(list)
    for row in csv.DictReader(blocks[1]):
        location = int(row["location_id"])
        clock = datetime.fromisoformat(row["time"])
        require(clock.isoformat(timespec="minutes") == row["time"] and clock.tzinfo is None
                and clock.year == year and clock.minute == 0,
                f"{path.name}: unexpected source_time format or hour")
        stamp = clock.replace(tzinfo=locations[location]).astimezone(UTC)
        observation = tuple(float(row[key]) for key in
                            ("temperature_2m (°C)", "cloud_cover (%)", "wind_speed_100m (km/h)"))
        require(location not in by_hour[stamp] and all(math.isfinite(value) for value in observation),
                f"{path.name}: duplicate or invalid weather observation")
        by_hour[stamp][location] = observation
        if clock.month == 7 and clock.hour == 12:
            july_midday[(year, location)].append(observation)
    require(len(by_hour) == YEARS[year] and all(points.keys() == LOCATIONS.keys() for points in by_hour.values()),
            f"{path.name}: incomplete hourly weather coverage")
    require(len(july_midday) == 6 and all(len(rows) == 31 for rows in july_midday.values()),
            f"{path.name}: incomplete July midday weather coverage")
    return by_hour, july_midday


def read_sources(data_dir):
    hours, midday, digests = [], {}, {}
    for year in YEARS:
        load_path = data_dir / "consumption" / f"consumption_{year}.csv"
        produced_path = data_dir / "generation" / f"generation_{year}.csv"
        weather_path = data_dir / "weather" / f"weather_{year}.csv"
        loads = read_energy(load_path, year, ("grid load", "Residual load"))
        generation = read_energy(produced_path, year, GENERATION)
        weather, july = read_weather(weather_path, year)
        midday.update(july)
        require(loads.keys() == generation.keys() == weather.keys(), f"{year}: mismatched UTC keys")
        require(sum(row["Nuclear"] is None for row in generation.values()) == (8076 if year == 2024 else 0),
                f"{year}: unexpected number of missing nuclear values")
        for stamp, load in loads.items():
            generated = generation[stamp]
            points = weather[stamp].values()
            hours.append(Hour(
                stamp, stamp.astimezone(BERLIN), load["grid load"], load["Residual load"],
                generated["Wind onshore"], generated["Wind offshore"], generated["Photovoltaics"],
                math.fsum(generated[key] for key in RENEWABLES),
                math.fsum(0 if value is None else value for value in generated.values()),
                fmean(point[0] for point in points), fmean(point[2] for point in points),
            ))
        for path in (load_path, produced_path, weather_path):
            with path.open("rb") as file:
                digests[path.name] = hashlib.file_digest(file, "sha256").hexdigest()
    return hours, midday, digests

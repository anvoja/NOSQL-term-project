"""Reproduce the audited joins and publish seven immutable normalized inputs."""

import csv
import hashlib
import json
import os
import re
import resource
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo

from model import (ANALYTICAL, CONSUMPTION, DIGESTS, GENERATION, INPUTS,
                   LOCATIONS, RADIATION, RENEWABLE, WEATHER, YEARS, write_rows)

BERLIN = ZoneInfo("Europe/Berlin")
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
NUMBER = re.compile(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?\Z")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def number(token, label, *, negative=False, grouped=False):
    require(NUMBER.fullmatch(token) and (grouped or "," not in token),
            f"{label}: invalid decimal")
    value = Decimal(token.replace(",", ""))
    require(negative or value >= 0, f"{label}: negative value")
    return value


def source(root, kind, year):
    return root / kind / f"{kind}_{year}.csv"


def iso_hour(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def year_bounds(year, zone):
    return (datetime(year, 1, 1, tzinfo=zone).astimezone(UTC),
            datetime(year + 1, 1, 1, tzinfo=zone).astimezone(UTC))


def local_time(token):
    match = re.fullmatch(r"([A-Z][a-z]{2}) ([0-9]{1,2}), ([0-9]{4}) ([0-9]{1,2}):00 (AM|PM)", token)
    require(match is not None, "Invalid SMARD local time")
    month, day, year, hour, half = match.groups()
    require(1 <= int(hour) <= 12, "Invalid SMARD clock hour")
    return datetime(int(year), MONTHS.index(month) + 1, int(day), int(hour) % 12 + 12 * (half == "PM"))


def energy(path, kind, year):
    fields = CONSUMPTION if kind == "consumption" else GENERATION
    expected, end = year_bounds(year, BERLIN)
    missing = 0
    common = {"region_code": "DE", "source_year": year, "source_file": path.name}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, delimiter=";", strict=True)
        header = ["Start date", "End date", *(f"{name} [MWh] Calculated resolutions" for name in fields)]
        require(next(reader, []) == header, f"{path.name}: unexpected header")
        for line, row in enumerate(reader, 2):
            label = f"{path.name}:{line}"
            require(len(row) == len(header), f"{label}: unexpected length")
            start_text, end_text, *tokens = row
            start = local_time(start_text)
            require(local_time(end_text) == start + HOUR, f"{label}: invalid source interval")
            # The monotonically advancing physical clock selects the correct fold.
            require(expected < end and start == expected.astimezone(BERLIN).replace(tzinfo=None),
                    f"{label}: missing, duplicate or out-of-order local hour")
            doc = dict(common, source_start=start_text, source_end=end_text,
                       timestamp_utc=iso_hour(expected), interval_end_utc=iso_hour(expected + HOUR))
            for field, token in zip(fields.values(), tokens, strict=True):
                if field == "nuclear_generation_mwh":
                    is_missing = token == "-"
                    audited = year == 2024 and expected >= datetime(2024, 1, 30, 11, tzinfo=UTC)
                    require(is_missing == audited, f"{label}: unexpected nuclear availability")
                    missing += is_missing
                    value = None if is_missing else number(token, label, grouped=True)
                    doc.update(nuclear_source_token=token, nuclear_missing_in_source=is_missing,
                               nuclear_generation_analytical_mwh=Decimal(0) if is_missing else value)
                    doc[field] = value
                else:
                    doc[field] = number(token, label, grouped=True, negative=field == "residual_load_mwh")
            yield doc
            expected += HOUR
    require(expected == end, f"{path.name}: incomplete coverage")
    require(missing == (8076 if kind == "generation" and year == 2024 else 0),
            f"{path.name}: incorrect nuclear missing count")


def weather(path, year):
    with path.open(encoding="utf-8-sig", newline="") as file:
        blocks = [list(rows) for nonempty, rows in
                  groupby(csv.reader(file, strict=True), key=bool) if nonempty]
    meta_header = ["location_id", "latitude", "longitude", "elevation", "utc_offset_seconds",
                   "timezone", "timezone_abbreviation"]
    require(len(blocks) == 3 and blocks[0][0] == meta_header
            and blocks[1][0] == ["location_id", "time", *WEATHER]
            and blocks[2][0] == ["location_id", "time", "shortwave_radiation_sum (MJ/m²)"],
            f"{path.name}: unexpected section headers")
    locations = {}
    for row in blocks[0][1:]:
        require(len(row) == len(meta_header), f"{path.name}: malformed location")
        key, lat, lon, elevation, offset, zone, abbreviation = row
        require(key in LOCATIONS and key not in locations and (offset, zone, abbreviation)
                == ("3600", "Europe/Berlin", "GMT+1"), f"{path.name}: invalid location metadata")
        point = {"lat": number(lat, path.name, negative=True), "lon": number(lon, path.name, negative=True)}
        require(-90 <= point["lat"] <= 90 and -180 <= point["lon"] <= 180, f"{path.name}: invalid coordinates")
        locations[key] = dict(location_id=key, location_name=LOCATIONS[key], location=point,
                              elevation_m=number(elevation, path.name, negative=True),
                              utc_offset_seconds=int(offset), source_timezone=zone,
                              source_timezone_abbreviation=abbreviation)
    require(locations.keys() == LOCATIONS.keys(), f"{path.name}: incomplete locations")
    common = {"region_code": "DE", "source_year": year, "source_file": path.name}
    start = datetime(year, 1, 1)
    days_in_year = (date(year + 1, 1, 1) - start.date()).days
    for kind, rows, step, size in (("weather", blocks[1], HOUR, days_in_year * 24),
                                   ("weather-daily", blocks[2], DAY, days_in_year)):
        per_location = Counter()
        for line, row in enumerate(rows[1:], 2):
            label = f"{path.name}:{kind}:{line}"
            require(len(row) == len(rows[0]), f"{label}: unexpected length")
            key, stamp, *tokens = row
            require(key in locations and per_location[key] < size, f"{label}: extra or unrecognized location")
            expected = start + per_location[key] * step
            expected_text = expected.isoformat(timespec="minutes") if step == HOUR else expected.date().isoformat()
            require(stamp == expected_text, f"{label}: missing, duplicate or out-of-order weather time")
            per_location[key] += 1
            doc = dict(common, **locations[key], weather_date=expected.date().isoformat())
            if step == HOUR:
                fixed = timezone(timedelta(seconds=locations[key]["utc_offset_seconds"]))
                doc.update(source_time=stamp, timestamp_utc=iso_hour(expected.replace(tzinfo=fixed).astimezone(UTC)))
                for field, value in zip(WEATHER.values(), tokens, strict=True):
                    numeric = number(value, label, negative=field.endswith("_c"))
                    if field.endswith("_pct"):
                        require(0 <= numeric <= 100 and numeric == int(numeric), f"{label}: invalid percent")
                        numeric = int(numeric)
                    doc[field] = numeric
            else:
                doc[RADIATION] = number(tokens[0], label)
            yield kind, doc
        require(per_location == dict.fromkeys(LOCATIONS, size), f"{path.name}: incomplete {kind} coverage")


def publish(target, write):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                         dir=target.parent, delete=False) as file:
            temporary = Path(file.name)
            write(file)
        sha = digest(temporary)
        if target.is_file() and digest(target) == sha:
            return sha, False
        temporary.chmod(0o644)
        os.replace(temporary, target)
        return sha, True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def prepare(root, output):
    for kind in ("consumption", "generation", "weather"):
        for year in YEARS:
            path = source(root, kind, year)
            require(digest(path) == DIGESTS[path.name], f"{path.name}: SHA-256 mismatch")
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"inputs": DIGESTS, "normalized": {}}
    yearly = {}
    geography = {}

    def save(pipeline, records):
        sha, changed = publish(output / f"{pipeline}.csv",
                               lambda file: write_rows(file, INPUTS[pipeline], records))
        manifest["normalized"][pipeline] = sha
        print(f"{pipeline}: {'published' if changed else 'unchanged'}", flush=True)

    def integrated():
        for year in YEARS:
            energy_docs = {}
            for kind in ("consumption", "generation"):
                path = source(root, kind, year)
                energy_docs[kind] = {doc["timestamp_utc"]: doc for doc in energy(path, kind, year)}
                save(f"{kind}-{year}", ((kind, doc) for doc in energy_docs[kind].values()))
            hourly = defaultdict(dict)
            path = source(root, "weather", year)

            def weather_records():
                for kind, doc in weather(path, year):
                    key = doc["location_id"]
                    point = tuple(doc[name] for name in ("location_name", "location", "elevation_m",
                                                         "utc_offset_seconds", "source_timezone",
                                                         "source_timezone_abbreviation"))
                    require(geography.setdefault(key, point) == point, f"{path.name}: location changed")
                    if kind == "weather":
                        points = hourly[doc["timestamp_utc"]]
                        require(key not in points, f"{path.name}: duplicate weather key")
                        points[key] = tuple(doc[field] for field in WEATHER.values())
                    yield kind, doc

            save(f"weather-{year}", weather_records())
            consumption = energy_docs["consumption"]
            generation = energy_docs["generation"]
            require(consumption.keys() == generation.keys(), f"{year}: energy join keys differ")
            # Weather years use a fixed offset. The audited Berlin source starts and ends in winter.
            require(consumption.keys() == hourly.keys(), f"{year}: weather and energy join keys differ")
            totals = [Decimal(0), Decimal(0), Decimal(0)]
            for stamp, load in consumption.items():
                produced = generation[stamp]
                points = hourly[stamp]
                require(points.keys() == LOCATIONS.keys(), f"{stamp}: incomplete weather join")
                local = datetime.fromisoformat(stamp).astimezone(BERLIN)
                doc = {field: load[field] for field in CONSUMPTION.values()}
                doc.update({field: produced[field] for field in
                            (*GENERATION.values(), "nuclear_generation_analytical_mwh", "nuclear_missing_in_source")})
                renewable = sum(doc[field] for field in RENEWABLE)
                total = sum(doc[field] for field in ANALYTICAL)
                totals = [value + delta for value, delta in zip(totals, (doc["grid_load_mwh"], total, renewable))]
                doc.update(region_code="DE", source_year=year, timestamp_utc=stamp,
                           interval_end_utc=load["interval_end_utc"],
                           source_files=[load["source_file"], produced["source_file"], path.name],
                           weather_location_count=len(points), renewable_generation_mwh=renewable,
                           total_generation_mwh=total, local_hour=local.hour, local_weekday=local.isoweekday(),
                           local_month=local.month, is_weekend=local.isoweekday() >= 6,
                           wind_generation_mwh=doc["wind_onshore_mwh"] + doc["wind_offshore_mwh"],
                           generation_load_difference_mwh=total - doc["grid_load_mwh"])
                doc.update({f"mean_{field}": sum(values) / Decimal(len(points))
                            for field, values in zip(WEATHER.values(), zip(*points.values(), strict=True), strict=True)})
                yield "hourly", doc
            yearly[year] = [str(value) for value in totals]

    save("energy-hourly", integrated())
    manifest["annual_totals_mwh"] = yearly
    publish(output / "manifest.json", lambda file: json.dump(manifest, file, sort_keys=True, indent=2))


if __name__ == "__main__":
    started = time.monotonic()
    try:
        prepare(Path(os.environ.get("RAW_DIR", "/raw")), Path(os.environ.get("NORMALIZED_DIR", "/normalized")))
    except (ValueError, KeyError, OSError, csv.Error) as error:
        sys.exit(f"Preprocessing failed: {error}")
    print(json.dumps({"preprocess_seconds": round(time.monotonic() - started, 2),
                      "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}), flush=True)

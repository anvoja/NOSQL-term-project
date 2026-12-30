"""Verify the stored documents, independently of the Logstash write path."""

import base64
import csv
import fcntl
import hashlib
import json
import math
import os
import resource
import sys
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from model import (ANALYTICAL, COUNTS, DIGESTS, INDEXES, INPUTS, LOCATIONS, RENEWABLE,
                   WEATHER, document_id, mappings, read_rows, template)

NORMALIZED = Path("/normalized")
LOGSTASH_DATA = Path("/logstash-data")
PENDING = Path("/pending")
RESULT = Path("/verification/import-check.json")
ES = "http://elasticsearch:9200"
LOGSTASH = "http://logstash:9600"
BERLIN = ZoneInfo("Europe/Berlin")
ANNUAL_MWH = {
    2023: (Decimal("458381732.25"), Decimal("453550339.50"), Decimal("251591371.25")),
    2024: (Decimal("465502857.78"), Decimal("437654476.75"), Decimal("256183993.25")),
}
COORDINATES = dict(zip(LOCATIONS, ((53.532513, 9.980879), (52.54833, 13.407822),
                                 (50.931458, 6.910714), (50.08787, 8.653846),
                                 (48.119507, 11.55), (51.072056, 13.709677))))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(path, body=None, *, base=ES, text=False, method=None):
    headers = {"Content-Type": "application/json"}
    if base == ES:
        credential = f"elastic:{os.environ['ELASTIC_PASSWORD']}".encode()
        headers["Authorization"] = "Basic " + base64.b64encode(credential).decode("ascii")
    request = Request(base + path, headers=headers,
                      data=None if body is None else json.dumps(body).encode(), method=method)
    try:
        with urlopen(request, timeout=15) as result:
            return result.read().decode("utf-8") if text else json.load(result)
    except HTTPError as error:
        raise ValueError(f"{request.get_method()} {path}: HTTP {error.code}") from None
    except (TimeoutError, URLError):
        raise ConnectionError(f"{request.get_method()} {path}: connection failed") from None


def expected_document(row, fields):
    doc = {}
    for field, rule in fields.items():
        kind = rule["type"]
        if kind == "geo_point":
            doc[field] = {key: float(row[name]) for key, name in (("lat", "latitude"), ("lon", "longitude"))}
        elif field == "source_files":
            doc[field] = json.loads(row[field])
        elif kind == "double":
            doc[field] = None if row[field] == "" and field == "nuclear_generation_mwh" else float(row[field])
        elif kind in {"byte", "short", "integer"}:
            doc[field] = int(row[field])
        elif kind == "boolean":
            require(row[field] in {"true", "false"}, f"Invalid expected boolean {field}")
            doc[field] = row[field] == "true"
        else:
            doc[field] = row[field]
    return doc


def expected(index, files, fields):
    documents = {}
    for pipeline, kinds in INPUTS.items():
        if index not in (INDEXES[kind] for kind in kinds):
            continue
        with files[pipeline].open(encoding="utf-8", newline="") as file:
            for target, row in read_rows(file, kinds):
                if target != index:
                    continue
                doc = expected_document(row, fields)
                key = document_id(doc)
                require(key not in documents, f"{index}/{key}: duplicate expected natural key")
                documents[key] = doc
    require(len(documents) == COUNTS[index], f"{index}: unexpected expected data size")
    return documents


def normalized_files():
    manifest = json.loads((NORMALIZED / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["inputs"] == DIGESTS and manifest["normalized"].keys() == INPUTS.keys(),
            "Normalized manifest does not describe the audited inputs")
    files, sizes = {}, {}
    for pipeline in INPUTS:
        path = NORMALIZED / f"{pipeline}.csv"
        with path.open("rb") as file:
            sha = hashlib.file_digest(file, "sha256").hexdigest()
        require(sha == manifest["normalized"][pipeline], f"{pipeline}: normalized SHA-256 mismatch")
        with path.open(encoding="utf-8", newline="") as file:
            sizes[pipeline] = sum(1 for _ in csv.reader(file))
        files[pipeline] = path
    require(sum(sizes.values()) == sum(COUNTS.values()), "Normalized total is inconsistent")
    return files, sizes


def check_ingestion_errors(pipelines):
    rejects = LOGSTASH_DATA / "ingest-rejected.jsonl"
    require(not rejects.exists() or rejects.stat().st_size == 0, "Logstash reported rejected normalized records")
    for pipeline, stats in pipelines.items():
        info = stats.get("dead_letter_queue", {})
        # Logstash 9.6 reports the one-byte header of an empty active segment.
        require(info.get("queue_size_in_bytes", 0) <= 1 and info.get("dropped_events", 0) == 0
                and info.get("expired_events", 0) == 0 and info.get("last_error", "no errors") == "no errors",
                f"{pipeline}: Logstash dead-letter queue has errors")
        for plugin in stats.get("plugins", {}).get("outputs", []):
            if plugin["name"] == "file":
                require(plugin["events"]["in"] == 0, f"{pipeline}: Logstash rejected normalized records")
            require(plugin.get("documents", {}).get("dlq_routed", 0) == 0,
                    f"{pipeline}: Elasticsearch rejected documents to the dead-letter queue")


def write_outcomes(pipelines):
    results = {}
    for pipeline, stats in pipelines.items():
        outcome = Counter()
        for plugin in stats["plugins"]["outputs"]:
            if plugin["name"] != "elasticsearch":
                continue
            metrics = plugin.get("documents", {})
            created = metrics.get("successes", 0)
            # With no drop_error_types and a clean DLQ, 12.1.6 counts 409 here.
            conflicts = metrics.get("non_retryable_failures", 0)
            outcome.update(created=created, create_conflicts=conflicts, retried=metrics.get("retryable_failures", 0))
        results[pipeline] = dict(outcome)
    return results


def read_plan():
    plan = json.loads((PENDING / "current" / "plan.json").read_text(encoding="utf-8"))
    require(plan["status"] in {"ready", "verified"}, plan.get("error", "Import planning failed"))
    return plan


@contextmanager
def plan_lock():
    with (PENDING / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_json(path, report):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")
    Path(file.name).replace(path)


def retire_plan(plan):
    # Do not retire a newer batch if another Compose invocation published one.
    with plan_lock():
        active = (PENDING / "current").resolve()
        require(active.parent == PENDING and active.name == plan["batch_id"], "Import plan changed during verification")
        for pipeline in INPUTS:
            (active / f"{active.name}-{pipeline}.csv").unlink(missing_ok=True)
        write_json(active / "plan.json", dict(plan, status="verified"))


def wait_for_import(plan):
    timeout = int(os.environ.get("VERIFY_TIMEOUT_SECONDS", "900"))
    require(1 <= timeout <= 3600, "Invalid verification timeout")
    deadline = time.monotonic() + timeout
    report_at = 0
    sizes = {key: counts["pending"] for key, counts in plan["pipelines"].items()}
    if plan["status"] == "verified":
        sizes = dict.fromkeys(sizes, 0)
    while True:
        response = api("/_node/stats/pipelines", base=LOGSTASH)
        pipelines = response["pipelines"]
        check_ingestion_errors(pipelines)
        metrics = write_outcomes(pipelines)
        same_process = response["ephemeral_id"] == plan["logstash_baseline"].get("ephemeral_id")
        prior = plan["logstash_baseline"]["pipelines"] if same_process else {}
        output = {}
        outcomes = {}
        for pipeline in sizes:
            emitted = pipelines.get(pipeline, {}).get("events", {}).get("out", 0)
            before = prior.get(pipeline, {})
            output[pipeline] = 0 if plan["status"] == "verified" else emitted - before.get("events_out", 0)
            outcomes[pipeline] = {
                key: (0 if plan["status"] == "verified" else metrics.get(pipeline, {}).get(key, 0) - before.get(key, 0))
                for key in ("created", "create_conflicts", "retried")
            }
            require(0 <= output[pipeline] <= sizes[pipeline], f"{pipeline}: unexpected input records for this plan")
        if output == sizes:
            for pipeline, writes in outcomes.items():
                require(min(writes.values()) >= 0 and writes["created"] + writes["create_conflicts"] == output[pipeline],
                        f"{pipeline}: unresolved Elasticsearch write outcomes")
            api(f"/{','.join(COUNTS)}/_refresh", method="POST")
            return output, outcomes
        if time.monotonic() >= deadline:
            raise ValueError(f"Import timeout, Logstash output counts: {output}")
        if time.monotonic() >= report_at:
            print(json.dumps({"state": "waiting", "pipeline_events_out": output}), flush=True)
            report_at = time.monotonic() + 15
        time.sleep(2)


def documents(index):
    page = api(f"/{index}/_search?scroll=60s", {"size": 1000, "sort": ["_doc"], "track_total_hits": True})
    scroll = page.get("_scroll_id")
    try:
        while True:
            require(not page.get("timed_out") and page["_shards"]["failed"] == 0, f"{index}: incomplete search")
            hits = page["hits"]["hits"]
            if not hits:
                break
            yield from hits
            page = api("/_search/scroll", {"scroll": "60s", "scroll_id": scroll})
            scroll = page.get("_scroll_id", scroll)
    finally:
        if scroll:
            api("/_search/scroll", {"scroll_id": [scroll]}, method="DELETE")


def same(actual, wanted):
    if isinstance(wanted, float):
        return type(actual) is float and actual == wanted
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and actual.keys() == wanted.keys() and all(
            same(actual[key], value) for key, value in wanted.items())
    return type(actual) is type(wanted) and actual == wanted


def compare_document(index, hit, wanted):
    key, actual = hit["_id"], hit["_source"]
    require(wanted is not None, f"{index}/{key}: unexpected or repeated stored ID")
    require(actual.keys() == wanted.keys(), f"{index}/{key}: source fields disagree")
    for field in wanted:
        require(same(actual[field], wanted[field]), f"{index}/{key}: conflicting content in {field}")
    require(key == document_id(actual), f"{index}/{key}: natural key disagrees")
    return actual


def inspect_index(index, files):
    definition = template(index)["template"]
    fields = mappings(index)
    installed = api(f"/_index_template/{index}")["index_templates"][0]["index_template"]
    require(installed["index_patterns"] == [index], f"{index}: unexpected template pattern")
    simulated = api(f"/_index_template/_simulate_index/{index}", method="POST")["template"]
    current = api(f"/{index}")[index]
    for label, config in (("installed", installed["template"]), ("simulated", simulated), ("effective", current)):
        require(config["mappings"] == definition["mappings"], f"{index}: {label} mapping drift")
        settings = config["settings"].get("index", config["settings"])
        require(str(settings["number_of_shards"]) == "1" and str(settings["number_of_replicas"]) == "0",
                f"{index}: {label} shard configuration drift")
    pending = expected(index, files, fields)
    for hit in documents(index):
        yield compare_document(index, hit, pending.pop(hit["_id"], None))
    require(not pending, f"{index}: missing {len(pending)} expected documents")


def verify():
    started = time.monotonic()
    files, sizes = normalized_files()
    plan = read_plan()
    require({key: value["pending"] + value["skipped"] for key, value in plan["pipelines"].items()} == sizes,
            "Import plan does not match normalized input sizes")
    pipeline_output, outcomes = wait_for_import(plan)
    indexing_observed_seconds = round(time.monotonic() - started, 2)
    weather_hours = defaultdict(dict)
    weather_days = Counter()
    daily = set()
    nuclear = Counter()
    bounds = defaultdict(lambda: [None, None])
    autumn = defaultdict(Counter)
    spring = defaultdict(set)
    annual = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    input_annual = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    counts = Counter()
    # Check all sources first so the final scan can compare actual indexed joins.
    for index in COUNTS:
        for doc in inspect_index(index, files):
            counts[index] += 1
            year = doc["source_year"]
            stamp = doc.get("timestamp_utc")
            if stamp:
                span = bounds[(index, year)]
                span[:] = [min(span[0] or stamp, stamp), max(span[1] or stamp, stamp)]
            if index in {"energy-weather", "energy-weather-daily"}:
                key = doc["location_id"]
                lat, lon = COORDINATES[key]
                require(doc["location"] == {"lat": lat, "lon": lon} and doc["location_name"] == LOCATIONS[key],
                        f"{index}/{document_id(doc)}: unexpected geographic metadata")
                day = (key, doc["weather_date"])
                if stamp:
                    local = datetime.fromisoformat(doc["source_time"])
                    require(local.date().isoformat() == day[1] and
                            local - timedelta(hours=1) == datetime.fromisoformat(stamp).replace(tzinfo=None),
                            f"{index}/{document_id(doc)}: fixed-offset mismatch")
                    weather_days[day] += 1
                    weather_hours[stamp][key] = tuple(doc[field] for field in WEATHER.values())
                else:
                    daily.add(day)
                continue
            if index in {"energy-generation", "energy-hourly"}:
                missing = doc["nuclear_missing_in_source"]
                nuclear[(index, year)] += missing
                raw, analytical = doc["nuclear_generation_mwh"], doc["nuclear_generation_analytical_mwh"]
                require((missing and year == 2024 and raw is None and analytical == 0)
                        or (not missing and analytical == raw), f"{index}/{stamp}: invalid analytical nuclear value")
            local = datetime.fromisoformat(stamp).astimezone(BERLIN)
            require(local.year == year and datetime.fromisoformat(doc["interval_end_utc"])
                    - datetime.fromisoformat(stamp) == timedelta(hours=1), f"{index}/{stamp}: invalid civil interval")
            if local.hour == 2 and local.month == 10 and local.day >= 25 and local.weekday() == 6:
                autumn[(index, year)][local.fold] += 1
            if local.month == 3 and local.day >= 25 and local.weekday() == 6:
                spring[(index, year)].add(local.hour)
            if index == "energy-consumption":
                input_annual[year][0] += Decimal(str(doc["grid_load_mwh"]))
            elif index == "energy-generation":
                input_annual[year][1] += sum(Decimal(str(doc[field])) for field in ANALYTICAL)
                input_annual[year][2] += sum(Decimal(str(doc[field])) for field in RENEWABLE)
            else:
                points = weather_hours.pop(stamp, {})
                require(points.keys() == LOCATIONS.keys() and doc["weather_location_count"] == len(points),
                        f"{index}/{stamp}: weather coverage differs")
                for field, values in zip(WEATHER.values(), zip(*points.values(), strict=True), strict=True):
                    mean = math.fsum(values) / len(points)
                    require(math.isclose(doc[f"mean_{field}"], mean, abs_tol=1e-12), f"{stamp}: wrong mean {field}")
                require((doc["local_hour"], doc["local_weekday"], doc["local_month"], doc["is_weekend"])
                        == (local.hour, local.isoweekday(), local.month, local.isoweekday() >= 6),
                        f"{stamp}: wrong local calendar")
                total = sum(Decimal(str(doc[field])) for field in ANALYTICAL)
                renewable = sum(Decimal(str(doc[field])) for field in RENEWABLE)
                load = Decimal(str(doc["grid_load_mwh"]))
                wind = Decimal(str(doc["wind_onshore_mwh"])) + Decimal(str(doc["wind_offshore_mwh"]))
                for field, value in (("total_generation_mwh", total), ("renewable_generation_mwh", renewable),
                                     ("wind_generation_mwh", wind), ("generation_load_difference_mwh", total - load)):
                    require(Decimal(str(doc[field])) == value, f"{stamp}: wrong derived energy {field}")
                for i, value in enumerate((load, total, renewable)):
                    annual[year][i] += value
        print(json.dumps({"index": index, "verified_documents": counts[index]}), flush=True)
    require(not weather_hours and daily == weather_days.keys() and set(weather_days.values()) == {24},
            "Weather hourly or daily coverage differs")
    require(all(count == 1 for folds in autumn.values() for count in folds.values())
            and len(autumn) == 6 and all(folds.keys() == {0, 1} for folds in autumn.values()),
            "Autumn DST hour pairs differ")
    require(spring.keys() == autumn.keys() and all(hours == set(range(24)) - {2} for hours in spring.values()),
            "Spring DST hour coverage differs")
    for (index, year), observed in bounds.items():
        if index == "energy-weather":
            expected_span = [f"{year - 1}-12-31T23:00:00Z", f"{year}-12-31T22:00:00Z"]
        else:
            expected_span = [(datetime(boundary, 1, 1, tzinfo=BERLIN).astimezone(UTC) - delta)
                             .strftime("%Y-%m-%dT%H:%M:%SZ")
                             for boundary, delta in ((year, timedelta()), (year + 1, timedelta(hours=1)))]
        require(observed == expected_span, f"{index}/{year}: incorrect timestamp bounds")
    for index in ("energy-generation", "energy-hourly"):
        require(nuclear[(index, 2023)] == 0 and nuclear[(index, 2024)] == 8076, f"{index}: nuclear count differs")
    require({year: tuple(values) for year, values in annual.items()} == ANNUAL_MWH
            and input_annual == annual, "Annual totals differ from the original CSV analysis")
    app_health = api(f"/_cluster/health/{','.join(COUNTS)}?level=indices")
    require(app_health["number_of_nodes"] == 1 and app_health["status"] == "green" and app_health["active_primary_shards"] == 5
            and app_health["active_shards"] == 5 and not app_health["unassigned_shards"],
            "Application shard allocation is unhealthy")
    report = {
        "status": "passed", "counts": dict(counts), "total": sum(counts.values()),
        "effective_templates_and_mappings_verified": list(COUNTS), "pipeline_events_out": pipeline_output,
        "pipeline_write_outcomes": outcomes,
        "import_summary": {
            "attempted": sum(value["created"] + value["create_conflicts"] + value["retried"]
                             for value in outcomes.values()),
            "created": sum(value["created"] for value in outcomes.values()),
            "skipped": sum(sizes.values()) if plan["status"] == "verified" else plan["skipped"],
            "create_conflicts": sum(value["create_conflicts"] for value in outcomes.values()),
            "content_conflicts": 0,
            "retried": sum(value["retried"] for value in outcomes.values()),
        },
        "planning_seconds": plan["planning_seconds"],
        "annual_totals_mwh": {year: list(map(str, totals)) for year, totals in annual.items()},
        "missing_source_nuclear_2024": nuclear[("energy-generation", 2024)],
        "utc_bounds": {f"{index}/{year}": span for (index, year), span in bounds.items()},
        "autumn_dst_folds": {f"{index}/{year}": dict(folds) for (index, year), folds in autumn.items()},
        "spring_dst_local_hours": {f"{index}/{year}": sorted(hours) for (index, year), hours in spring.items()},
        "weather_locations_per_hour": 6, "application_health": app_health,
        "cluster_health": api("/_cluster/health"),
        "cat": {name: api(f"/_cat/{name}?v", text=True) for name in ("indices", "shards", "allocation")},
        "verification_seconds": round(time.monotonic() - started, 2),
        "indexing_observed_from_verify_seconds": indexing_observed_seconds,
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }
    retire_plan(plan)
    return report


if __name__ == "__main__":
    try:
        report = verify()
    except (ValueError, KeyError, TypeError, OSError, csv.Error) as error:
        report = {"status": "failed", "error": str(error)}
    write_json(RESULT, report)
    print(json.dumps({"result": str(RESULT), "status": report["status"], "error": report.get("error")}), flush=True)
    sys.exit(0 if report["status"] == "passed" else 1)

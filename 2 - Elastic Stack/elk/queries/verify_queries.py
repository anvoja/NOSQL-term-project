"""Capture Kibana Console responses and check them against the archived CSVs."""

import argparse
import base64
import csv
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from source_reference import BERLIN, LOCATIONS, YEARS, read_sources, require

HERE = Path(__file__).resolve().parent
FILES = {
    "Q1": "q1-peak-demand.json",
    "Q2": "q2-demand-profiles.json",
    "Q3": "q3-july-weather.json",
    "Q4": "q4-monthly-renewables.json",
    "Q5": "q5-negative-residual.json",
    "Q6-ESQL": "q6-wind-esql.json",
    "Q6-DSL": "q6-wind-dsl.json",
}
WIND_COLUMNS = (
    "wind_bin", "hours", "avg_wind_speed_kmh", "avg_wind_generation_mwh", "avg_onshore_mwh",
    "avg_offshore_mwh", "wind_sum_mwh", "total_generation_sum_mwh", "wind_share_pct",
)
REL_TOL = 1e-10
ABS_TOL = 1e-8
PERCENTILE_TOL_MWH = 200
PERCENTILE_RANK_TOL = 0.01


def utc_text(stamp):
    return stamp.isoformat(timespec="seconds").replace("+00:00", "Z")


def close(actual, expected, label):
    if expected is None:
        require(actual is None, f"{label}: expected a missing value")
    else:
        require(type(actual) in {int, float} and math.isclose(actual, expected, rel_tol=REL_TOL, abs_tol=ABS_TOL),
                f"{label}: actual {actual}, reference {expected}")


def verify_search(result, expected_hits):
    require(not result["timed_out"] and result["_shards"]["failed"] == 0, "Incomplete search response")
    require(result["hits"]["total"] == {"value": expected_hits, "relation": "eq"},
            f"Unexpected total hits: {result['hits']['total']}")


def check_keys(buckets, expected, label, key="key"):
    require([bucket[key] for bucket in buckets] == list(expected), f"{label}: missing, extra or unordered buckets")


def check_hit(hit, reference, fields, label):
    source = hit["_source"]
    stamp = utc_text(reference.timestamp)
    require(hit["_index"] == "energy-hourly" and hit["_id"] == f"DE|{stamp}" and source["timestamp_utc"] == stamp,
            f"{label}: wrong document or timestamp")
    require(source.keys() == {"timestamp_utc", *fields}, f"{label}: unexpected fields")
    for field in fields:
        close(source[field], getattr(reference, field), f"{label}/{field}")
    return source


def check_peaks(result, hours):
    verify_search(result, len(hours))
    years = result["aggregations"]["by_year"]["buckets"]
    check_keys(years, YEARS, "Q1")
    first = {}
    fields = ("grid_load_mwh", "mean_temperature_2m_c", "wind_generation_mwh",
              "photovoltaics_mwh", "renewable_generation_mwh")
    for bucket in years:
        year = bucket["key"]
        rows = [hour for hour in hours if hour.local.year == year]
        top = sorted(rows, key=lambda hour: (-hour.grid_load_mwh, hour.timestamp))[:10]
        hits = bucket["peak_hours"]["hits"]["hits"]
        require(bucket["doc_count"] == len(rows) and len(hits) == 10, f"Q1/{year}: incorrect result size")
        for rank, (hit, hour) in enumerate(zip(hits, top, strict=True), 1):
            source = check_hit(hit, hour, fields, f"Q1/{year}/{rank}")
            (clock,) = hit["fields"]["local_time"]
            require(datetime.fromisoformat(clock).isoformat() == hour.local.isoformat(),
                    f"Q1/{year}/{rank}: incorrect local time or UTC offset")
            if rank == 1:
                first[year] = dict(source, local_time=clock)
    return {"peak_rows": 20, "highest_load_per_year": first}


def percentile(ordered, fraction):
    """Linear interpolation on the sorted sample, as in the notebook's Pandas tooling."""
    position = fraction * (len(ordered) - 1)
    lower, upper = math.floor(position), math.ceil(position)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def check_profiles(result, hours):
    verify_search(result, len(hours))
    groups = defaultdict(list)
    for hour in hours:
        groups[(hour.local.hour, hour.local.isoweekday() >= 6)].append(hour.grid_load_mwh)
    buckets = result["aggregations"]["by_hour"]["buckets"]
    check_keys(buckets, range(24), "Q2")
    max_errors = {"50.0": 0.0, "95.0": 0.0}
    for bucket in buckets:
        hour = bucket["key"]
        means = {}
        for key, weekend in (("weekday", False), ("weekend", True)):
            actual = bucket[key]
            loads = sorted(groups[(hour, weekend)])
            require(actual["doc_count"] == len(loads), f"Q2/{hour}/{key}: wrong count")
            means[key] = fmean(loads)
            close(actual["avg_load"]["value"], means[key], f"Q2/{hour}/{key}/avg")
            for name, estimate in actual["percentiles_load"]["values"].items():
                fraction = float(name) / 100
                reference = percentile(loads, fraction)
                error = abs(estimate - reference)
                low = percentile(loads, fraction - PERCENTILE_RANK_TOL)
                high = percentile(loads, fraction + PERCENTILE_RANK_TOL)
                require(error <= PERCENTILE_TOL_MWH and low - ABS_TOL <= estimate <= high + ABS_TOL,
                        f"Q2/{hour}/{key}/P{name}: actual {estimate}, reference {reference},"
                        f" allowed rank interval [{low}, {high}]")
                max_errors[name] = max(max_errors[name], error)
            require(actual["percentiles_load"]["values"].keys() == max_errors.keys(), f"Q2/{hour}/{key}: percentiles")
        require(bucket["doc_count"] == sum(bucket[key]["doc_count"] for key in means), f"Q2/{hour}: incomplete profile")
        close(bucket["weekday_minus_weekend"]["value"], means["weekday"] - means["weekend"], f"Q2/{hour}/difference")
    return {"local_hours": len(buckets), "percentiles_checked": 96, "max_percentile_error_mwh": max_errors}


def check_weather(result, midday):
    verify_search(result, sum(map(len, midday.values())))
    buckets = result["aggregations"]["by_year"]["buckets"]
    check_keys(buckets, YEARS, "Q3")
    for bucket in buckets:
        year = bucket["key"]
        locations = bucket["by_location"]["buckets"]
        check_keys(locations, map(str, LOCATIONS), f"Q3/{year}")
        require(bucket["doc_count"] == 31 * len(LOCATIONS), f"Q3/{year}: wrong annual count")
        for site in locations:
            location = int(site["key"])
            temperatures, clouds, winds = zip(*midday[(year, location)], strict=True)
            require(site["doc_count"] == len(temperatures), f"Q3/{year}/{location}: wrong observation count")
            names = site["location_name"]["buckets"]
            require(names == [{"key": LOCATIONS[location], "doc_count": len(temperatures)}],
                    f"Q3/{year}/{location}: wrong location name")
            for field, value in (("avg_temperature", fmean(temperatures)), ("max_temperature", max(temperatures)),
                                 ("avg_cloud_cover", fmean(clouds)), ("avg_wind_speed", fmean(winds))):
                close(site[field]["value"], value, f"Q3/{year}/{location}/{field}")
    return {"year_location_buckets": len(midday), "observations": result["hits"]["total"]["value"]}


def months(result, hours, label):
    verify_search(result, len(hours))
    reference = defaultdict(list)
    for hour in hours:
        reference[hour.local.strftime("%Y-%m")].append(hour)
    buckets = result["aggregations"]["by_month"]["buckets"]
    check_keys(buckets, sorted(reference), label, key="key_as_string")
    for bucket in buckets:
        key = bucket["key_as_string"]
        start = datetime.fromisoformat(key + "-01").replace(tzinfo=BERLIN)
        require(bucket["key"] == int(start.timestamp() * 1000), f"{label}/{key}: not a Berlin calendar month")
        require(bucket["doc_count"] == len(reference[key]), f"{label}/{key}: wrong hour count")
        yield key, bucket, reference[key]


def check_coverage(result, hours):
    count = 0
    for key, bucket, rows in months(result, hours, "Q4"):
        load = math.fsum(row.grid_load_mwh for row in rows)
        renewables = math.fsum(row.renewable_generation_mwh for row in rows)
        close(bucket["load_mwh"]["value"], load, f"Q4/{key}/load")
        close(bucket["renewables_mwh"]["value"], renewables, f"Q4/{key}/renewables")
        close(bucket["coverage_pct"]["value"], 100 * renewables / load, f"Q4/{key}/coverage")
        count += 1
    return {"months": count}


def check_residual(result, hours):
    year_counts, excess, stamps = Counter(), Counter(), []
    fields = ("residual_load_mwh", "grid_load_mwh", "wind_generation_mwh", "photovoltaics_mwh")
    for key, bucket, rows in months(result, hours, "Q5"):
        negatives = sorted((row for row in rows if row.residual_load_mwh < 0), key=lambda row: row.timestamp)
        negative = bucket["negative_hours"]
        require(negative["doc_count"] == len(negatives), f"Q5/{key}: wrong negative hour count")
        hits = negative["hours"]["hits"]["hits"]
        require(len(hits) == len(negatives), f"Q5/{key}: truncated negative-hour detail")
        for hit, row in zip(hits, negatives, strict=True):
            stamps.append(check_hit(hit, row, fields, f"Q5/{key}"))
        signed = math.fsum(row.residual_load_mwh for row in negatives)
        close(negative["negative_sum_mwh"]["value"], signed, f"Q5/{key}/signed sum")
        close(bucket["min_residual_mwh"]["value"], min(row.residual_load_mwh for row in rows), f"Q5/{key}/minimum")
        close(bucket["excess_mwh"]["value"], -signed, f"Q5/{key}/excess")
        close(bucket["negative_pct"]["value"], 100 * len(negatives) / len(rows), f"Q5/{key}/percent")
        year_counts[key[:4]] += negative["doc_count"]
        excess[key[:4]] += bucket["excess_mwh"]["value"]
    minimum = min(stamps, key=lambda row: row["residual_load_mwh"])
    require(year_counts == {"2023": 51, "2024": 75}, "Q5: independent hard count controls differ")
    require((minimum["residual_load_mwh"], minimum["timestamp_utc"]) == (-8323.75, "2024-05-01T11:00:00Z"),
            "Q5: independent hard minimum control differs")
    gaps = [row.residual_load_mwh - (row.grid_load_mwh - row.wind_generation_mwh - row.photovoltaics_mwh)
            for row in hours]
    sign_mismatches = sum((row.residual_load_mwh < 0) != (row.wind_generation_mwh + row.photovoltaics_mwh > row.grid_load_mwh)
                          for row in hours)
    return {"negative_hours_by_year": dict(year_counts), "excess_mwh_by_year": dict(excess), "minimum": minimum,
            "max_residual_identity_error_mwh": max(map(abs, gaps)), "residual_sign_mismatches": sign_mismatches}


def check_wind(esql, dsl, hours):
    require([column["name"] for column in esql["columns"]] == list(WIND_COLUMNS) and not esql.get("is_partial", False),
            "Q6: incomplete ES|QL response or incorrect columns")
    groups = defaultdict(list)
    for hour in hours:
        speed = hour.mean_wind_speed_100m_kmh
        if speed >= 0:
            groups[min(50, 10 * math.floor(speed / 10))].append(hour)
    verify_search(dsl, sum(map(len, groups.values())))
    esql_rows = [dict(zip(WIND_COLUMNS, row, strict=True)) for row in esql["values"]]
    dsl_rows = [
        {"wind_bin": int(bucket["key"]), "hours": bucket["doc_count"],
         **{key: bucket.get(key, {}).get("value") for key in WIND_COLUMNS[2:]}}
        for bucket in dsl["aggregations"]["by_speed"]["buckets"]
    ]
    for language, data in (("ES|QL", esql_rows), ("DSL", dsl_rows)):
        check_keys(data, sorted(groups), f"Q6/{language}", key="wind_bin")
    differences = dict.fromkeys(WIND_COLUMNS[2:], 0.0)
    for eq, dq in zip(esql_rows, dsl_rows, strict=True):
        bound = eq["wind_bin"]
        group = groups[bound]
        require(eq["hours"] == dq["hours"] == len(group), f"Q6/{bound}: wrong count")
        wind = math.fsum(row.wind_generation_mwh for row in group)
        total = math.fsum(row.total_generation_mwh for row in group)
        expected = (
            fmean(row.mean_wind_speed_100m_kmh for row in group), fmean(row.wind_generation_mwh for row in group),
            fmean(row.wind_onshore_mwh for row in group), fmean(row.wind_offshore_mwh for row in group),
            wind, total, 100 * wind / total if total > 0 else None,
        )
        for key, value in zip(WIND_COLUMNS[2:], expected, strict=True):
            close(eq[key], value, f"Q6/ES|QL/{bound}/{key}")
            close(dq[key], value, f"Q6/DSL/{bound}/{key}")
            close(eq[key], dq[key], f"Q6/equivalence/{bound}/{key}")
            if value is not None:
                differences[key] = max(differences[key], abs(eq[key] - dq[key]))
    boundary_counts = {bound: sum(hour.mean_wind_speed_100m_kmh == bound for hour in hours)
                       for bound in range(0, 51, 10)}
    return {"equivalent": True, "bins": esql_rows, "max_language_difference": differences,
            "hours_exactly_on_boundaries": boundary_counts}


def console_requests(path):
    blocks = re.split(r"^# (Q[1-5]|Q6-ESQL|Q6-DSL) —[^\n]*\n",
                      path.read_text(encoding="utf-8"), flags=re.M)
    require(blocks[1::2] == list(FILES), "Expected six numbered questions and exactly seven Console requests")
    for question, block in zip(blocks[1::2], blocks[2::2], strict=True):
        clean = "\n".join(line for line in block.splitlines() if not line.startswith("#")).strip()
        request, body = clean.split("\n", 1)
        method, endpoint = request.split()
        require((method == "GET" and endpoint.endswith("/_search")) or (method, endpoint) == ("POST", "/_query"),
                f"{question}: expected an analytical read request")
        # Kibana Console supports triple-quoted strings. Its proxy takes ordinary JSON.
        body = re.sub(r'"""(.*?)"""', lambda match: json.dumps(match[1]), body, flags=re.S)
        yield question, method, endpoint, json.loads(body)


def call(url, method="GET", body=None, headers=None):
    try:
        request = Request(url, method=method, headers=headers or {},
                          data=None if body is None else json.dumps(body).encode())
        with urlopen(request, timeout=60) as response:
            return json.load(response)
    except HTTPError as error:
        details = json.load(error)
        reason = details.get("error", details.get("message", ""))
        if isinstance(reason, dict):
            reason = reason.get("reason", reason.get("type"))
        raise ValueError(f"{method} returned HTTP {error.code}: {reason}") from None
    except (TimeoutError, URLError):
        raise ValueError(f"{method} could not reach {url}") from None


def capture(args):
    token = base64.b64encode(f"elastic:{os.environ['ELASTIC_PASSWORD']}".encode()).decode("ascii")
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json",
               "kbn-xsrf": "analytical-verification", "x-elastic-internal-origin": "Kibana"}
    versions = {
        "elasticsearch": call(args.elasticsearch_url + "/", headers=headers)["version"]["number"],
        "kibana": call(args.kibana_url + "/api/status", headers=headers)["version"]["number"],
        "logstash": call(args.logstash_url + "/")["version"],
    }
    require(len(set(versions.values())) == 1, f"Different installed versions: {versions}")
    responses = {}
    for question, method, endpoint, body in console_requests(HERE / "queries.txt"):
        params = urlencode({"path": endpoint.lstrip("/"), "method": method})
        try:
            responses[question] = call(args.kibana_url + "/api/console/proxy?" + params, "POST", body, headers)
        except ValueError as error:
            raise ValueError(f"{question} {method} {endpoint}: {error}") from None
    return responses, versions


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=HERE.parent.parent / "data")
    parser.add_argument("--results-dir", type=Path, default=HERE.parent.parent / "results")
    parser.add_argument("--capture", action="store_true", help="Execute all requests through Kibana Console")
    parser.add_argument("--elasticsearch-url", default="http://elasticsearch:9200")
    parser.add_argument("--kibana-url", default="http://kibana:5601")
    parser.add_argument("--logstash-url", default="http://logstash:9600")
    args = parser.parse_args()
    if args.capture:
        responses, versions = capture(args)
    else:
        responses = {name: json.loads((args.results_dir / file).read_text(encoding="utf-8"))
                     for name, file in FILES.items()}
    hours, midday, digests = read_sources(args.data_dir)
    report = {
        "status": "passed",
        "source_sha256": digests,
        "tolerances": {"relative": REL_TOL, "absolute": ABS_TOL, "percentile_mwh": PERCENTILE_TOL_MWH,
                       "percentile_fraction_rank": PERCENTILE_RANK_TOL},
        "requests_verified": list(FILES),
        "questions": {
            "Q1": check_peaks(responses["Q1"], hours),
            "Q2": check_profiles(responses["Q2"], hours),
            "Q3": check_weather(responses["Q3"], midday),
            "Q4": check_coverage(responses["Q4"], hours),
            "Q5": check_residual(responses["Q5"], hours),
            "Q6": check_wind(responses["Q6-ESQL"], responses["Q6-DSL"], hours),
        },
    }
    if args.capture:
        args.results_dir.mkdir(parents=True, exist_ok=True)
        for name, file in FILES.items():
            save(args.results_dir / file, responses[name])
        report.update(stack_versions=versions, captured_utc=datetime.now(UTC).isoformat(),
                      request_transport="Kibana Dev Tools Console proxy")
        save(args.results_dir / "analytical-verification.json", report)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, csv.Error) as error:
        sys.exit(f"Verification failed: {error}")

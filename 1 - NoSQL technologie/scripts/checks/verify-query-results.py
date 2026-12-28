"""Verify the MongoDB evidence against the original NDJSON exports."""

import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from math import isclose
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
REPAIRS = {"FORMWORK_REPAIR", "REINFORCEMENT_REPAIR", "PRODUCT_REPAIR"}
ZONE = ZoneInfo("Europe/Prague")
JULY_START = datetime.fromisoformat("2025-06-30T22:00:00+00:00")
JULY_END = datetime.fromisoformat("2025-07-31T22:00:00+00:00")


def decode_special(value):
    if "$date" in value:
        return datetime.fromisoformat(value["$date"])
    if "$numberDecimal" in value:
        return Decimal(value["$numberDecimal"])
    return value


def read_lines(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line, parse_float=Decimal, object_hook=decode_special) for line in file]


def assert_result(label, reference, source, database):
    if source != reference or database != source:
        raise ValueError(f"{label}: expected {reference}, source {source}, MongoDB {database}")
    print(f"{label}: {database}")


def percent(part, total):
    return Fraction(100 * part, total) if total else None


def check_weekly(rows, inspections):
    counts = defaultdict(Counter)
    types = {row["inspection_type"] for row in inspections}
    for row in inspections:
        local_day = row["inspected_at"].astimezone(ZONE).date()
        monday = local_day - timedelta(days=local_day.weekday())
        counts[row["inspection_type"], monday]["inspections"] += 1
        counts[row["inspection_type"], monday]["unsuccessful"] += row["result"] in {"FAILED", "REJECTED"}
    first = datetime(2024, 12, 30).date()
    last = datetime(2025, 12, 29).date()
    weeks = [first + timedelta(weeks=n) for n in range((last - first).days // 7 + 1)]
    by_key = {(row["inspectionType"], row["weekStart"]): row for row in rows}
    if len(rows) != len(by_key) or set(by_key) != {(kind, week.isoformat()) for kind in types for week in weeks}:
        raise ValueError("Q9: missing or duplicate keys in the calendar grid")
    for kind in types:
        rates = []
        for week in weeks:
            row = by_key[kind, week.isoformat()]
            count = counts[kind, week]
            assert row["inspections"] == count["inspections"] and row["unsuccessful"] == count["unsuccessful"]
            rate = percent(count["unsuccessful"], count["inspections"])
            rates.append(rate)
            known = [number for number in rates[-4:] if number is not None]
            average = sum(known) / len(known) if known else None
            assert row["windowWeeks"] == min(len(rates), 4) and row["observedWeeks"] == len(known)
            assert row["partialCalendarWeek"] == (week in (first, last))
            for field, expected in (("weeklyFailurePct", rate), ("fourWeekAvgPct", average)):
                assert (row[field] is None if expected is None else isclose(row[field], expected, abs_tol=1e-10))


def main():
    products = read_lines(ROOT / "data/products.json")
    operations = read_lines(ROOT / "data/production_records.json")
    inspections = read_lines(ROOT / "data/inspections.json")
    results = read_lines(ROOT / "results/mongodb-queries-01-11.jsonl")
    by_query = {row["query"]: row["rows"] for row in results}
    assert [row["query"] for row in results] == list(range(1, 12))
    assert all(by_query.values())
    with (ROOT / "results/mongodb-query-12.json").open(encoding="utf-8") as file:
        benchmark = json.load(file, object_hook=decode_special)

    completed = [row for row in products if row["status"] == "COMPLETED"]
    assert_result("Q1 completed products", 13969, len(completed), sum(row["products"] for row in by_query[1]))
    completed_types = Counter(row["product_type"] for row in completed)
    assert completed_types == {row["productType"]: row["products"] for row in by_query[1]}

    intervals = {}
    labor = Counter()
    concreting = {}
    completed_concreting = set()
    repair_minutes = 0
    repair_allocations = defaultdict(Fraction)
    inspection_by_id = {row["_id"]: row for row in inspections}
    for row in operations:
        identifier, operation = row["product_id"], row["operation"]
        if operation == "CONCRETING":
            concreting[identifier] = row["started_at"]
        if row["finished_at"] is None:
            continue
        if operation == "CONCRETING":
            completed_concreting.add(identifier)
        milliseconds = (row["finished_at"] - row["started_at"]) // timedelta(milliseconds=1)
        minutes = Fraction(milliseconds, 60000)
        person_minutes = minutes * len(row["workers"])
        labor[operation] += person_minutes
        if operation in {"FORMWORK", "REINFORCEMENT"}:
            intervals[identifier, operation] = (row["started_at"], row["finished_at"])
        if operation in REPAIRS:
            repair_minutes += person_minutes
            defects = inspection_by_id[row["triggered_by_inspection_id"]]["defects"]
            for defect in defects:
                repair_allocations[defect["code"]] += Fraction(person_minutes, len(defects))
    assert_result("Q2 person-minutes", 5158783, sum(labor.values()), sum(row["totalLaborMinutes"] for row in by_query[2]))
    assert labor == {row["operation"]: row["totalLaborMinutes"] for row in by_query[2]}
    terminal = [row for row in products if row["status"] in {"COMPLETED", "REJECTED"}
                and row["_id"] in completed_concreting]
    assert_result("Q3 terminal products", 14040, len(terminal), sum(row["products"] for row in by_query[3]))

    overlaps = 0
    for row in products:
        left = intervals.get((row["_id"], "FORMWORK"))
        right = intervals.get((row["_id"], "REINFORCEMENT"))
        overlaps += bool(left and right and min(left[1], right[1]) > max(left[0], right[0]))
    assert_result("Q4 positive overlaps", 13780, overlaps, sum(row["productsWithOverlap"] for row in by_query[4]))

    success = defaultdict(dict)
    for row in inspections:
        if row["result"] == "PASSED" and row["inspection_type"] != "FINAL_INSPECTION":
            success[row["product_id"]][row["inspection_type"]] = row["inspected_at"]
    waiting = [start - max(success[identifier].values()) for identifier, start in concreting.items()
               if len(success[identifier]) == 2]
    assert_result("Q5 concreting products", 14094, len(waiting), sum(row["products"] for row in by_query[5]))
    assert_result("Q5 negative waits", 0, sum(delay < timedelta() for delay in waiting),
                  sum(row["negativeWaits"] for row in by_query[5]))

    defective = [row for row in inspections if row["defects"]]
    q6 = by_query[6][0]
    assert_result("Q6 defects", 3080, sum(len(row["defects"]) for row in defective),
                  q6["overall"][0]["individualDefects"])
    assert_result("Q6 affected products", 2248, len({row["product_id"] for row in defective}),
                  q6["overall"][0]["affectedProducts"])
    assert sum(row["defects"] for row in q6["defectDetails"]) == 3080
    assert q6["overall"][0]["defectiveInspections"] == len(defective)

    first_passes = sum(row["attempt"] == 1 and row["result"] == "PASSED" for row in inspections)
    assert_result("Q7 first passes", 39820, first_passes, sum(row["passed"] for row in by_query[7]))
    assert all(row["firstInspections"] == row["passed"] + row["failed"] + row["rejected"] for row in by_query[7])

    q8 = by_query[8][0]
    assert_result("Q8 source repair person-minutes", 127749, repair_minutes, q8["overall"][0]["laborMinutesBeforeAllocation"])
    assert_result("Q8 allocated person-minutes", 127749, repair_minutes, q8["allocatedLaborMinutesTotal"])
    assert q8["overall"][0]["unsupportedDefectCounts"] == 0
    units = q8["allocationUnitsPerPersonMinute"]
    assert repair_allocations == {row["defectCode"]: Fraction(row["allocatedUnits"]) / units for row in q8["byCode"]}

    assert_result("Q9 inspections", 44613, len(inspections), sum(row["inspections"] for row in by_query[9]))
    unsuccessful = sum(row["result"] in {"FAILED", "REJECTED"} for row in inspections)
    assert_result("Q9 unsuccessful", 2456, unsuccessful, sum(row["unsuccessful"] for row in by_query[9]))
    check_weekly(by_query[9], inspections)

    differences = [row["completed_at"] - row["schedule"]["planned_finish"] for row in completed]
    assert_result("Q10 completed products", 13969, len(differences), sum(row["products"] for row in by_query[10]))
    for key, reference, signs in (
        ("delayed", 6783, (difference > timedelta() for difference in differences)),
        ("early", 7169, (difference < timedelta() for difference in differences)),
        ("onTime", 17, (difference == timedelta() for difference in differences)),
    ):
        assert_result(f"Q10 {key}", reference, sum(signs), sum(row[key] for row in by_query[10]))

    q11 = by_query[11][0]
    rejected = [row for row in products if row["status"] == "REJECTED"]
    rejected_counts = Counter(row["order"]["id"] for row in rejected)
    terminal_counts = Counter(row["order"]["id"] for row in products if row["status"] in {"COMPLETED", "REJECTED"})
    weights = defaultdict(Decimal)
    for row in rejected:
        weights[row["order"]["id"]] += row["weight_kg"]
    overall = q11["overall"][0]
    assert_result("Q11 rejected products", 71, len(rejected), overall["rejectedProducts"])
    assert_result("Q11 orders with rejection", 59, len(rejected_counts), overall["ordersWithRejection"])
    assert_result("Q11 rejected weight kg", Decimal("293284.3"), sum(weights.values()), overall["rejectedWeightKg"])
    ordered = sorted(terminal_counts, key=lambda key: (-percent(rejected_counts[key], terminal_counts[key]), -weights[key], key))
    assert [row["orderId"] for row in q11["topOrders"]] == ordered[:10]

    july = [row for row in inspections if row["inspection_type"] == "FINAL_INSPECTION"
            and JULY_START <= row["inspected_at"] < JULY_END]
    assert_result("Q12 July final inspections", 1305, len(july), benchmark["resultCount"])
    assert benchmark["query"] == 12 and benchmark["identicalResults"] and "idx_inspections_type_date" not in benchmark["restoredIndexes"]
    for mode in ("baseline", "indexed"):
        measurements = benchmark[mode]["measurements"]
        assert len(measurements) >= 5 and all(row["nReturned"] == len(july) for row in measurements)


if __name__ == "__main__":
    main()

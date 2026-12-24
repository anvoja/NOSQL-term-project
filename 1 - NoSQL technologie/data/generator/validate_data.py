"""Independently verify the exported synthetic data and report observed statistics."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from model import (
    COLLECTIONS, INSPECTIONS, INSPECTOR_ROLES, OPERATION_ROLES, REGULAR, REPAIRS,
    RESULTS, STATUSES, Calendar, Document, Table, arguments, employees, load_config, parse_date, tables,
)

SCHEMAS = {
    "products": {
        "_id": int,
        "order": {"id": str, "position": str, "quantity_index": int},
        "product_type": str,
        "dimensions": {"length_mm": int, "width_mm": int, "height_mm": int},
        "material": {"concrete_grade": str, "concrete_volume_m3": float, "reinforcement_kg": float},
        "weight_kg": float,
        "production_location": {"hall": str, "line": str, "table": str},
        "schedule": {"planned_start": "date", "planned_finish": "date", "planned_dispatch": "date"},
        "demolded_at": ("date", None),
        "completed_at": ("date", None),
        "status": str,
    },
    "production_records": {
        "_id": int, "product_id": int, "operation": str, "station": str, "shift": str,
        "started_at": "date", "finished_at": ("date", None), "workers": [int],
        "triggered_by_inspection_id": (int, None),
    },
    "inspections": {
        "_id": int, "product_id": int, "production_record_id": int, "inspection_type": str,
        "inspected_at": "date", "inspector_id": int, "result": str, "attempt": int,
        "defects": [{"code": str, "severity": str, "repairable": bool}],
    },
}

MAX_BYTES = 100_000_000


def decode(value: Any, schema: Any, path: str) -> Any:
    """Check exact JSON fields and types, converting only date values."""
    if isinstance(schema, tuple):
        return None if value is None else decode(value, schema[0], path)
    if schema == "date":
        try:
            return parse_date(value)
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected an object")
        if value.keys() != schema.keys():
            raise ValueError(f"{path}: missing {sorted(schema.keys() - value.keys())}, "
                             f"unexpected {sorted(value.keys() - schema.keys())}")
        return {key: decode(value[key], rule, f"{path}.{key}") for key, rule in schema.items()}
    if isinstance(schema, list):
        if not isinstance(value, list):
            raise ValueError(f"{path}: expected an array")
        return [decode(item, schema[0], f"{path}[{index}]") for index, item in enumerate(value)]
    if type(value) is not schema:
        raise ValueError(f"{path}: expected {schema.__name__}, got {type(value).__name__}")
    if (schema is float and not math.isfinite(value)) or (schema is str and not value.strip()):
        raise ValueError(f"{path}: expected a finite number or a non-blank string")
    return value


class Findings:
    def __init__(self) -> None:
        self.total = 0
        self.examples: list[str] = []

    def check(self, condition: bool, subject: str, message: str) -> bool:
        if not condition:
            self.total += 1
            if len(self.examples) < 40:
                self.examples.append(f"{subject}: {message}")
        return condition


def load_data(directory: Path, findings: Findings) -> tuple[dict[str, dict[int, Document]], Document]:
    data = {}
    stats = {}
    for collection in COLLECTIONS:
        path = directory / f"{collection}.json"
        size = path.stat().st_size
        documents: dict[int, Document] = {}
        data[collection] = documents
        if not findings.check(size < MAX_BYTES, path.name, f"{size} bytes must be below {MAX_BYTES}"):
            continue
        previous = 0
        count = 0
        with path.open(encoding="utf-8") as source:
            for count, line in enumerate(source, 1):
                subject = f"{path.name}:{count}"
                try:
                    record = decode(json.loads(line), SCHEMAS[collection], subject)
                except (ValueError, KeyError) as error:
                    findings.check(False, subject, str(error))
                    continue
                identifier = record["_id"]
                findings.check(identifier > 0 and identifier > previous, subject,
                               f"ID {identifier} is not positive and strictly increasing")
                findings.check(identifier not in documents, subject, f"duplicate _id {identifier}")
                previous = identifier
                documents[identifier] = record
        findings.check(count > 0, path.name, "expected at least one Extended JSON document")
        stats[collection] = {"documents": count, "bytes": size}
    findings.check(any(s["documents"] >= 5000 for s in stats.values()), "datasets",
                   "at least one file must contain 5,000 documents")
    return data, stats


class Validator:
    def __init__(self, config: Document, data: dict[str, dict[int, Document]], findings: Findings) -> None:
        self.config = config
        self.calendar = Calendar(config)
        self.products = data["products"]
        self.operations = data["production_records"]
        self.inspections = data["inspections"]
        self.findings = findings
        self.tables = {table.table: table for table in tables(config)}
        self.employees = employees(config)
        self.by_product: defaultdict[int, list[Document]] = defaultdict(list)
        self.inspections_by_product: defaultdict[int, list[Document]] = defaultdict(list)
        self.repairs_by_inspection: dict[int, Document] = {}
        self.work: defaultdict[int, list[tuple[datetime, datetime, str]]] = defaultdict(list)
        self.station_use: defaultdict[str, list[tuple[datetime, datetime, str]]] = defaultdict(list)
        self.table_use: defaultdict[str, list[tuple[datetime, datetime, str]]] = defaultdict(list)

    def check(self, condition: bool, subject: str, message: str) -> bool:
        return self.findings.check(condition, subject, message)

    def actual(self, timestamp: datetime) -> bool:
        return self.calendar.start <= timestamp < self.calendar.cutoff

    def inside_shift(self, start: datetime, end: datetime, shift_name: str) -> bool:
        return any(shift.name == shift_name and shift.start <= start < end <= shift.end
                   for shift in self.calendar.shifts(self.calendar.local_date(start)))

    def check_products(self) -> None:
        positions: dict[tuple[str, str], tuple] = {}
        order_positions: set[tuple[str, str, int]] = set()
        for identifier, product in self.products.items():
            label = f"products/{identifier}"
            order = product["order"]
            position = (order["id"], order["position"])
            quantity = (*position, order["quantity_index"])
            self.check(quantity not in order_positions and quantity[-1] > 0, label, f"invalid order-position-quantity {quantity}")
            order_positions.add(quantity)

            kind = product["product_type"]
            dimensions, material = product["dimensions"], product["material"]
            signature = (kind, tuple(dimensions.items()), tuple(material.items()), product["weight_kg"])
            self.check(positions.setdefault(position, signature) == signature, label,
                       f"technical characteristics differ within order position {position}")
            location = product["production_location"]
            table = self.tables.get(location["table"])
            if self.check(table is not None, label, f"unknown table {location['table']}"):
                self.check((table.hall, table.line) == (location["hall"], location["line"]), label,
                           "table does not belong to the stated hall and line")
                self.check(kind in self.config["halls"][table.hall]["product_types"], label,
                           f"{kind} is not manufactured in hall {table.hall}")
            if self.check(kind in self.config["product_types"], label, f"unknown product type {kind}"):
                self.check_physics(product, label)
            self.check(product["status"] in STATUSES, label, "unknown product status")
            schedule = product["schedule"]
            self.check(self.actual(schedule["planned_start"]) and
                       schedule["planned_start"] < schedule["planned_finish"] < schedule["planned_dispatch"],
                       label, "invalid planned dates")
            self.check(all(self.calendar.local_date(d).weekday() < 5 for d in schedule.values()),
                       label, "planned dates must be on working days")
            for field in ("demolded_at", "completed_at"):
                self.check(product[field] is None or self.actual(product[field]), label, f"{field} is outside the snapshot")

    def check_physics(self, product: Document, label: str) -> None:
        params = self.config["product_types"][product["product_type"]]
        dimensions = product["dimensions"]
        material = product["material"]
        for name, value in dimensions.items():
            low, high = params["dimensions"][name]
            self.check(value > 0 and low <= value <= high, label, f"{name} outside the configured range")
        self.check(material["concrete_grade"] in params["concrete_grades"], label, "unexpected concrete grade")
        volume = material["concrete_volume_m3"]
        steel = material["reinforcement_kg"]
        weight = product["weight_kg"]
        self.check(min(volume, steel, weight) > 0, label, "volume and weights must be positive")
        # Small tolerances account for the documented rounding of volume and weights.
        bbox = math.prod(dimensions.values()) / 1e9
        fill_min, fill_max = params["fill_fraction"]
        vol_min, vol_max = params["concrete_volume_m3"]
        self.check(vol_min <= volume <= vol_max and
                   bbox * fill_min - 0.0005 <= volume <= bbox * fill_max + 0.0005, label,
                   "concrete volume inconsistent with its envelope and fill ratio")
        steel_min, steel_max = params["reinforcement_kg_per_m3"]
        self.check(volume * steel_min - 0.051 <= steel <= volume * steel_max + 0.051, label,
                   "reinforcement weight inconsistent with the concrete volume")
        weight_min, weight_max = params["weight_kg"]
        self.check(weight_min <= weight <= weight_max and
                   abs(weight - (volume * self.config["concrete_density_kg_m3"] + steel)) <= 0.051, label,
                   "product weight inconsistent with concrete and steel")

    def check_operations(self) -> None:
        for identifier, record in self.operations.items():
            label = f"production_records/{identifier}"
            product = self.products.get(record["product_id"])
            if not self.check(product is not None, label, f"unknown product {record['product_id']}"):
                continue
            self.by_product[record["product_id"]].append(record)
            kind = record["operation"]
            valid_kind = self.check(kind in OPERATION_ROLES, label, f"unknown operation {kind}")
            start, end = record["started_at"], record["finished_at"]
            self.check(self.actual(start), label, "operation starts outside the snapshot")
            self.check(end is None or (self.actual(end) and start < end), label, "invalid operation finish")
            shift = record["shift"]
            window = next((s for s in self.calendar.shifts(self.calendar.local_date(start)) if s.name == shift), None)
            if end is None:
                self.check(window is not None and window.end >= self.calendar.cutoff, label,
                           "unfinished operation could not cross the cutoff within its shift")
            occupied_until = end if end is not None else self.calendar.cutoff
            self.check(self.inside_shift(start, occupied_until, shift), label, f"operation outside {shift} shift")

            workers = record["workers"]
            self.check(bool(workers) and len(set(workers)) == len(workers), label, "worker IDs must be unique and nonempty")
            for worker in workers:
                employee = self.employees.get(worker)
                self.check(bool(valid_kind and employee and employee.role == OPERATION_ROLES[kind] and employee.shift == shift),
                           label, f"worker {worker} has the wrong specialty or shift")
                self.work[worker].append((start, occupied_until, label))

            table = self.tables.get(product["production_location"]["table"])
            if valid_kind and table is not None:
                self.check_station(record, table, label)
            if kind in REPAIRS:
                trigger = record["triggered_by_inspection_id"]
                inspection = self.inspections.get(trigger)
                if self.check(inspection is not None, label, f"unknown triggering inspection {trigger}"):
                    stage = REPAIRS.index(kind)
                    self.check(inspection["product_id"] == record["product_id"] and
                               inspection["inspection_type"] == INSPECTIONS[stage] and
                               inspection["result"] == "FAILED" and inspection["inspected_at"] <= start,
                               label, f"invalid triggering inspection {trigger}")
                    self.check(trigger not in self.repairs_by_inspection, label, f"multiple repairs for inspection {trigger}")
                    self.repairs_by_inspection[trigger] = record
            elif valid_kind:
                self.check(record["triggered_by_inspection_id"] is None, label, "regular operation has a repair trigger")

    def check_station(self, record: Document, table: Table, label: str) -> None:
        kind = record["operation"]
        expected = (table.reinforcement_station if kind in ("REINFORCEMENT", "REINFORCEMENT_REPAIR")
                    else table.repair_station if kind == "PRODUCT_REPAIR" else table.table)
        self.check(record["station"] == expected, label, f"expected workstation {expected}")
        self.station_use[record["station"]].append((
            record["started_at"], record["finished_at"] or self.calendar.cutoff, label
        ))

    def inspection_start(self, inspection: Document) -> datetime:
        duration = self.config["inspection_minutes"][inspection["inspection_type"]]
        return inspection["inspected_at"] - timedelta(minutes=duration)

    def check_inspections(self) -> None:
        for identifier, inspection in self.inspections.items():
            label = f"inspections/{identifier}"
            product_id = inspection["product_id"]
            self.check(product_id in self.products, label, f"unknown product {product_id}")
            kind = inspection["inspection_type"]
            if not self.check(kind in INSPECTIONS, label, f"unknown inspection type {kind}"):
                continue
            self.inspections_by_product[product_id].append(inspection)
            time = inspection["inspected_at"]
            begin = self.inspection_start(inspection)
            self.check(self.actual(time) and self.actual(begin), label, "inspection outside the snapshot")
            inspector = self.employees.get(inspection["inspector_id"])
            self.check(bool(inspector and inspector.role == INSPECTOR_ROLES[kind] and
                            self.inside_shift(begin, time, inspector.shift)),
                       label, f"inspector {inspection['inspector_id']} has the wrong specialty or shift")
            self.work[inspection["inspector_id"]].append((begin, time, label))

            record = self.operations.get(inspection["production_record_id"])
            stage = INSPECTIONS.index(kind)
            attempt = inspection["attempt"]
            self.check(attempt > 0, label, "attempt must start at 1")
            expected = REGULAR[stage] if attempt == 1 else REPAIRS[stage]
            self.check(bool(record and record["product_id"] == product_id and record["operation"] == expected
                            and record["finished_at"] is not None and record["finished_at"] <= begin),
                       label, f"reference must be a finished {expected} for the same product")
            self.check_defects(inspection, label)

    def check_defects(self, inspection: Document, label: str) -> None:
        rules = self.config["quality"]
        kind, attempt, defects = inspection["inspection_type"], inspection["attempt"], inspection["defects"]
        observed = inspection["result"]
        self.check(observed in RESULTS, label, f"unknown result {observed}")
        codes = [defect["code"] for defect in defects]
        self.check(len(codes) == len(set(codes)) and all(c in self.config["defect_codes"][kind] for c in codes),
                   label, "duplicate or invalid defect code")
        points = rules["severity_points"]
        self.check(all(defect["severity"] in points for defect in defects), label, "unknown defect severity")
        if kind != INSPECTIONS[2]:
            self.check(all(defect["repairable"] for defect in defects), label, "pre-concreting defects must be repairable")
            self.check(attempt <= 1 + rules["max_pre_repairs"] and
                       (attempt <= rules["max_pre_repairs"] or not defects), label, "pre-concreting repair limit exceeded")
            expected = "FAILED" if defects else "PASSED"
        else:
            self.check(attempt <= rules["max_final_attempts"], label, "final inspection attempt limit exceeded")
            expected = "PASSED"
            if defects:
                score = sum(points.get(defect["severity"], 0) for defect in defects)
                reject = (not all(defect["repairable"] for defect in defects) or score >= rules["rejection_score"]
                          or attempt >= rules["max_final_attempts"])
                expected = "REJECTED" if reject else "FAILED"
        self.check(observed == expected, label, f"result must be {expected} for these defects and this attempt")

    def check_lifecycles(self) -> None:
        for identifier, product in self.products.items():
            label = f"products/{identifier}"
            operations = self.by_product[identifier]
            inspections = self.inspections_by_product[identifier]
            regular = {kind: [r for r in operations if r["operation"] == kind] for kind in REGULAR}
            for kind, records in regular.items():
                self.check(len(records) <= 1, label, f"duplicate regular operation {kind}")
            stages = {kind: sorted((i for i in inspections if i["inspection_type"] == kind),
                                   key=lambda i: i["attempt"]) for kind in INSPECTIONS}
            for kind, series in stages.items():
                self.check([i["attempt"] for i in series] == list(range(1, len(series) + 1)), label,
                           f"non-contiguous attempts for {kind}")
                for previous, repeated in zip(series, series[1:]):
                    repair = self.repairs_by_inspection.get(previous["_id"])
                    self.check(bool(previous["result"] == "FAILED" and repair and
                                    repair["_id"] == repeated["production_record_id"] and
                                    previous["inspected_at"] < repeated["inspected_at"]), label,
                               f"inspection {repeated['_id']} must follow the repair triggered by attempt {previous['attempt']}")
            concrete = regular["CONCRETING"][0] if regular["CONCRETING"] else None
            self.check_demolding(product, concrete, stages, label)
            self.check_status(product, operations, inspections, concrete, stages[INSPECTIONS[2]], label)
            if regular["FORMWORK"]:
                start = regular["FORMWORK"][0]["started_at"]
                end = product["demolded_at"] or self.calendar.cutoff
                self.check(start < end, label, "invalid table occupation interval")
                self.table_use[product["production_location"]["table"]].append((start, end, label))

    def check_demolding(self, product: Document, concrete: Document | None,
                        stages: dict[str, list[Document]], label: str) -> None:
        demold = product["demolded_at"]
        final = stages[INSPECTIONS[2]]
        if concrete is not None:
            for kind in INSPECTIONS[:2]:
                series = stages[kind]
                self.check(bool(series and series[-1]["result"] == "PASSED" and
                                series[-1]["inspected_at"] <= concrete["started_at"]), label,
                           f"{kind} must pass before concreting")
        if concrete is None or concrete["finished_at"] is None:
            self.check(demold is None and not final, label, "demolding or final inspection without finished concreting")
            return
        day = self.calendar.next_workday(self.calendar.local_date(concrete["finished_at"]))
        table = self.tables.get(product["production_location"]["table"])
        if table is not None:
            schedule = self.config["schedule"]
            offset = schedule["demold_minutes_after_open"] + (table.slot - 1) * schedule["demold_table_stagger_minutes"]
            expected = self.calendar.after_open(day, offset)
            self.check(demold == (expected if self.actual(expected) else None), label,
                       "demolding must occur on the scheduled next working day or remain beyond the cutoff")
            self.check(bool(final) == self.actual(expected), label,
                       "the first final inspection is required on the same working day as demolding")
        if final:
            first = final[0]
            self.check(bool(demold and self.calendar.local_date(first["inspected_at"]) == day and
                            demold <= self.inspection_start(first)), label,
                       "the first final inspection must start after demolding on the next working day")

    def check_status(self, product: Document, operations: list[Document], inspections: list[Document],
                     concrete: Document | None, final: list[Document], label: str) -> None:
        terminal = [i for i in final if i["result"] in ("PASSED", "REJECTED")]
        expected_completion = None
        if terminal:
            event = terminal[0]
            expected_completion = event["inspected_at"]
            expected_status = "COMPLETED" if event["result"] == "PASSED" else "REJECTED"
            self.check(len(terminal) == 1 and
                       all(i["inspected_at"] <= expected_completion for i in inspections) and
                       all(r["finished_at"] is not None and r["finished_at"] <= expected_completion for r in operations),
                       label, "events continue after the terminal final inspection")
        elif not operations:
            expected_status = "PLANNED"
        elif any(i["result"] == "FAILED" and self.repairs_by_inspection.get(i["_id"], {}).get("finished_at") is None
                 for i in inspections):
            expected_status = "UNDER_REPAIR"
        elif concrete is not None and concrete["finished_at"] is not None:
            expected_status = "AWAITING_INSPECTION"
        else:
            expected_status = "IN_PROGRESS"
        self.check(product["status"] == expected_status and product["completed_at"] == expected_completion, label,
                   f"expected status {expected_status} and completion {expected_completion}")

    def check_overlaps(self) -> None:
        for group, calendars in (("employee", self.work), ("station", self.station_use), ("table", self.table_use)):
            for identifier, intervals in calendars.items():
                previous_end, previous_label = None, ""
                for start, end, label in sorted(intervals):
                    self.check(previous_end is None or previous_end <= start, label,
                               f"overlap on {group} {identifier} with {previous_label}")
                    if previous_end is None or end > previous_end:
                        previous_end, previous_label = end, label

    def run(self) -> None:
        self.check_products()
        self.check_operations()
        self.check_inspections()
        self.check_lifecycles()
        self.check_overlaps()

    def statistics(self, file_stats: Document) -> Document:
        statuses = dict(sorted(Counter(p["status"] for p in self.products.values()).items()))
        product_types = dict(sorted(Counter(p["product_type"] for p in self.products.values()).items()))
        quality = {name: dict(sorted(Counter(i["result"] for i in self.inspections.values()
                                            if i["inspection_type"] == name).items())) for name in INSPECTIONS}
        repair_counts = {kind: sum(r["operation"] == kind for r in self.operations.values()) for kind in REPAIRS}
        planned_completion = Counter(
            "early" if p["completed_at"] < p["schedule"]["planned_finish"]
            else "late" if p["completed_at"] > p["schedule"]["planned_finish"] else "on_time"
            for p in self.products.values() if p["status"] == "COMPLETED"
        )
        parallel = 0
        for records in self.by_product.values():
            preparation = {r["operation"]: r for r in records if r["operation"] in REGULAR[:2]}
            if len(preparation) == 2:
                formwork, rebar = (preparation[kind] for kind in REGULAR[:2])
                parallel += max(formwork["started_at"], rebar["started_at"]) < min(
                    formwork["finished_at"] or self.calendar.cutoff, rebar["finished_at"] or self.calendar.cutoff)
        workdays = self.calendar.workdays()
        table_minutes = sum(self.calendar.working_minutes(start, end)
                            for intervals in self.table_use.values() for start, end, _ in intervals)
        available_minutes = len(self.tables) * sum((shift.end - shift.start).total_seconds() / 60
                                                  for day in workdays for shift in self.calendar.shifts(day))
        first_passed = sum(i["attempt"] == 1 and i["result"] == "PASSED" for i in self.inspections.values())
        repeated = sum(i["attempt"] > 1 for i in self.inspections.values())
        multiple_defects = sum(len(i["defects"]) > 1 for i in self.inspections.values())
        return {
            "files": file_stats, "workdays": len(workdays), "tables": len(self.tables), "employees": len(self.employees),
            "orders": len({p["order"]["id"] for p in self.products.values()}),
            "product_types": product_types, "product_statuses": statuses, "inspection_results": quality,
            "repairs": repair_counts, "completed_schedule": dict(sorted(planned_completion.items())),
            "first_passed_inspections": first_passed, "repeated_inspections": repeated,
            "inspections_with_multiple_defects": multiple_defects, "products_with_parallel_preparation": parallel,
            "occupied_table_working_minutes": round(table_minutes),
            "available_table_working_minutes": round(available_minutes),
            "table_utilization_pct": round(100 * table_minutes / available_minutes, 3),
        }


def main() -> int:
    args = arguments(__doc__)
    findings = Findings()
    try:
        config = load_config(args.config)
        data, stats = load_data(args.data_dir, findings)
        if findings.total == 0:
            validator = Validator(config, data, findings)
            validator.run()
            if findings.total == 0:
                print("Validation passed.")
                print(json.dumps(validator.statistics(stats), ensure_ascii=False, indent=2))
                return 0
    except (OSError, ValueError) as error:
        findings.check(False, "input", str(error))
    print(f"Validation failed with {findings.total} violation(s).", file=sys.stderr)
    for message in findings.examples:
        print(f"- {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

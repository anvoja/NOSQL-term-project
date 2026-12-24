"""Generate three deterministic, line-delimited Extended JSON collections."""

from __future__ import annotations

import json
import math
import sys
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
from uuid import uuid4

from model import (
    COLLECTIONS, INSPECTIONS, INSPECTOR_ROLES, OPERATION_ROLES, REGULAR, REPAIRS,
    Calendar, Document, Table, arguments, date_value, employees, load_config, tables,
)


@dataclass
class Resource:
    starts: list[datetime] = field(default_factory=list)
    ends: list[datetime] = field(default_factory=list)

    def first_gap(self, start: datetime, duration: timedelta) -> datetime:
        index = bisect_right(self.starts, start)
        if index:
            start = max(start, self.ends[index - 1])
        while index < len(self.starts) and start + duration > self.starts[index]:
            start = self.ends[index]
            index += 1
        return start

    def reserve(self, start: datetime, end: datetime) -> None:
        if self.first_gap(start, end - start) != start:
            raise RuntimeError("Attempted to double-book a resource")
        index = bisect_right(self.starts, start)
        self.starts.insert(index, start)
        self.ends.insert(index, end)


@dataclass(frozen=True)
class Booking:
    start: datetime
    end: datetime
    shift: str
    workers: tuple[int, ...]
    station: str | None


class Scheduler:
    """Find the first shared gap in a shift without moving existing reservations."""

    def __init__(self, config: Document, calendar: Calendar) -> None:
        self.calendar = calendar
        self.max_days = config["schedule"]["max_search_days"]
        self.pools: dict[tuple[str, str], list[int]] = defaultdict(list)
        self.work: dict[int, Resource] = {}
        self.stations: defaultdict[str, Resource] = defaultdict(Resource)
        for employee in employees(config).values():
            self.pools[employee.role, employee.shift].append(employee.identifier)
            self.work[employee.identifier] = Resource()

    def find(
        self, role: str, size: int, minutes: int, earliest: datetime,
        station: str | None = None, last_day: date | None = None,
    ) -> Booking | None:
        day = self.calendar.local_date(earliest)
        if last_day is None:
            last_day = day + timedelta(days=self.max_days)
        duration = timedelta(minutes=minutes)
        station_calendar = self.stations[station] if station is not None else None
        while day <= last_day:
            for shift in self.calendar.shifts(day):
                candidates = self.pools[role, shift.name]
                if len(candidates) < size:
                    continue
                start = max(shift.start, earliest)
                while start + duration <= shift.end:
                    options = sorted(
                        (self.work[worker].first_gap(start, duration), worker) for worker in candidates
                    )[:size]
                    station_start = station_calendar.first_gap(start, duration) if station_calendar else start
                    next_start = max(options[-1][0], station_start)
                    if next_start == start:
                        return Booking(start, start + duration, shift.name, tuple(w for _, w in options), station)
                    start = next_start
            day = self.calendar.next_workday(day)
        return None

    def require(self, role: str, size: int, minutes: int, earliest: datetime, station: str | None) -> Booking:
        booking = self.find(role, size, minutes, earliest, station)
        if booking is None:
            raise RuntimeError(f"No slot found for {role} with {size} employees after {earliest.isoformat()}")
        return booking

    def reserve(self, booking: Booking) -> None:
        for worker in booking.workers:
            self.work[worker].reserve(booking.start, booking.end)
        if booking.station is not None:
            self.stations[booking.station].reserve(booking.start, booking.end)


@dataclass(frozen=True)
class Specification:
    dimensions: dict[str, int]
    grade: str
    volume: float
    reinforcement: float
    weight: float
    formwork_complexity: float
    reinforcement_complexity: float

    @property
    def bounding_volume(self) -> float:
        return math.prod(self.dimensions.values()) / 1e9


@dataclass(frozen=True)
class Plan:
    identifier: int
    order_id: str
    position: str
    quantity_index: int
    kind: str
    table: Table
    specification: Specification
    start: datetime
    finish: datetime
    dispatch: datetime


def specification(config: Document, kind: str, rng: Random) -> Specification:
    parameters = config["product_types"][kind]
    for _ in range(100):
        dimensions = {name: rng.randint(*bounds) for name, bounds in parameters["dimensions"].items()}
        volume = round(math.prod(dimensions.values()) / 1e9 * rng.uniform(*parameters["fill_fraction"]), 3)
        reinforcement = round(volume * rng.uniform(*parameters["reinforcement_kg_per_m3"]), 1)
        weight = round(volume * config["concrete_density_kg_m3"] + reinforcement, 1)
        if (parameters["concrete_volume_m3"][0] <= volume <= parameters["concrete_volume_m3"][1]
                and parameters["weight_kg"][0] <= weight <= parameters["weight_kg"][1]):
            return Specification(
                dimensions, rng.choice(parameters["concrete_grades"]), volume, reinforcement, weight,
                rng.uniform(*parameters["formwork_complexity"]), rng.uniform(*parameters["reinforcement_complexity"]),
            )
    raise ValueError(f"No plausible physical sample found for {kind}; check its configured ranges")


def plan_orders(config: Document, calendar: Calendar) -> list[Plan]:
    rng = Random(config["seed"])
    capacity = tables(config)
    daily_count = config["scheduled_tables_per_day"]
    if not 0 < daily_count <= len(capacity):
        raise ValueError("scheduled_tables_per_day must fit the configured factory")
    slots: list[tuple[datetime, Table]] = []
    schedule = config["schedule"]
    for index, day in enumerate(calendar.workdays()):
        rotation = index * (len(capacity) - daily_count)
        for offset in range(daily_count):
            table = capacity[(rotation + offset) % len(capacity)]
            start = calendar.after_open(day, rng.randint(*schedule["planned_start_minutes_after_open"]))
            slots.append((start, table))
    slots.sort(key=lambda slot: (slot[0], slot[1].table))

    counts: defaultdict[tuple[int, str], int] = defaultdict(int)
    positions: defaultdict[int, dict[str, tuple[str, Specification]]] = defaultdict(dict)
    plans = []
    for index, (start, table) in enumerate(slots):
        order = 1 + index * config["order_count"] // len(slots)
        kind = rng.choice(config["halls"][table.hall]["product_types"])
        order_positions = positions[order]
        if kind not in order_positions:
            order_positions[kind] = (f"{len(order_positions) + 1:02}", specification(config, kind, rng))
        position, spec = order_positions[kind]
        counts[order, position] += 1
        finish_day = calendar.next_workday(calendar.local_date(start))
        finish = calendar.after_open(finish_day, rng.randint(*schedule["planned_finish_minutes_after_open"]))
        dispatch_day = calendar.next_workday(finish_day, rng.randint(*schedule["dispatch_workdays"]))
        dispatch = calendar.after_open(dispatch_day, schedule["dispatch_minutes_after_open"])
        plans.append(Plan(
            index + 1, f"O{config['year']}-{order:04}", position, counts[order, position],
            kind, table, spec, start, finish, dispatch,
        ))
    return plans


class Simulation:
    def __init__(self, config: Document, calendar: Calendar) -> None:
        self.config = config
        self.calendar = calendar
        self.scheduler = Scheduler(config, calendar)
        self.rng = Random(config["seed"] + 1)
        self.table_ready: dict[str, datetime] = {}
        self.products: list[Document] = []
        self.operations: list[Document] = []
        self.inspections: list[Document] = []

    def duration(self, plan: Plan, stage: int, size: int, defects: list[Document] | None) -> int:
        params = self.config["product_types"][plan.kind]
        spec = plan.specification
        if defects is None:
            typ_bbox = math.prod(sum(bounds) / 2 for bounds in params["dimensions"].values()) / 1e9
            typ_volume = typ_bbox * sum(params["fill_fraction"]) / 2
            typical = (typ_bbox, typ_volume * sum(params["reinforcement_kg_per_m3"]) / 2, typ_volume)
            observed = (spec.bounding_volume, spec.reinforcement, spec.volume)
            complexity = (spec.formwork_complexity, spec.reinforcement_complexity, 1.0)
            scale = 0.6 + 0.4 * math.sqrt(observed[stage] / typical[stage])
            base = params["operation_minutes"][stage] * scale * complexity[stage]
        else:
            points = sum(self.config["quality"]["severity_points"][defect["severity"]] for defect in defects)
            base = params["repair_base_minutes"][stage] + points * self.config["repair_minutes_per_point"][stage]
        team_factor = math.sqrt(self.config["reference_team_size"] / size)
        return max(self.config["minimum_duration_minutes"],
                   round(base * team_factor * self.rng.uniform(*self.config["duration_noise"])))

    def defects(self, plan: Plan, stage: int, attempt: int) -> list[Document]:
        quality = self.config["quality"]
        probability = self.config["product_types"][plan.kind]["first_defect_probabilities"][stage]
        probability *= self.config["line_defect_factors"][plan.table.line][stage]
        if attempt > 1:
            probability *= quality["post_repair_probability_factor"]
        if stage < 2 and attempt > quality["max_pre_repairs"]:
            return []
        if self.rng.random() >= probability:
            return []
        codes = self.config["defect_codes"][INSPECTIONS[stage]]
        count = self.rng.choices(range(1, len(quality["defect_count_weights"]) + 1),
                                 weights=quality["defect_count_weights"])[0]
        defects = []
        for code in sorted(self.rng.sample(codes, count)):
            severity = self.rng.choices(list(quality["severity_points"]), weights=quality["severity_weights"])[0]
            repairable = stage < 2 or self.rng.random() >= quality["final_nonrepairable_probabilities"][severity]
            defects.append({"code": code, "severity": severity, "repairable": repairable})
        return defects

    def result(self, stage: int, attempt: int, defects: list[Document]) -> str:
        if not defects:
            return "PASSED"
        if stage < 2:
            return "FAILED"
        quality = self.config["quality"]
        score = sum(quality["severity_points"][defect["severity"]] for defect in defects)
        return ("REJECTED" if any(not defect["repairable"] for defect in defects)
                or score >= quality["rejection_score"] or attempt >= quality["max_final_attempts"] else "FAILED")

    def book_operation(self, plan: Plan, stage: int, earliest: datetime, station: str,
                       inspection: Document | None = None) -> Booking:
        params = self.config["product_types"][plan.kind]
        team = self.rng.randint(*(params["repair_team"] if inspection else params["operation_team"])[stage])
        minutes = self.duration(plan, stage, team, inspection["defects"] if inspection else None)
        operation = REPAIRS[stage] if inspection else REGULAR[stage]
        return self.scheduler.require(OPERATION_ROLES[operation], team, minutes, earliest, station)

    def record_operation(self, plan: Plan, operation: str, booking: Booking,
                         triggered_by: int | None = None) -> Document:
        self.scheduler.reserve(booking)
        record = {"_id": len(self.operations) + 1, "product_id": plan.identifier, "operation": operation,
                  "station": booking.station, "shift": booking.shift, "started_at": booking.start,
                  "finished_at": booking.end, "workers": list(booking.workers),
                  "triggered_by_inspection_id": triggered_by}
        self.operations.append(record)
        return record

    def inspection_slot(self, stage: int, earliest: datetime, day: date | None = None) -> Booking | None:
        kind = INSPECTIONS[stage]
        return self.scheduler.find(INSPECTOR_ROLES[kind], 1, self.config["inspection_minutes"][kind],
                                   earliest, last_day=day)

    def inspect(self, plan: Plan, stage: int, record: Document, earliest: datetime, repair_station: str,
                first_slot: Booking | None = None) -> Document:
        attempt = 1
        while True:
            booking = first_slot if attempt == 1 and first_slot else self.inspection_slot(stage, earliest)
            if booking is None:
                raise RuntimeError(f"No inspector slot for product {plan.identifier} ({INSPECTIONS[stage]})")
            self.scheduler.reserve(booking)
            defects = self.defects(plan, stage, attempt)
            inspection = {"_id": len(self.inspections) + 1, "product_id": plan.identifier,
                          "production_record_id": record["_id"], "inspection_type": INSPECTIONS[stage],
                          "inspected_at": booking.end, "inspector_id": booking.workers[0],
                          "result": self.result(stage, attempt, defects), "attempt": attempt, "defects": defects}
            self.inspections.append(inspection)
            if inspection["result"] != "FAILED":
                return inspection
            repair = self.book_operation(plan, stage, booking.end, repair_station, inspection)
            record = self.record_operation(plan, REPAIRS[stage], repair, inspection["_id"])
            earliest = repair.end
            attempt += 1

    def concreting(self, plan: Plan, earliest: datetime) -> tuple[Booking, datetime, Booking]:
        # Choose an initial slot only if the next working day has a final inspection opening.
        limit = self.calendar.local_date(earliest) + timedelta(days=self.config["schedule"]["max_search_days"])
        while self.calendar.local_date(earliest) <= limit:
            booking = self.book_operation(plan, 2, earliest, plan.table.table)
            day = self.calendar.next_workday(self.calendar.local_date(booking.end))
            schedule = self.config["schedule"]
            offset = schedule["demold_minutes_after_open"] + (plan.table.slot - 1) * schedule["demold_table_stagger_minutes"]
            demold = self.calendar.after_open(day, offset)
            final_slot = self.inspection_slot(2, demold, day)
            if final_slot is not None and self.calendar.local_date(booking.start) <= limit:
                return booking, demold, final_slot
            earliest = self.calendar.after_open(self.calendar.next_workday(self.calendar.local_date(booking.start)), 0)
        raise RuntimeError(f"No concreting and next-day inspection capacity for product {plan.identifier}")

    def make_product(self, plan: Plan) -> None:
        first_op = len(self.operations)
        first_insp = len(self.inspections)
        release = self.calendar.after_open(self.calendar.local_date(plan.start),
                                           self.rng.randint(*self.config["schedule"]["actual_release_minutes_after_open"]))
        table = plan.table
        formwork = self.book_operation(plan, 0, max(release, self.table_ready.get(table.table, release)), table.table)
        form_record = self.record_operation(plan, REGULAR[0], formwork)
        form_pass = self.inspect(plan, 0, form_record, formwork.end, table.table)
        rebar = self.book_operation(plan, 1, release, table.reinforcement_station)
        rebar_record = self.record_operation(plan, REGULAR[1], rebar)
        rebar_pass = self.inspect(plan, 1, rebar_record, rebar.end, table.reinforcement_station)
        concrete, demold, final_slot = self.concreting(plan, max(form_pass["inspected_at"], rebar_pass["inspected_at"]))
        concrete_record = self.record_operation(plan, REGULAR[2], concrete)
        self.table_ready[table.table] = demold
        terminal = self.inspect(plan, 2, concrete_record, demold, table.repair_station, final_slot)

        cutoff = self.calendar.cutoff
        visible_ops = [r for r in self.operations[first_op:] if r["started_at"] < cutoff]
        visible_inspections = [i for i in self.inspections[first_insp:] if i["inspected_at"] < cutoff]
        completed_repairs = {r["triggered_by_inspection_id"] for r in visible_ops if r["finished_at"] < cutoff}
        completed = terminal["inspected_at"] if terminal["inspected_at"] < cutoff else None
        if completed is not None:
            status = "REJECTED" if terminal["result"] == "REJECTED" else "COMPLETED"
        elif not visible_ops:
            status = "PLANNED"
        elif any(i["result"] == "FAILED" and i["_id"] not in completed_repairs for i in visible_inspections):
            status = "UNDER_REPAIR"
        elif concrete.end < cutoff:
            status = "AWAITING_INSPECTION"
        else:
            status = "IN_PROGRESS"

        spec = plan.specification
        self.products.append({
            "_id": plan.identifier, "order": {"id": plan.order_id, "position": plan.position,
                                               "quantity_index": plan.quantity_index},
            "product_type": plan.kind, "dimensions": spec.dimensions,
            "material": {"concrete_grade": spec.grade, "concrete_volume_m3": spec.volume,
                         "reinforcement_kg": spec.reinforcement},
            "weight_kg": spec.weight, "production_location": {"hall": table.hall, "line": table.line, "table": table.table},
            "schedule": {"planned_start": date_value(plan.start), "planned_finish": date_value(plan.finish),
                         "planned_dispatch": date_value(plan.dispatch)},
            "demolded_at": date_value(demold if demold < cutoff else None),
            "completed_at": date_value(completed), "status": status,
        })

    def export(self, directory: Path) -> None:
        cutoff = self.calendar.cutoff
        records = [r for r in self.operations if r["started_at"] < cutoff]
        inspections = [i for i in self.inspections if i["inspected_at"] < cutoff]
        operation_ids = {row["_id"]: index for index, row in enumerate(records, 1)}
        inspection_ids = {row["_id"]: index for index, row in enumerate(inspections, 1)}
        operation_docs = [
            {**r, "_id": operation_ids[r["_id"]], "started_at": date_value(r["started_at"]),
             "finished_at": date_value(r["finished_at"] if r["finished_at"] < cutoff else None),
             "triggered_by_inspection_id": inspection_ids.get(r["triggered_by_inspection_id"])}
            for r in records
        ]
        inspection_docs = [
            {**i, "_id": inspection_ids[i["_id"]], "production_record_id": operation_ids[i["production_record_id"]],
             "inspected_at": date_value(i["inspected_at"])}
            for i in inspections
        ]
        directory.mkdir(parents=True, exist_ok=True)
        batch = uuid4().hex
        staging = {name: directory / f".{name}-{batch}.tmp" for name in COLLECTIONS}
        try:
            for collection, docs in zip(COLLECTIONS, (self.products, operation_docs, inspection_docs), strict=True):
                path = staging[collection]
                with path.open("w", encoding="utf-8", newline="\n") as destination:
                    for document in docs:
                        destination.write(json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
                print(f"{collection}: {len(docs)} documents, {path.stat().st_size} bytes")
            for name in COLLECTIONS:
                staging[name].replace(directory / f"{name}.json")
        finally:
            for path in staging.values():
                path.unlink(missing_ok=True)


def main() -> int:
    args = arguments(__doc__)
    try:
        config = load_config(args.config)
        calendar = Calendar(config)
        simulation = Simulation(config, calendar)
        for plan in plan_orders(config, calendar):
            simulation.make_product(plan)
        simulation.export(args.data_dir)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Generation failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

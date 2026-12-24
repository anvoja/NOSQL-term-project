"""Shared configuration, calendar and identifiers for the synthetic factory."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from importlib.resources import files
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

CONFIG_PATH = Path(__file__).with_name("config.json")
DATA_DIR = CONFIG_PATH.parents[1]
COLLECTIONS = ("products", "production_records", "inspections")
INSPECTIONS = ("FORMWORK_INSPECTION", "REINFORCEMENT_INSPECTION", "FINAL_INSPECTION")
REGULAR = ("FORMWORK", "REINFORCEMENT", "CONCRETING")
REPAIRS = ("FORMWORK_REPAIR", "REINFORCEMENT_REPAIR", "PRODUCT_REPAIR")
OPERATION_ROLES = dict(zip(REGULAR + REPAIRS, (
    "formwork", "reinforcement", "concreting", "formwork", "reinforcement", "product_repair"
), strict=True))
INSPECTOR_ROLES = dict(zip(INSPECTIONS, (
    "formwork_inspector", "reinforcement_inspector", "final_inspector"
), strict=True))
STATUSES = ("PLANNED", "IN_PROGRESS", "AWAITING_INSPECTION", "UNDER_REPAIR", "COMPLETED", "REJECTED")
RESULTS = ("PASSED", "FAILED", "REJECTED")

Document = dict[str, Any]


@dataclass(frozen=True)
class Table:
    hall: str
    line: str
    table: str
    slot: int

    @property
    def reinforcement_station(self) -> str:
        return f"{self.line}-R{self.slot:02}"

    @property
    def repair_station(self) -> str:
        return f"{self.line}-P01"


@dataclass(frozen=True)
class Employee:
    identifier: int
    role: str
    shift: str


@dataclass(frozen=True)
class Shift:
    name: str
    start: datetime
    end: datetime


class Calendar:
    """Construct shift instants from the pinned IANA database, then compare in UTC."""

    def __init__(self, config: Document) -> None:
        zone = config["timezone"]
        with files("tzdata.zoneinfo").joinpath(*zone.split("/")).open("rb") as source:
            self.zone = ZoneInfo.from_file(source, key=zone)
        self.year = config["year"]
        self.first_day = date(self.year, 1, 1)
        self.last_day = date(self.year + 1, 1, 1)
        self.start = self.at(self.first_day, time.min)
        self.cutoff = self.at(self.last_day, time.min)
        self.shift_times = {
            name: tuple(map(time.fromisoformat, times)) for name, times in config["shifts"].items()
        }
        self.opening_time = min(start for start, _ in self.shift_times.values())
        self.cached_shifts: dict[date, tuple[Shift, ...]] = {}

    def local_date(self, timestamp: datetime) -> date:
        return timestamp.astimezone(self.zone).date()

    def at(self, day: date, clock: time) -> datetime:
        return datetime.combine(day, clock, self.zone).astimezone(UTC)

    def after_open(self, day: date, minutes: int) -> datetime:
        return self.at(day, self.opening_time) + timedelta(minutes=minutes)

    def shifts(self, day: date) -> tuple[Shift, ...]:
        if day not in self.cached_shifts:
            self.cached_shifts[day] = tuple(
                Shift(name, self.at(day, start), self.at(day, end))
                for name, (start, end) in self.shift_times.items()
            ) if day.weekday() < 5 else ()
        return self.cached_shifts[day]

    @staticmethod
    def next_workday(day: date, step: int = 1) -> date:
        for _ in range(step):
            day += timedelta(days=1)
            while day.weekday() >= 5:
                day += timedelta(days=1)
        return day

    def workdays(self) -> list[date]:
        return [
            day for offset in range((self.last_day - self.first_day).days)
            if (day := self.first_day + timedelta(days=offset)).weekday() < 5
        ]

    def working_minutes(self, start: datetime, end: datetime) -> float:
        day = self.local_date(start)
        total = 0.0
        while day <= self.local_date(end):
            for shift in self.shifts(day):
                overlap = min(end, shift.end) - max(start, shift.start)
                total += max(0.0, overlap.total_seconds() / 60)
            day += timedelta(days=1)
        return total


def load_config(path: Path) -> Document:
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def tables(config: Document) -> list[Table]:
    return [
        Table(hall, line, f"{line}-T{slot:02}", slot)
        for hall, definition in config["halls"].items()
        for line in definition["lines"]
        for slot in range(1, config["tables_per_line"] + 1)
    ]


def employees(config: Document) -> dict[int, Employee]:
    result: dict[int, Employee] = {}
    for role, count in config["workforce"].items():
        morning = config["morning_workers"].get(role, (count + 1) // 2)
        if not 0 < morning < count:
            raise ValueError(f"{role} must be staffed on both shifts")
        for index in range(count):
            identifier = len(result) + 1
            shift = "MORNING" if index < morning else "AFTERNOON"
            result[identifier] = Employee(identifier, role, shift)
    return result


def date_value(value: datetime | None) -> Document | None:
    if value is None:
        return None
    return {"$date": value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")}


def parse_date(value: object) -> datetime:
    if not isinstance(value, dict) or set(value) != {"$date"}:
        raise ValueError("expected an Extended JSON date object")
    iso = value["$date"]
    if not isinstance(iso, str) or not iso.endswith("Z") or "T" not in iso:
        raise ValueError("expected an ISO 8601 UTC timestamp with Z")
    return datetime.fromisoformat(iso)


def arguments(description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH, help="factory configuration")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR, help="directory holding the three datasets")
    return parser.parse_args()

"""Publish only the input rows whose Elasticsearch documents are missing."""

import csv
import json
import sys
import tempfile
import time
from pathlib import Path

from model import COUNTS, INDEXES, INPUTS, columns, mappings
from verify import (LOGSTASH, PENDING, api, compare_document, documents, expected, normalized_files,
                    plan_lock, require, write_json, write_outcomes)

REPORT = Path("/verification/import-plan.json")


def existing_state(files):
    remaining = {}
    matched, conflicts, first_error = 0, 0, None
    refreshed = api(f"/{','.join(COUNTS)}/_refresh", method="POST")
    require(refreshed["_shards"]["failed"] == 0, "Could not refresh all project shards")
    for index in COUNTS:
        missing = expected(index, files, mappings(index))
        for hit in documents(index):
            try:
                compare_document(index, hit, missing.pop(hit["_id"], None))
                matched += 1
            except ValueError as error:
                conflicts += 1
                first_error = first_error or str(error)
        remaining[index] = set(missing)
    return remaining, matched, conflicts, first_error


def stage_missing(batch, files, remaining):
    counts = {}
    for pipeline, kinds in INPUTS.items():
        fields = columns(kinds)
        pending = skipped = 0
        path = batch / f"{batch.name}-{pipeline}.csv"
        with files[pipeline].open(encoding="utf-8", newline="") as src, path.open(
                "w", encoding="utf-8", newline="") as dest:
            writer = csv.DictWriter(dest, fields, lineterminator="\n")
            for row in csv.DictReader(src, fieldnames=fields):
                index = INDEXES[row["record_type"]]
                parts = (row["region_code"], row.get("location_id"), row.get("timestamp_utc") or row["weather_date"])
                key = "|".join(part for part in parts if part)
                if key in remaining[index]:
                    remaining[index].remove(key)
                    writer.writerow(row)
                    pending += 1
                else:
                    skipped += 1
        if pending == 0:
            path.unlink()
        counts[pipeline] = {"pending": pending, "skipped": skipped}
    require(not any(remaining.values()), "Missing document IDs have no normalized rows")
    return counts


def logstash_baseline():
    try:
        response = api("/_node/stats/pipelines", base=LOGSTASH)
    except ConnectionError:
        # A fresh or stopped Logstash process will start with zero counters.
        return {"pipelines": {}}
    pipelines = response["pipelines"]
    outcomes = write_outcomes(pipelines)
    return {
        "ephemeral_id": response["ephemeral_id"],
        "pipelines": {name: dict(outcomes[name], events_out=stats["events"]["out"]) for name, stats in pipelines.items()},
    }


def remove_batch(batch):
    require(batch.parent == PENDING and batch.name.startswith("batch-"), "Invalid staging directory")
    for pipeline in INPUTS:
        (batch / f"{batch.name}-{pipeline}.csv").unlink(missing_ok=True)
    (batch / "plan.json").unlink(missing_ok=True)
    batch.rmdir()


def publish(batch, report):
    write_json(batch / "plan.json", report)
    link = PENDING / "current"
    previous = link.resolve() if link.is_symlink() else None
    swap = PENDING / ".next"
    swap.unlink(missing_ok=True)
    swap.symlink_to(batch.name, target_is_directory=True)
    swap.replace(link)
    if previous is not None:
        remove_batch(previous)
    write_json(REPORT, report)


def plan():
    started = time.monotonic()
    with plan_lock():
        batch = Path(tempfile.mkdtemp(prefix="batch-", dir=PENDING))
        batch.chmod(0o755)
        try:
            files, _ = normalized_files()
            remaining, matched, conflicts, error = existing_state(files)
            report = {"batch_id": batch.name, "status": "blocked" if error else "ready",
                      "skipped": matched, "content_conflicts": conflicts, "pending": 0}
            if error:
                report.update(error=error, attempted=0, created=0, create_conflicts=0)
            else:
                counts = stage_missing(batch, files, remaining)
                require(sum(item["skipped"] for item in counts.values()) == matched, "Incorrect skipped record total")
                report.update(pipelines=counts, pending=sum(item["pending"] for item in counts.values()),
                              logstash_baseline=logstash_baseline())
        except (ValueError, KeyError, TypeError, OSError, csv.Error) as error:
            # A failed check must never leave an older batch available for ingestion.
            remove_batch(batch)
            batch.mkdir(mode=0o755)
            report = {"batch_id": batch.name, "status": "blocked", "error": str(error)}
        report["planning_seconds"] = round(time.monotonic() - started, 2)
        publish(batch, report)
        return report


if __name__ == "__main__":
    result = plan()
    print(json.dumps({key: value for key, value in result.items() if key != "logstash_baseline"}), flush=True)
    sys.exit(0 if result["status"] == "ready" else 1)

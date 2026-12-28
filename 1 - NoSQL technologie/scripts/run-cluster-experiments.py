"""Run MongoDB experiments in a Compose project owned by this harness."""

import argparse
import json
import math
import os
import queue
import re
import statistics
import subprocess
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATABASE_SERVICES = ["mongos", *(f"cfg-{n}" for n in range(1, 4)),
                     *(f"shard{s:02}-{n}" for s in range(1, 4) for n in range(1, 4))]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def milliseconds(start, end):
    return round(1000 * (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 3)


def execute(args, timeout=180, env=None):
    result = subprocess.run(args, cwd=ROOT, timeout=timeout, capture_output=True, encoding="utf-8",
                            errors="replace", env=env)
    if result.returncode:
        detail = "\n".join((result.stdout + "\n" + result.stderr).strip().splitlines()[-8:])
        raise RuntimeError(f"Command exited {result.returncode}\n{detail}")
    return result.stdout.strip()


def payload(text):
    objects = []
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            objects.append(item)
    if len(objects) != 1:
        raise RuntimeError(f"Expected one JSON report, found {len(objects)}")
    return objects[0]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    staging.replace(path)


class Project:
    def __init__(self, name):
        if not re.fullmatch(r"precast-cluster-[a-z0-9][a-z0-9-]{0,40}", name):
            raise ValueError("Use a dedicated precast-cluster-* project name")
        self.name = name
        self.work = ROOT / ".tmp" / name
        self.marker = self.work / "ownership.json"
        self.base = ["docker", "compose", "--env-file", ".env.example", "-p", name]
        # The isolated project consistently uses the pinned demonstration environment.
        self.env = {key: value for key, value in os.environ.items()
                    if not key.upper().startswith(("MONGO_", "MONGOS_", "COMPOSE_"))}

    def docker(self, *args, timeout=180):
        return execute(["docker", *args], timeout=timeout, env=self.env)

    def compose(self, *args, timeout=180):
        return execute([*self.base, *args], timeout=timeout, env=self.env)

    def ps_id(self, service):
        value = self.compose("ps", "-a", "-q", service)
        if not re.fullmatch(r"[a-f0-9]{12,64}", value):
            raise RuntimeError(f"{self.name}: expected one {service} container")
        return self.docker("inspect", "--format", "{{.Id}}", value)

    def state(self, identifier):
        return payload(self.docker("inspect", "--format", "{{json .State}}", identifier))

    def healthy_ids(self):
        return self.docker("ps", "--no-trunc", "--filter", "health=healthy", "--format", "{{.ID}}").splitlines()

    def guard(self, service):
        ownership = json.loads(self.marker.read_text(encoding="utf-8"))
        actual = self.ps_id(service)
        if ownership["project"] != self.name or ownership["containers"].get(service) != actual:
            raise RuntimeError(f"Unregistered container for {self.name}/{service}")
        labels = payload(self.docker("inspect", "--format", "{{json .Config.Labels}}", actual))
        if (labels.get("com.docker.compose.project"), labels.get("com.docker.compose.service"),
                labels.get("com.docker.compose.oneoff", "").lower()) != (self.name, service, "false"):
            raise RuntimeError("Unexpected Compose ownership")
        if service.startswith("shard"):
            template = '{{range .Mounts}}{{if eq .Destination "/data/db"}}{{.Name}}{{end}}{{end}}'
            if self.docker("inspect", "--format", template, actual) != f"{self.name}_{service}-data":
                raise RuntimeError("The target shard does not mount its isolated named volume")
        return actual

    def prepare(self):
        project_filter = f"label=com.docker.compose.project={self.name}"
        if (self.marker.exists() or self.docker("ps", "-aq", "--filter", project_filter)
                or self.docker("volume", "ls", "-q", "--filter", project_filter)):
            raise RuntimeError("Prepare requires a fresh project name and fresh volumes")
        healthy = self.healthy_ids()
        self.compose("config", "--quiet")
        print(f"Preparing isolated project {self.name}", flush=True)
        self.compose("up", "-d", timeout=900)
        init = self.ps_id("data-init")
        if self.docker("wait", init, timeout=1000) != "0":
            raise RuntimeError("Isolated data initialization failed")
        write_json(self.marker, {"project": self.name, "containers": {service: self.ps_id(service) for service in DATABASE_SERVICES},
                                 "originalHealthy": healthy})
        print(self.verify()["confirmation"])

    def arguments(self, service, script, variables=(), mount=None):
        args = [*self.base, "run", "--rm", "--no-deps", "-T"]
        if mount:
            args.extend(["--volume", f"{mount}:/control:ro"])
        for key, value in variables:
            args.extend(["-e", f"{key}={value}"])
        return [*args, "--entrypoint", "mongosh", service, "--quiet", "--norc", "--nodb", "--file", f"/scripts/checks/{script}"]

    def verify(self):
        ownership = json.loads(self.marker.read_text(encoding="utf-8"))
        ids = [self.guard(service) for service in DATABASE_SERVICES]
        restored = self.wait_healthy(ids)
        previous = self.wait_healthy(ownership["originalHealthy"])
        lines = self.compose("run", "--rm", "--no-deps", "-T", "check").splitlines()
        return {"confirmation": lines[-1], "projectHealthy": restored, "originalHealthy": previous,
                "applicationSummary": [line for line in lines if "logical=" in line]}

    def wait_healthy(self, ids):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            ready = set(self.healthy_ids())
            if all(identifier in ready for identifier in ids):
                return len(ids)
            time.sleep(0.5)
        raise RuntimeError("The expected Docker health checks did not recover")

    def distribution(self):
        self.guard("mongos")
        report = payload(execute(self.arguments("check", "cluster-distribution.js"), env=self.env))
        keys = payload(execute(self.arguments("check-analysis", "check-analysis.js",
            [("MONGO_CLUSTER_METRICS", "1")]), env=self.env))
        for name, row in report["collections"].items():
            metrics = keys[name]
            row["keyCharacteristics"] = metrics
            row["maximumFrequency"] = max(item["frequency"] for item in metrics["mostCommonValues"])
        return report

    def probe_command(self, mode, run, route=None, control=None):
        options = [("MONGO_CLUSTER_ISOLATED", "1"), ("MONGO_EXPERIMENT_MODE", mode), ("MONGO_EXPERIMENT_RUN", run)]
        if route is not None:
            options.append(("MONGO_EXPERIMENT_ROUTE", route))
        return self.arguments("data-init" if mode == "prepare" else "check", "cluster-probes.js", options, control)

    def stop(self):
        if (self.work / "active-experiment").exists():
            raise RuntimeError("Wait for the active experiment to restore its target first")
        ids = [self.guard(service) for service in DATABASE_SERVICES]
        self.docker("stop", "--time", "30", *ids, timeout=120)
        volumes = self.docker("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={self.name}").splitlines()
        print(f"{self.name}: stopped {len(ids)} verified containers, retained {len(volumes)} volumes.")


class Stream:
    def __init__(self, args, log, env):
        self.events = []
        self.queue = queue.Queue()
        self.errors = log.open("w", encoding="utf-8")
        self.process = subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                        stderr=self.errors, encoding="utf-8", errors="replace")
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.process.stdout:
            try:
                self.queue.put(json.loads(line))
            except ValueError:
                continue
        self.queue.put(None)

    def until(self, condition, seconds):
        deadline = time.monotonic() + seconds
        while not condition():
            try:
                item = self.queue.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as error:
                raise RuntimeError("Timed out while waiting for diagnostic observations") from error
            if item is None or item.get("kind") == "error":
                raise RuntimeError(f"Diagnostic stream failed: {item}")
            self.events.append(item)

    def finish(self, signal):
        signal.touch()
        try:
            code = self.process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            code = self.process.wait(timeout=5)
        finally:
            self.reader.join(timeout=3)
            self.errors.close()
        while not self.queue.empty():
            item = self.queue.get_nowait()
            if item is not None:
                self.events.append(item)
        if code or any(event.get("kind") == "error" for event in self.events):
            raise RuntimeError("The probe container failed to finish")


def acknowledged_variants(probes):
    return {row["concern"] for row in probes if row.get("acknowledged")}


def first(rows, key, predicate=lambda row: True):
    return min((row for row in rows if predicate(row)), default=None, key=lambda row: row[key])


def measure(rows, presence):
    successful = sorted(row["durationMs"] for row in rows if row["acknowledged"])
    return {
        "attempted": len(rows), "acknowledged": len(successful),
        "failed": sum(row["outcome"] == "failed" for row in rows),
        "unknown": sum(row["outcome"] == "unknown" for row in rows),
        "acknowledgementTimeouts": sum(row["acknowledgementTimeout"] for row in rows),
        "present": sum(row["id"] in presence for row in rows),
        "confirmedMissing": sum(row["id"] not in presence for row in rows),
        "missingAcknowledged": [row["id"] for row in rows if row["acknowledged"] and row["id"] not in presence],
        "presentUnknown": sum(row["outcome"] == "unknown" and row["id"] in presence for row in rows),
        "errors": dict(Counter(
            f'{row["errorType"] or "Unknown"} ({row["code"]})' for row in rows if not row["acknowledged"])),
        "latencyMs": ({"min": successful[0], "max": successful[-1], "mean": statistics.mean(successful),
                       "median": statistics.median(successful), "p95": successful[math.ceil(0.95 * len(successful)) - 1]}
                      if successful else None),
    }


def experiment(project, mode):
    project.guard("mongos")
    run = uuid.uuid4().hex
    directory = (project.work / run).resolve()
    directory.mkdir()
    signal = directory / "finish"
    execute(project.probe_command("prepare", run), env=project.env)
    before = payload(execute(project.probe_command("presence", run, 1), env=project.env))
    stream = Stream(project.probe_command(mode, run, control=directory), directory / "probe.log", project.env)
    target = service = None
    timeline = {}
    statuses = lambda: [event for event in stream.events if event.get("kind") == "status"]
    probes = lambda: [event for event in stream.events if event.get("kind") == "probe"]
    original = elected = restored = None
    try:
        stream.until(lambda: any(event.get("kind") == "ready" for event in stream.events)
                     and bool(statuses()) and statuses()[-1]["healthy"], 75)
        original = statuses()[-1]
        service = original["primary"].split(":")[0]
        if service not in {"shard01-1", "shard01-2", "shard01-3"}:
            raise RuntimeError("The observed primary is outside the chosen shard")
        target = project.guard(service)
        if not project.state(target)["Running"]:
            raise RuntimeError("The verified primary container is not running")
        timeline["stopRequested"] = now()
        print(f"Q{mode}: requesting graceful stop of {project.name}/{service}", flush=True)
        project.docker("stop", "--time", "30", target, timeout=40)
        timeline["stopCompleted"] = now()
        timeline["containerExitCode"] = project.state(target)["ExitCode"]
        election = lambda: first(statuses(), "timestamp",
            lambda row: row["timestamp"] >= timeline["stopRequested"] and row["primary"] not in (None, original["primary"]))
        stream.until(lambda: election() is not None, 25)
        elected = election()
        timeline["newPrimaryObserved"] = elected["timestamp"]
        timeline["newPrimary"] = elected["primary"]

        def traffic_recovered():
            recent = [row for row in probes() if row["start"] >= elected["timestamp"] and row["outcome"] == "success"]
            return ({"read", "write"} <= {row["type"] for row in recent}
                    if mode == "14" else {1, "majority"} <= acknowledged_variants(recent))

        stream.until(traffic_recovered, 20)
        timeline["startRequested"] = now()
        project.guard(service)
        project.docker("start", target)
        stream.until(lambda: first(statuses(), "timestamp", lambda row: row["healthy"]
                                   and row["timestamp"] >= timeline["startRequested"]) is not None, 55)
        restored = first(statuses(), "timestamp", lambda row: row["healthy"] and row["timestamp"] >= timeline["startRequested"])
        timeline["healthyRestored"] = restored["timestamp"]
    finally:
        try:
            if target:
                project.guard(service)
                if not project.state(target)["Running"]:
                    project.docker("start", target)
                project.wait_healthy([target])
        finally:
            stream.finish(signal)

    started = next(event for event in stream.events if event["kind"] == "start")
    finished = payload(execute(project.probe_command("presence", run, started["routing"]["route"]), env=project.env))
    if before["counts"] != finished["counts"] or timeline["containerExitCode"] != 0:
        raise RuntimeError("Application counts changed or the shutdown was not graceful")
    presence_ids = set(finished["ids"])
    window = [row for row in probes()
              if timeline["stopRequested"] <= row["start"] < timeline["startRequested"]]
    writes = [row for row in probes() if row["type"] == "write"]
    recovered_writes = measure(writes, presence_ids)
    summaries = {}
    if mode == "14":
        for kind in ("read", "write"):
            subset = [row for row in probes() if row["type"] == kind
                      and row["end"] >= timeline["stopRequested"] and row["start"] < timeline["startRequested"]]
            fault = first(subset, "end", lambda row: row["outcome"] != "success")
            after_stop = first(subset, "end", lambda row: row["outcome"] == "success" and row["start"] >= timeline["stopRequested"])
            after_election = first(subset, "end", lambda row: row["outcome"] == "success" and row["start"] >= elected["timestamp"])
            success = first(subset, "end", lambda row: row["outcome"] == "success" and row["start"] >= fault["end"]) if fault else None
            summaries[kind] = {"attempted": len(subset), "failed": sum(row["outcome"] != "success" for row in subset),
                "firstFailure": fault, "firstSuccessAfterInterruption": success,
                "firstSuccessAfterStop": after_stop, "firstSuccessAfterElection": after_election,
                "observedInterruptionMs": milliseconds(fault["start"], success["end"]) if fault and success else None}
    else:
        pairs = {row["pair"] for row in window if row["concern"] == 1} & {
            row["pair"] for row in window if row["concern"] == "majority"}
        for concern in (1, "majority"):
            summaries[str(concern)] = {
                "healthy": measure([row for row in writes if row["phase"] == "healthy" and row["concern"] == concern], presence_ids),
                "failover": measure([row for row in window if row["pair"] in pairs and row["concern"] == concern], presence_ids),
            }
    return {"query": int(mode), "project": project.name, "settings": started,
            "before": original, "elected": elected, "after": restored, "timeline": timeline,
            "results": summaries, "allDiagnosticWrites": recovered_writes,
            "countsBefore": before["counts"], "countsAfter": finished["counts"],
            "presence": finished, "events": stream.events, "verification": project.verify()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "13", "14", "15", "verify", "stop"))
    parser.add_argument("--project", required=True)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    project = Project(args.project)
    if args.action == "prepare":
        project.prepare()
    elif args.action == "stop":
        project.stop()
    elif args.action == "verify":
        print(json.dumps(project.verify(), indent=2))
    else:
        if args.action == "13":
            report = project.distribution()
        else:
            project.guard("mongos")
            lock = project.work / "active-experiment"
            lock.mkdir()
            try:
                report = experiment(project, args.action)
            finally:
                lock.rmdir()
        path = args.output_dir / f"mongodb-query-{args.action}.json"
        write_json(path, report)
        print(f"Q{args.action}: {path}")


if __name__ == "__main__":
    main()

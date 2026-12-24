"""Read existing engine and coordinator logs. Does not launch or connect to a world.

python load_profile.py PATH [PATH ...] > profile.json
"""
import argparse
from collections import defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
import re
import statistics


STAMP = re.compile(r"\[(\d\d):(\d\d):(\d\d)\.(\d{3})\]")
WORLD = re.compile(r"^(\d+-\d+-\d+ \d+:\d+:\d+) (\w+) (starting|running|QA preload)$")
LUA = re.compile(r"\[s3load\] unlocal_us=(\d+) script=(\S+)")
CHUNKS = re.compile(r"\[s3load\] lua_hits=(\d+) misses=(\d+) hit_us=(\d+) miss_us=(\d+) cached_bytes=(\d+)")
PHASE = re.compile(r"\[s3load\] phase=(\w+) wall_us=(\d+) cpu_us=(\d+)")
PHASES = ("request", "approved", "connect", "spawn", "live", "answer")


def summary(values):
    values = sorted(values)
    if not values:
        return {"n": 0}
    return {"n": len(values), "median": round(statistics.median(values), 3),
            "p95": round(values[math.ceil(0.95 * len(values)) - 1], 3),
            "p99": round(values[math.ceil(0.99 * len(values)) - 1], 3), "max": round(values[-1], 3)}


def timed(lines):
    last = days = 0
    for line in lines:
        stamp = STAMP.search(line, 0, 20)
        if not stamp:
            continue
        h, m, s, ms = map(int, stamp.groups())
        now = ((h * 60 + m) * 60 + s) * 1000 + ms
        if last - now > 43200000:
            days += 86400000
        last = now
        yield now + days, line


def client(lines, samples):
    """Only complete crossings, excluding initial joins, cancelled requests and reconnections after crashes."""
    move, boot = {}, None
    for now, line in timed(lines):
        samples.profile("client", line)
        if "[s3travel] requested" in line:
            move, boot = {"request": now}, None
        elif "[s3travel] denied" in line:
            move = {}
        elif move:
            if "[s3travel] approved" in line:
                move["approved"] = now
            elif "[s3travel] connect " in line:
                move.setdefault("connect", now)
            elif "entry Idle -> Booting" in line:
                boot = now
            elif "ClientReady sent:" in line:
                move["spawn"] = now
            elif "-> Live (world ready)" in line:
                move["live"] = now
            elif "S3_TRAVEL map=" in line:
                move["answer"] = now
                if all(k in move for k in PHASES) and [move[k] for k in PHASES] == sorted(move.values()):
                    for a, b in zip(PHASES, PHASES[1:]):
                        samples.add("client", a + "_to_" + b, move[b] - move[a])
                    samples.add("client", "approved_to_live", move["live"] - move["approved"])
                    samples.add("client", "request_to_answer", now - move["request"])
                    if boot is not None and move["connect"] <= boot <= move["spawn"]:
                        samples.add("client", "connect_to_boot", boot - move["connect"])
                        samples.add("client", "boot_to_spawn", move["spawn"] - boot)
                else:
                    samples.incomplete += 1
                move = {}
    samples.incomplete += int(bool(move))


def server(lines, samples):
    start = load = prefetch = None
    for now, line in timed(lines):
        samples.profile("server", line)
        if "[x-ray]: Starting Main Loop" in line:
            start = now
        elif "[s3server] loading " in line:
            load = now
            if start is not None:
                samples.add("server", "main_loop_to_load", now - start)
        elif "[x-ray]: Prefetching Data" in line:
            prefetch = now
        elif prefetch is not None and "[x-ray]: Prefetched Data" in line:
            samples.add("server", "prefetch", now - prefetch)
            prefetch = None
        elif "[s3server] ready" in line and load is not None:
            samples.add("server", "load_to_ready", now - load)
            load = None  # The render warmup can end after the server becomes available.


class Samples:
    def __init__(self):
        self.data = defaultdict(lambda: defaultdict(list))
        self.cost = defaultdict(int)
        self.chunks = defaultdict(lambda: dict(hits=0, misses=0, hit_us=0, miss_us=0, peak_bytes=0))
        self.incomplete = self.hints = 0

    def add(self, role, name, ms):
        self.data[role][name].append(ms / 1000)

    def profile(self, role, line):
        if "[s3load]" not in line:
            return
        if m := PHASE.search(line):
            self.add(role, m[1] + "_wall", int(m[2]) / 1000)
            self.add(role, m[1] + "_cpu", int(m[3]) / 1000)
        elif m := LUA.search(line):
            self.cost[role, m[2]] += int(m[1])
        elif m := CHUNKS.search(line):
            totals = self.chunks[role]
            for name, value in zip(("hits", "misses", "hit_us", "miss_us"), m.groups()):
                totals[name] += int(value)
            totals["peak_bytes"] = max(totals["peak_bytes"], int(m[5]))

    def read(self, root):
        # A map can have a log left over from an earlier run. Include only maps started this time.
        started, first = {}, {}
        for line in (root / "world.log").read_text("utf-8").splitlines():
            if m := WORLD.match(line):
                time = datetime.fromisoformat(m[1])
                if m[3] == "starting":
                    started[m[2]] = time
                    first.setdefault(m[2], time.timestamp())
                elif m[3] == "QA preload":
                    self.hints += 1
                elif m[2] in started:
                    self.add("server", "process_to_running", (time - started.pop(m[2])).total_seconds() * 1000)
        for path in [*root.glob("peer*/appdata/logs/xray*.log"), *root.glob("sync/peer*-until-*.log")]:
            if first and path.stat().st_mtime < min(first.values()):
                continue
            with path.open(encoding="cp1251", errors="replace") as lines:
                client(lines, self)
        for level, since in first.items():
            app = root / "maps" / level / "appdata"
            for path in [*app.glob("logs/xray*.log"), *app.glob("logs-old/*.log")]:
                if path.stat().st_mtime < since:
                    continue
                with path.open(encoding="cp1251", errors="replace") as lines:
                    server(lines, self)

    def report(self):
        costs = sorted(self.cost.items(), key=lambda pair: -pair[1])
        return {"seconds": {role: {name: summary(values) for name, values in times.items()}
                            for role, times in self.data.items()},
                "incomplete": self.incomplete, "preloads": self.hints,
                "finished_lua_vms": dict(self.chunks),
                "top_unlocalizer_ms_total": {role + "/" + key: round(us / 1000, 2)
                                             for (role, key), us in costs[:10]}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", type=Path, nargs="+")
    samples = Samples()
    for path in parser.parse_args().roots:
        samples.read(path)
    print(json.dumps(samples.report(), indent=2))

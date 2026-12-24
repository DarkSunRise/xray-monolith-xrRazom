"""A crowd on several maps of one online world, through real logins.

Each group is a faction whose camp is on another map. All of its synthetic
players log in on the first map and are led home by the server, like full
clients. They stand in the camp, send their poses, shoot and place marks. With
--walk they run around the whole map in squads of three. --hybrid counts four
full games inside --players and additionally validates gameplay during HOLD.
"""
import argparse
import ctypes
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import statistics
import subprocess
import time

from run_online import OnlineLab
from run_travel import log_for, require, wait_for
from hybrid import Activities, HybridLab
from load_profile import summary, timed

# Faction, map, camp of new_game_start_locations.ltx.
GROUPS = (("stalker", "l01_escape", "rookie_village"), ("dolg", "l05_bar", "makeshift_barracks"),
          ("ecolog", "l03_agroprom", "research_institute"), ("freedom", "l07_military", "military_base"))
TICKS = re.compile(r"render world_ticks=(\d+)")


class Memory(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + \
        [(name, ctypes.c_size_t) for name in ("peak_working", "working", "peak_paged", "paged", "peak_nonpaged",
                                              "nonpaged", "pagefile", "peak_pagefile", "private")]


def usage(pid):
    """CPU seconds since the start, and private GiB."""
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))
    require(handle.value, "process ended")
    try:
        times, memory = [ctypes.c_ulonglong() for _ in range(4)], Memory(ctypes.sizeof(Memory))
        kernel.GetProcessTimes(handle, *map(ctypes.byref, times))
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size)
        return (times[2].value + times[3].value) / 1e7, memory.private / 2**30
    finally:
        kernel.CloseHandle(handle)


def camp(game, name):
    text = (game / "gamedata/configs/plugins/new_game_start_locations.ltx").read_text("cp1251")
    section = re.search(rf"^\[{name}\]\s*\n(.*?)(?=^\[|\Z)", text, re.S | re.M)[1]
    return ",".join(re.search(rf"^{axis}\s*=\s*(-?[\d.]+)", section, re.M)[1] for axis in "xyz")


def save_peaks(intervals, saves):
    """Longest tick per confirmed save entirely inside the sampled window."""
    intervals.sort()  # individual sample batches are logged and read backwards
    first = 0
    for begin, end in saves:
        if begin < intervals[0][0] or end > intervals[-1][1]:
            continue
        while first < len(intervals) and intervals[first][1] <= begin:
            first += 1
        peak = 0
        for i in range(first, len(intervals)):
            start_tick, _, ms = intervals[i]
            if start_tick >= end:
                break
            peak = max(peak, ms)
        if peak:
            yield peak


def ticks(lines, start, end, all_save_peaks=None):
    """Whole ten-second windows, plus individual intervals and work from -s3_bench."""
    rows, intervals, busy = [], [], []
    saving, saves, slow = None, [], []
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    for i, (ms, line) in enumerate(timed(lines)):
        if i == 0 and midnight + timedelta(milliseconds=ms) > start:
            midnight -= timedelta(days=1)  # process started the night before the measured interval
        now = midnight + timedelta(milliseconds=ms)
        # A save may begin before HOLD or be acknowledged after its end.
        if "[s3server] saving s3_world" in line:
            saving = now
        elif "[s3server] saved s3_world" in line and saving is not None:
            saves.append((saving, now))
            saving = None
        if not start <= now <= end:
            continue
        if match := TICKS.search(line):
            rows.append((ms, int(match[1])))
        elif "[s3bench]" in line and " samples " in line:
            # Intervals run from tick start to tick start. The log timestamp
            # follows the work of the last tick, which can itself be long.
            samples = re.findall(r"(\d+)/(\d+)", line)
            if not samples:
                continue
            now -= timedelta(microseconds=int(samples[-1][1]))
            for dt, work in reversed(samples):
                until = now
                now -= timedelta(microseconds=int(dt))
                if now < start:
                    break
                if int(dt) >= 100000:
                    slow.append((now, until))
                intervals.append((now, until, int(dt) / 1000))
                busy.append(int(work) / 1000)
    rates = [(b[1] - a[1]) * 1000 / (b[0] - a[0]) for a, b in zip(rows, rows[1:]) if b[0] > a[0]]
    require(rates, "no simulation rate in the log")
    require(intervals, "no tick samples, check -s3_bench and the server build")
    overlaps = sum(any(a < end_save and b > begin_save for begin_save, end_save in saves) for a, b in slow)
    peaks = list(save_peaks(intervals, saves))
    if all_save_peaks is not None:
        all_save_peaks.extend(peaks)
    return dict(ticks_per_second=round(statistics.mean(rates), 1), slowest_10_s=round(min(rates), 1),
                intervals_ge_100_ms=len(slow), slow_intervals_overlapping_saves=overlaps,
                save_peak_interval_ms=summary(peaks),
                interval_ms=summary(ms for _, _, ms in intervals), work_ms=summary(busy))


def fields(line):
    return {name: float(value) for name, value in re.findall(r"(\w+)=([0-9.]+)", line)}


def crowd(lab, players, seconds, maps, walk, hybrid=False):
    groups = [one for one in GROUPS if one[1] in {each["level"] for each in lab.config["maps"]}][:maps]
    require(groups and players >= len(groups), "need at least one synthetic player per map")
    if hybrid:
        require([one[1] for one in groups[:2]] == ["l01_escape", "l05_bar"], "hybrid needs Cordon and Bar")
    lab.start_with("-s3_bench")
    lab.client_flags += ["-s3_idle", str(seconds + 1200)]
    first = lab.root / "maps" / lab.config["maps"][0]["level"]
    lab.serve()
    lab.said(lab.config["maps"][0]["level"] + " running")
    # The compatibility check needs what a full client reports about this build.
    if hybrid:
        lab.party()
    else:
        observer = lab.client("peer1")
        observer.result(fresh=True)
        observer.do("seed", 1301, 0.91, 0.78)
    profile = lab.sync / "profile.log"
    profile.write_bytes(log_for(lab.root / "peer1/appdata").read_bytes())
    began, bots, go = time.monotonic(), [], lab.sync / "go"
    for index, (faction, level, name) in enumerate(groups):
        count = players // len(groups) + (index < players % len(groups))
        flags = ["--profile", profile, "--port", lab.port, "--players", count, "--seconds", seconds, "--stagger", 1500,
                 "--drain", 250, "--timeout", 600, "--cohort", index + 1, "--online", faction, "--level", level,
                 "--home", camp(first, name), "--tags", 1, "--shots", 1, "--go", go,
                 "--observers", len(lab.clients) if level == lab.config["maps"][0]["level"] else 0]
        if walk:
            flags += ["--walk", lab.root / "maps" / level / "appdata/s3-places.txt"]
        with (lab.sync / f"crowd-{level}.log").open("wb") as out:
            process = subprocess.Popen([str(first / "bin/S3Load.exe"), *map(str, flags)], cwd=first / "bin", stdout=out,
                                       stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        lab.processes.append(process)
        bots.append((level, count, lab.sync / f"crowd-{level}.log", process))

    def holding():
        lab.all_alive()
        texts = [path.read_text() for _, _, path, _ in bots]
        require(all(process.poll() is None for *_, process in bots), "a group ended before the others were ready")
        lost = [line for text in texts for line in text.splitlines() if " disconnect " in line or "timeout" in line]
        require(not lost, "somebody did not come home: " + " ".join(lost[:3]))
        return all("\nHOME " in text for text in texts)
    wait_for(holding, "everybody in their camps", 900, 1)
    joined = time.monotonic() - began
    print(f"== {players} synthetic players at home after {joined:.0f} s.", flush=True)
    before = {level: usage(lab.server(level).pid) for level, *_ in bots}
    memory = {level: [round(one[1], 2)] for level, one in before.items()}
    start, watched = datetime.now(), time.monotonic()
    go.touch()
    until, sample_at = watched + seconds, watched + 300
    jobs = lab.jobs = Activities(lab, until) if hybrid else None
    while (left := until - time.monotonic()) > 0:
        time.sleep(min(left, 2))
        lab.all_alive()
        if jobs:
            jobs.check()
        for level, _, path, _ in bots:
            require("JOIN_ERROR" not in (text := path.read_text()) and " disconnect " not in text,
                    f"players left {level}, see {path.name}")
        if time.monotonic() >= sample_at:
            sample_at += 300
            for level, *_ in bots:
                memory[level].append(round(usage(lab.server(level).pid)[1], 2))
    end, watched = datetime.now(), time.monotonic() - watched
    after = {level: usage(lab.server(level).pid) for level, *_ in bots}
    activities = jobs.finish() if jobs else {}
    if not hybrid:
        observer.do("observe")
    result, all_save_peaks = {}, []
    for level, count, path, process in bots:
        lab.all_alive()
        wait_for(lambda: process.poll() is not None, level + " group to leave", 300, 0.5)
        text = path.read_text()
        final = fields(next(line for line in text.splitlines() if line.startswith("RESULT")))
        rates = fields(next(line for line in text.splitlines() if line.startswith("RATES")))
        with log_for(lab.root / "maps" / level / "appdata").open(encoding="cp1251", errors="replace") as log:
            rate = ticks(log, start, end, all_save_peaks)
        result[level] = dict(
            players=count, passed=process.returncode == 0 and "status=PASS" in text,
            **rate,
            cores=round((after[level][0] - before[level][0]) / watched, 2), private_gib=round(after[level][1], 1),
            private_gib_every_5_min=memory[level],
            max_join_seconds=round(final["max_join_ms"] / 1000), max_ping_ms=final["max_ping_ms"],
            kib_per_second_to_each=round(rates["rx_bytes_sec"] / count / 1024, 1),
            npc_updates_per_second_each=round(rates["ai_updates_sec"] / count, 1))
        print(level, json.dumps(result[level]), flush=True)
    for client in lab.clients.values():
        client.release(sessions=1 + (2 * lab.round_trips if client.role == "peer4" else 0))
    lab.stop()
    require(all(one["passed"] for one in result.values()), "a group had errors, see its log")
    return dict(players=players, walking=walk, full_clients=len(lab.clients), total=players + len(lab.clients),
                joined_in_seconds=round(joined), held_seconds=seconds, measured_seconds=round(watched, 2),
                activities=activities, maps=result, save_peak_interval_ms=summary(all_save_peaks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--players", type=int, default=60)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--maps", type=int, default=len(GROUPS), help="1 puts everybody into one village")
    parser.add_argument("--walk", action="store_true", help="squads of three run from place to place")
    parser.add_argument("--hybrid", action="store_true", help="include four active full clients in --players")
    parser.add_argument("--net", metavar="LAG,LOSS,REORDER", help="ms each way and percents, such as 40,1,1")
    parser.add_argument("--respawn", action="store_true", help="every place may send its next squad at once")
    parser.add_argument("--new", action="store_true", help="create the maps again")
    a = parser.parse_args()
    if not 1 <= a.maps <= len(GROUPS) or a.seconds < 25 or a.players < a.maps:
        parser.error("use 1 to 4 maps, at least one player per map, and at least 25 seconds")
    if a.hybrid and (a.maps < 2 or a.players < a.maps + 4 or a.seconds < 60):
        parser.error("hybrid needs at least 2 maps, one bot per map and 4 clients, and 60 seconds")
    root = a.root.resolve(strict=True)
    config = json.loads((root / "world.json").read_text("utf-8"))
    if "-s3_loopback" not in config.get("server_flags", []) or not config["database"].endswith("-qa"):
        parser.error("use an isolated loopback QA world")
    if a.hybrid and ("l05_bar" not in {one["level"] for one in config["maps"]} or
                     config["maps"][0]["level"] != "l01_escape"):
        parser.error("hybrid needs Cordon as entry and Bar")
    if not (root / "maps" / config["maps"][0]["level"] / "bin/S3Load.exe").is_file():
        parser.error("build the QA load driver first")
    lab = (HybridLab if a.hybrid else OnlineLab)(root)
    try:
        lab.prepare(a.new)
        if a.net:
            lab.internet(a.net)
        if a.respawn:
            lab.start_with("-s3_respawn")
        result = crowd(lab, a.players - 4 if a.hybrid else a.players, a.seconds, a.maps, a.walk or a.hybrid, a.hybrid)
        (lab.sync / "result.json").write_text(json.dumps(result, indent=2) + "\n")
        print("PASS", json.dumps(result))
    finally:
        lab.close()

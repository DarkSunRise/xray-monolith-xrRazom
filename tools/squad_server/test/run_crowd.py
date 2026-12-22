"""A crowd on several maps of one online world, through real logins.

Each group is a faction whose camp is on another map. All of its synthetic
players log in on the first map and are led home by the server, like full
clients. They stand in the camp, send their poses, shoot and place marks. With
--walk they run around the whole map in squads of three.
"""
import argparse
import ctypes
from datetime import datetime
import json
from pathlib import Path
import re
import statistics
import subprocess
import time

from run_online import OnlineLab
from run_travel import log_for, require, wait_for

# Faction, map, camp of new_game_start_locations.ltx.
GROUPS = (("stalker", "l01_escape", "rookie_village"), ("dolg", "l05_bar", "makeshift_barracks"),
          ("ecolog", "l03_agroprom", "research_institute"), ("freedom", "l07_military", "military_base"))
STAMP = re.compile(r"\[(\d\d:\d\d:\d\d\.\d{3})\].*render world_ticks=(\d+)")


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


def ticks(app, start, end):
    """Simulation rate from the log, in every whole window of 10 s between two times."""
    rows = [(datetime.strptime(found[1], "%H:%M:%S.%f"), int(found[2]))
            for line in log_for(app).read_text("cp1251", "replace").splitlines() if (found := STAMP.match(line))]
    rows = [row for row in rows if start <= row[0].time() <= end]
    rates = [(b[1] - a[1]) / (b[0] - a[0]).total_seconds() for a, b in zip(rows, rows[1:])]
    require(rates, "no simulation rate in the log")
    return rates


def fields(line):
    return {name: float(value) for name, value in re.findall(r"(\w+)=([0-9.]+)", line)}


def crowd(lab, players, seconds, maps, walk):
    groups = [one for one in GROUPS if one[1] in {each["level"] for each in lab.config["maps"]}][:maps]
    first = lab.root / "maps" / lab.config["maps"][0]["level"]
    lab.serve()
    lab.said(lab.config["maps"][0]["level"] + " running")
    # The compatibility check needs what a full client reports about this build.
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
                 "--observers", int(level == lab.config["maps"][0]["level"])]
        if walk:
            flags += ["--walk", lab.root / "maps" / level / "appdata/s3-places.txt"]
        out = (lab.sync / f"crowd-{level}.log").open("wb")
        process = subprocess.Popen([str(first / "bin/S3Load.exe"), *map(str, flags)], cwd=first / "bin", stdout=out,
                                   stderr=subprocess.STDOUT)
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
    go.touch()
    print(f"== {players} synthetic players at home after {joined:.0f} s.", flush=True)
    start = datetime.now().time()
    before = {level: usage(lab.server(level).pid) for level, *_ in bots}
    memory = {level: [round(one[1], 2)] for level, one in before.items()}
    watched = time.monotonic()
    # The full client gives up after 20 minutes without a command. Its answer also shows that one can still play.
    until = watched + max(seconds - 45, 20)
    while (left := until - time.monotonic()) > 0:
        time.sleep(min(left, 300))
        observer.do("observe")
        for level, _, path, _ in bots:
            require("JOIN_ERROR" not in (text := path.read_text()) and " disconnect " not in text,
                    f"players left {level}, see {path.name}")
        for level, *_ in bots:
            memory[level].append(round(usage(lab.server(level).pid)[1], 2))
    end, watched = datetime.now().time(), time.monotonic() - watched
    after = {level: usage(lab.server(level).pid) for level, *_ in bots}
    result = {}
    for level, count, path, process in bots:
        lab.all_alive()
        wait_for(lambda: process.poll() is not None, level + " group to leave", 300, 0.5)
        text = path.read_text()
        final = fields(next(line for line in text.splitlines() if line.startswith("RESULT")))
        rates = fields(next(line for line in text.splitlines() if line.startswith("RATES")))
        rate = ticks(lab.root / "maps" / level / "appdata", start, end)
        result[level] = dict(
            players=count, passed=process.returncode == 0 and "status=PASS" in text,
            ticks_per_second=round(statistics.mean(rate), 1), slowest_10_s=round(min(rate), 1),
            cores=round((after[level][0] - before[level][0]) / watched, 2), private_gib=round(after[level][1], 1),
            private_gib_every_5_min=memory[level],
            max_join_seconds=round(final["max_join_ms"] / 1000), max_ping_ms=final["max_ping_ms"],
            kib_per_second_to_each=round(rates["rx_bytes_sec"] / count / 1024, 1),
            npc_updates_per_second_each=round(rates["ai_updates_sec"] / count, 1))
        print(level, json.dumps(result[level]), flush=True)
    observer.release(sessions=1)
    lab.stop()
    require(all(one["passed"] for one in result.values()), "a group had errors, see its log")
    return dict(players=players, walking=walk, full_clients=1, joined_in_seconds=round(joined), held_seconds=seconds, maps=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--players", type=int, default=60)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--maps", type=int, default=len(GROUPS), help="1 puts everybody into one village")
    parser.add_argument("--walk", action="store_true", help="squads of three run from place to place")
    parser.add_argument("--net", metavar="LAG,LOSS,REORDER", help="ms each way and percents, such as 40,1,1")
    parser.add_argument("--respawn", action="store_true", help="every place may send its next squad at once")
    parser.add_argument("--new", action="store_true", help="create the maps again")
    a = parser.parse_args()
    lab = OnlineLab(a.root.resolve(strict=True))
    try:
        lab.prepare(a.new)
        if a.net:
            lab.internet(a.net)
        if a.respawn:
            lab.start_with("-s3_respawn")
        summary = crowd(lab, a.players, a.seconds, a.maps, a.walk)
        (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
        print("PASS", json.dumps(summary))
    finally:
        lab.close()

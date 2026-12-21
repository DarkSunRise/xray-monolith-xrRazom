"""Exercise a crossing with two real hidden clients, using only fresh QA instances."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "load"))
from probe_handoff import require
from travel import Host, Crossing, publish, wait_for
from travel_db import TravelDB


def log_for(app):
    return max((app / "logs").glob("xray*.log"), key=lambda f: f.stat().st_mtime_ns)


class Lab:
    def __init__(self, root, port):
        self.root, self.port = root, port
        self.sync = root / "sync"
        self.run = uuid4().hex
        self.processes = []
        self.clients = {}
        require(1024 <= port < 65535 and not re.search(r"\s", str(root) + str(HERE)), "invalid port or path")
        for role in ("cordon", "garbage", "peer1", "peer2"):
            folder = root / role
            kind = role if role.startswith("peer") else "server"
            require((folder / "s3-instance.txt").read_text().splitlines() == [kind, "qa", "travel"],
                    "expected disposable travel installation")
            app = folder / "appdata"
            require(not (app / "s3-status.txt").exists() and not any((app / "savedgames").iterdir()),
                    "use fresh QA profiles")
            if kind == "server":
                settings = (app / "user.ltx").read_bytes().splitlines()
                expected = port + int(role == "garbage")
                require(f"xrr_host_lan_port {expected}".encode() in settings and b"xrr_max_players 4" in settings,
                        "QA port or capacity mismatch")
        self.sync.mkdir()

    def launch(self, role, exe, flags):
        folder = self.root / role / "bin"
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        process = subprocess.Popen([str(folder / exe), "-nointro", "-no_focus", "-silent_error_mode", *flags],
                                   cwd=folder, env=dict(os.environ, ALSOFT_DRIVERS="null"), startupinfo=startup)
        self.processes.append(process)
        print("Started", role, "PID", process.pid)
        return process

    def host(self, role, restart=False):
        app = self.root / role / "appdata"
        flags = ["-s3_server", "-s3_bench", "-s3_travel"]
        if restart:
            require(role == "garbage" and all((app / "savedgames" / ("s3_world." + ext)).stat().st_size
                                             for ext in ("scoc", "scop")), "missing clean target checkpoint")
            require(not (app / "savedgames/s3_world.xrr_peers").exists(), "unexpected saved staging data")
            (app / "s3-status.txt").rename(self.sync / "crash-status.txt")
            log_for(app).rename(self.sync / "crash.log")
            flags += ["-s3_load", "s3_world"]
        else:
            flags += ["-s3_new"]
            if role == "garbage":
                flags += ["-s3_garbage"]
        publish(app / "s3-command.txt", b"")
        level = "l01_escape" if role == "cordon" else "l02_garbage"
        return Host(app, self.launch(role, "Squad3Server.exe", flags), level)

    def start_client(self, role, phase):
        port = self.port + int(phase != "seed")
        flags = ["-s3_hidden", "-xrr_role", role, "-xrr_peers", "2", "-xrr_connect", f"127.0.0.1:{port}",
                 "-xrr_test", str(HERE / "travel.lua"), "-s3_phase", phase, "-s3_run", self.run,
                 "-s3_sync", str(self.sync)]
        self.clients[role] = (self.launch(role, "AnomalyDX11AVX.exe", flags), phase)

    def signal(self, role, suffix="ready"):
        _, phase = self.clients[role]
        marker = self.sync / f"{phase}-{role}.{suffix}"

        def arrived():
            for name, (process, _) in self.clients.items():
                require(process.poll() is None, name + " exited early, see QA log")
            return marker.exists() and marker.read_text() == self.run
        wait_for(arrived, marker.name, 420)
        print(marker.name)

    def release(self, role):
        process, phase = self.clients.pop(role)
        prefix = f"{phase}-{role}"
        publish(self.sync / (prefix + ".go"), self.run.encode())
        require(process.wait(timeout=90) == 0, prefix + " failed")
        path = log_for(self.root / role / "appdata")
        log = path.read_bytes()
        path.rename(self.sync / (prefix + ".log"))
        for line in log.splitlines():
            if b"S3_TRAVEL " in line:
                print(line[line.index(b"S3_TRAVEL "):].decode("ascii", "replace"))
        for marker in (b"DONE ok failures=0", b"S3_TRAVEL PASS run=" + self.run.encode(),
                       b"[s3server] leave confirmed=1"):
            require(marker in log, prefix + " missing " + marker.decode())

    def close(self):
        # Only handles returned by this invocation, never an existing game.
        for process in reversed(self.processes):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)


def exercise(lab, db, crash):
    source, target = lab.host("cordon"), lab.host("garbage")
    for host in (source, target):
        host.ready()
        db.register(host.boot, host.level, 4)
    if crash:
        target.save()  # empty recovery point, before any incoming gear
    for role, nick in (("peer1", "SquadQA1"), ("peer2", "SquadQA2")):
        source.gate("seed", nick, 0)
        lab.start_client(role, "seed")
        if role == "peer1":
            time.sleep(6)
    lab.signal("peer1")
    lab.signal("peer2")
    source.expect("connected 2")
    offset = len(source.events())
    lab.release("peer1")
    source.expect("connected 1", offset)
    lab.signal("peer2", "alone")
    crossing = Crossing(db, source, "SquadQA1")
    (lab.sync / "frozen.xrr_peers").write_bytes(source.roster())
    crossing.prepare(target)
    if crash:
        print("Interrupting staged destination before SQL acceptance")
        target.process.kill()
        require(target.process.wait(timeout=30) != 0, "target unexpectedly stopped cleanly")
        crossing.cancel_dead_target()
        target = lab.host("garbage", restart=True)
        target.ready()
        db.register(target.boot, target.level, 4)
        crossing.prepare(target)
    crossing.accept()
    require(db.finish(crossing.ticket, target.boot, True) == "replay-accepted", "accept replay failed")
    for phase in ("arrival", "rejoin"):
        before = len(target.events())
        lab.start_client("peer1", phase)
        lab.signal("peer1")
        target.expect("connected 1", before)
        lab.release("peer1")
        target.expect("saved s3_world", before)
        (lab.sync / (phase + ".xrr_peers")).write_bytes(target.roster())
    require(not any(line.startswith("connected ") for line in source.events()[offset + 1:]),
            "unexpected Cordon population change")
    before = len(source.events())
    lab.release("peer2")
    source.expect("saved s3_world", before)
    source.stop()
    target.stop()
    summary = db.verify(source.roster(), target.roster(), log_for(target.app).read_bytes())
    summary.update(crash_before_accept=crash, replay_accepted=True, full_clients=2,
                   rejoined=True, stayed_on_cordon=True)
    (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("PASS", json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=28773)
    parser.add_argument("--crash", action="store_true", help="stop the staged QA destination before acceptance")
    args = parser.parse_args()
    with TravelDB() as database:
        lab = Lab(args.root.resolve(strict=True), args.port)
        try:
            exercise(lab, database, args.crash)
        finally:
            lab.close()

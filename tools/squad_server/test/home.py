"""A long evening of two full clients on the world of a home package, which its owner's squad3.sh starts and stops.

  test/home.sh FOLDER HOURS SEED   in the Linux where squad3-server.tar is unpacked, see there

It runs in a container of its own, that sees the processes and the network of the computer. The world has only what
squad3.sh gives it. When the evening wants a stop or a start, home.sh outside does it with squad3.sh.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time
from uuid import uuid4

from live import Live
from run_online import CORDON, publish, require, wait_for
from run_travel import Lab
from travel import processes


def seen_from_here(ends, number=None):
    """Processes of the containers. Their own numbers are the last ones of NSpid."""
    for one in Path("/proc").glob("[0-9]*"):
        try:
            exe = os.readlink(one / "exe").removesuffix(" (deleted)")
            if not exe.endswith(ends):
                continue
            status = dict(line.split(":", 1) for line in (one / "status").read_text().splitlines())
            words = (one / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        if number is None or int(status["NSpid"].split()[-1]) == number:
            yield int(one.name), words


class World:
    """The coordinator in the container of the world. world.sh starts it again after a crash."""
    gone = None

    def poll(self):
        if any("/squad3/world" in words and "run" in words for _, words in seen_from_here(("/python3", "/python3.13"))):
            self.gone = None
        elif self.gone is None:
            self.gone = time.monotonic()
        elif time.monotonic() - self.gone > 60:
            return 1


class Home(Live):
    def __init__(self, root, known):
        self.root, self.sync, own = root, root / "sync", root / "players-run.txt"
        if not known:
            own.write_text(uuid4().hex)
        self.run = own.read_text()  # each character remembers it
        self.config = json.loads((root / "world.json").read_text("utf-8"))
        self.port, self.ingame, self.service = self.config["port"], True, World()
        self.processes, self.clients, self.hosts = [], {}, {}
        self.client_flags = ["-s3_headless", "-s3_idle", "100000", "-s3_profile", "-s3_fight", "/squad3/ds/tools/squad_server/load/combat.lua"]
        shutil.rmtree(self.sync, ignore_errors=True)
        self.sync.mkdir()

    @staticmethod
    def runs(app, game):
        path = app / "s3-process.json"
        if path.exists():
            number = json.loads(path.read_text())["pid"]
            for pid, _ in seen_from_here(f"maps/{game.name}/bin/{processes.SERVER}", number):
                return processes.LinuxProcess(os.pidfd_open(pid), pid)

    def all_alive(self):
        require(self.service.poll() is None, "the world ended")
        Lab.all_alive(self)

    def squad3(self, action):
        answer = self.root / "owner-answer.txt"
        answer.unlink(missing_ok=True)
        publish(self.root / "owner-request.txt", action.encode())
        wait_for(answer.exists, "squad3.sh " + action, 400)
        require(answer.read_text().strip() == "0", f"squad3.sh {action} failed")

    def serve(self):
        self.squad3("start")
        self.service = World()

    def stop(self):
        self.squad3("stop")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path)
    parser.add_argument("hours", type=float)
    parser.add_argument("seed", type=int)
    parser.add_argument("--known", action="store_true", help="the characters of the last evening play on")
    a = parser.parse_args()
    import evening
    lab = Home(a.root.resolve(strict=True), a.known)
    try:
        since = len(lab.lines())
        lab.serve()
        lab.said(CORDON + " running", since, 600)
        lab.enter(not a.known)
        evening.play(lab, a.hours, a.seed)
        lab.stop()
    finally:
        Lab.close(lab)
        sys.stdout.flush()

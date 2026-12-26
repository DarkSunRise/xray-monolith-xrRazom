"""A QA world that stays up between checks, with two full clients in it.

  python live.py start ROOT             opens it with the current scripts and builds, serves until "stop"
  python live.py run ROOT a.py b.py     runs files that use lab, first, second and what run_online.py knows,
                                        until one fails. Each file works after any other, once per character.
  python live.py run ROOT -c "print(first.lua('db.actor:money()'))"
  python live.py reload ROOT            installs changed scripts (and the server's build), all games read them again
  python live.py reload ROOT --new      the same with a new world and new characters
  python live.py reload ROOT --clients  the same with the current build for the clients too
  python live.py stop ROOT

Changes of travel.lua and of a check need no reload.
"""
import argparse
from contextlib import redirect_stderr, redirect_stdout, suppress
import importlib
import json
from multiprocessing.connection import Client as Connect, Listener
from pathlib import Path
from uuid import uuid4
import sys
import time
import traceback

import run_online
from run_online import CORDON, HERE, PARTNER, TRAVELLER, OnlineLab, publish, require, wait_for
import walk

sys.path.insert(0, str(HERE.parent))
import provision

CAMP = -221.0, -19.9, -168.2  # where a loner begins on Cordon


class Live(OnlineLab):
    plan = ()

    def warm(self, level, check=None):
        if self.plan and (not check or check in self.plan):
            publish(self.sync / "warm.txt", f"{uuid4().hex} {level}".encode("ascii"))

    first = second = None
    factions = {}  # of the next new characters, by role. Loners otherwise.

    def enter(self, new):
        """Both players in the running world."""
        for role in ("peer1", "peer2"):
            if role not in self.clients or self.clients[role].finished:
                self.client(role, self.factions.get(role, "stalker"))
        self.first, self.second = self.clients["peer1"], self.clients["peer2"]
        for client, cash in ((self.first, 1301), (self.second, 2702)):
            client.result(fresh=new)
            if new:
                client.do("seed", cash, 0.9, 1)

    def open(self):
        (self.sync / "warm.txt").unlink(missing_ok=True)
        for left in self.root.glob("peer*/appdata/s3-each-map.lua"):
            left.unlink()  # by a check that failed
        since = len(self.lines())
        self.serve()
        self.said(CORDON + " running", since)
        if self.plan:
            target = {"switches": "l10u_bunker", "story_mode": "l10_radar", "story_task": "l02_garbage",
                      "far_task": "y04_pole", "people": "zaton", "underground": "l03_agroprom"}.get(self.plan[0])
            if target:
                self.warm(target)

    def reload(self, new, clients):
        for client in self.clients.values():
            if clients:
                client.process.kill()
                client.process.wait()
            if client.process.poll() is None:
                client.send("outage")
            else:
                client.finished = True  # or it had crashed, and a new process continues
        if self.service.poll() is None:  # else an earlier reload failed halfway
            self.stop()
        if new:
            if clients:  # else the test driver waits for what the old character had
                self.clients.clear()
                for left in self.sync.glob("peer*"):
                    left.unlink()
            self.forget_world()
            self.prepare(False)
        importlib.reload(provision).redeploy(self.root, clients)  # its list of files may have changed
        self.open()
        self.enter(new)


    def place(self, second):
        """The first player to Cordon and the second one to this map, both at once."""
        away = [(player, level) for player, level in ((self.first, CORDON), (self.second, second))
                if player.do("observe")["map"] != level]
        for player, level in away:
            player.send(*(("guide", CORDON, *CAMP) if level == CORDON else ("cross", level)))
        for player, level in away:
            require(player.result()["map"] == level, "wrong map")

    def gather(self, squad=False, second=CORDON):
        """One squad or strangers, the first on Cordon and the second on this map. A change of
        maps takes a quarter of a minute, so nobody moves who is already in place."""
        players = self.first, self.second
        if all(bool(player.do("observe")["mates"]) == squad for player in players):
            return self.place(second)
        for player in players:
            if player.do("observe")["mates"]:
                player.do("squad", "leave")
        self.place(CORDON)  # an invitation needs both on one map
        self.first.meet(PARTNER)
        self.second.meet(TRAVELLER)
        for player in players:
            player.until("without a squad", mates="")
        if squad:
            self.first.do("squad", "invite", PARTNER)
            self.second.do("squad", "join")
            self.first.until("in a squad", mates=PARTNER)
        self.place(second)


def learned(client):
    """Achievements and articles that a character has."""
    return set(client.do("observe")["known"].split("+")) - {""}


def knows_road(client, one, other):
    return client.lua(f"txr_routes.is_route_discovered('{one}', '{other}')") == "true"


class Remote:
    """Text for the terminal that asked. The world stays open if nobody listens any more."""
    def __init__(self, connection):
        self.connection = connection

    def write(self, text):
        with suppress(OSError):
            self.connection.send(text)

    def flush(self):
        pass


def obey(lab, action, text, name):
    if action == "reload":
        lab.plan = name.split()
        lab.reload("new" in text, "clients" in text)
    elif action == "run":
        lab.all_alive()
        importlib.reload(walk)  # a longer walk often needs a new step
        space = {**vars(run_online), "lab": lab, "first": lab.first, "second": lab.second,
                 "Walk": walk.Walk, "protect": walk.protect, "press": walk.press,
                 "learned": learned, "knows_road": knows_road, "__name__": "check"}
        exec(compile(text, name, "exec"), space)


def start(root, gpu, plan, fight=False, net=None):
    run_online.check_client_mode(root, gpu)
    lab = Live(root)
    lab.plan = plan
    if gpu:
        lab.client_flags = []
    lab.client_flags += ["-s3_idle", "100000", "-s3_profile"]
    if fight:
        lab.client_flags += ["-s3_fight", str(HERE.parent / "load/combat.lua")]
    try:
        lab.start_with("-s3_profile", "-full_dumps")  # a crash of a map leaves all its memory
        if net:
            lab.internet(net)
        lab.prepare(False)
        provision.redeploy(root, True)
        lab.open()
        lab.enter(True)
        with Listener(("127.0.0.1", 0), authkey=lab.run.encode()) as door:
            publish(root / "live.json", json.dumps([door.address[1], lab.run]).encode())
            print("Ready", flush=True)
            action = ""
            while action != "stop":
                try:
                    connection = door.accept()
                except (OSError, EOFError):  # whoever wanted to ask has gone
                    continue
                with connection:
                    action, text, name = connection.recv()
                    began = time.monotonic()
                    remote, good = Remote(connection), True
                    with redirect_stdout(remote), redirect_stderr(remote):
                        try:
                            obey(lab, action, text, name)
                        except Exception:
                            good = False
                            traceback.print_exc()
                        print(f"{'OK' if good else 'FAILED'} in {time.monotonic() - began:.1f} s")
                    with suppress(OSError):
                        connection.send(good)
        lab.stop()
    finally:
        lab.close()
        (root / "live.json").unlink(missing_ok=True)


def ask(root, *request):
    port, key = json.loads((root / "live.json").read_text())
    with Connect(("127.0.0.1", port), authkey=key.encode()) as connection:
        connection.send(request)
        while isinstance(answer := connection.recv(), str):
            print(answer, end="", flush=True)
    if request[0] == "stop":
        wait_for(lambda: not (root / "live.json").exists(), "the world to close", 90)
    return answer


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["start", "run", "reload", "stop"])
    parser.add_argument("root", type=Path)
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("-c", dest="code", help="run this text and not a file")
    parser.add_argument("--new", action="store_true", help="reload into a new world")
    parser.add_argument("--clients", action="store_true", help="reload with new processes of the clients")
    parser.add_argument("--gpu", action="store_true", help="start clients that draw, for screenshots")
    parser.add_argument("--fight", action="store_true", help="start clients that can shoot and be hurt, for evening.py")
    parser.add_argument("--net", metavar="PING,LOSS,REORDER", help="delay and lose packets on every map, as in run_online.py")
    parser.add_argument("--plan", default="", help="ordered checks for QA preloading")
    a = parser.parse_args()
    root = a.root.resolve(strict=True)
    if a.action == "start":
        start(root, a.gpu, a.plan.split(), a.fight, a.net)
    else:
        text = "new " * a.new + "clients" * a.clients
        tasks = [(a.code or text, a.plan if a.action == "reload" else "-c")]
        if a.action == "run" and a.files:
            tasks = [(one.read_text("utf-8"), str(one)) for one in a.files]
        for text, name in tasks:
            if len(tasks) > 1:
                print("==", Path(name).stem, flush=True)
            if not ask(root, a.action, text, name):
                sys.exit(1)

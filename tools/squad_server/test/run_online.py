"""The online service as its players see it, with two full clients.

The world runs as its own process, exactly as an owner starts it. This driver
only plays, and kills things.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from run_travel import (CORDON, GARBAGE, HERE, PARTNER, TRAVELLER, Client, Lab, distance, log_for, require,
                        same_character, wait_for)
from headless_assets import check_maps
from travel.common import discard
from travel.copies import template
from travel.database import Database
from travel.host import publish
from travel import processes
import provision


def check_client_mode(root, gpu):
    # Do this before constructing OnlineLab, which resets the QA characters.
    if gpu and any((root / peer / "s3-headless-only.txt").exists() for peer in ("peer1", "peer2")):
        raise SystemExit("--gpu needs a complete client installation")


class OnlineLab(Lab):
    def __init__(self, root):
        self.root, self.sync, self.run = root, root / "sync", uuid4().hex
        self.settings = (root / "world.json").read_text("utf-8")
        self.config = json.loads(self.settings)
        require(self.config["database"].endswith("-qa"), "not a QA world")
        check_maps(root, self.config)
        self.port, self.ingame = self.config["port"], True
        self.processes, self.clients, self.hosts, self.service = [], {}, {}, None
        self.client_flags = ["-s3_headless"]
        self.outputs, self.pristine = 0, root / "pristine"
        for one in self.config["maps"]:
            running = self.server(one["level"])
            require(running is None, "a map of this world still runs")
        shutil.rmtree(self.sync, ignore_errors=True)
        self.sync.mkdir()
        self.forget_world()

    def internet(self, quality):
        """Delay and lose packets on every map."""
        self.start_with("-s3_net_sim", quality)

    def start_with(self, *flags):
        """More flags for every map, until close."""
        self.config["server_flags"] += flags
        (self.root / "world.json").write_text(json.dumps(self.config), "utf-8")

    def prepare(self, new):
        """Maps without players. Creating them takes minutes, so they are kept for the next run."""
        private = self.config.get("private", {}).get("maps", [])
        levels = [one["level"] for one in self.config["maps"] if one["level"] not in private]
        templates = [self.root / "maps" / level / "copies" / template(level) for level in private]
        if new:
            for folder in (self.pristine, *templates):
                shutil.rmtree(folder, ignore_errors=True)
        missing = [level for level in levels if not (self.pristine / level).exists()]
        unmade = [one.name for one in templates if not (one / "appdata/checkpoint/complete").exists()]

        def put():
            for level in levels:
                if (self.pristine / level).exists():
                    shutil.copytree(self.pristine / level, self.root / "maps" / level / "appdata/checkpoint")
        if missing or unmade:
            put()
            self.serve()
            for name in missing + unmade:
                self.said(name + " running", timeout=600)
            self.stop()
            for level in missing:
                shutil.copytree(self.root / "maps" / level / "appdata/checkpoint", self.pristine / level)
            self.forget_world()
        put()

    def forget_world(self):
        """Only a QA world: its characters, saves, and the identities of its clients."""
        database = Database(self.config["database"])
        if database.docker("ps", "-aq", "--filter", f"name=^/{database.name}$"):
            database.docker("rm", "-f", database.name)
        if database.docker("volume", "ls", "-q", "--filter", f"name=^{database.name}$"):
            database.docker("volume", "rm", database.name)
        for copy in self.root.glob("maps/*/copies/*"):
            if copy.name != template(copy.parents[1].name):
                shutil.rmtree(copy)
        for app in self.root.glob("maps/*/appdata"):
            for name in ("checkpoint", "checkpoint-new", "logs-old"):
                shutil.rmtree(app / name, ignore_errors=True)
            for path in (*(app / "savedgames").iterdir(), *app.glob("s3-*")):
                path.unlink()
        for app in self.root.glob("peer*/appdata"):
            for path in (*(app / "savedgames").iterdir(), *app.glob("s3*")):
                path.unlink()
        for name in ("status.json", "world.log"):
            (self.root / name).unlink(missing_ok=True)

    def folders(self, level):
        """The data of a map and of its copies, those that run first."""
        game = self.root / "maps" / level
        return sorted((game / "appdata", *game.glob("copies/*/appdata")), key=lambda app: not self.runs(app, game))

    @staticmethod
    def runs(app, game):
        path = app / "s3-process.json"
        if path.exists():
            return processes.find(json.loads(path.read_text())["pid"], game / "bin" / processes.SERVER)

    def server(self, level):
        return self.runs(self.folders(level)[0], self.root / "maps" / level)

    def serve(self):
        self.outputs += 1
        with (self.sync / f"world-{self.outputs}.out").open("wb") as out:
            self.service = subprocess.Popen([sys.executable, "-B", "-u", str(HERE.parent / "online.py"), "run",
                                             str(self.root)], stdout=out, stderr=subprocess.STDOUT,
                                            **processes.APART)

    def lines(self):
        path = self.root / "world.log"
        return path.read_text("utf-8").splitlines() if path.exists() else []

    def said(self, text, since=0, timeout=120):
        def found():
            self.all_alive()
            return [line for line in self.lines()[since:] if text in line]
        line = wait_for(found, "the world to say: " + text, timeout, 0.1)[0]
        print(line, flush=True)
        return line

    def all_alive(self):
        require(self.service.poll() is None, "the service ended, see " + f"world-{self.outputs}.out")
        for line in (self.sync / f"world-{self.outputs}.out").read_text("utf-8", "replace").splitlines():
            if " travel level " in line:  # said whenever a process has opened a map
                require(line.split()[2] == line.split()[-1], "a map left its place: " + line)
        super().all_alive()

    def client(self, role, faction="stalker", extra=()):
        flags = ["-s3_hidden", "-xrr_role", role, "-xrr_peers", "2", "-xrr_test", str(HERE / "travel.lua"),
                 "-s3_run", self.run, "-s3_sync", str(self.sync), "-xrr_repl", str(self.sync), "-s3_ingame",
                 "-s3_online", f"127.0.0.1:{self.port}", "-s3_faction", faction, *self.client_flags, *extra]
        # A shortcut gives every launch its own -s3_run. Here all of them share one.
        (self.root / role / "appdata/s3-travel-local.txt").unlink(missing_ok=True)
        old = self.clients.get(role)
        self.clients[role] = Client(self, role, self.launch(role, processes.CLIENT, flags),
                                    old.number + 1 if old else 0)
        return self.clients[role]

    def lua(self, text, level=CORDON):
        """Run an expression or statements in the process of a map, by its level or by the name of a copy."""
        copies = list(self.root.glob(f"maps/*/copies/{level}/appdata"))
        app = copies[0] if copies else self.folders(level)[0]
        request, answer = app / "s3-lua.txt", app / "s3-lua-answer.txt"
        number = uuid4().hex  # two threads may ask two maps at once
        publish(request, f"--{number}\n{text}".encode("cp1251"))

        def answered():
            self.all_alive()
            lines = answer.read_text("cp1251", "replace").splitlines() if answer.exists() else []
            return len(lines) == 4 and lines[0] == number and lines
        try:
            _, verdict, result, _ = wait_for(answered, level + " to answer", 30, 0.05)
        finally:
            discard(request)
        require(verdict == "ok", result)
        return result

    def owner(self, action, *words):
        subprocess.run([sys.executable, "-B", str(HERE.parent / "online.py"), action, str(self.root), *words], check=True)

    def agreed(self):
        """Whether the last reports of all running maps name the same next events."""
        last = [[line for line in (self.folders(one["level"])[0] / "s3-status.txt").read_text().splitlines()
                 if line.startswith("clock 2")][-1].split(maxsplit=3)[3]
                for one in self.config["maps"] if self.server(one["level"])]
        print(last, flush=True)
        return len(last) > 1 and len(set(last)) == 1

    def stop(self, *words):
        self.owner("stop", *words)
        require(self.service.wait(timeout=30) == 0, "the service failed at its end")

    def close(self):
        (self.root / "world.json").write_text(self.settings, "utf-8")
        if self.service and self.service.poll() is None:
            self.service.kill()
            self.service.wait()
        super().close()
        for one in self.config["maps"]:
            while running := self.server(one["level"]):
                running.kill()
                running.wait(30)


CAR_PARK, BARRACKS = (106.27, -2.86, -1.75), (230.95, -3.79, 128.78)  # new_game_start_locations.ltx


# Whether the story sends this player to the leader of the faction for the first work, and to nobody else.
LEADER = """(function()
    local leaders, right = axr_task_manager.drx_sl_main_honcho_table, true
    for _, leader in pairs(leaders) do
        right = right and db.actor:has_info('drx_sl_start_game_' .. leader) == (leader == leaders['{0}'])
    end
    return right
end)()"""


def camps(lab):
    """New characters begin with their factions, and guides lead to other maps."""
    began = time.monotonic()
    lab.serve()
    lab.said(CORDON + " running")
    print("== A bandit and a Duty member log in for the first time.")
    first, second = lab.client("peer1", "bandit"), lab.client("peer2", "dolg")
    first.result(fresh=True)
    first.do("seed", 1301, 0.91, 0.78)
    first.until("at the car park", x=lambda x: abs(x - CAR_PARK[0]) < 3)
    second.result(fresh=True)
    lab.said(f"l05_bar login {PARTNER} open", timeout=240)
    second.do("seed", 2702, 0.85, 1)
    b = second.until("in the barracks", map="l05_bar", x=lambda x: abs(x - BARRACKS[0]) < 3)
    for client, faction in ((first, "bandit"), (second, "dolg")):
        require(client.lua(LEADER.format(faction)) == "true", f"the story sends a new member of {faction} to others")
    print("== A guide leads the Duty member back to Cordon.")
    second.send("guide", CORDON, -221.0, -19.9, -168.2)
    seen = second.result()
    require(seen["map"] == CORDON and abs(seen["x"] + 221) < 3, "the guide led elsewhere")
    same_character(b, seen)
    first.release(sessions=1)
    second.release(sessions=3)
    lab.stop()
    return dict(full_clients=2, seconds=round(time.monotonic() - began), camp_on_this_map=True,
                camp_on_another_map=True, leader_of_the_faction=True, guide_to_another_map=True)


def emission(lab):
    """One emission passes over two maps at the same time, and both agree on the next one."""
    began = time.monotonic()
    lab.serve()
    lab.said(CORDON + " running")
    first, second = lab.client("peer1"), lab.client("peer2", "dolg")
    first.result(fresh=True)
    second.result(fresh=True)
    lab.said(f"l05_bar login {PARTNER} open", timeout=240)
    first.do("seed", 1301, 0.91, 1)
    second.do("seed", 2702, 0.85, 1)
    second.until("on Bar", map="l05_bar")
    lab.owner("emission")
    lab.said("the next emission begins")
    seen = []
    for client in (first, second):
        client.send("emission")
    for client in (first, second):
        client.result()
        seen.append(time.monotonic())
    print(f"== Both emissions were seen within {seen[1] - seen[0]:.0f} s.", flush=True)
    for client in (first, second):
        client.send("calm")
    for client in (first, second):
        client.result(timeout=600)
    time.sleep(65)  # two reports of each map
    require(lab.agreed(), "the maps expect different emissions")
    first.release(sessions=1)
    second.release(sessions=2)
    lab.stop()
    return dict(full_clients=2, seconds=round(time.monotonic() - began), one_emission_on_two_maps=True,
                one_next_emission=True)


def online(lab):
    began = time.monotonic()
    passed = {}
    unknown = "k00_marsh"  # Cordon has exits there, this world does not

    def step(name, title):
        passed[name] = True
        print(f"== {time.monotonic() - began:.0f} s. {title}", flush=True)

    lab.serve()
    lab.said(CORDON + " running")

    step("new_characters", "Two players log in for the first time.")
    first, second = lab.client("peer1"), lab.client("peer2")
    first.result(fresh=True)
    second.result(fresh=True)
    a, b = first.do("seed", 1301, 0.91, 0.78), second.do("seed", 2702, 0.85, 1)
    first.meet(PARTNER)

    step("closed_exit", "One tries an exit to a map that this world does not have.")
    first.do("closed", unknown)

    step("death", "One dies on the road and comes back to a camp without the backpack.")
    a = first.do("die")
    require(a["hp"] > 0.99 and a["rounds"] == 5, "did not come back whole")
    a = first.do("observe")

    step("map_on_demand", "One goes to a map that nobody has been on.")
    require(lab.server(GARBAGE) is None, "Garbage runs without a player")
    first.send("cross", GARBAGE)
    seen = first.result()
    require(seen["map"] == GARBAGE, "wrong map")
    same_character(a, seen)
    a = seen

    step("login_leads_to_the_character", "The game is closed and started again. Its first map sends it on.")
    first.release(sessions=2)
    since = len(lab.lines())
    first = lab.client("peer1")
    a2 = first.result()
    require(a2["map"] == GARBAGE and distance(a2, (a["x"], a["y"], a["z"])) < 3, "not where the player left")
    same_character(a, a2)
    lab.said(f"{CORDON} login {TRAVELLER} s3_goto:", since)

    step("coordinator_killed", "The coordinator is killed. Both maps and players go on.")
    lab.service.kill()
    lab.service.wait()
    lab.service = argparse.Namespace(poll=lambda: None)
    first.do("roam")
    b = second.do("play")
    since = len(lab.lines())
    lab.serve()
    lab.said(GARBAGE + " still runs", since)
    lab.said(CORDON + " running", since)
    second.send("cross", GARBAGE)
    seen = second.result()
    require(seen["map"] == GARBAGE, "the new coordinator did not move a player")
    same_character(b, seen)
    first.meet(PARTNER)

    step("map_killed", "Their map crashes after an autosave, and both come back by themselves.")
    a = first.do("observe")
    time.sleep(lab.config["autosave_seconds"] + 5)
    first.send("outage")
    second.send("outage")
    since = len(lab.lines())
    lab.server(GARBAGE).kill()
    b2, a2 = second.result(), first.result()
    require(a2["map"] == b2["map"] == GARBAGE, "not back on the crashed map")
    same_character(a, a2, ("cash", "items"))
    same_character(seen, b2, ("cash", "items"))
    lab.said(GARBAGE + " continues", since)

    step("restart_leads_back", "The world restarts. Both come back to their map, which starts for them.")
    first.send("outage")
    second.send("outage")
    since = len(lab.lines())
    lab.owner("restart")
    b2, a3 = second.result(), first.result()
    require(a3["map"] == b2["map"] == GARBAGE, "not back on their map after the restart")
    same_character(a2, a3)
    same_character(seen, b2, ("cash", "items"))
    lab.said("Restarting", since)

    step("impostor", "Somebody with the same account number but another key is turned away.")
    second.release(sessions=2)
    key = lab.root / "peer2/appdata/s3_account.key"
    secret = key.read_bytes()
    key.write_bytes(bytes(reversed(secret)))
    since = len(lab.lines())
    number = second.number
    thief = lab.client("peer2")
    lab.said(f"{CORDON} login {PARTNER} st_s3_login_key", since)
    thief.process.kill()
    thief.process.wait()
    thief.finished = True
    key.write_bytes(secret)
    require(not (lab.sync / f"peer2-{number + 1}.out").exists(), "the impostor played")

    step("owner_stops_the_world", "The world stops, and continues another day.")
    a = first.do("observe")
    first.release(sessions=1)  # the crashed map did not say goodbye
    lab.stop()
    require(not any(lab.server(one["level"]) for one in lab.config["maps"]), "a map outlived the world")
    lab.serve()
    first = lab.client("peer1")
    a2 = first.result()
    require(a2["map"] == GARBAGE, "forgot the map")
    same_character(a, a2)
    first.release(sessions=1)
    lab.stop()
    return dict(full_clients=2, seconds=round(time.monotonic() - began), **passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--camps", action="store_true", help="only where new characters begin, and guides")
    parser.add_argument("--emission", action="store_true", help="only one emission on two maps")
    parser.add_argument("--net", metavar="LAG,LOSS,REORDER", help="ms each way and percents, such as 40,1,1")
    parser.add_argument("--new", action="store_true", help="create the maps again, for a changed save format")
    parser.add_argument("--gpu", action="store_true", help="clients that draw")
    a = parser.parse_args()
    check_client_mode(a.root, a.gpu)
    lab = OnlineLab(a.root.resolve(strict=True))
    provision.redeploy(lab.root, True)  # or it would check the build of another day
    if a.gpu:
        lab.client_flags = []
    try:
        lab.prepare(a.new)
        if a.net:
            lab.internet(a.net)
        summary = (camps if a.camps else emission if a.emission else online)(lab)
        (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
        print("PASS", json.dumps(summary))
    finally:
        lab.close()

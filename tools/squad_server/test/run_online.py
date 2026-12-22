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
import threading
import time
from uuid import uuid4

from run_travel import (CORDON, GARBAGE, HERE, PARTNER, TRAVELLER, Client, Lab, distance, log_for, require,
                        same_character, wait_for)
from travel.database import Database
from travel.host import publish
from travel.mapserver import RunningProcess


GREETING = "Сегодня вечером общий рейд"


class OnlineLab(Lab):
    def __init__(self, root):
        self.root, self.sync, self.run = root, root / "sync", uuid4().hex
        self.settings = (root / "world.json").read_text("utf-8")
        self.config = json.loads(self.settings)
        require(self.config["database"].endswith("-qa"), "not a QA world")
        self.port, self.ingame = self.config["port"], True
        self.processes, self.clients, self.hosts, self.service = [], {}, {}, None
        self.client_flags, self.questions = ["-s3_headless"], 0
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
        levels = [one["level"] for one in self.config["maps"]]
        if new:
            shutil.rmtree(self.pristine, ignore_errors=True)
        if not self.pristine.exists():
            self.serve()
            for level in levels:
                self.said(level + " running", timeout=600)
            self.stop()
            for level in levels:
                shutil.copytree(self.root / "maps" / level / "appdata/checkpoint", self.pristine / level)
            self.forget_world()
        for level in levels:
            shutil.copytree(self.pristine / level, self.root / "maps" / level / "appdata/checkpoint")

    def forget_world(self):
        """Only a QA world: its characters, saves, and the identities of its clients."""
        database = Database(self.config["database"])
        if database.docker("ps", "-aq", "--filter", f"name=^/{database.name}$"):
            database.docker("rm", "-f", database.name)
        if database.docker("volume", "ls", "-q", "--filter", f"name=^{database.name}$"):
            database.docker("volume", "rm", database.name)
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

    def server(self, level):
        path = self.root / "maps" / level / "appdata/s3-process.json"
        if path.exists():
            return RunningProcess.find(json.loads(path.read_text())["pid"], path.parents[1] / "bin/Squad3Server.exe")

    def serve(self):
        self.outputs += 1
        with (self.sync / f"world-{self.outputs}.out").open("wb") as out:
            self.service = subprocess.Popen([sys.executable, "-B", "-u", str(HERE.parent / "online.py"), "run",
                                             str(self.root)], stdout=out, stderr=subprocess.STDOUT,
                                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)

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
        super().all_alive()

    def client(self, role, faction="stalker"):
        flags = ["-s3_hidden", "-xrr_role", role, "-xrr_peers", "2", "-xrr_test", str(HERE / "travel.lua"),
                 "-s3_run", self.run, "-s3_sync", str(self.sync), "-xrr_repl", str(self.sync), "-s3_ingame",
                 "-s3_online", f"127.0.0.1:{self.port}", "-s3_faction", faction, *self.client_flags]
        # A shortcut gives every launch its own -s3_run. Here all of them share one.
        (self.root / role / "appdata/s3-travel-local.txt").unlink(missing_ok=True)
        old = self.clients.get(role)
        self.clients[role] = Client(self, role, self.launch(role, "AnomalyDX11AVX.exe", flags),
                                    old.number + 1 if old else 0)
        return self.clients[role]

    def lua(self, text, level=CORDON):
        """Run an expression or statements in the process of a map."""
        app = self.root / "maps" / level / "appdata"
        request, answer = app / "s3-lua.txt", app / "s3-lua-answer.txt"
        self.questions += 1
        publish(request, f"--{self.questions}\n{text}".encode("cp1251"))

        def answered():
            self.all_alive()
            lines = answer.read_text("cp1251").splitlines() if answer.exists() else []
            return len(lines) == 4 and lines[0] == str(self.questions) and lines
        try:
            _, verdict, result, _ = wait_for(answered, level + " to answer", 30, 0.05)
        finally:
            request.unlink()
        require(verdict == "ok", result)
        return result

    def owner(self, action, *words):
        subprocess.run([sys.executable, "-B", str(HERE.parent / "online.py"), action, str(self.root), *words], check=True)

    def agreed(self):
        """Whether the last reports of all running maps name the same next events."""
        last = [[line for line in (self.root / "maps" / one["level"] / "appdata/s3-status.txt").read_text().splitlines()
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
            running = self.server(one["level"])
            if running:
                running.kill()


CAR_PARK, BARRACKS = (106.27, -2.86, -1.75), (230.95, -3.79, 128.78)  # new_game_start_locations.ltx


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
    print("== A guide leads the Duty member back to Cordon.")
    second.send("guide", CORDON, -221.0, -19.9, -168.2)
    seen = second.result()
    require(seen["map"] == CORDON and abs(seen["x"] + 221) < 3, "the guide led elsewhere")
    same_character(b, seen)
    first.release(sessions=1)
    second.release(sessions=3)
    lab.stop()
    return dict(full_clients=2, seconds=round(time.monotonic() - began), camp_on_this_map=True,
                camp_on_another_map=True, guide_to_another_map=True)


NOTES = "encyclopedia__notes_letter_rf_tip_controller", "encyclopedia__notes_letter_rf_tip_burer"


def pvp(lab):
    """Where the owner allows it players can fight each other, but not their own squad."""
    began = time.monotonic()
    settings = lab.root / "maps" / CORDON / "appdata/user.ltx"
    before = settings.read_bytes()
    require(b"xrr_friendly_fire off" in before, "QA worlds are peaceful")
    try:
        for allowed in (False, True):
            settings.write_bytes(before.replace(b"xrr_friendly_fire off", b"xrr_friendly_fire " +
                                                (b"on" if allowed else b"off")))
            lab.serve()
            lab.said(CORDON + " running", len(lab.lines()))
            first, second = lab.client("peer1"), lab.client("peer2")
            for client, cash in ((first, 1301), (second, 2702)):
                client.result(fresh=not allowed)
                if not allowed:
                    client.do("seed", cash, 0.9, 1)
            first.meet(PARTNER)
            second.meet(TRAVELLER)
            first.do("shoot")
            require(second.do("observe")["wounds"] == int(allowed), f"pvp={allowed} was not respected")
            if not allowed:
                stranger = second.do("observe")["respect"]
                own = first.do("earn", "geologist", NOTES[0])
                require(own["known"] == "+".join((NOTES[0], "geologist")), f"earned {own['known']}")
                seen = second.do("observe")
                require(seen["known"] == "" and seen["respect"] == stranger, f"a stranger got {seen}")
            if allowed:
                first.do("squad", "invite", PARTNER)
                second.do("squad", "join")
                first.until("in a squad", mates=PARTNER)
                before_quest = second.do("observe")["respect"]
                own = first.do("earn", "infopreneur", NOTES[1])
                require(own["known"] == "+".join((NOTES[1], NOTES[0], "geologist", "infopreneur")),
                        f"the character knows {own['known']}")
                seen = second.do("observe")
                require(seen["known"] == "+".join((NOTES[1], "infopreneur")) and
                        float(seen["respect"]) == float(before_quest) + 50, f"the squad got {seen}")
                first.do("shoot")
                require(second.do("observe")["wounds"] == 1, "hurt by a squadmate")
                first.do("road", "agr", "agr_u")
                require(second.do("observe")["manholes"] == "true", "the squad did not hear of a road")
                lab.owner("say", GREETING)
                first.send("outage")
                second.send("outage")
                since = len(lab.lines())
                lab.owner("restart", "--minutes", "1")
                lab.said("st_s3_restarting 1", since)
                require({first.result()["map"], second.result()["map"]} == {CORDON}, "not back after the restart")
                goodbye = threading.Thread(target=lab.stop, args=("--minutes", "1"))
                goodbye.start()
                lab.said("st_s3_closing 1")
                time.sleep(5)
            for client in (first, second):
                client.release(sessions=1)
            if not allowed:
                lab.stop()
                continue
            goodbye.join()
            for role in ("peer1", "peer2"):
                heard = max(lab.sync.glob(role + "-until-*.log"), key=lambda one: one.stat().st_mtime).read_bytes()
                heard = [line.split("the owner says: ")[1].strip() for line in heard.decode("cp1251").splitlines()
                         if "the owner says: " in line]
                require(len(heard) == 3 and heard[0] == GREETING and
                        all("1" in one and "st_s3" not in one for one in heard[1:]),
                        f"{role} heard {heard}")
    finally:
        settings.write_bytes(before)
    return dict(full_clients=2, seconds=round(time.monotonic() - began), peace=True, war=True, squad_is_spared=True,
                owner_heard=True, back_after_restart=True)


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


def underground(lab):
    """Down through a manhole of Agroprom and up again, while somebody stays there."""
    began = time.monotonic()
    surface, below = "l03_agroprom", "l03u_agr_underground"
    lab.serve()
    lab.said(CORDON + " running")
    first, second = lab.client("peer1"), lab.client("peer2")
    for client, cash in ((first, 1301), (second, 2702)):
        client.result(fresh=True)
        client.do("seed", cash, 0.9, 1)
    require(first.do("observe")["manholes"] == "false", "a new character knows the way down")
    first.do("road", "agr", "agr_u")  # on Cordon, for another map
    for client in (first, second):
        client.send("guide", surface, -146.0, 0.0, -140.0)
    for client in (first, second):
        require(client.result()["map"] == surface, "the guide led elsewhere")
    a = first.do("observe")
    require(a["manholes"] == "true", "the road was forgotten on the way")
    require(second.do("observe")["manholes"] == "false", "a stranger learnt the road")
    print("== One goes down.", flush=True)
    first.send("cross", below, "agr_space_restrictor_to_agr_ug_1")
    seen = first.result()
    require(seen["map"] == below, "not in the underground")
    same_character(a, seen)
    require(second.do("observe")["map"] == surface, "the other one was taken along")
    print("== And up again.", flush=True)
    first.send("step", 83.4, -20.4, -186.7)  # agru_level_changer_to_agroprom_2
    up = first.result()
    require(up["map"] == surface and distance(up, (70.4, -2.4, -261.3)) < 5, "not at the way out")
    same_character(seen, up)
    first.release(sessions=4)
    second.release(sessions=2)
    lab.stop()
    return dict(full_clients=2, seconds=round(time.monotonic() - began), down=True, up=True, the_other_stayed=True,
                road_goes_with_the_character=True)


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
    parser.add_argument("--pvp", action="store_true", help="only whether players can hurt each other")
    parser.add_argument("--emission", action="store_true", help="only one emission on two maps")
    parser.add_argument("--underground", action="store_true", help="only down to an underground and back")
    parser.add_argument("--net", metavar="LAG,LOSS,REORDER", help="ms each way and percents, such as 40,1,1")
    parser.add_argument("--new", action="store_true", help="create the maps again, for a changed save format")
    parser.add_argument("--gpu", action="store_true", help="clients that draw")
    a = parser.parse_args()
    lab = OnlineLab(a.root.resolve(strict=True))
    if a.gpu:
        lab.client_flags = []
    try:
        lab.prepare(a.new)
        if a.net:
            lab.internet(a.net)
        summary = (camps if a.camps else underground if a.underground else emission if a.emission else pvp if a.pvp else online)(lab)
        (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
        print("PASS", json.dumps(summary))
    finally:
        lab.close()

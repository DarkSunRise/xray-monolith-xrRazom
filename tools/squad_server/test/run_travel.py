"""Character travel between Cordon and Garbage on fresh, isolated QA instances."""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "load")]
from postgres_lab import PostgresLab
from travel.common import require, wait_for
from travel.coordinator import Coordinator, Crossing, Traveller
from travel.host import Host, publish
from travel.roster import compare, gear_mappings, parse_roster
from travel.store import CharacterStore, DestinationFull

CAPACITY = 4
LEVELS = {"cordon": "l01_escape", "garbage": "l02_garbage"}
TRAVELLER, PARTNER = "SquadQA1", "SquadQA2"
SOUVENIR = b"medkit_army"  # picked up by travel.lua
GARBAGE, CORDON = LEVELS["garbage"], LEVELS["cordon"]


def log_for(app):
    return max((app / "logs").glob("xray*.log"), key=lambda f: f.stat().st_mtime_ns)


class Lab:
    """Disposable installations and the processes started by this invocation."""
    def __init__(self, root, port, ingame=False, interactive=False):
        self.root, self.port, self.ingame = root, port, ingame or interactive
        self.sync = root / "sync"
        self.run = uuid4().hex
        self.processes = []
        self.clients = {}
        self.client_flags = []
        self.hosts = {}
        require(1024 <= port < 65535 and not re.search(r"\s", str(root) + str(HERE)), "invalid port or path")
        if not interactive:
            require((root / "peer2").is_dir(), "automated travel requires the two-client lab")
        for role in ("cordon", "garbage", "peer1") + (() if interactive else ("peer2",)):
            self._check_folder(root / role, role)
        self.sync.mkdir()

    def port_of(self, role):
        return self.port + list(LEVELS).index(role)

    def _check_folder(self, folder, role):
        server = role in LEVELS
        require((folder / "s3-instance.txt").read_text().splitlines() ==
                ["server" if server else role, "qa", "travel"], "expected disposable travel installation")
        half = "s3_travel_host.script" if server else "modxml_s3_travel.script"
        for script in ("s3_routes.script", half):
            require((folder / "gamedata/scripts" / script).is_file(), "prepare a fresh travel lab")
        app = folder / "appdata"
        require(not (app / "s3-status.txt").exists() and not any((app / "savedgames").iterdir()),
                "use fresh QA profiles")
        if server:
            settings = (app / "user.ltx").read_bytes().splitlines()
            require(f"xrr_host_lan_port {self.port_of(role)}".encode() in settings and
                    f"xrr_max_players {CAPACITY}".encode() in settings, "QA port or capacity mismatch")

    def launch(self, role, exe, flags, visible=False):
        folder = self.root / role / "bin"
        startup = subprocess.STARTUPINFO()
        if not visible:
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = subprocess.SW_HIDE
        capture = "-s3_qa_stderr" in flags
        with ((self.sync / f"{role}-stderr.log").open("xb") if capture else nullcontext()) as errors:
            process = subprocess.Popen([str(folder / exe), "-nointro", "-no_focus", "-silent_error_mode", *flags],
                                       cwd=folder, env=None if visible else dict(os.environ, ALSOFT_DRIVERS="null",
                                                                                  ALSOFT_CONF=str(HERE / "alsoft.ini")),
                                       startupinfo=startup, stderr=errors)
        self.processes.append(process)
        print("Started", role, "PID", process.pid)
        return process

    def host(self, role, restart=False, players=False):
        app = self.root / role / "appdata"
        flags = ["-s3_server", "-s3_bench", "-s3_travel"]
        if self.ingame:
            flags.append("-s3_ingame")
        if restart:
            require(all((app / "savedgames" / ("s3_world." + ext)).stat().st_size for ext in ("scoc", "scop")),
                    "missing clean checkpoint")
            require((app / "savedgames/s3_world.xrr_peers").exists() == players, "unexpected saved characters")
            (app / "s3-status.txt").rename(self.sync / "crash-status.txt")
            log_for(app).rename(self.sync / "crash.log")
            flags += ["-s3_load", "s3_world"]
        else:
            flags.append("-s3_new")
            if role == "garbage":
                flags += ["-s3_start", "train_hangar"]
        publish(app / "s3-command.txt", b"")
        self.hosts[role] = Host(app, self.launch(role, "Squad3Server.exe", flags), LEVELS[role], self.port_of(role))
        return self.hosts[role]

    def client(self, role, server):
        """Start a full client that takes commands from this driver."""
        flags = ["-s3_hidden", "-xrr_role", role, "-xrr_peers", "2",
                 "-xrr_connect", f"127.0.0.1:{self.port_of(server)}", "-xrr_test", str(HERE / "travel.lua"),
                 "-s3_run", self.run, "-s3_sync", str(self.sync)]
        if self.ingame:
            flags += ["-s3_ingame", "-xrr_repl", str(self.sync)]
        old = self.clients.get(role)
        self.clients[role] = Client(self, role, self.launch(role, "AnomalyDX11AVX.exe", flags),
                                    old.number + 1 if old else 0)
        return self.clients[role]

    def all_alive(self):
        for role, host in self.hosts.items():
            require(host.alive(), f"{role} server stopped, see its log")
        for client in self.clients.values():
            require(client.finished or client.process.poll() is None, client.role + " exited early, see QA log")

    def close(self):
        # Only handles returned by this invocation, never an existing game.
        for process in reversed(self.processes):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)


class Client:
    """One game process. See travel.lua for the commands."""
    def __init__(self, lab, role, process, number):
        self.lab, self.role, self.process, self.number = lab, role, process, number
        self.nickname = {"peer1": TRAVELLER, "peer2": PARTNER, "peer3": "SquadQA3", "peer4": "SquadQA4"}[role]
        self.finished = False
        if number:
            # A new process of the same character answers the next number.
            publish(lab.sync / f"{role}.seq", str(number).encode())

    def send(self, *words):
        self.number += 1
        publish(self.lab.sync / f"{self.role}-{self.number}.cmd", " ".join(map(str, words)).encode())

    def result(self, timeout=420, fresh=False):
        path = self.lab.sync / f"{self.role}-{self.number}.out"

        def answered():
            self.lab.all_alive()
            text = path.read_text() if path.exists() else ""
            return text.endswith("end=\n") and dict(line.split("=", 1) for line in text.splitlines())
        seen = wait_for(answered, path.name, timeout)
        require("error" not in seen, f"{self.role}: {seen.get('error')}")
        require((seen["marker"] == "true") != fresh, self.role + " plays a different character")
        for name in ("x", "y", "z", "hp", "wear", "rounds", "cash", "wounds"):
            seen[name] = float(seen[name])
        print(f"{self.role} {seen['map']} ({seen['x']:.1f}, {seen['y']:.1f}, {seen['z']:.1f})",
              f"with [{seen['partners']}] items={seen['items'].count(',') + 1} rounds={seen['rounds']:.0f}")
        return seen

    def do(self, *words):
        self.send(*words)
        return self.result()

    def lua(self, text):
        """Run an expression or statements in this game."""
        path = self.lab.sync / f"{self.role}.lua"
        publish(path, text.encode("cp1251"))
        return self.do("lua", path)["value"]

    def until(self, label, **expected):
        """Observe until each named value is as expected."""
        def matches():
            seen = self.do("observe")
            return all(value(seen[name]) if callable(value) else seen[name] == value
                       for name, value in expected.items()) and seen
        return wait_for(matches, f"{self.role} {label}", 60)

    def meet(self, nickname):
        """Wait until the other player's avatar is live in this client."""
        return self.until("to see " + nickname, partners=nickname)

    def release(self, sessions):
        """Quit through the menu and check the client's own log."""
        self.do("done")
        self.finished = True
        require(self.process.wait(timeout=90) == 0, self.role + " failed")
        path = log_for(self.lab.root / self.role / "appdata")
        log = path.read_bytes()
        path.rename(self.lab.sync / f"{self.role}-until-{self.number}.log")
        require(b"DONE ok failures=0" in log, self.role + " did not finish")
        require(log.count(b"[s3server] leave confirmed=1") == sessions, self.role + " had an unclean leave")
        return log


def same_character(before, after, exact=("cash", "items", "rounds")):
    for name in exact:
        require(before[name] == after[name], name + " changed on the way")
    require(abs(before["wear"] - after["wear"]) <= 0.002 and abs(before["hp"] - after["hp"]) <= 0.02,
            "wear or health changed on the way")


def distance(seen, point):
    return sum((seen[axis] - value) ** 2 for axis, value in zip("xyz", point)) ** 0.5


class Ledger:
    """Follow every item of every crossing through the servers' own records."""
    def __init__(self):
        self.last = {}  # nickname -> (profile, mapping, host) of the latest crossing
        self.checked = 0

    def record(self, crossing):
        host, moved = crossing.target, crossing.travellers
        mappings = gear_mappings(log_for(host.app).read_bytes())[-len(moved):]
        for one, mapping in zip(moved, mappings):
            self.last[one.nickname] = one.profile, mapping, host
            # The destination has saved the accepted record. Nobody has played it yet.
            self.verify(one.nickname)

    def verify(self, nickname):
        profile, mapping, host = self.last[nickname]
        saved = parse_roster(host.roster())[nickname]
        items = compare(profile, saved, mapping)
        require(saved.netid == profile.netid, "wrong account at destination")
        require(not (items.added or items.removed or items.changed), "inventory changed in transit")
        # GAMMA can tick between measurements.
        require(saved.cash == profile.cash and abs(saved.health - profile.health) <= 0.02,
                "money or health changed in transit")
        self.checked += items.kept
        return saved, items

    def played(self, profile):
        """What changed in the last world, given the record that left it."""
        before, mapping, _ = self.last[profile.nickname]
        return compare(before, profile, mapping)


def start(lab, database, roles=LEVELS):
    coordinator = Coordinator(CharacterStore(database.sql), CAPACITY)
    hosts = [lab.host(role) for role in roles]
    for host in hosts:
        coordinator.attach(host)
    return coordinator, *hosts


def seat_clients(lab, cordon):
    """Both characters on Cordon, with different money, wear and health."""
    if lab.ingame:
        publish(lab.sync / "join", lab.run.encode())
    for nick in (TRAVELLER, PARTNER):
        cordon.gate("seed", nick, 0)
    first = lab.client("peer1", "cordon")
    time.sleep(6)
    second = lab.client("peer2", "cordon")
    first.result(fresh=True)
    second.result(fresh=True)
    cordon.expect("connected 2")
    # GAMMA repairs a PM below 83% on pickup, so stay above.
    return (first, first.do("seed", 1301, 0.91, 0.78)), (second, second.do("seed", 2702, 0.85, 1))


def settle(lab, coordinator, ledger, *names):
    """Serve exits until each named player has moved or was taken back."""
    left, crossings = set(names), []
    while left:
        crossing = coordinator.serve(150, check=lab.all_alive)
        if crossing.travellers:
            ledger.record(crossing)
        left -= {one.nickname for one in (*crossing.travellers, *crossing.returned)}
        crossings.append(crossing)
        index = len(list(lab.sync.glob("crossing-*.xrr_peers"))) + 1
        (lab.sync / f"crossing-{index}.xrr_peers").write_bytes(crossing.frozen)
        for one in crossing.travellers:
            print(f"crossing {index}: {one.nickname} to {crossing.target.level} at {one.arrival}")
    return crossings


def arrived(client, before, crossings, level):
    """The client's own view after a crossing."""
    seen = client.result()
    same_character(before, seen)
    require(seen["map"] == level, "wrong map")
    one, = (one for crossing in crossings for one in crossing.travellers if one.nickname == client.nickname)
    require(one.arrival and distance(seen, one.arrival) < 6, f"did not arrive at the exit {one.arrival}")
    return seen


STRANGER = dict(mates="", spots="", panel="0", ping="false", target="false")


def squad_change(lab, coordinator, done):
    def step():
        lab.all_alive()
        require(coordinator.poll() is None, "unexpected crossing")
        return done(coordinator.squads)
    wait_for(step, "squad change", 30)


def form_squad(lab, coordinator, first, second, strangers=lambda: None):
    """Strangers on one map see nothing of each other's plans until one invites the other."""
    first.meet(PARTNER)
    first.do("mark", "alpha")
    a = first.until("alone", partners=PARTNER, marks="alpha", **STRANGER)
    b = second.until("alone", partners=TRAVELLER, marks="", **STRANGER)
    require(second.do("squad", "join")["mates"] == "", "joined without an invitation")
    strangers()
    first.do("squad", "invite", PARTNER)
    second.do("squad", "join")
    squad_change(lab, coordinator, lambda squads: len(squads) == 2 and len(set(squads.values())) == 1)
    first.until("in a squad", mates=PARTNER, spots=PARTNER, panel="1", marks="alpha")
    second.until("in a squad", mates=TRAVELLER, spots=TRAVELLER, panel="1", marks="alpha")
    return a, b


def squads(lab, database):
    """Two full clients that separate, pass each other and never restart."""
    coordinator, cordon, garbage = start(lab, database)
    ledger = Ledger()
    (first, a), (second, b) = seat_clients(lab, cordon)
    # Disable the generic QA runner's retries to the original port. The game
    # module is the only code allowed to select and connect to a destination.
    (lab.sync / "join").unlink()

    print("== Two strangers form a squad.")
    form_squad(lab, coordinator, first, second)
    first.do("take", "trader")
    a = first.until("with a task", quests="trader:0")
    b = second.until("with a squadmate's task", quests="trader:0")

    print("== Refused after leaving. The client comes back by itself.")
    reserve = coordinator.store.prepare

    def no_slot(*_):
        coordinator.store.prepare = reserve
        raise DestinationFull("injected")
    coordinator.store.prepare = no_slot
    first.send("cross", GARBAGE)
    crossing, = settle(lab, coordinator, ledger, TRAVELLER)
    require(not crossing.travellers, "nobody should have moved")
    seen = first.result()
    same_character(a, seen)
    require(seen["map"] == CORDON, "did not return to Cordon")
    first.meet(PARTNER)
    require(seen["exit"], "expected to stand where the player left")
    before = len(cordon.events())
    time.sleep(6)
    require(not any("requested" in line for line in cordon.events()[before:]), "left again without walking out")

    print("== Both leave together.")
    first.send("cross", GARBAGE)
    second.send("cross", GARBAGE)
    crossings = settle(lab, coordinator, ledger, TRAVELLER, PARTNER)
    together = len(crossings)
    arrived(first, a, crossings, GARBAGE)
    arrived(second, b, crossings, GARBAGE)
    # Whoever loaded first saw the other one appear later.
    a = first.until("with a squadmate", partners=PARTNER, mates=PARTNER, spots=PARTNER, panel="1")
    b = second.until("with a squadmate", partners=TRAVELLER, mates=TRAVELLER, spots=TRAVELLER, panel="1")
    require(not parse_roster(cordon.roster()), "somebody left on Cordon")

    print("== One plays and goes home. The other stays.")
    a = first.do("play")
    first_lease = coordinator.store.lease(ledger.last[TRAVELLER][0].netid)
    first.send("cross", CORDON)
    crossings = [coordinator.serve(150, check=lab.all_alive)]
    out = crossings[0].travellers[0]
    played = ledger.played(out.profile)
    ledger.record(crossings[0])
    (lab.sync / "played.xrr_peers").write_bytes(crossings[0].frozen)
    require([item.section for item in played.added] == [SOUVENIR] and not played.removed,
            "unexpected items after Garbage")
    require([new.section for _, new in played.changed] == [b"wpn_pm"], "unexpected item changes on Garbage")
    fired, spent = played.changed[0]
    require(0 <= spent.rounds < fired.rounds, "spent rounds returned")
    a = arrived(first, a, crossings, CORDON)
    b = second.do("roam")
    require(b["map"] == GARBAGE and not b["partners"], "the other player was disturbed")
    # Still a squad while apart.
    a = first.until("apart", mates=PARTNER, spots="", panel="0", marks="alpha", quests="trader:0")
    b = second.until("apart", mates=TRAVELLER, spots="", panel="0", marks="", quests="")
    # Garbage tries to write with the lease it held before.
    stale = database.sql(f"SELECT s3.save_record({first_lease.character},{garbage.boot},{first_lease.epoch},"
                         f"{first_lease.revision},'late') IS NULL;")
    require(stale == "t", "stale write accepted")

    print("== They swap maps at the same time.")
    first.send("cross", GARBAGE)
    second.send("cross", CORDON)
    crossings = settle(lab, coordinator, ledger, TRAVELLER, PARTNER)
    a = arrived(first, a, crossings, GARBAGE)
    b = arrived(second, b, crossings, CORDON)
    lab.all_alive()

    print("== One leaves the squad from the other map.")
    second.until("with the mark and task of an absent squadmate", mates=TRAVELLER, marks="alpha", quests="trader:0")
    second.do("squad", "leave")
    squad_change(lab, coordinator, lambda squads: not squads)
    first.until("alone", marks="", quests="", **STRANGER)
    second.until("alone", marks="", quests="", **STRANGER)

    for crossing in crossings:
        for one in crossing.travellers:
            require(coordinator.store.finish(one.ticket, one.netid, crossing.target.boot, True) == "replay-accepted",
                    "accept replay failed")

    logs = [first.release(sessions=5), second.release(sessions=3)]
    for log in logs:
        require(b"S3_TRAVEL outside denied" in log, "no refusal outside the exits")
    for host in (cordon, garbage):
        host.expect("connected 0", len(host.events()) - 5)
        host.save()
        host.stop()
    require((parse_roster(cordon.roster()).keys(), parse_roster(garbage.roster()).keys()) ==
            ({PARTNER}, {TRAVELLER}), "wrong final rosters")
    traveller, items = ledger.verify(TRAVELLER)
    partner, _ = ledger.verify(PARTNER)
    sections = Counter(item.section for item in map(traveller.item, traveller.items))
    pistol, = (item for item in map(traveller.item, traveller.items) if item.section == b"wpn_pm")
    require(sections[SOUVENIR] == 1 and pistol.rounds == spent.rounds, "wrong final inventory")
    for profile, host in ((traveller, garbage), (partner, cordon)):
        require(coordinator.store.owner(profile.netid)[0] == host.boot, "wrong final owner")
    exits = sorted({name.decode() for log in logs for name in re.findall(rb"S3_TRAVEL inside (\S+)", log)})
    return dict(full_clients=2, same_client_process=True, characters_moved=5, returned_after_refusal=1,
                party_crossings=together, simultaneous_opposite=True, arrived_at_exit=True, exits=exits,
                items_followed=ledger.checked, items_at_end=[len(traveller.items), len(partner.items)],
                picked_up_once=True, rounds=[fired.rounds, spent.rounds], money=[traveller.cash, partner.cash],
                replay_accepted=True, stale_write_rejected=True, squad_formed_in_chat=True,
                strangers_hidden=True, squad_kept_across_maps=True, squad_left_from_other_map=True,
                task_kept_for_absent_owner=True)


def steady(client, label, **expected):
    """The same after the server had time to act on the wrong thing."""
    time.sleep(5)
    seen = client.do("observe")
    for name, value in expected.items():
        require(seen[name] == value, f"{client.role} {label}: {name}={seen[name]}, expected {value}")
    return seen


def quick_squad(lab, database):
    """The short check while developing. One map, no crossing and no inventory evidence."""
    coordinator, cordon = start(lab, database, ["cordon"])
    (first, _), (second, _) = seat_clients(lab, cordon)

    def strangers():
        print("== Strangers with the same task, an item, a ping and a target.")
        first.do("take", "trader")
        first.until("with a task", quests="trader:0")
        steady(second, "saw a stranger's task", quests="")
        second.do("take", "trader")
        second.until("with a task of their own", quests="trader:0")
        second.do("part")
        second.until("with the item", quests="trader:1")
        steady(first, "counted a stranger's item", quests="trader:0", parts="0")
        first.do("learn", "story")
        require(first.do("reveal")["stashes"] == "1", "no stash was marked")
        first.do("follow")
        first.do("ping")
        steady(second, "saw a stranger", parts="1", marks="", infos="", stashes="0", **STRANGER)
        first.until("with a story", infos="story", stashes="1")
    form_squad(lab, coordinator, first, second, strangers)

    print("== The squad has one task instead of two. One brings the item, the other hands it in.")
    a = first.until("with the squad's item", quests="trader:1")
    b = second.until("with the squad's task", quests="trader:1", target="true", infos="story", stashes="1")
    second.do("learn", "tale")
    first.until("with the squad's story", infos="story,tale")
    second.do("ping")
    first.until("with a squadmate's ping", ping="true")
    first.do("hand_in", "trader")
    a = first.until("rewarded", quests="", cash=lambda cash: cash > a["cash"])
    b = second.until("rewarded", quests="", parts="0", cash=lambda cash: cash > b["cash"])
    # The reward may point to one more stash. Both know that one, also after they part.
    a = steady(first, "lost the story", infos="story,tale")
    marked = int(a["stashes"])
    second.until("with the squad's stashes", stashes=str(marked))

    print("== A task leaves the squad with its owner. Then strangers hand in the same one.")
    second.do("take", "fanat")
    first.until("with a squadmate's task", quests="fanat:0", ping="true")
    second.do("squad", "leave")
    squad_change(lab, coordinator, lambda squads: not squads)
    first.until("alone", marks="alpha", quests="", infos="story,tale", stashes=str(marked), **STRANGER)
    second.until("alone", marks="", quests="fanat:0", infos="tale", stashes=str(marked - 1), **STRANGER)
    first.do("unlearn", "tale")
    first.do("part")
    b = steady(second, "counted a former squadmate's item", quests="fanat:0", parts="0")
    first.do("take", "fanat")
    a = first.until("with a task of their own", quests="fanat:1")
    second.do("part")
    second.until("with the item", quests="fanat:1")
    # In the talk window: decline the lesson, then "The job is done".
    second.do("talk", "fanat")
    second.do("press", "2")
    second.do("press", "2")
    b = second.until("rewarded", quests="", parts="0", cash=lambda cash: cash > b["cash"])
    second.do("hang_up")
    steady(first, "took part in a stranger's delivery", quests="fanat:1", parts="1", cash=a["cash"])
    first.do("hand_in", "fanat")
    first.until("rewarded", quests="", parts="0", cash=lambda cash: cash > a["cash"])
    steady(second, "took part in a stranger's delivery", quests="", parts="0", cash=b["cash"], infos="tale")
    first.until("with their own story", infos="story")

    print("== A courier gets the package, not the server.")
    first.do("courier")
    first.until("with the package", quests="courier:1", packages="1")
    steady(second, "got a stranger's package", quests="", packages="0")
    cordon.save()
    first.do("cancel", "courier")
    first.until("without the package", quests="", packages="0")
    cordon.save()
    owned = re.findall(rb"own items: (\S*)", log_for(cordon.app).read_bytes())
    require(owned[-2:] == [b"bolt"] * 2, f"the server's actor kept {owned[-2:]}")
    first.release(sessions=1)
    second.release(sessions=1)
    cordon.stop()
    return dict(quick=True, full_clients=2, squad_formed_in_chat=True, strangers_hidden=True,
                pings_and_targets_by_squad=True, task_and_reward_by_squad=True, items_only_from_squad=True,
                task_left_with_owner=True, same_task_for_strangers=True,
                progress_and_stashes_by_squad=True, package_given_to_courier=True, server_actor_empty=True)


def outage(lab, database):
    """A map with a squad on it crashes, and the squad goes on after the restart."""
    coordinator, cordon, garbage = start(lab, database)
    ledger = Ledger()
    (first, a), (second, b) = seat_clients(lab, cordon)
    form_squad(lab, coordinator, first, second)
    first.do("learn", "story")
    require(first.do("reveal")["stashes"] == "1", "no stash was marked")

    print("== One carries the squad's story to another map and back.")
    second.until("with the squad's story", infos="story", stashes="1")
    b = second.do("observe")
    (lab.sync / "join").unlink()
    second.send("cross", GARBAGE)
    crossings = settle(lab, coordinator, ledger, PARTNER)
    b = arrived(second, b, crossings, GARBAGE)
    second.until("with the story on another map", infos="story", mates=TRAVELLER)
    second.do("learn", "tale")
    b = second.do("observe")
    second.send("cross", CORDON)
    crossings = settle(lab, coordinator, ledger, PARTNER)
    b = arrived(second, b, crossings, CORDON)
    second.until("with both stories", infos="story,tale", stashes="1")
    first.until("with a squadmate's story", infos="story,tale", partners=PARTNER)

    print("== Cordon crashes after its save, with a task taken and its item found.")
    first.do("take", "trader")
    second.do("part")
    expected = dict(quests="trader:1", infos="story,tale", stashes="1", marks="alpha", panel="1")
    a = first.until("ready", **expected)
    b = second.until("ready", **expected)
    cordon.save()
    first.send("outage")
    second.send("outage")
    del lab.hosts["cordon"]
    cordon.process.kill()
    require(cordon.process.wait(timeout=30) != 0, "Cordon unexpectedly stopped cleanly")
    cordon = lab.host("cordon", restart=True, players=True)
    coordinator.attach(cordon)
    publish(lab.sync / "join", lab.run.encode())
    # The first one's magazine was set by script. The server only hears of that on an orderly leave.
    same_character(a, first.result(), ("cash", "items"))
    same_character(b, second.result())
    a = first.until("back in the squad", partners=PARTNER, mates=PARTNER, spots=PARTNER, **expected)
    b = second.until("back in the squad", partners=TRAVELLER, mates=TRAVELLER, spots=TRAVELLER, **expected)

    print("== The squad finishes the task, and one leaves the restarted map.")
    first.do("hand_in", "trader")
    first.until("rewarded", quests="", cash=lambda cash: cash > a["cash"])
    b = second.until("rewarded", quests="", parts="0", cash=lambda cash: cash > b["cash"])
    (lab.sync / "join").unlink()
    second.send("cross", GARBAGE)
    crossings = settle(lab, coordinator, ledger, PARTNER)
    arrived(second, b, crossings, GARBAGE)
    second.until("with both stories", infos="story,tale", mates=TRAVELLER)
    first.release(sessions=1)
    second.release(sessions=4)
    cordon.stop()
    garbage.stop()
    return dict(full_clients=2, same_client_process=True, crashed_with_squad_and_task=True,
                squad_task_story_and_stash_restored=True, reward_after_restart=True,
                story_travels=True, left_restarted_map=True)


def cold(lab, database, crash):
    """One way, a fresh client process per connection."""
    coordinator, cordon, garbage = start(lab, database)
    ledger = Ledger()
    if crash:
        garbage.save()  # empty recovery point, before any incoming gear
    (first, a), (second, b) = seat_clients(lab, cordon)
    offset = len(cordon.events())
    first.release(sessions=1)
    cordon.expect("connected 1", offset)
    crossing = Crossing(coordinator.store, cordon, [Traveller(TRAVELLER)])
    crossing.prepare(garbage)
    if crash:
        print("Interrupting staged destination before SQL acceptance")
        del lab.hosts["garbage"]
        garbage.process.kill()
        require(garbage.process.wait(timeout=30) != 0, "target unexpectedly stopped cleanly")
        crossing.cancel_dead_target()
        garbage = lab.host("garbage", restart=True)
        coordinator.attach(garbage)
        crossing.prepare(garbage)
    crossing.accept()
    ledger.record(crossing)
    for _ in range(2):  # arrival, then an ordinary reconnect
        offset = len(garbage.events())
        first = lab.client("peer1", "garbage")
        seen = first.result()
        same_character(a, seen)
        require(seen["map"] == GARBAGE and not seen["partners"], "wrong map or company")
        first.release(sessions=1)
        garbage.expect("saved s3_world", offset)
    offset = len(cordon.events())
    stayed = second.do("roam")
    same_character(b, stayed)
    require(stayed["map"] == CORDON and not stayed["partners"], "the partner was disturbed")
    second.release(sessions=1)
    cordon.expect("saved s3_world", offset)
    cordon.stop()
    garbage.stop()
    _, items = ledger.verify(TRAVELLER)
    require(parse_roster(cordon.roster()).keys() == {PARTNER}, "wrong Cordon roster")
    return dict(items_verified=items.kept, se_blob_changes=items.blob_changes,
                normalized_only=items.normalized, crash_before_accept=crash,
                full_clients=2, rejoined=True, stayed_on_cordon=True)


def play(lab, database):
    """Interactive travel in both directions. No test script, movement, or scripted kit."""
    coordinator, cordon, garbage = start(lab, database)
    cordon.gate("seed", TRAVELLER, 0)
    client = lab.launch("peer1", "AnomalyDX11AVX.exe",
                        ["-s3_ingame", "-s3_run", lab.run, "-s3_source", str(cordon.port)], visible=True)
    print("Choose a character, then use the exits between Cordon and Garbage. Quit the client to stop both worlds.")

    class ClientClosed(Exception):
        pass

    def active():
        if client.poll() is not None:
            raise ClientClosed()

    try:
        while True:
            crossing = coordinator.serve(24 * 3600, check=active)
            level = crossing.target.level if crossing.travellers else crossing.source.level
            print(level, "is open. The client connects automatically.")
    except ClientClosed:
        pass
    cordon.stop()
    garbage.stop()
    require(client.returncode == 0, "client exited with an error")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=28773)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--crash", action="store_true", help="stop the staged QA destination before acceptance")
    mode.add_argument("--ingame", action="store_true", help="two full clients that travel together, apart and past each other")
    mode.add_argument("--squad", action="store_true", help="short: two full clients form and leave a squad on one map")
    mode.add_argument("--outage", action="store_true", help="a map with a squad and its task crashes and restarts")
    mode.add_argument("--play", action="store_true", help="one visible, manually controlled client")
    args = parser.parse_args()
    with PostgresLab("desktop-linux").running() as database:
        lab = Lab(args.root.resolve(strict=True), args.port, args.ingame or args.squad or args.outage, args.play)
        try:
            if args.play:
                return play(lab, database)
            summary = (squads(lab, database) if args.ingame else quick_squad(lab, database) if args.squad else
                       outage(lab, database) if args.outage else
                       cold(lab, database, args.crash))
            (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
            print("PASS", json.dumps(summary))
        finally:
            lab.close()


if __name__ == "__main__":
    main()

"""Character travel between Cordon and Garbage on fresh, isolated QA instances."""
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
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "load")]
from postgres_lab import PostgresLab
from travel.common import require, wait_for
from travel.coordinator import Coordinator, Transfer
from travel.host import Host, publish
from travel.roster import compare, gear_mappings, parse_roster
from travel.store import CharacterStore

CAPACITY = 4
LEVELS = {"cordon": "l01_escape", "garbage": "l02_garbage"}
TRAVELLER, PARTNER = "SquadQA1", "SquadQA2"
SOUVENIR = b"medkit_army"  # picked up on Garbage by travel.lua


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
        process = subprocess.Popen([str(folder / exe), "-nointro", "-no_focus", "-silent_error_mode", *flags],
                                   cwd=folder, env=None if visible else dict(os.environ, ALSOFT_DRIVERS="null"),
                                   startupinfo=startup)
        self.processes.append(process)
        print("Started", role, "PID", process.pid)
        return process

    def host(self, role, restart=False):
        app = self.root / role / "appdata"
        flags = ["-s3_server", "-s3_bench", "-s3_travel"]
        if self.ingame:
            flags.append("-s3_ingame")
        if restart:
            require(all((app / "savedgames" / ("s3_world." + ext)).stat().st_size for ext in ("scoc", "scop")),
                    "missing clean checkpoint")
            require(not (app / "savedgames/s3_world.xrr_peers").exists(), "unexpected saved staging data")
            (app / "s3-status.txt").rename(self.sync / "crash-status.txt")
            log_for(app).rename(self.sync / "crash.log")
            flags += ["-s3_load", "s3_world"]
        else:
            flags.append("-s3_new")
            if role == "garbage":
                flags.append("-s3_garbage")
        publish(app / "s3-command.txt", b"")
        return Host(app, self.launch(role, "Squad3Server.exe", flags), LEVELS[role], self.port_of(role))

    def start_client(self, role, phase):
        port = self.port_of("cordon" if phase == "seed" else "garbage")
        flags = ["-s3_hidden", "-xrr_role", role, "-xrr_peers", "2", "-xrr_connect", f"127.0.0.1:{port}",
                 "-xrr_test", str(HERE / "travel.lua"), "-s3_phase", phase, "-s3_run", self.run,
                 "-s3_sync", str(self.sync)]
        if self.ingame:
            flags += ["-s3_ingame", "-xrr_repl", str(self.sync)]
        self.clients[role] = (self.launch(role, "AnomalyDX11AVX.exe", flags), phase)

    def clients_alive(self):
        for role, (process, _) in self.clients.items():
            require(process.poll() is None, role + " exited early, see QA log")

    def signal(self, role, suffix="ready", timeout=420):
        marker = self.sync / f"{self.clients[role][1]}-{role}.{suffix}"

        def arrived():
            self.clients_alive()
            return marker.exists() and marker.read_text() == self.run
        wait_for(arrived, marker.name, timeout)
        print(marker.name)

    def go(self, role):
        publish(self.sync / f"{self.clients[role][1]}-{role}.go", self.run.encode())

    def advance(self, role, phase):
        """The same process has entered another world."""
        self.clients[role] = (self.clients[role][0], phase)

    def release(self, role, markers=(), leaves=1):
        self.go(role)
        process, phase = self.clients.pop(role)
        prefix = f"{phase}-{role}"
        require(process.wait(timeout=90) == 0, prefix + " failed")
        path = log_for(self.root / role / "appdata")
        log = path.read_bytes()
        path.rename(self.sync / (prefix + ".log"))
        for line in log.splitlines():
            if b"S3_TRAVEL " in line:
                print(line[line.index(b"S3_TRAVEL "):].decode("ascii", "replace"))
        for marker in ("DONE ok failures=0", "S3_TRAVEL PASS run=" + self.run, *markers):
            require(marker.encode() in log, f"{prefix} missing {marker}")
        require(log.count(b"[s3server] leave confirmed=1") == leaves, prefix + " had an unclean leave")

    def close(self):
        # Only handles returned by this invocation, never an existing game.
        for process in reversed(self.processes):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)


def in_order(events, *expected):
    """Each event appears after the previous one."""
    position = 0
    for event in expected:
        require(event in events[position:], "missing or misplaced event " + " ".join(event.split()[:2]))
        position = events.index(event, position) + 1


def saved_copy(host, transfer):
    """Compare the destination's saved traveller with the frozen source record."""
    saved = parse_roster(host.roster())[transfer.nickname]
    require(saved.netid == transfer.netid, "wrong account at destination")
    return saved, compare(transfer.profile, saved, gear_mappings(log_for(host.app).read_bytes())[-1])


def require_identical(host, transfer):
    saved, items = saved_copy(host, transfer)
    require(not (items.added or items.removed or items.changed), "inventory changed in transit")
    # GAMMA can tick between measurements.
    require(saved.cash == transfer.profile.cash and abs(saved.health - transfer.profile.health) <= 0.02,
            "money or health changed in transit")
    return items


def start(lab, database):
    coordinator = Coordinator(CharacterStore(database.sql), CAPACITY)
    hosts = [lab.host(role) for role in LEVELS]
    for host in hosts:
        coordinator.attach(host)
    return coordinator, *hosts


def seat_clients(lab, cordon):
    if lab.ingame:
        publish(lab.sync / "join", lab.run.encode())
    for role, nick in (("peer1", TRAVELLER), ("peer2", PARTNER)):
        cordon.gate("seed", nick, 0)
        lab.start_client(role, "seed")
        if role == "peer1":
            time.sleep(6)
    lab.signal("peer1")
    lab.signal("peer2")
    cordon.expect("connected 2")


def cross_in_game(lab, coordinator, source, target, phase):
    """Send peer1 through a real exit and wait for it in the next world."""
    left, entered = len(source.events()), len(target.events())
    lab.go("peer1")
    transfer = coordinator.serve(100, check=lab.clients_alive)
    name = f"{lab.clients['peer1'][1]}-{phase}"
    (lab.sync / (name + ".xrr_peers")).write_bytes(transfer.frozen)
    # The destination has saved the accepted record. Nobody has played it yet.
    items = require_identical(target, transfer)
    print("PASS", name, items.kept, "items unchanged in transit")

    events = source.events()[left:]
    requested = [line for line in events if line.startswith(f"travel requested {TRAVELLER} ")]
    denied = [line for line in events if line.startswith(f"travel denied {TRAVELLER} ")]
    require(len(requested) == len(denied) == 1, "expected one refusal outside and one authorized exit")
    in_order(events, denied[0], requested[0], "travel grant ok",
             requested[0].replace("requested", "departed"), "travel drop ok")
    others = len(lab.clients) if target.level == LEVELS["cordon"] else 1
    target.expect(f"connected {others}", entered, timeout=240)
    in_order(target.events()[entered:], "travel expect ok", "travel stage ok", "travel open ok",
             f"connected {others}")
    lab.advance("peer1", phase)
    lab.signal("peer1")
    return transfer


def round_trip(lab, database):
    coordinator, cordon, garbage = start(lab, database)
    seat_clients(lab, cordon)
    processes = [process.pid for process, _ in lab.clients.values()]
    # Disable the generic QA runner's retries to the original port. The game
    # module is the only code allowed to select and connect to a destination.
    (lab.sync / "join").unlink()

    out = cross_in_game(lab, coordinator, cordon, garbage, "arrival")
    lab.signal("peer2", "alone")
    first_lease = coordinator.store.lease(out.netid)
    back = cross_in_game(lab, coordinator, garbage, cordon, "back")
    lab.signal("peer2", "reunited")
    lab.clients_alive()
    require(processes == [process.pid for process, _ in lab.clients.values()], "a client was restarted")

    # What was played on Garbage is exactly what came back.
    played = compare(out.profile, back.profile, gear_mappings(log_for(garbage.app).read_bytes())[-1])
    require([item.section for item in played.added] == [SOUVENIR] and not played.removed,
            "unexpected items after Garbage")
    require([new.section for _, new in played.changed] == [b"wpn_pm"], "unexpected item changes on Garbage")
    before, after = played.changed[0]
    require(0 <= after.rounds < before.rounds, "spent rounds returned")

    for trip, target in ((out, garbage), (back, cordon)):
        require(coordinator.store.finish(trip.ticket, trip.netid, target.boot, True) == "replay-accepted",
                "accept replay failed")
    # Garbage tries to write with the lease it held before the way back.
    stale = database.sql(f"SELECT s3.save_record({first_lease.character},{garbage.boot},{first_lease.epoch},"
                         f"{first_lease.revision},'late') IS NULL;")
    require(stale == "t", "stale write accepted")

    saves = len(cordon.events())
    lab.release("peer1", leaves=3, markers=(
        "S3_TRAVEL phase=seed map=l01_escape", "S3_TRAVEL phase=arrival map=l02_garbage",
        "S3_TRAVEL phase=back map=l01_escape", "S3_TRAVEL inside esc_space_restrictor_to_garbage_",
        "S3_TRAVEL inside gar_space_restrictor_to_escape_", "S3_TRAVEL picked up " + SOUVENIR.decode()))
    cordon.expect("connected 1", saves)
    lab.release("peer2")
    cordon.expect("saved s3_world", saves)
    cordon.stop()
    garbage.stop()

    final = require_identical(cordon, back)
    roster = parse_roster(cordon.roster())
    traveller = roster[TRAVELLER]
    sections = [traveller.item(identity).section for identity in traveller.items]
    pistol, = (item for item in map(traveller.item, traveller.items) if item.section == b"wpn_pm")
    require(roster.keys() == {TRAVELLER, PARTNER} and not parse_roster(garbage.roster()), "wrong final rosters")
    require(sections.count(SOUVENIR) == 1 and pistol.rounds == after.rounds, "wrong final inventory")
    stayed, partner = parse_roster(out.frozen)[PARTNER], roster[PARTNER]
    require(stayed.netid == partner.netid and stayed.cash == partner.cash and
            stayed.items.keys() == partner.items.keys(), "the partner's character changed")
    owner, _ = coordinator.store.owner(back.netid)
    require(owner == cordon.boot, "wrong final owner")
    return dict(items_out=len(out.profile.items), items_back=len(back.profile.items),
                items_verified_at_end=final.kept, picked_up_once=True,
                rounds_before=before.rounds, rounds_after=pistol.rounds,
                money=traveller.cash, health_out=round(out.profile.health, 5),
                health_end=round(traveller.health, 5), partner_items=len(partner.items),
                se_blob_changes=final.blob_changes, normalized_only=final.normalized,
                replay_accepted=True, stale_write_rejected=True, full_clients=2,
                same_client_process=True, server_rejected_outside=True, crossings=2)


def cold(lab, database, crash):
    """One way, a fresh client process per connection."""
    coordinator, cordon, garbage = start(lab, database)
    if crash:
        garbage.save()  # empty recovery point, before any incoming gear
    seat_clients(lab, cordon)
    offset = len(cordon.events())
    lab.release("peer1")
    cordon.expect("connected 1", offset)
    lab.signal("peer2", "alone")
    transfer = Transfer(coordinator.store, cordon, TRAVELLER)
    (lab.sync / "seed-arrival.xrr_peers").write_bytes(transfer.frozen)
    transfer.prepare(garbage)
    if crash:
        print("Interrupting staged destination before SQL acceptance")
        garbage.process.kill()
        require(garbage.process.wait(timeout=30) != 0, "target unexpectedly stopped cleanly")
        transfer.cancel_dead_target()
        garbage = lab.host("garbage", restart=True)
        coordinator.attach(garbage)
        transfer.prepare(garbage)
    transfer.accept()
    for phase in ("arrival", "rejoin"):
        before = len(garbage.events())
        lab.start_client("peer1", phase)
        lab.signal("peer1")
        garbage.expect("connected 1", before)
        lab.release("peer1")
        garbage.expect("saved s3_world", before)
    require(coordinator.store.finish(transfer.ticket, transfer.netid, garbage.boot, True) == "replay-accepted",
            "accept replay failed")
    before = len(cordon.events())
    lab.release("peer2")
    cordon.expect("saved s3_world", before)
    cordon.stop()
    garbage.stop()
    items = require_identical(garbage, transfer)
    require(parse_roster(cordon.roster()).keys() == {PARTNER}, "wrong Cordon roster")
    return dict(items_verified=items.kept, se_blob_changes=items.blob_changes,
                normalized_only=items.normalized, crash_before_accept=crash, replay_accepted=True,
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
            trip = coordinator.serve(24 * 3600, check=active)
            print(trip.target.level, "is open. The client connects automatically.")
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
    mode.add_argument("--ingame", action="store_true", help="two full clients, there and back without restarting")
    mode.add_argument("--play", action="store_true", help="one visible, manually controlled client")
    args = parser.parse_args()
    with PostgresLab("desktop-linux").running() as database:
        lab = Lab(args.root.resolve(strict=True), args.port, args.ingame, args.play)
        try:
            if args.play:
                return play(lab, database)
            summary = round_trip(lab, database) if args.ingame else cold(lab, database, args.crash)
            (lab.sync / "result.json").write_text(json.dumps(summary, indent=2) + "\n")
            print("PASS", json.dumps(summary))
        finally:
            lab.close()


if __name__ == "__main__":
    main()

"""Coordinator decisions against fake servers, and the record format."""
from pathlib import Path
import struct
import sys
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel import coordinator as module
from travel.coordinator import Coordinator
from travel.database import Database, DatabaseLost
from travel.host import Departure, Host, Refused, SquadRequest, publish
from travel.roster import InvalidProfiles, Profile, compare, gear_mappings, parse_roster
from travel.store import CharacterStore, DestinationFull, Member, News, StaleOwner


def item(section=b"bandage", count=1, condition=1.0, rounds=0, modes=b"\0\0\0\0", blob=None):
    data = section + b"\0" + struct.pack("<HfH", count, condition, rounds) + bytes(5) + b"\0"
    data += b"\0" if blob is None else b"\1" + struct.pack("<H", len(blob)) + blob
    return data + modes + b"\0"


def record(name=b"Alice", netid=7, items=((40, item()),), health=0.8, cash=500, heard=0):
    variables = b"s3_news\0%d\0" % heard if heard else b""
    return (name + b"\0" + struct.pack("<Q", netid) + bytes(6) + bytes(2) + b"l01_escape\0" +
            struct.pack("<3f8xf4xI", 1, 2, 3, health, cash) + bytes(4) + b"\1" + struct.pack("<H", len(items)) +
            b"".join(struct.pack("<I", identity) + data for identity, data in items) +
            bytes(8 + 2 + 2 + 3) + struct.pack("<H", bool(heard)) + variables + bytes(2 + 2 + 18))


def roster(*records):
    return struct.pack("<4sII", b"XPRR", 20, len(records)) + b"".join(records)


class RosterTests(unittest.TestCase):
    def test_transfer_keeps_everything_but_item_ids(self):
        source = Profile(record(items=((40, item(blob=b"mod")), (9, item(b"wpn_pm", rounds=5)))))
        sent = parse_roster(source.for_transfer())["Alice"]
        self.assertEqual(list(sent.items), [65536, 65537])
        self.assertEqual(list(sent.items.values()), list(source.items.values()))
        self.assertEqual((sent.netid, sent.cash, sent.level), (7, 500, "l01_escape"))
        self.assertEqual(source.item(9).rounds, 5)
        self.assertEqual(source.item(40).blob, b"\1\3\0mod")

    def test_transfer_can_place_the_character_at_an_exit(self):
        source = Profile(record(items=((40, item(blob=b"mod")),)))
        sent = parse_roster(source.for_transfer("l02_garbage", (-5.5, 0.25, 7.0)))["Alice"]
        self.assertEqual((sent.level, sent.position), ("l02_garbage", (-5.5, 0.25, 7.0)))
        self.assertEqual((source.level, source.position), ("l01_escape", (1, 2, 3)))
        self.assertEqual((sent.cash, sent.health, list(sent.items.values())),
                         (source.cash, source.health, list(source.items.values())))

    def test_record_tells_the_last_news(self):
        self.assertEqual([Profile(record(heard=number)).heard for number in (0, 12)], [0, 12])
        self.assertEqual(parse_roster(Profile(record(heard=12)).for_transfer())["Alice"].heard, 12)

    def test_account_keeps_all_64_bits(self):
        self.assertEqual(Profile(record(netid=2**64 - 1)).account, -1)

    def test_comparison_sees_play_and_ignores_known_normalization(self):
        before = Profile(record(items=((1, item(b"wpn_pm", count=0, rounds=5)),
                                       (2, item(b"wpn_knife", modes=b"\0\0\0\xff")),
                                       (3, item(blob=b"a")), (4, item(b"vodka")))))
        after = Profile(record(items=((11, item(b"wpn_pm", count=1, rounds=3)), (12, item(b"wpn_knife")),
                                      (13, item(blob=b"b")), (20, item(b"medkit_army")))))
        result = compare(before, after, {65536: 11, 65537: 12, 65538: 13, 65539: 14})
        self.assertEqual([i.section for i in result.added], [b"medkit_army"])
        self.assertEqual([i.section for i in result.removed], [b"vodka"])
        self.assertEqual([(a.rounds, b.rounds) for a, b in result.changed], [(5, 3)])
        self.assertEqual((result.kept, result.blob_changes, result.normalized), (2, 1, 1))
        with self.assertRaises(InvalidProfiles):
            compare(before, after, {65536: 11, 65537: 11, 65538: 13, 65539: 14})

    def test_normalization_does_not_hide_ammo_or_launcher_changes(self):
        def changed(old, new):
            return len(compare(Profile(record(items=((1, old),))), Profile(record(items=((9, new),))),
                               {65536: 9}).changed)
        self.assertEqual(changed(item(count=0), item(count=1)), 0)
        self.assertEqual(changed(item(b"ammo_9x18_fmj", count=0), item(b"ammo_9x18_fmj", count=1)), 1)
        self.assertEqual(changed(item(count=1), item(count=2)), 1)
        off, on, unstated = b"\0\0\0\0", b"\0\0\0\1", b"\0\0\0\xff"
        self.assertEqual(changed(item(modes=off), item(modes=unstated)), 0)
        self.assertEqual(changed(item(modes=on), item(modes=unstated)), 1)

    def test_each_stage_has_its_own_mapping(self):
        line = "[s3travel] gear synth=%d local=%d\n"
        log = (line % (65536, 5) + line % (65537, 6) + "other\n" + line % (65536, 90)).encode()
        self.assertEqual(gear_mappings(log), [{65536: 5, 65537: 6}, {65536: 90}])


class HostTests(unittest.TestCase):
    def test_departures_are_reported_once_and_only_while_valid(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            host = Host(app, None, "l01_escape", 1)

            def happen(nickname, nonce, private, *more):
                (app / f"s3-exit-{nickname}-{nonce}.txt").write_text(private)
                with (app / "s3-status.txt").open("a") as file:
                    file.write("\n".join((f"travel requested {nickname} {nonce}", *more, "")))
            self.assertEqual(host.departures(), [])
            happen("Alice", 100, "7 l02_garbage 1.5 -2.0 3.25\n")
            happen("Bob", 90, "8 l05_bar\n")
            self.assertEqual(host.departures(), [Departure("Alice", 7, "100", "l02_garbage", (1.5, -2.0, 3.25)),
                                                 Departure("Bob", 8, "90", "l05_bar")])
            self.assertFalse(list(app.glob("s3-exit-*")))
            self.assertEqual(host.departures(), [])
            happen("Alice", 200, "7 l02_garbage\n", "travel denied Alice 200")
            self.assertEqual(host.departures(), [])
            self.assertFalse(list(app.glob("s3-exit-*")))

    def test_half_written_event_is_not_read(self):
        with tempfile.TemporaryDirectory() as folder:
            host = Host(Path(folder), None, "l01_escape", 1)
            (Path(folder) / "s3-status.txt").write_text("ready\ntravel requ")
            self.assertEqual(host.events(), ["ready"])


    def test_squad_requests_are_read_once(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            host = Host(app, None, "l01_escape", 1)
            (app / "s3-squad-1.txt").write_text("join 8 Bob 18446744073709551615 Alice\n")
            (app / "s3-squad-2.txt").write_text("leave 7 Alice\n")
            # The last file is gone, as after a restart of the coordinator.
            (app / "s3-status.txt").write_text("".join(f"squad requested {n}\n" for n in (1, 2, 3)))
            self.assertEqual(host.squad_requests(),
                             [SquadRequest(8, "Bob", 2**64 - 1, "Alice"), SquadRequest(7, "Alice")])
            self.assertEqual(host.squad_requests(), [])
            self.assertFalse(list(app.glob("s3-squad-*")))

    def test_news_is_read_once_and_only_as_words(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("builtins.print"):
            app = Path(folder)
            host = Host(app, None, "l01_escape", 1)
            (app / "s3-news-1.txt").write_text("7 want\n8 goodwill dolg -50 more\n8 road a'b c\n0 want\n8 road agr agr_u\n"
                                              "@l02_garbage create_squad a b\n@labx8 spawn_x8_documents 7\n@l01_escape want 5\n@A x y\n")
            (app / "s3-status.txt").write_text("news told 1\nnews told 2\n")
            self.assertEqual(host.news(), [(7, "want"), (8, "goodwill dolg -50 more"), (8, "road agr agr_u"),
                                           ("@l02_garbage", "create_squad a b"), ("@labx8", "spawn_x8_documents 7"), ("@l01_escape", "want 5")])
            self.assertEqual(host.news(), [])

    def test_bad_request_of_one_player_does_not_stop_the_others(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("builtins.print"):
            app = Path(folder)
            host = Host(app, None, "l01_escape", 1)
            key = "a" * 64
            for number, netid in enumerate((0, 2**64, 7)):
                (app / f"s3-login-{number}.txt").write_text(f"{netid} Bob {key}")
                (app / f"s3-squad-{number}.txt").write_text(f"leave {netid} Bob")
                (app / f"s3-exit-Bob-{number}.txt").write_text(f"{netid} l05_bar")
            (app / "s3-status.txt").write_text("".join(
                f"login requested {n}\nsquad requested {n}\ntravel requested Bob {n}\n" for n in range(3)))
            self.assertEqual([one.netid for one in host.logins()], [7])
            self.assertEqual([one.netid for one in host.squad_requests()], [7])
            self.assertEqual([one.netid for one in host.departures()], [7])

    def test_command_waits_for_a_file_that_somebody_reads(self):
        with tempfile.TemporaryDirectory() as folder:
            path, replace, refusals = Path(folder) / "s3-command.txt", Path.replace, [PermissionError(), PermissionError()]

            def locked(self, target):
                if refusals:
                    raise refusals.pop()
                return replace(self, target)
            with mock.patch.object(Path, "replace", locked):
                publish(path, b"save")
            self.assertEqual(path.read_bytes(), b"save")


class CommandTests(unittest.TestCase):
    def test_a_save_of_its_own_is_not_the_answer(self):
        """The server confirms the save it was busy with, then takes the command."""
        with tempfile.TemporaryDirectory() as folder:
            command, status = Path(folder) / "s3-command.txt", Path(folder) / "s3-status.txt"
            command.write_bytes(b"")
            host = Host(Path(folder), mock.Mock(poll=lambda: None), "map", 1)
            answered = []

            def server():
                while not command.read_bytes():
                    time.sleep(0.005)
                with status.open("ab") as file:
                    file.write(b"saved s3_world\n")
                time.sleep(0.2)
                command.write_bytes(b"")
                time.sleep(0.2)
                answered.append(1)
                with status.open("ab") as file:
                    file.write(b"saved s3_world\n")
            thread = threading.Thread(target=server)
            thread.start()
            with mock.patch("builtins.print"):
                host.save()
            self.assertTrue(answered)
            thread.join()


class DatabaseTests(unittest.TestCase):
    def test_docker_without_an_answer_is_a_lost_database(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("docker", 1)):
            self.assertRaises(DatabaseLost, Database("x").docker, "ps")

    def test_a_database_of_somebody_else_needs_no_docker(self):
        here = Database.of(dict(database="x"))
        there = Database.of(dict(database="x", database_socket="/var/run/postgresql"))
        self.assertEqual(here._tool("pg_dump", "-Fc")[-4:], ["postgres", "x", "pg_dump", "-Fc"])
        self.assertEqual(there._tool("pg_dump", "-Fc"), ["pg_dump", "-h", "/var/run/postgresql", "-Fc"])
        with mock.patch.object(there, "_run", return_value=""), mock.patch.object(there, "docker") as docker:
            self.assertTrue(there._ready())
        docker.assert_not_called()

    def test_unfinished_backup_does_not_take_the_place_of_a_good_one(self):
        with tempfile.TemporaryDirectory() as name:
            folder, database = Path(name), Database("x")
            good = folder / "characters-20260101-000000.dump"
            good.touch()
            with mock.patch.object(database, "_run", side_effect=DatabaseLost("gone")):
                self.assertRaises(DatabaseLost, database.backup, folder, 1)
            self.assertEqual(list(folder.glob("*.dump")), [good])
            with mock.patch.object(database, "_run"):
                database.backup(folder, 1)
            self.assertEqual(len(list(folder.iterdir())), 1)
            self.assertFalse(good.exists())


class FakeHost:
    """The engine's admission gate, reduced to what the coordinator can see."""
    def __init__(self, level, boot, *records):
        self.level, self.name, self.boot, self.port = level, level, boot, 1000 + boot
        self.records = {parse_roster(roster(r)).popitem()[0]: r for r in records}
        self.open = set(self.records)
        self.expected, self.slow, self.dead = set(), set(), False
        self.lines, self.trips, self.log, self.refuse = [], [], [], set()
        self.squad_changes, self.squads = [], None
        self.told, self.heard = [], []

    def ready(self): pass
    def alive(self): return not self.dead
    def save(self): self.log.append("save")
    def events(self): return list(self.lines)
    def roster(self): return roster(*self.records.values())
    def characters(self): return parse_roster(self.roster())

    def departures(self):
        trips, self.trips = self.trips, []
        return trips

    def squad_requests(self):
        changes, self.squad_changes = self.squad_changes, []
        return changes

    def news(self):
        told, self.told = self.told, []
        return told

    def share_news(self, news):
        self.heard += news

    def share_squads(self, members):
        self.squads = {one.nickname: one.squad for one in members}

    def leave(self, nickname):
        self.lines.append(f"travel departed {nickname} 1")

    def gate(self, operation, nickname, netid, *extra):
        self.log.append(operation)
        if operation in self.refuse or (operation, nickname) in self.refuse:
            raise Refused(operation)
        if operation == "expect":
            self.expected.add(nickname)
        elif operation == "forget":
            self.expected.remove(nickname)
        elif operation == "grant":
            if nickname not in self.slow:
                self.leave(nickname)
        elif operation == "freeze":
            self.open.discard(nickname)
        elif operation == "open":
            self.open.add(nickname)
            self.expected.discard(nickname)
        elif operation == "drop":
            del self.records[nickname]

    def stage(self, nickname, netid, payload):
        self.gate("stage", nickname, netid)
        self.records[nickname] = bytes(payload[12:])


class FakeStore(CharacterStore):
    """Ownership without SQL. probe_handoff.py covers the real rules."""
    def __init__(self):
        super().__init__(None)
        self.owners, self.full = {}, False
        self.levels, self.unsettled = {}, set()
        self.members = {}
        self.rows = []

    def copies(self): return []
    def old_copies(self, hours, grace): return []

    def register(self, boot, level, capacity):
        self.levels[boot] = level

    def take_over(self, boot):
        mine = [netid for netid in self.owners if self.location(netid) == self.levels[boot]]
        for netid in mine:
            self.owners[netid][0] = boot
        return {netid: netid not in self.unsettled for netid in mine}

    def settle(self, boot):
        self.unsettled -= {netid for netid, owner in self.owners.items() if owner[0] == boot}

    def location(self, netid):
        return self.levels[self.owners[netid][0]] if netid in self.owners else ""

    def record(self, netid):
        return self.owners[netid][1]

    def squads(self): return list(self.members.values())

    def join_squad(self, netid, nickname, leader, leader_nickname, limit):
        squad = self.members.setdefault(leader, Member(leader, leader_nickname, leader)).squad
        self.members[netid] = Member(netid, nickname, squad)
        return "joined"

    def leave_squad(self, netid):
        del self.members[netid]
        return "left"

    def checkpoint(self, boot, profile):
        if self.owners.setdefault(profile.netid, [boot, None])[0] != boot:
            raise StaleOwner()
        self.owners[profile.netid][1] = profile
        self.rows = [one for one in self.rows if one.to != profile.netid or one.number > profile.heard]

    def add_news(self, netid, words):
        self.rows.append(News(len(self.rows) + 1, netid, words))
        return self.rows[-1]

    def news(self, netid): return [one for one in self.rows if one.to == netid]

    add_errand = add_news

    def errands(self, level, done):
        self.rows = [one for one in self.rows if one.to != level or one.number > int(done)]
        return self.news(level)

    def prepare(self, ticket, netid, source, target):
        if self.full:
            raise DestinationFull()
        return self.owners[netid][1]

    def finish(self, ticket, netid, target, accept):
        if accept:
            self.owners[netid][0] = target
            self.unsettled.add(netid)
        return "accepted" if accept else "cancelled"


class CoordinatorTests(unittest.TestCase):
    IDS = {"Alice": 7, "Bob": 8, "Carol": 9}

    def setUp(self):
        self.now = 0.0
        self.cordon = FakeHost("l01_escape", 1, record(), record(b"Bob", 8, ((41, item()),)))
        self.garbage = FakeHost("l02_garbage", 2, record(b"Carol", 9, ((5, item()),)))
        self.store = FakeStore()
        self.coordinator = Coordinator(self.store, 4, clock=lambda: self.now)
        for host in (self.cordon, self.garbage):
            self.coordinator.attach(host)
            host.log.clear()

    def ask(self, source, level, *names):
        source.trips += [Departure(name, self.IDS[name], "1", level, (1.0, 2.0, 3.0)) for name in names]

    def travel(self, source, level, *names):
        self.ask(source, level, *names)
        return self.coordinator.poll()

    def where(self):
        """Every character is recorded once and playable in that world only."""
        for host in (self.cordon, self.garbage):
            self.assertEqual(host.open, set(host.records))
        self.assertFalse(set(self.cordon.records) & set(self.garbage.records))
        return set(self.cordon.records), set(self.garbage.records)

    def test_repeated_round_trips(self):
        for _ in range(3):
            self.travel(self.cordon, "l02_garbage", "Alice")
            self.assertEqual(self.where(), ({"Bob"}, {"Alice", "Carol"}))
            arrived = Profile(self.garbage.records["Alice"])
            self.assertEqual((arrived.level, arrived.position), ("l02_garbage", (1, 2, 3)))
            # Whatever the owner saved last is what comes back.
            grown = arrived.cash + 100
            self.garbage.records["Alice"] = record(cash=grown)
            self.travel(self.garbage, "l01_escape", "Alice")
            self.assertEqual(self.where(), ({"Alice", "Bob"}, {"Carol"}))
            self.assertEqual(Profile(self.cordon.records["Alice"]).cash, grown)

    def test_party_moves_with_one_pair_of_saves(self):
        crossing = self.travel(self.cordon, "l02_garbage", "Alice", "Bob")
        self.assertEqual([one.nickname for one in crossing.travellers], ["Alice", "Bob"])
        self.assertEqual(self.where(), (set(), {"Alice", "Bob", "Carol"}))
        # The destination opens after its own save, the source's drop and its save.
        self.assertEqual(self.cordon.log, ["grant"] * 2 + ["freeze"] * 2 + ["save"] + ["drop"] * 2 + ["save"])
        self.assertEqual(self.garbage.log, ["expect"] * 2 + ["stage"] * 2 + ["save"] + ["open"] * 2)

    def join(self, host, name, leader):
        host.squad_changes.append(SquadRequest(self.IDS[name], name, self.IDS[leader], leader))
        self.coordinator.poll()

    def test_every_map_learns_about_a_squad(self):
        self.join(self.cordon, "Bob", "Alice")
        self.assertEqual(self.cordon.squads, {"Alice": 7, "Bob": 7})
        self.assertEqual(self.garbage.squads, self.cordon.squads)
        # Also a map that starts later, and a new coordinator on the same store.
        bar = FakeHost("l05_bar", 3)
        self.coordinator.attach(bar)
        self.assertEqual(bar.squads, self.cordon.squads)
        self.assertEqual(Coordinator(self.store, 4).squads, {7: 7, 8: 7})
        # Apart from each other they are still a squad, and can leave it from anywhere.
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.garbage.squad_changes.append(SquadRequest(7, "Alice"))
        self.coordinator.poll()
        self.assertEqual(self.cordon.squads, {"Bob": 7})
        self.assertEqual(self.where(), ({"Bob"}, {"Alice", "Carol"}))

    def test_map_forgets_a_squad_that_ended_while_it_slept(self):
        self.assertEqual(self.garbage.squads, {})

    def test_what_a_player_asked_survives_a_lost_database(self):
        self.cordon.squad_changes.append(SquadRequest(8, "Bob", 7, "Alice"))
        self.cordon.told.append((9, "road agr agr_u"))
        with mock.patch.object(self.store, "join_squad", side_effect=DatabaseLost("gone")):
            self.assertRaises(DatabaseLost, self.coordinator.poll)
        with mock.patch.object(self.store, "add_news", side_effect=DatabaseLost("gone")):
            self.assertRaises(DatabaseLost, self.coordinator.poll)
        self.coordinator.poll()
        self.assertEqual(self.garbage.squads, {"Alice": 7, "Bob": 7})
        self.assertEqual(self.garbage.heard, [News(1, 9, "road agr agr_u")])

    def test_news_waits_until_a_saved_character_has_heard_it(self):
        self.cordon.told.append((9, "road agr agr_u"))
        self.coordinator.poll()
        news = [News(1, 9, "road agr agr_u")]
        self.assertEqual(self.garbage.heard, news)
        # The map fails before it saved the character. It asks again when the player is back.
        self.garbage.heard.clear()
        self.garbage.told.append((9, "want"))
        self.coordinator.poll()
        self.assertEqual(self.garbage.heard, news)
        self.store.checkpoint(2, Profile(record(b"Carol", 9, heard=1)))
        self.garbage.heard.clear()
        self.garbage.told.append((9, "want"))
        self.coordinator.poll()
        self.assertEqual(self.garbage.heard, [])

    def test_errand_waits_until_a_save_contains_it(self):
        self.cordon.told.append(("@l02_garbage", "create_squad boars gar_1"))
        self.coordinator.poll()
        errand = [News(1, "@l02_garbage", "create_squad boars gar_1")]
        self.assertEqual(self.garbage.heard, errand)
        for done, expected in (("0", errand), ("1", []), ("0", [])):
            self.garbage.heard.clear()
            self.garbage.told.append(("@l02_garbage", "want " + done))
            self.coordinator.poll()
            self.assertEqual(self.garbage.heard, expected)

    def test_strangers_do_not_wait_for_each_other(self):
        self.cordon.slow = {"Alice"}
        crossing = self.travel(self.cordon, "l02_garbage", "Alice", "Bob")
        self.assertEqual([one.nickname for one in crossing.travellers], ["Bob"])

    def test_squadmate_who_asks_during_a_grant_goes_along(self):
        self.join(self.cordon, "Bob", "Alice")
        gate = self.cordon.gate

        def slow_gate(operation, nickname, *rest):
            gate(operation, nickname, *rest)
            if (operation, nickname) == ("grant", "Alice"):
                self.ask(self.cordon, "l02_garbage", "Bob")
        self.cordon.gate = slow_gate
        crossing = self.travel(self.cordon, "l02_garbage", "Alice")
        self.assertEqual([one.nickname for one in crossing.travellers], ["Alice", "Bob"])

    def test_stranger_does_not_take_a_waiting_squadmate_along(self):
        self.IDS = dict(self.IDS, Dave=10)
        self.cordon.records["Dave"] = record(b"Dave", 10, ((42, item()),))
        self.cordon.open.add("Dave")
        self.join(self.cordon, "Bob", "Alice")
        self.cordon.slow = {"Alice"}
        crossing = self.travel(self.cordon, "l02_garbage", "Alice", "Bob", "Dave")
        self.assertEqual([one.nickname for one in crossing.travellers], ["Dave"])
        self.cordon.leave("Alice")
        self.assertEqual([one.nickname for one in self.coordinator.poll().travellers], ["Alice", "Bob"])

    def test_slow_player_blocks_neither_party_nor_other_squad(self):
        self.join(self.cordon, "Bob", "Alice")
        self.cordon.slow = {"Alice"}
        self.assertIsNone(self.travel(self.cordon, "l02_garbage", "Alice", "Bob"))
        # A squad on the other map crosses the opposite way meanwhile.
        opposite = self.travel(self.garbage, "l01_escape", "Carol")
        self.assertEqual([one.nickname for one in opposite.travellers], ["Carol"])
        self.now += module.PARTY_SECONDS
        self.assertEqual([one.nickname for one in self.coordinator.poll().travellers], ["Bob"])
        self.cordon.leave("Alice")
        self.coordinator.poll()
        self.assertEqual(self.where(), ({"Carol"}, {"Alice", "Bob"}))

    def test_player_who_never_leaves_is_forgotten(self):
        self.cordon.slow = {"Alice"}
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.assertEqual(self.garbage.expected, {"Alice"})
        self.now += module.LEAVE_SECONDS
        self.assertIsNone(self.coordinator.poll())
        self.assertFalse(self.garbage.expected or self.coordinator.leaving)
        self.assertEqual(self.where(), ({"Alice", "Bob"}, {"Carol"}))

    def test_unknown_map_and_full_server_leave_the_player_in_place(self):
        self.assertIsNone(self.travel(self.cordon, "l05_bar", "Alice"))
        self.garbage.refuse = {"expect"}
        self.assertIsNone(self.travel(self.cordon, "l02_garbage", "Alice"))
        self.assertEqual(self.cordon.log, ["deny", "deny"])
        self.assertEqual(self.where(), ({"Alice", "Bob"}, {"Carol"}))

    def test_refused_member_returns_and_the_rest_arrive(self):
        self.garbage.refuse = {("stage", "Alice")}
        crossing = self.travel(self.cordon, "l02_garbage", "Alice", "Bob")
        self.assertEqual([one.nickname for one in crossing.returned], ["Alice"])
        self.assertEqual(self.where(), ({"Alice"}, {"Bob", "Carol"}))
        self.assertEqual(self.store.owners[7][0], 1)
        # Reopened at home before the destination turns the client away.
        self.assertNotIn("Alice", self.garbage.expected)
        self.garbage.refuse = set()
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.assertEqual(self.where(), (set(), {"Alice", "Bob", "Carol"}))

    def test_reservation_refused_after_leaving_returns_everybody(self):
        self.store.full = True
        crossing = self.travel(self.cordon, "l02_garbage", "Alice", "Bob")
        self.assertFalse(crossing.travellers)
        self.assertEqual(self.where(), ({"Alice", "Bob"}, {"Carol"}))
        self.assertNotIn("stage", self.garbage.log)

    def test_stopped_map_only_closes_its_own_routes(self):
        self.garbage.dead = True
        self.assertIsNone(self.travel(self.cordon, "l02_garbage", "Alice"))
        self.assertEqual(self.cordon.log, ["deny"])
        bar = FakeHost("l05_bar", 3)
        self.coordinator.attach(bar)
        self.travel(self.cordon, "l05_bar", "Alice")
        self.assertEqual(set(bar.records), {"Alice"})

    def test_restarted_map_keeps_its_characters(self):
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.garbage.dead = True
        again = FakeHost("l02_garbage", 3, *self.garbage.records.values())
        again.open.clear()
        self.coordinator.attach(again)
        self.garbage = again
        self.travel(again, "l01_escape", "Alice")
        self.assertEqual(self.where(), ({"Alice", "Bob"}, {"Carol"}))

    def test_restarted_map_does_not_admit_who_has_moved_on(self):
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.cordon.dead = True
        old_save = FakeHost("l01_escape", 3, record(), record(b"Bob", 8, ((41, item()),)))
        old_save.open.clear()
        self.coordinator.attach(old_save)
        self.assertEqual((set(old_save.records), old_save.open), ({"Bob"}, {"Bob"}))

    def test_arrival_that_the_map_never_saved_comes_back_from_the_database(self):
        played = record(cash=900)
        for copy in ((), (record(cash=100),)):  # lost, or left over from an earlier visit
            with self.subTest(copy=len(copy)):
                self.store.owners[7] = [self.garbage.boot, Profile(played)]
                self.store.unsettled.add(7)
                self.garbage.dead = True
                self.garbage = FakeHost("l02_garbage", self.garbage.boot + 10,
                                        record(b"Carol", 9, ((5, item()),)), *copy)
                self.garbage.open.clear()
                self.coordinator.attach(self.garbage)
                self.assertEqual(self.garbage.open, {"Alice", "Carol"})
                self.assertEqual(Profile(self.garbage.records["Alice"]).cash, 900)
                self.assertFalse(self.store.unsettled)

    def test_character_of_this_map_on_its_way_stops_the_start(self):
        self.store.take_over = lambda boot: {}
        with self.assertRaises(RuntimeError):
            self.coordinator.reconcile(self.cordon)

    def test_character_in_two_worlds_stops_everything(self):
        self.travel(self.cordon, "l02_garbage", "Alice")
        self.cordon.records["Alice"] = record()
        self.cordon.open.add("Alice")
        with self.assertRaises(StaleOwner):
            self.travel(self.cordon, "l02_garbage", "Alice")
        self.assertNotIn("Alice", self.cordon.open)


if __name__ == "__main__":
    unittest.main()

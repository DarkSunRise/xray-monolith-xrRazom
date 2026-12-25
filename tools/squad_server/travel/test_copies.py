"""Dungeons of their own, against fake maps and a fake database. probe_copies.py asks a real one."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel import mapserver, online as module
from travel.host import Departure, HostFailed
from travel.mapserver import MapServer
from travel.online import World
from travel.roster import Profile
from travel.store import Member, News
from travel.test_online import FakeServer
from travel.test_travel import FakeStore, item, record

CORDON, LAB, NEW = "l01_escape", "l04u_labx18", "l04u_labx18_new"
PLAYERS = {"Alice": 7, "Bob": 8, "Carol": 9}
HOUR = 3600


class CopyServer(FakeServer):
    removed, prepared, news_lost = [], [], False

    def known(self): return self.name in self.disk

    def furnish(self, first):
        self.prepared.append((self.name, self.port))
        if first and not self.known():
            self.disk[self.name] = self.disk[first.name]

    def discard(self):
        self.disk.pop(self.name, None)
        self.removed.append(self.name)


class CopyStore(FakeStore):
    """What 004-copies.sql does, with the time of the test."""
    def __init__(self, clock):
        super().__init__()
        self.clock, self.rooms, self.visits, self.wishes, self.granted, self.count = clock, {}, {}, [], set(), 0

    def copies(self): return [(name, one["level"]) for name, one in self.rooms.items()]

    def make_copy(self, level):
        self.count += 1
        self.rooms[f"{level}_{self.count}"] = dict(level=level, made=self.clock(), seen=self.clock())
        return f"{level}_{self.count}"

    def _is_old(self, name, hours, grace):
        one = self.rooms[name]
        return self.clock() - one["made"] > hours * HOUR and self.clock() - one["seen"] > grace * HOUR

    def find_copy(self, level, netid, squad, hours, grace):
        found = [(bool(squad) and theirs == squad, at, name) for (name, who), (theirs, at) in self.visits.items()
                 if self.rooms[name]["level"] == level and not self._is_old(name, hours, grace) and
                 (who == netid or squad and theirs == squad)]
        return max(found)[2] if found else ""

    def visit_copy(self, name, netid, squad):
        self.visits[name, netid] = squad, self.clock()
        self.see_copy(name)

    def see_copy(self, name): self.rooms[name]["seen"] = self.clock()

    def old_copies(self, hours, grace):
        homes = {self.location(netid) for netid in self.owners}
        return [name for name in self.rooms if self._is_old(name, hours, grace) and name not in homes]

    def forget_copy(self, name):
        del self.rooms[name]
        self.visits = {key: value for key, value in self.visits.items() if key[0] != name}

    def drop_wish(self, *wish): self.wishes = [one for one in self.wishes if one[1:] != wish]

    def add_wish(self, level, netid, words, done_in=None):
        self.drop_wish(level, netid, words)
        self.count += 1
        self.wishes.append((self.count, level, netid, words))
        self.granted |= {(done_in, self.count)} if done_in else set()

    def grant_wishes(self, name, netids):
        news = []
        for number, level, netid, words in self.wishes:
            if level == self.rooms[name]["level"] and netid in netids and (name, number) not in self.granted:
                self.granted.add((name, number))
                news.append(self.add_errand("@" + name, words))
        return news


class CopyTests(unittest.TestCase):
    def setUp(self):
        CopyServer.disk, CopyServer.removed, CopyServer.prepared = {}, [], []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.configure(maps=[{"level": level, "start": "camp"} for level in (CORDON, LAB)], port=1, maps_at_once=9,
                       idle_seconds=900, private={"maps": [LAB], "hours": 24, "at_once": 2})
        self.now = 1000.0
        self.store = CopyStore(lambda: self.now)
        self.store.cancel_moves = lambda: None
        for patch in (mock.patch.object(module, "MapServer", CopyServer),
                      mock.patch.object(module, "CharacterStore", lambda _: self.store), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)
        self.open()
        cordon = self.server(CORDON)
        for number, (name, netid) in enumerate(PLAYERS.items()):
            cordon.records[name] = record(name.encode(), netid, ((41 + number, item()),))
            cordon.open.add(name)
            self.store.checkpoint(cordon.boot, Profile(cordon.records[name]))
        cordon.commit()

    def configure(self, **options):
        path = self.root / "world.json"
        path.write_text(json.dumps({**(json.loads(path.read_text()) if path.exists() else {}), **options}))

    def open(self):
        self.world = World(self.root, mock.Mock(), clock=lambda: self.now)
        self.steps(5)

    def steps(self, count=1):
        for _ in range(count):
            self.now += 0.1
            self.world.step()

    def server(self, name): return self.world.maps[name].server
    def state(self, name): return self.world.maps[name].state
    def where(self, player): return self.store.location(PLAYERS[player])

    def go(self, player, level=LAB):
        source = self.server(self.where(player))
        source.trips.append(Departure(player, PLAYERS[player], "1", level, (1.0, 2.0, 3.0)))
        self.steps(5)
        if self.where(player) != source.name:
            source.players = max(0, source.players - 1)
            self.server(self.where(player)).players += 1
        self.steps()
        return self.where(player)

    def squad(self, *players, number=1):
        for one in players:
            self.store.members[PLAYERS[one]] = Member(PLAYERS[one], one, number)
        self.world.squads = {one.netid: one.squad for one in self.store.squads()}

    def test_only_the_template_is_made_ahead_and_it_does_not_stay(self):
        self.assertIn(NEW, CopyServer.disk)
        self.assertEqual((self.state(LAB), self.state(NEW)), ("stopped", "stopped"))
        self.assertNotIn(LAB, CopyServer.disk)

    def test_strangers_do_not_meet_and_find_their_own_again(self):
        alice, bob = self.go("Alice"), self.go("Bob")
        self.assertEqual((alice, bob), (LAB + "_1", LAB + "_2"))
        self.assertNotEqual(self.server(alice).port, self.server(bob).port)
        self.assertTrue({self.server(alice).port, self.server(bob).port} <= {3, 4})
        self.assertEqual(self.go("Alice", CORDON), CORDON)
        self.assertEqual(self.go("Alice"), alice)
        self.assertEqual(Profile(self.server(alice).records["Alice"]).level, LAB)

    def test_a_squad_is_together(self):
        self.squad("Alice", "Bob")
        source = self.server(CORDON)
        source.trips += [Departure(one, PLAYERS[one], "1", LAB) for one in ("Alice", "Bob")]
        self.steps(5)
        self.assertEqual((self.where("Alice"), self.where("Bob")), (LAB + "_1",) * 2)
        self.squad("Carol")
        self.assertEqual(self.go("Carol"), LAB + "_1")  # joined later, while they are still inside or not

    def test_whoever_is_first_decides_between_an_old_copy_and_a_new_one(self):
        alice = self.go("Alice")
        self.go("Alice", CORDON)
        self.squad("Alice", "Bob")
        self.assertEqual(self.go("Bob"), LAB + "_2")   # has never been there
        self.assertEqual(self.go("Alice"), LAB + "_2")
        self.store.leave_squad(8)
        self.store.leave_squad(7)
        self.world.squads = {}
        self.go("Alice", CORDON)
        self.assertIn(self.go("Alice"), (alice, LAB + "_2"))

    def test_mates_inside_count_more_than_an_own_copy(self):
        self.go("Alice")
        self.go("Bob")
        self.go("Bob", CORDON)
        self.squad("Alice", "Bob")
        self.assertEqual(self.go("Bob"), LAB + "_1")

    def test_a_new_one_a_day_later_and_the_old_one_goes(self):
        self.go("Alice")
        self.go("Alice", CORDON)
        self.now += 23 * HOUR
        self.steps(3)
        self.assertEqual(self.go("Alice"), LAB + "_1")
        self.now += 2 * HOUR
        self.steps(3)                       # still inside, and dies there
        self.go("Alice", CORDON)
        self.assertEqual(self.go("Alice"), LAB + "_1")
        self.go("Alice", CORDON)
        self.now += 1.1 * HOUR
        self.steps(4)                       # it stops first
        self.now += module.SEEN_SECONDS
        self.steps()
        self.assertNotIn(LAB + "_1", self.world.maps)
        self.assertNotIn(LAB + "_1", CopyServer.disk)
        self.assertFalse(self.store.rooms)
        self.assertEqual(self.go("Alice"), LAB + "_2")

    def test_nobody_loses_the_map_where_they_have_logged_out(self):
        name = self.go("Alice")
        self.server(name).players = 0
        self.now += 100 * HOUR
        self.steps(4)
        self.assertEqual(self.state(name), "stopped")
        self.open()  # also after a restart
        self.assertIn(name, self.world.maps)
        self.assertEqual(self.go("Bob"), LAB + "_2")
        self.world._start(self.world.maps[name])
        self.steps(2)
        self.assertIn("Alice", self.server(name).records)

    def test_an_empty_copy_leaves_the_memory_soon(self):
        name = self.go("Alice")
        self.go("Alice", CORDON)
        self.now += 100
        self.steps(2)
        self.assertEqual(self.state(name), "running")
        self.now += 30
        self.steps(2)
        self.assertEqual(self.state(name), "stopped")

    def test_the_third_squad_waits_for_a_free_place(self):
        self.go("Alice")
        self.go("Bob")
        self.assertEqual(self.go("Carol"), CORDON)
        self.go("Alice", CORDON)
        self.now += module.ARRIVE_SECONDS + 1
        self.steps(5)
        self.assertEqual(self.where("Carol"), LAB + "_3")
        self.assertEqual(self.state(LAB + "_1"), "stopped")

    def test_a_task_reaches_every_copy_until_its_thing_is_taken(self):
        words = "spawn_object 7 notes path"
        self.server(CORDON).told.append(("@" + LAB, words))
        self.steps()
        self.assertFalse(self.store.rows)  # there is no copy yet
        self.squad("Alice", "Bob")
        name = self.go("Bob")
        self.server(name).told.append(("@" + LAB, "want 0"))
        self.steps()
        self.assertEqual([one.words for one in self.server(name).heard], [words])
        self.go("Alice")
        self.assertEqual(len(self.store.granted), 1)  # once in each
        self.server(CORDON).told.append(("@" + LAB, "create_squad 7 boars camp"))
        self.steps()
        self.assertEqual(self.server(name).heard[-1].words, "create_squad 7 boars camp")
        self.server(name).told.append(("@" + LAB, "taken " + words))
        self.steps()
        self.assertEqual([one[3] for one in self.store.wishes], ["create_squad 7 boars camp"])

    def test_what_a_dungeon_has_made_itself_is_not_made_twice_there(self):
        name = self.go("Alice")
        self.server(name).told.append(("@" + LAB, "keep spawn_object 7 notes path"))
        self.go("Alice", CORDON)
        self.go("Alice")
        self.assertFalse(self.store.rows)
        self.now += 26 * HOUR
        self.go("Alice", CORDON)
        self.now += 2 * HOUR
        self.steps(3)
        self.assertEqual(self.go("Alice"), LAB + "_3")
        self.assertEqual([one.words for one in self.store.rows], ["spawn_object 7 notes path"])

    def test_a_copy_that_fails_while_it_hears_costs_nobody_a_trip(self):
        name = self.go("Alice")
        self.squad("Alice", "Bob")
        self.store.add_wish(LAB, 8, "spawn_object 8 notes path")
        broken = self.server(name)
        broken.share_news = mock.Mock(side_effect=HostFailed(broken, "no answer"))
        self.go("Bob")
        self.steps(4)
        self.assertEqual(self.where("Bob"), name)
        self.assertIsNot(self.server(name), broken)

    def test_a_world_without_private_maps_keeps_who_is_in_a_copy(self):
        name = self.go("Alice")
        self.configure(private={})
        self.open()
        self.assertIn(name, self.world.maps)
        self.assertEqual(self.go("Bob"), LAB)

    def test_wrong_settings_are_an_error(self):
        for wrong in ({"maps": [CORDON]}, {"maps": ["nowhere"]}, {"maps": [LAB], "hours": 0}, {"at_once": 0}, {"map": []}, [LAB]):
            self.configure(private=wrong)
            with self.assertRaises(RuntimeError):
                World(self.root, mock.Mock())


class FolderTests(unittest.TestCase):
    def test_a_copy_has_its_own_data_and_goes_without_a_trace(self):
        with tempfile.TemporaryDirectory() as name:
            game = Path(name)
            app = game / "appdata"
            app.mkdir()
            (app / "user.ltx").write_bytes(b"xrr_host_lan_port 5\r\nx 1\r\n")
            (game / "fsgame.ltx").write_bytes(b"$app_data_root$ = true | false | $fs_root$ | appdata\\\r\n$logs$ = $app_data_root$ | logs\\\r\n")
            first = MapServer(game, LAB, 6, name=NEW)
            first.furnish(None)
            (first.saves / "s3_world.scop").write_bytes(b"new")
            first.commit()
            copy = MapServer(game, LAB, 7, name=LAB + "_1")
            copy.furnish(first)
            copy.furnish(first)
            self.assertTrue(copy.known())
            self.assertEqual((copy._checkpoint() / "s3_world.scop").read_bytes(), b"new")
            self.assertEqual((copy.app / "user.ltx").read_bytes(), b"xrr_host_lan_port 7\r\nx 1\r\n")
            self.assertIn(b"| copies\\l04u_labx18_1\\appdata\\\r\n", (game / f"fsgame-{LAB}_1.ltx").read_bytes())
            with mock.patch.object(mapserver.processes, "start") as start:
                start.return_value.pid = 1
                copy.launch("camp")
            self.assertIn(f"../fsgame-{LAB}_1.ltx", start.call_args.args[1])
            self.assertEqual(json.loads((copy.app / "s3-process.json").read_text())["port"], 7)
            copy.discard()
            self.assertEqual(sorted(path.name for path in game.iterdir()), ["appdata", "copies", f"fsgame-{NEW}.ltx", "fsgame.ltx"])
            self.assertTrue(first.known())
            with self.assertRaises(RuntimeError):
                MapServer(game, LAB, 5).discard()

    def test_a_server_hears_only_what_is_for_its_own_copy(self):
        with tempfile.TemporaryDirectory() as name:
            one = MapServer(Path(name), LAB, 6, name=LAB + "_1")
            one.app.mkdir(parents=True)
            heard = []
            one.send = lambda *_: heard.append((one.app / "s3-news.txt").read_text())
            one.share_news([News(1, "@" + LAB, "a b"), News(2, f"@{LAB}_1", "c d"), News(3, f"@{LAB}_2", "e f"), News(4, 7, "g h")])
            self.assertEqual(heard, [f"2 @{LAB} c d\n4 7 g h\n"])


if __name__ == "__main__":
    unittest.main()

"""Decisions of an online world against fake maps and a fake database."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import online as program
from travel import mapserver, online as module
from travel.database import DatabaseLost
from travel.host import Departure, HostFailed, Login
from travel.mapserver import SAVE, MapServer
from travel.online import World
from travel.roster import Profile
from travel.worldclock import WorldClock
from travel.test_travel import FakeHost, FakeStore, item, record, roster

CORDON, GARBAGE, BAR = "l01_escape", "l02_garbage", "l05_bar"


class FakeServer(FakeHost):
    """A process that starts at once and keeps its confirmed save."""
    disk, boots, unprepared = {}, 100, False

    def __init__(self, folder, level, port, name=None):
        FakeServer.boots += 1
        super().__init__(level, FakeServer.boots, *self.disk.get(name or level, ()))
        self.name = name or level
        self.port, self.players, self.dead = port, 0, True
        self.report = self.clock = None
        self.doors, self.answers, self.kept = [], [], False

    def launch(self, start, extra=(), rules=b""):
        self.dead, self.rules = False, rules
        return self.name in self.disk

    def known(self): return self.name in self.disk or not self.unprepared
    def started(self): return True
    def count_players(self): return self.players
    def commit(self): self.disk[self.name] = tuple(self.records.values())
    def set_clock(self, command): self.clock = command
    def say(self, text): self.heard = text

    def clock_report(self):
        report, self.report = self.report, None
        return report

    def saved(self):
        kept, self.kept = self.kept, False
        return kept

    def save(self):
        super().save()
        self.commit()

    def logins(self):
        doors, self.doors = self.doors, []
        return doors

    def answer_login(self, connection, verdict):
        self.answers.append((connection, verdict))
        return True

    def ask_to_stop(self):
        self.save()
        self.dead = True

    def finish(self): return True
    def kill(self): self.dead = True


class OnlineTests(unittest.TestCase):
    def setUp(self):
        FakeServer.disk = {}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "world.json").write_text(json.dumps({"port": 1, "maps_at_once": 2, "idle_seconds": 100, "maps": [
            {"level": level, "start": "camp"} for level in (CORDON, GARBAGE, BAR)]}))
        self.now, self.store = 1000.0, FakeStore()
        self.store.cancel_moves = lambda: None
        self.keys = {}
        self.store.login = lambda netid, name, key: "ok" if self.keys.setdefault(netid, key) == key else "key"
        for patch in (mock.patch.object(module, "MapServer", FakeServer),
                      mock.patch.object(module, "CharacterStore", lambda _: self.store),
                      mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = root
        self.open()

    def open(self):
        self.world = World(self.root, mock.Mock(), clock=lambda: self.now)
        self.steps(2)

    def steps(self, count=1):
        for _ in range(count):
            self.world.step()

    def server(self, level): return self.world.maps[level].server
    def state(self, level): return self.world.maps[level].state

    def knock(self, level, netid=7, name="Alice", key="a", connection=5):
        self.server(level).doors.append(Login(connection, netid, name, key))
        self.steps(3)
        return self.server(level).answers

    def settle_in(self, level, *records):
        """Characters that a map has saved."""
        server = self.server(level)
        for one in records:
            profile = Profile(one)
            server.records[profile.nickname] = one
            server.open.add(profile.nickname)
            self.store.checkpoint(server.boot, profile)
        server.commit()

    def test_only_the_first_map_runs_until_somebody_needs_another(self):
        self.assertEqual([self.state(one) for one in (CORDON, GARBAGE, BAR)], ["running", "stopped", "stopped"])
        self.assertEqual(self.knock(CORDON), [(5, "open")])

    def test_check_changed_renderer_flags_before_booting_any_map(self):
        game = self.root / "maps" / BAR
        game.mkdir(parents=True, exist_ok=True)
        (game / "s3-headless-only.txt").touch()
        boots = FakeServer.boots
        with self.assertRaisesRegex(ValueError, "complete installation"):
            self.configure(server_flags=["-S3_Stage_0"])
        (game / "s3-media.txt").touch()
        with self.assertRaisesRegex(ValueError, "original models"):
            self.configure(server_flags=["-s3_FULL_VERTICES"])
        self.assertEqual(FakeServer.boots, boots)
        self.configure(server_flags=["-s3_stage_6"])

    def test_rules_of_the_world_reach_a_map(self):
        self.assertEqual(self.world.maps[CORDON].server.rules, b"")
        self.configure(rules={"healing": False, "armour_repair": "player", "loot_back_minutes": [5, 10], "stash_hours": 0,
                              "stash_days": False})
        self.assertEqual(self.world.maps[CORDON].server.rules, b"healing false\narmour_repair player\nloot_back_from 5\nloot_back_to 10\nstash_hours 0\nstash_days -1\n")
        boots = FakeServer.boots
        for wrong in ({"healing": 1}, {"loot_back_minutes": [10, 5]}, {"loot_back_minutes": True}, {"stash_hours": "48"}, {"stash_days": 0},
                      {"heeling": True}, ["healing"]):
            with self.assertRaises((ValueError, RuntimeError)):
                self.configure(rules=wrong)
        self.assertEqual(FakeServer.boots, boots)

    def configure(self, **options):
        path = self.root / "world.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **options}))
        self.open()

    def test_preload_only_in_loopback_qa_once_per_hint(self):
        (self.root / "sync").mkdir()
        hint = self.root / "sync/warm.txt"
        hint.write_text("test " + GARBAGE)
        self.configure(database="real", server_flags=["-s3_loopback"])
        self.assertEqual(self.state(GARBAGE), "stopped")
        self.configure(database="world-qa", server_flags=[])
        self.assertEqual(self.state(GARBAGE), "stopped")
        self.configure(database="world-qa", server_flags=["-s3_loopback"])
        self.now += 1
        self.steps(3)
        self.assertEqual(self.state(GARBAGE), "running")
        self.now += 101
        self.steps(4)
        self.assertEqual(self.state(GARBAGE), "stopped")

    def test_preload_cannot_steal_a_reserved_slot(self):
        self.configure(database="world-qa", server_flags=["-s3_loopback"])
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        self.world.maps[GARBAGE].expects_until = self.now + 30
        (self.root / "sync").mkdir()
        self.world.warm_file.write_text("one " + BAR)
        self.now += 1
        self.steps(3)
        self.assertEqual((self.state(GARBAGE), self.state(BAR)), ("running", "stopped"))

    def test_repeat_visits_extend_the_grace_period(self):
        self.configure(adaptive_idle=True, idle_seconds=900)
        one = self.world.maps[GARBAGE]
        self.world._start(one)
        self.steps()
        for expected in [240, 480]:
            one.server.players = 1
            self.steps(5)
            one.server.players = 0
            self.now += 10
            self.steps()
            self.assertEqual(self.world.retention.seconds(one), expected)
        self.now += 250
        self.steps()
        self.assertEqual(one.state, "running")
        self.now += 230
        self.steps(2)
        self.assertEqual(one.state, "stopped")

    def test_undergrounds_and_map_override(self):
        config = {"maps": [{"level": BAR, "idle_seconds": 18}], "adaptive_idle": True, "idle_seconds": 250}
        policy = module.Capacity(config)
        for level in ("l04u_labx18", "jupiter_underground", "labx8"):
            self.assertEqual(policy.seconds(mock.Mock(copy=False, level=level, visits=1)), 75)
            self.assertEqual(policy.seconds(mock.Mock(copy=False, level=level, visits=8)), 250)
        self.assertEqual(policy.seconds(mock.Mock(copy=False, level=BAR, visits=1)), 18)
        self.assertEqual(module.Capacity({"maps": []}).seconds(mock.Mock(copy=False, level=BAR)), 900)

    @mock.patch("travel.capacity.available_mib", return_value=500)
    def test_pressure_respects_login_and_players(self, _):
        self.configure(reserve_mib=1024)
        self.world._start(self.world.maps[GARBAGE])
        self.world.maps[GARBAGE].expects_until = self.now + 20
        self.steps(2)
        self.server(GARBAGE).players = 1
        self.now += 21
        self.steps(2)
        self.assertEqual(self.state(GARBAGE), "running")
        self.server(GARBAGE).players = 0
        self.steps(2)
        self.assertEqual(self.state(GARBAGE), "stopped")
        self.assertEqual(self.state(CORDON), "running")

    def test_new_world_creates_every_map_ahead(self):
        with mock.patch.object(FakeServer, "unprepared", True):
            self.open()
            self.steps(20)
            self.assertEqual(set(FakeServer.disk), {CORDON, GARBAGE, BAR})
            self.assertFalse(self.world.unborn)
        self.assertEqual([self.state(one) for one in (CORDON, GARBAGE, BAR)], ["running", "stopped", "running"])

    def test_login_starts_the_map_of_the_character_and_leads_there(self):
        self.store.levels[50] = GARBAGE
        self.store.owners[7] = [50, Profile(record())]
        self.assertEqual(self.knock(CORDON), [(5, "s3_goto:2")])
        self.assertEqual(self.state(GARBAGE), "running")
        self.assertIn("Alice", self.server(GARBAGE).records)  # it had no save, so from the database
        self.assertEqual(self.knock(GARBAGE), [(5, "open")])

    def test_wrong_key_is_refused_before_anything_else(self):
        self.knock(CORDON)
        self.assertEqual(self.knock(CORDON, key="b")[-1], (5, "st_s3_login_key"))

    def test_trip_waits_for_its_map(self):
        self.settle_in(CORDON, record())
        self.server(CORDON).trips.append(Departure("Alice", 7, "1", GARBAGE, (1.0, 2.0, 3.0)))
        self.steps(4)
        self.assertEqual(set(self.server(GARBAGE).records), {"Alice"})
        self.assertFalse(self.server(CORDON).records)
        self.assertEqual(self.knock(GARBAGE), [(5, "open")])

    def test_map_that_stops_answering_costs_nobody_a_trip(self):
        self.settle_in(CORDON, record(), record(b"Bob", 8, ((41, item()),)))
        self.knock(GARBAGE if self.state(GARBAGE) == "running" else CORDON)
        cordon = self.server(CORDON)
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        broken = self.server(GARBAGE)
        cordon.trips += [Departure("Alice", 7, "1", GARBAGE), Departure("Bob", 8, "1", GARBAGE)]
        with mock.patch.object(broken, "gate", side_effect=HostFailed(broken, "no answer")):
            self.steps(1)
        self.steps(4)
        self.assertIsNot(self.server(GARBAGE), broken)
        self.assertEqual(set(self.server(GARBAGE).records), {"Alice", "Bob"})

    def test_player_between_maps_waits_at_the_door(self):
        self.settle_in(CORDON, record())
        self.world._start(self.world.maps[GARBAGE])
        self.steps()
        self.server(CORDON).slow = {"Alice"}
        self.server(CORDON).trips.append(Departure("Alice", 7, "1", GARBAGE, (1.0, 2.0, 3.0)))
        self.steps()
        self.assertEqual(self.knock(GARBAGE), [])
        self.server(CORDON).leave("Alice")
        self.steps(2)
        self.assertEqual(self.server(GARBAGE).answers, [(5, "open")])

    def test_map_that_cannot_start_does_not_stop_anything(self):
        self.store.levels[50] = GARBAGE
        self.store.owners[7] = [50, Profile(record())]
        with mock.patch.object(FakeServer, "launch", side_effect=PermissionError()):
            self.assertEqual(self.knock(CORDON), [])
            self.knock(CORDON, netid=8, name="Bob", connection=6)
            self.assertEqual(self.server(CORDON).answers, [(6, "open")])
            self.now += 200
            self.steps()
        self.assertEqual(self.server(CORDON).answers[-1], (5, "st_s3_login_timeout"))

    def test_first_map_starts_again_after_a_locked_file(self):
        self.server(CORDON).dead = True
        with mock.patch.object(FakeServer, "launch", side_effect=PermissionError()):
            self.steps(2)
        self.assertEqual(self.state(CORDON), "stopped")
        self.steps(2)
        self.assertEqual(self.state(CORDON), "running")

    def test_map_that_cannot_load_is_not_asked_to_save(self):
        self.world._start(self.world.maps[GARBAGE])
        garbage = self.server(GARBAGE)
        garbage.started = mock.Mock(side_effect=HostFailed(garbage, "a damaged save"))
        garbage.ask_to_stop = mock.Mock()
        self.steps()
        garbage.ask_to_stop.assert_not_called()
        self.assertEqual((garbage.dead, self.state(GARBAGE)), (True, "stopped"))

    def test_closing_starts_nothing_and_survives_a_lost_database(self):
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        for level in (CORDON, GARBAGE):
            self.server(level).players = 3
        self.server(CORDON).ask_to_stop = mock.Mock(side_effect=HostFailed(self.server(CORDON), "busy"))
        with mock.patch.object(self.world, "_store", side_effect=DatabaseLost()):
            self.world.close()
        self.assertEqual([self.state(one) for one in (CORDON, GARBAGE)], ["stopped", "stopped"])
        self.assertTrue(self.server(CORDON).dead)

    def test_unclean_exit_of_one_map_does_not_keep_the_others_running(self):
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        self.server(CORDON).finish = lambda: False
        with mock.patch.object(self.world, "_store", side_effect=[ValueError(), None]):
            self.world.close()
        self.assertEqual([self.state(one) for one in (CORDON, GARBAGE)], ["stopped", "stopped"])

    def test_empty_map_stops_and_makes_room(self):
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        self.world._start(self.world.maps[BAR])  # only two fit, and nobody is on Garbage
        self.steps(2)
        self.world._start(self.world.maps[BAR])
        self.steps(2)
        self.assertEqual([self.state(one) for one in (CORDON, GARBAGE, BAR)], ["running", "stopped", "running"])
        self.now += 101
        self.steps(2)
        self.assertEqual([self.state(one) for one in (CORDON, BAR)], ["running", "stopped"])

    def test_map_waits_for_a_player_who_was_sent_there(self):
        self.store.levels[50] = GARBAGE
        self.store.owners[7] = [50, Profile(record())]
        self.assertEqual(self.knock(CORDON), [(5, "s3_goto:2")])
        self.world._start(self.world.maps[BAR])  # wants the place of an empty map
        self.steps(2)
        self.assertEqual(self.state(GARBAGE), "running")
        self.now += 61
        self.world._start(self.world.maps[BAR])
        self.steps(2)
        self.assertEqual(self.state(GARBAGE), "stopped")

    def test_map_whose_guest_has_left_gives_its_place_away_at_once(self):
        self.settle_in(CORDON, record(), record(b"Bob", 8, ((41, item()),)))
        self.server(CORDON).trips.append(Departure("Alice", 7, "1", GARBAGE, (1.0, 2.0, 3.0)))
        self.steps(4)
        self.server(GARBAGE).players = 1
        self.steps()
        self.server(GARBAGE).players = 0
        self.server(CORDON).trips.append(Departure("Bob", 8, "1", BAR, (1.0, 2.0, 3.0)))
        self.steps(5)
        self.assertEqual((self.state(GARBAGE), self.state(BAR)), ("stopped", "running"))

    def test_sleeping_map_gets_the_time_before_its_player(self):
        self.server(CORDON).players = 1
        self.world._start(self.world.maps[GARBAGE])
        self.server(CORDON).report = "clock 2012-05-01T10:00:00 6.0 2012-05-01T00:00:00 90000 2012-05-01T00:00:00 90000"
        self.steps(2)
        self.store.levels[50] = GARBAGE
        self.store.owners[7] = [50, Profile(record())]
        self.knock(GARBAGE)
        self.assertRegex(self.server(GARBAGE).clock, "^clock 2012-05-01T10:00:00 ")

    def test_crashed_map_returns_with_its_last_confirmed_save(self):
        self.settle_in(CORDON, record())
        server = self.server(CORDON)
        server.players, server.dead = 1, True
        server.records["Alice"] = record(cash=9999)  # played on, never saved
        self.steps(2)
        self.assertIsNot(self.server(CORDON), server)
        self.assertEqual(Profile(self.server(CORDON).records["Alice"]).cash, 500)

    def test_map_that_never_starts_does_not_start_forever(self):
        with mock.patch.object(FakeServer, "started", lambda self: self.level == CORDON or self.fail()), \
             mock.patch.object(FakeServer, "fail", create=True, new=lambda self: (_ for _ in ()).throw(HostFailed(self, "x"))):
            for _ in range(10):
                self.world._start(self.world.maps[GARBAGE])
                self.steps()
            self.assertEqual((self.state(GARBAGE), len(self.world.maps[GARBAGE].failures)), ("stopped", 3))
            self.now += 61  # a minute later it may try once more
            self.world._start(self.world.maps[GARBAGE])
            self.steps()
            self.world._start(self.world.maps[GARBAGE])
            self.assertEqual((self.state(GARBAGE), len(self.world.maps[GARBAGE].failures)), ("stopped", 4))

    def test_three_falls_do_not_close_the_door_of_the_world(self):
        self.settle_in(CORDON, record())
        for _ in range(3):
            self.server(CORDON).players, self.server(CORDON).dead = 1, True
            self.steps(3)
        self.assertEqual(self.state(CORDON), "stopped")
        self.now += 61
        self.steps(3)
        self.assertEqual(self.state(CORDON), "running")

    def test_traveller_gets_through_although_the_map_hangs_at_its_first_start(self):
        self.settle_in(CORDON, record())
        hung = []

        def started(server):
            if server.level == GARBAGE and not hung:
                hung.append(server)
            return server not in hung
        with mock.patch.object(FakeServer, "started", started):
            self.server(CORDON).trips.append(Departure("Alice", 7, "1", GARBAGE, (1.0, 2.0, 3.0)))
            self.steps()
            self.assertEqual(self.state(GARBAGE), "starting")
            self.now += module.START_SECONDS + 1
            self.steps(4)
        self.assertTrue(hung[0].dead)
        self.assertEqual(set(self.server(GARBAGE).records), {"Alice"})
        self.assertLess(module.START_SECONDS + 40, module.TRIP_SECONDS)

    def test_failed_move_is_settled_without_a_restart(self):
        self.settle_in(CORDON, record(), record(b"Bob", 8, ((41, item()),)))
        self.world._start(self.world.maps[GARBAGE])
        self.steps(2)
        cordon, garbage = self.server(CORDON), self.server(GARBAGE)
        cordon.refuse = {"drop"}  # after the database has already decided
        cordon.trips.append(Departure("Alice", 7, "1", GARBAGE, (1.0, 2.0, 3.0)))
        real = self.world.reconcile

        def reconcile(host):
            cordon.refuse = set()
            real(host)
        self.world.reconcile = reconcile
        self.steps(2)
        self.assertIs(self.server(CORDON), cordon)
        self.assertEqual((set(cordon.records), set(garbage.records)), ({"Bob"}, {"Alice"}))
        self.assertEqual(self.knock(CORDON), [(5, "s3_goto:2")])

    def test_lost_database_is_reopened_and_nobody_is_disconnected(self):
        self.settle_in(CORDON, record())
        server, take_over = self.server(CORDON), self.store.take_over
        self.store.login = mock.Mock(side_effect=[DatabaseLost(), "ok"])
        self.server(CORDON).doors.append(Login(5, 7, "Alice", "a"))
        self.steps(3)
        self.world.database.open.assert_called_once()
        self.assertEqual(self.server(CORDON).answers, [(5, "open")])
        self.assertIs(self.server(CORDON), server)


class ProgramTests(unittest.TestCase):
    def test_a_lost_database_never_ends_the_program_but_ctrl_c_does(self):
        rounds = []

        def serve(root, database, daily, asked):
            rounds.append(1)
            if len(rounds) == 1:
                return True  # the daily restart
            if len(rounds) == 3:
                asked.append(1)
            raise DatabaseLost()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(program, "serve", serve), \
                mock.patch.object(program, "Log", lambda path: sys.stdout), \
                mock.patch.object(program, "Database") as database, mock.patch.object(program.time, "sleep"), \
                mock.patch.object(program.signal, "signal"), mock.patch("builtins.print"):
            (Path(folder) / "world.json").write_text('{"database": "none"}')
            database.return_value.open.side_effect = [None, None, DatabaseLost(), None]
            program.run(Path(folder))
        self.assertEqual(len(rounds), 3)


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.world = WorldClock(lambda: self.now)

    def hear(self, time, surge="01T00:00:00 7200", psi="01T00:00:00 90000"):
        return self.world.hear(f"clock 2012-05-{time} 10.0 2012-05-{surge} 2012-05-{psi}")

    def test_the_map_that_is_ahead_is_right(self):
        self.assertIsNone(self.world.told())
        self.assertFalse(self.hear("01T00:10:00"))
        self.now = 30  # five minutes in the Zone
        self.assertFalse(self.hear("01T00:14:30"))
        self.assertTrue(self.hear("01T00:03:00"))
        self.assertFalse(self.hear("01T01:00:00"))
        self.assertTrue(self.hear("01T00:15:00"))
        self.assertEqual(self.world.told(),
                         "clock 2012-05-01T01:00:00 2012-05-01T00:00:00 7200 2012-05-01T00:00:00 90000")

    def test_the_owner_brings_an_emission_closer(self):
        self.hear("01T00:10:00")
        self.world.hasten("emission", 60)
        self.assertEqual(str(self.world.due("emission")), "2012-05-01 00:20:00")
        self.assertTrue(self.hear("01T00:10:00"))  # still has the old one
        self.assertFalse(self.hear("01T00:10:30", "01T00:00:00 1200"))
        self.assertFalse(self.hear("01T00:30:00", "01T00:30:00 9000"))  # it is over
        self.assertTrue(self.hear("01T00:30:00", "01T00:30:20 8000"))   # a map that ended it later

    def test_an_underground_does_not_cancel_an_emission(self):
        self.hear("01T00:10:00")
        self.assertTrue(self.hear("01T02:00:20", "01T02:00:00 9000", "01T00:00:00 90000 calm"))
        self.assertFalse(self.hear("01T02:35:00", "01T02:33:00 8000"))  # the emission above is over
        self.assertEqual(str(self.world.due("emission")), "2012-05-01 04:46:20")
        self.assertFalse(self.hear("01T06:00:20", "01T06:00:00 9000", "01T00:00:00 90000 calm"))  # nobody was above

    def test_time_stands_still_without_players(self):
        self.hear("01T00:10:00")
        self.now = 3600
        self.assertEqual(str(self.world.now()), "2012-05-01 00:20:00")

    def test_first_schedule_after_an_emission_is_for_everybody(self):
        self.hear("01T00:10:00")
        self.assertTrue(self.hear("01T00:10:00", surge="01T00:00:00 9000"))
        self.assertFalse(self.hear("01T02:10:00", surge="01T02:09:00 50000"))
        self.assertTrue(self.hear("01T02:10:00", surge="01T02:09:20 60000"))
        self.assertEqual(str(self.world.due("emission")), "2012-05-01 16:02:20")


class SaveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = MapServer(Path(folder.name), CORDON, 1)
        self.server.saves.mkdir(parents=True)

    def write(self, cash):
        for name in SAVE:
            (self.server.saves / name).write_bytes(roster(record(cash=cash)))

    def cash(self): return self.server.last_characters()["Alice"].cash

    def test_only_a_readable_save_replaces_the_last_one(self):
        self.write(1)
        self.server.commit()
        self.write(2)
        self.server.commit()
        self.assertEqual(self.cash(), 2)
        (self.server.saves / SAVE[2]).write_bytes(b"XPRR")
        with self.assertRaises(ValueError):
            self.server.commit()
        self.assertEqual(self.cash(), 2)

    def test_interrupted_replacement_leaves_a_complete_save(self):
        self.write(1)
        self.server.commit()
        self.write(2)
        with mock.patch.object(Path, "rename", side_effect=OSError), self.assertRaises(OSError):
            self.server.commit()
        self.assertEqual(self.cash(), 2)
        self.write(3)
        self.server.commit()
        self.assertEqual(self.cash(), 3)

    def test_world_that_does_not_load_goes_back_a_day(self):
        def worlds():
            return [(self.server.saves / name).read_bytes() for name in SAVE]
        aged = self.server.app / "checkpoint-old/complete"
        for cash in (1, 2, 3):
            self.write(cash)
            self.server.commit()
        made = aged.stat().st_mtime
        os.utime(self.server.app / "checkpoint/complete", (made + 5, made + 5))
        old = [roster(record(cash=1))] * 2 + [roster(record(cash=3))]
        (self.server.app / "logs").mkdir()
        with mock.patch.object(mapserver.processes, "start", return_value=mock.Mock(pid=1)):
            for expected in ([roster(record(cash=3))] * 3, [roster(record(cash=3))] * 3, old):
                self.server.process = None
                self.server.launch("start")
                self.assertEqual(worlds(), expected)
            with mock.patch.object(self.server, "events", return_value=["travel level " + CORDON, "connected 0"]):
                self.assertTrue(self.server.started())
            self.server.process = None
            self.server.launch("start")
            self.assertEqual(worlds(), [roster(record(cash=3))] * 3)
        os.utime(aged, (made - 2 * 24 * 3600,) * 2)
        self.server.commit()
        self.assertEqual(aged.stat().st_mtime, made + 5)


if __name__ == "__main__":
    unittest.main()

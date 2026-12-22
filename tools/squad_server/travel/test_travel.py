"""Coordinator decisions against fake servers, and the record format."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel import coordinator as module
from travel.coordinator import Coordinator
from travel.host import Departure, Host, Refused
from travel.roster import InvalidProfiles, Profile, compare, gear_mappings, parse_roster
from travel.store import CharacterStore, DestinationFull, StaleOwner


def item(section=b"bandage", count=1, condition=1.0, rounds=0, modes=b"\0\0\0\0", blob=None):
    data = section + b"\0" + struct.pack("<HfH", count, condition, rounds) + bytes(5) + b"\0"
    data += b"\0" if blob is None else b"\1" + struct.pack("<H", len(blob)) + blob
    return data + modes + b"\0"


def record(name=b"Alice", netid=7, items=((40, item()),), health=0.8, cash=500):
    return (name + b"\0" + struct.pack("<Q", netid) + bytes(6) + bytes(2) + b"l01_escape\0" +
            struct.pack("<20xf4xI", health, cash) + bytes(4) + b"\1" + struct.pack("<H", len(items)) +
            b"".join(struct.pack("<I", identity) + data for identity, data in items) +
            bytes(8 + 2 + 2 + 3 + 2 + 2 + 2 + 18))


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
    def test_departure_is_reported_once_and_only_while_valid(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Path(folder)
            host = Host(app, None, "l01_escape", 1)
            status, private = app / "s3-status.txt", app / "s3-exit.txt"
            self.assertIsNone(host.departure())
            private.write_text("Alice 7 100 l02_garbage\n")
            status.write_text("travel requested Alice 100\n")
            self.assertEqual(host.departure(), Departure("Alice", 7, "100", "l02_garbage"))
            self.assertFalse(private.exists())
            self.assertIsNone(host.departure())
            private.write_text("Alice 7 200 l02_garbage\n")
            with status.open("a") as file:
                file.write("travel requested Alice 200\ntravel denied Alice 200\n")
            self.assertIsNone(host.departure())


class FakeHost:
    """The engine's admission gate, reduced to what the coordinator can see."""
    def __init__(self, level, boot, *records):
        self.level, self.boot, self.port = level, boot, 1000 + boot
        self.records = {parse_roster(roster(r)).popitem()[0]: r for r in records}
        self.open = set(self.records)
        self.lines, self.trips, self.log, self.refuse = [], [], [], set()

    def ready(self): pass
    def alive(self): return True
    def save(self): self.log.append("save")
    def events(self): return list(self.lines)
    def departure(self): return self.trips.pop() if self.trips else None
    def roster(self): return roster(*self.records.values())

    def gate(self, operation, nickname, netid, *extra):
        self.log.append(operation)
        if operation in self.refuse:
            raise Refused(operation)
        if operation == "grant":
            self.lines.append(f"travel departed {nickname} 1")
        elif operation == "freeze":
            self.open.discard(nickname)
        elif operation == "open":
            self.open.add(nickname)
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

    def register(self, *_): pass

    def checkpoint(self, boot, profile):
        if self.owners.setdefault(profile.netid, [boot, None])[0] != boot:
            raise StaleOwner()
        self.owners[profile.netid][1] = profile

    def prepare(self, ticket, netid, source, target):
        if self.full:
            raise DestinationFull()
        return self.owners[netid][1]

    def finish(self, ticket, netid, target, accept):
        if accept:
            self.owners[netid][0] = target
        return "accepted" if accept else "cancelled"


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.cordon = FakeHost("l01_escape", 1, record(), record(b"Bob", 8, ((41, item()),)))
        self.garbage = FakeHost("l02_garbage", 2)
        self.store = FakeStore()
        self.coordinator = Coordinator(self.store, 4)
        for host in (self.cordon, self.garbage):
            self.coordinator.attach(host)

    def travel(self, source, level):
        source.trips.append(Departure("Alice", 7, "1", level))
        return self.coordinator.serve(0.01)

    def declined(self, level="l02_garbage"):
        with self.assertRaises(module.WaitTimeout):
            self.travel(self.cordon, level)

    def test_repeated_round_trips(self):
        for _ in range(3):
            self.travel(self.cordon, "l02_garbage")
            self.assertEqual((set(self.cordon.records), set(self.garbage.records)), ({"Bob"}, {"Alice"}))
            # Whatever the owner saved last is what comes back.
            grown = Profile(self.garbage.records["Alice"]).cash + 100
            self.garbage.records["Alice"] = record(cash=grown)
            self.travel(self.garbage, "l01_escape")
            self.assertEqual(set(self.cordon.records), {"Alice", "Bob"})
            self.assertFalse(self.garbage.records)
            self.assertEqual(Profile(self.cordon.records["Alice"]).cash, grown)
        self.assertIn("Alice", self.cordon.open)

    def test_destination_opens_after_both_checkpoints(self):
        self.travel(self.cordon, "l02_garbage")
        self.assertEqual(self.cordon.log, ["grant", "freeze", "save", "drop", "save"])
        self.assertEqual(self.garbage.log, ["expect", "stage", "save", "open"])

    def test_unknown_map_and_full_server_leave_the_player_in_place(self):
        self.declined("l05_bar")
        self.garbage.refuse = {"expect"}
        self.declined()
        self.assertEqual(self.cordon.log, ["deny", "deny"])
        self.assertIn("Alice", self.cordon.open)

    def test_failed_reservation_or_stage_reopens_the_source(self):
        self.store.full = True
        self.declined()
        self.store.full = False
        self.garbage.refuse = {"stage"}
        self.declined()
        self.assertIn("Alice", self.cordon.open)
        self.assertEqual(self.store.owners[7][0], 1)
        self.assertFalse(self.garbage.records)
        self.garbage.refuse = set()
        self.travel(self.cordon, "l02_garbage")

    def test_character_in_two_worlds_stops_everything(self):
        self.travel(self.cordon, "l02_garbage")
        self.cordon.records["Alice"] = record()
        self.cordon.open.add("Alice")
        with self.assertRaises(StaleOwner):
            self.travel(self.cordon, "l02_garbage")
        self.assertNotIn("Alice", self.cordon.open)


if __name__ == "__main__":
    unittest.main()

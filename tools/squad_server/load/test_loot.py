"""Verify that the QA drop still belongs to the right inventory after save."""
import struct
import unittest

from check_profiles import check_loot, InvalidProfiles


def character(name, items):
    head = name + b"\0" + bytes(8 + 6 + 2 + 1 + 32 + 4) + b"\1"
    records = [struct.pack("<I", identity) + section + b"\0" + bytes(20) for identity, section in items]
    return head + struct.pack("<H", len(items)) + b"".join(records) + bytes(8 + 2 + 2 + 3 + 2 + 2 + 2 + 18)


class LootTests(unittest.TestCase):
    def test_split_players_keep_their_own_drops(self):
        data = (struct.pack("<4sII", b"XPRR", 20, 2)
                + character(b"SquadQA2", [(882, b"wpn_test")])
                + character(b"SquadQA1", [(227, b"wpn_test")]))
        a = b"PASS count=2 item=227 owner=37 section=wpn_test\n"
        b = b"PASS count=2 item=882 owner=38 section=wpn_test\n"
        self.assertEqual(check_loot(data, a, second=b)["drops_verified"], 2)
        for first, last in ((a, a), (b, a), (a, b.replace(b"38", b"37")), (a, b.replace(b"=2 ", b"=3 "))):
            with self.assertRaises(InvalidProfiles):
                check_loot(data, first, second=last)

    def test_owner_and_uniqueness(self):
        head = struct.pack("<4sII", b"XPRR", 20, 2)
        item = [(227, b"wpn_test")]
        witness = b"PASS count=2 item=227 owner=37 section=wpn_test\r\n"

        def verify(own, other, evidence=witness):
            data = head + character(b"S3Bot01", other) + character(b"SquadQA1", own)
            return check_loot(data, evidence, bots=1)

        checked = verify(item, [(228, b"wpn_test")])
        self.assertTrue(checked["saved_loot_verified"])
        self.assertEqual(checked["unique_item_ids"], 2)
        for mine, theirs in (([], item), (item, item), (item*2, []), ([(227, b"other")], [])):
            with self.assertRaises(InvalidProfiles):
                verify(mine, theirs)
        for invalid in (witness*2, b"", witness + b"FAIL test", witness.replace(b"count=2", b"count=1")):
            with self.assertRaises(InvalidProfiles):
                verify(item, [], invalid)
        with self.assertRaises(InvalidProfiles):
            verify(item, [(228, b"other"), (228, b"another")])


if __name__ == "__main__":
    unittest.main()

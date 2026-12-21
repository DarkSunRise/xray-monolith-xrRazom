"""Verify that the QA drop still belongs to the right inventory after save."""
import struct
import unittest

from check_profiles import check_loot, InvalidProfiles


def character(name, items):
    head = name + b"\0" + bytes(8 + 6 + 2 + 1 + 32 + 4) + b"\1"
    records = [struct.pack("<I", identity) + section + b"\0" + bytes(20) for identity, section in items]
    return head + struct.pack("<H", len(items)) + b"".join(records) + bytes(8 + 2 + 2 + 3 + 2 + 2 + 2 + 18)


class LootTests(unittest.TestCase):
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

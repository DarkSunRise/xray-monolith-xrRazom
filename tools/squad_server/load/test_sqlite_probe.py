from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import struct
import tempfile
import unittest

from sqlite_probe import main, probe


def fixture(directory, names, trailer=b""):
    # Minimal v20 characters with no gear or Lua fields, in non-sorted order.
    records = [name + b"\0" + bytes(8 + 6 + 2 + 1 + 32 + 4)
               + b"\1" + bytes(2 + 8 + 2 + 2 + 3 + 2 + 2 + 2 + 18) for name in names]
    sidecar = Path(directory) / "fixture.xrr_peers"
    sidecar.write_bytes(struct.pack("<4sII", b"XPRR", 20, len(records)) + b"".join(records) + trailer)
    sidecar.with_suffix(".scop").write_bytes(b"synthetic world")
    sidecar.with_suffix(".scoc").write_bytes(b"synthetic client")
    return sidecar


class ProbeTests(unittest.TestCase):
    def test_roundtrip_and_interrupted_transactions(self):
        with tempfile.TemporaryDirectory() as work:
            path = fixture(work, [b"Z", b"A", b"L"], b"SEAT\x01\x02\x03")
            def contents():
                return {file.name: file.read_bytes() for file in path.parent.iterdir()}
            before = contents()
            result = probe(path.parent)
            self.assertEqual(contents(), before)
            self.assertEqual(result["profiles"], 3)
            self.assertEqual(result["trailer_bytes"], 7)
            self.assertEqual(result["world_hashes_verified"], 2)
            self.assertEqual(result["rollback_checks"], 2)
            self.assertEqual(result["active_generation"], 1)
            self.assertTrue(result["byte_exact"] and result["integrity_ok"])

    def test_interrupted_then_committed_update(self):
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
            fixture(old, [b"Z", b"A"])
            second = fixture(new, [b"A", b"L", b"Z"], b"SEAT\x02\x03\x04")
            second.with_suffix(".scop").write_bytes(b"updated world")
            second.with_suffix(".scoc").write_bytes(b"updated client")
            result = probe(Path(old), Path(new))
            self.assertEqual([g["profiles"] for g in result["generations"]], [2, 3])
            self.assertEqual([g["trailer_bytes"] for g in result["generations"]], [0, 7])
            self.assertEqual(result["profile_rows"], 5)
            self.assertEqual(result["world_hashes_verified"], 4)
            self.assertEqual(result["rollback_checks"], 2)
            self.assertEqual(result["active_generation"], 2)
            self.assertTrue(result["byte_exact"] and result["integrity_ok"])

    def test_reject_invalid_copy_without_reporting_identifiers(self):
        with tempfile.TemporaryDirectory() as work:
            path = fixture(work, [b"Private", b"private"])
            for candidate in (path, path.parent / "missing.xrr_peers"):
                with redirect_stderr(StringIO()) as errors:
                    self.assertEqual(main([str(candidate)]), 1)
                self.assertNotIn("private", errors.getvalue().lower())
                self.assertNotIn(candidate.name, errors.getvalue())
                self.assertNotIn(work, errors.getvalue())


if __name__ == "__main__":
    unittest.main()

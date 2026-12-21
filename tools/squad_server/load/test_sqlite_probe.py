from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from sqlite_probe import main, probe


def fixture(directory, names, trailer=b"", basename="fixture"):
    # Minimal v20 characters with no gear or Lua fields, in non-sorted order.
    records = [name + b"\0" + bytes(8 + 6 + 2 + 1 + 32 + 4)
               + b"\1" + bytes(2 + 8 + 2 + 2 + 3 + 2 + 2 + 2 + 18) for name in names]
    sidecar = Path(directory) / (basename + ".xrr_peers")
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

    def test_restore_latest_triplet_after_rollback(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            old, new, output = root / "old", root / "new", root / "out"
            old.mkdir()
            new.mkdir()
            fixture(old, [b"Z", b"A"])
            second = fixture(new, [b"L", b"Z", b"A"], b"SEAT\x02\x03\x04", "s3_world")
            second.with_suffix(".scop").write_bytes(b"updated world")
            second.with_suffix(".scoc").write_bytes(b"updated client")

            def contents(directory):
                return {f.name: f.read_bytes() for f in directory.iterdir()}

            before = contents(old), contents(new)
            result = probe(old, second, restore_copy=output)
            self.assertEqual(result["restored_generation"], 2)
            self.assertTrue(result["restore_verified"])
            self.assertEqual(contents(output), before[1])
            self.assertEqual((contents(old), contents(new)), before)
            for name in before[1]:
                self.assertFalse((new / name).samefile(output / name))

    def test_restore_single_cli_prints_only_aggregates(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, output = root / "source", root / "PrivateOutput"
            source.mkdir()
            sidecar = fixture(source, [b"PrivateName"], basename="PrivateSlot")
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                status = main([str(sidecar), "--restore-copy", str(output)])
            self.assertEqual(status, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertNotIn("private", out.getvalue().lower())
            self.assertNotIn(work, out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["restored_generation"], 1)
            self.assertEqual((output / sidecar.name).read_bytes(), sidecar.read_bytes())

    def test_refuse_existing_and_nested_destinations(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            old, new, existing = root / "old", root / "new", root / "existing"
            for directory in (old, new, existing):
                directory.mkdir()
            first = fixture(old, [b"A"])
            second = fixture(new, [b"B"])
            sentinel = existing / "keep"
            sentinel.write_bytes(b"keep")
            for target in (old, new, existing, sentinel, old / "output", new / "output",
                           existing / ".." / "old" / "other", root / "missing" / "child"):
                with self.subTest(target=target), redirect_stderr(StringIO()) as err:
                    self.assertEqual(main(["--restore-copy", str(target), str(first), str(new)]), 1)
                    self.assertNotIn(work, err.getvalue())
            self.assertEqual(sentinel.read_bytes(), b"keep")
            self.assertEqual(list(existing.iterdir()), [sentinel])
            self.assertEqual(len(list(first.parent.iterdir())), 3)
            self.assertEqual(len(list(second.parent.iterdir())), 3)
            self.assertFalse((root / "missing").exists())

    def test_restore_rejects_bad_world_digest_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source, output = root / "source", root / "out"
            source.mkdir()
            path = fixture(source, [b"A"])
            with patch("sqlite_probe.shutil.copyfileobj", side_effect=lambda src, dst, size: dst.write(b"bad")):
                with self.assertRaises(ValueError):
                    probe(path, restore_copy=output)
            self.assertFalse(output.exists())
            self.assertEqual(path.with_suffix(".scop").read_bytes(), b"synthetic world")
            self.assertEqual(path.with_suffix(".scoc").read_bytes(), b"synthetic client")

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

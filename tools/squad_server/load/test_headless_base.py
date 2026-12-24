"""Synthetic archives only. No installation or game processes required."""
import io
from pathlib import Path, PureWindowsPath
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from headless_base import AREAS, catalog, extra, overrides, reduce_archive, selection
from headless_media import chunk
from headless_pack import HEADER, MOUNT, index_row, write_archive


def fixture():
    prefix = chunk(666, HEADER)
    start = len(prefix) + 8
    parts, rows = [], []
    for name, payload in ((b"levels\\a\\", b""), (b"levels\\a\\level.geom", b"render"),
                          (b"levels\\a\\level.som", b"hearing"), (b"levels\\a\\level.cform", b"physics"),
                          (b"meshes\\x.ogf", b"model"), (b"sounds\\x.ogg", b"sound")):
        pos = start if payload else 0
        rows.append(index_row(name, len(payload), zlib.crc32(payload), pos))
        if name.endswith(b".ogg"):
            rows.append(index_row(b"sounds\\y.ogg", len(payload), zlib.crc32(payload), pos))
        start += len(payload)
        parts.append(payload)
    return prefix + chunk(0, b"".join(parts)) + chunk(1, b"".join(rows))


class Codec:
    @staticmethod
    def convert(kind, raw):
        return raw[:1]


class BaseTests(unittest.TestCase):
    def test_limit_pruning_to_the_expected_folders(self):
        for name in ("sounds/source.aup3", "levels/test/level.bak", "meshes/rain.dm",
                     "meshes/editor.object", "fomod/ModuleConfig.xml", "sounds/take.mp3"):
            self.assertTrue(extra(PureWindowsPath(name)), name)
        for name in ("sounds/rain.ogg", "levels/test/level.som", "meshes/spine.omf",
                     "meshes/spine.ogf", "levels/test/level.cform", "configs/data.xml",
                     "mods/data.object", "meshes/tracks.anm", "scripts/setup.script"):
            self.assertFalse(extra(PureWindowsPath(name)), name)

    def test_keep_archive_header_when_only_directory_markers_remain(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source", Path(tmp)/"out"
            prefix = chunk(666, HEADER)
            rows = index_row(b"textures\\", 0, 0, 0) + index_row(b"textures\\x.dds", 1, 0, len(prefix)+8)
            src.write_bytes(prefix + chunk(0, b"x") + chunk(1, rows))
            self.assertEqual(reduce_archive(src, dst, Codec(), prune=True)["visual_files"], 1)
            with dst.open("rb") as file:
                self.assertEqual(catalog(file, Codec()), (HEADER, [(b"textures\\", 0, 0, 0, 0)]))

    def test_require_valid_overrides_and_mount_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "db/s3/s3_001.db0"
            path.parent.mkdir(parents=True)
            config = root / "fsgame.ltx"
            prefix = b"$arch_dir$ = false | false | $fs_root$ | db\\\n"
            stock = b"".join(("$arch_dir_" + s + "$ = false | false | $arch_dir$ | " + s + "\\\n").encode()
                             for s in sorted(AREAS))
            tail = b"$game_data$ = true | true | $fs_root$ | gamedata\\\n"
            src = root / "data"
            src.write_bytes(b"mod")
            write_archive(path, [(b"levels\\A\\level.cform", src, 3)])
            for bad in (prefix+MOUNT+stock+tail, prefix+stock+tail, prefix+stock+MOUNT+MOUNT+tail):
                config.write_bytes(bad)
                with self.assertRaises(ValueError):
                    overrides(root)
            config.write_bytes(prefix+stock+MOUNT+tail)
            self.assertEqual(overrides(root), {b"levels\\a\\level.cform"})
            raw = path.read_bytes()
            for bad in (raw[:-1], raw[:-1]+b"!", raw.replace(b"auto_load = true", b"auto_load = nope")):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    overrides(root)

    def test_keep_unshadowed_alias_and_reject_delayed_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source", Path(tmp)/"out"
            src.write_bytes(fixture())
            mask = {b"sounds\\x.ogg", b"levels\\a\\level.cform"}
            totals = reduce_archive(src, dst, Codec(), mask)
            self.assertEqual(totals["shadowed"], 2)
            with dst.open("rb") as f:
                _, rows = catalog(f, Codec())
                names = {r[0] for r in rows}
                self.assertFalse(names & mask)
                self.assertIn(b"levels\\a\\level.som", names)
                self.assertIn(b"sounds\\y.ogg", names)
                f.seek(rows[-1][-1])
                self.assertEqual(f.read(rows[-1][2]), b"s")
            src.write_bytes(fixture().replace(b"auto_load = true", b"auto_load = nope"))
            with self.assertRaises(ValueError):
                reduce_archive(src, Path(tmp)/"delayed", Codec(), mask)

    def test_only_omit_display_inputs(self):
        for ext in (b"som", b"cform", b"lights", b"ai", b"spawn", b"game", b"ltx"):
            self.assertEqual(selection(b"levels\\a\\level."+ext), "copy")
        for ext in (b"hom", b"details", b"wallmarks", b"geom", b"geomx", b"dds", b"ps_static"):
            self.assertEqual(selection(b"levels\\a\\level."+ext), "omit")
        self.assertEqual(selection(b"textures\\ui\\font.ini"), "copy")
        self.assertEqual(selection(b"meshes\\x.OMF"), "copy")
        self.assertEqual(selection(b"meshes\\x.OGF"), ".ogf")
        with self.assertRaises(ValueError):
            selection(b"..\\unrelated")

    def test_rewrite_preserves_order_header_and_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"source", Path(tmp)/"out"
            original = fixture()
            src.write_bytes(original)
            totals = reduce_archive(src, dst, Codec())
            self.assertEqual(src.read_bytes(), original)
            self.assertEqual(totals["visual_files"], 1)
            self.assertEqual(totals["models"], 1)
            self.assertEqual(totals["waves"], 1)
            with dst.open("rb") as file:
                header, rows = catalog(file, Codec())
                self.assertEqual(header, HEADER)
                self.assertEqual(rows[-1][1:], rows[-2][1:])
                for row, expected in zip(rows, (b"", b"hearing", b"physics", b"m", b"s", b"s"), strict=True):
                    _, real, stored, crc, offset = row
                    file.seek(offset)
                    self.assertEqual(file.read(stored), expected)
                    self.assertEqual((real, crc), (len(expected), zlib.crc32(expected)))
            with self.assertRaises(FileExistsError):
                reduce_archive(src, dst, Codec())

    def test_reject_incomplete_or_unrecognized_archives(self):
        data = fixture()
        for bad in (b"", data[:-1], data+b"x", data[:-4]+b"\xff"*4, data.replace(b"$fs_root$", b"$badpath$")):
            with self.assertRaises(ValueError):
                catalog(io.BytesIO(bad), Codec())

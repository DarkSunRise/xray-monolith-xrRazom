"""Synthetic archives only. No installation or game processes required."""
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from headless_base import catalog, reduce_archive, selection
from headless_media import chunk
from headless_pack import HEADER, index_row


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

"""Synthetic OGF containers, optional comparison against the native media helper."""
import os
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from headless_media import Media, chunk, model


def header(kind):
    return chunk(1, bytes([4, kind]) + b"bounds")


class MediaTests(unittest.TestCase):
    def test_only_skin_vertices_change_in_nested_meshes(self):
        def skeleton(value):
            parts = chunk(3, value) + chunk(4, b"indices") + chunk(6, b"slide")
            return header(5) + chunk(2, b"texture") + parts

        def root(value):
            rigid = header(10) + chunk(9, chunk(0, skeleton(value)))
            children = chunk(0, header(0) + chunk(3, b"static")) + chunk(1, rigid)
            return header(3) + chunk(9, children) + chunk(16, b"ik") + chunk(9999, b"other")

        self.assertEqual(model(root(b"original"), lambda _: b"small"), root(b"small"))

    def test_unknown_compressed_and_truncated_sections_remain_unchanged(self):
        skin = header(4) + chunk(3, b"original")
        for raw in (b"", skin[:5], skin[:-1], header(1) + chunk(9, chunk(0, skin)[:-1]),
                    header(1) + chunk(9, chunk(0x80000000, skin)),
                    header(4) + chunk(0x80000003, b"zipped"),
                    header(5) + skin, header(21) + chunk(3, b"other")):
            with self.subTest(raw=raw):
                self.assertEqual(model(raw, lambda _: b"small"), raw)

    @unittest.skipUnless(os.environ.get("S3_MEDIA_HELPER"), "optional local native media helper")
    def test_bone_layouts_match_hit_mesh(self):
        media = Media(Path(os.environ["S3_MEDIA_HELPER"]))
        for links, code in enumerate((1, 2, 4, 5), 1):
            for key in (links, 0x12071980*code):
                original = expected = b""
                for i in (3, 20, 45):
                    ids = bytes(range(i, i+(4 if links == 1 else 2*links)))
                    pos = bytes(range(i+10, i+22))
                    weights = bytes(range(i+23, i+23+(links-1)*4))
                    if links == 1:
                        original += pos + b"x"*44 + ids
                    else:
                        original += ids + pos + b"x"*36 + weights + b"y"*8
                    expected += pos + ids + weights
                original = struct.pack("<II", key, 3) + original
                expected = struct.pack("<II", 0x31483350+links, 3) + expected
                self.assertEqual(media.vertices(original), expected)
                for bad in (original[:-1], original+b"x", original[:4]+b"\xff"*4+original[8:],
                            b"\xff"*4+original[4:]):
                    self.assertEqual(media.vertices(bad), bad)

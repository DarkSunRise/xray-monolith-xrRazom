"""Synthetic files only. Exercise the private VFS packer without a game."""
from pathlib import Path
import json
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import headless_pack as pack
import provision


class PackedMediaTests(unittest.TestCase):
    @patch("headless_pack.time.sleep")
    def test_publish_retries_a_transient_windows_lock_only(self, pause):
        busy = PermissionError()
        busy.winerror = 5
        game, dest = Mock(), Mock()
        dest.exists.return_value = False
        game.rename.side_effect = [busy, dest]
        self.assertIs(pack.publish(game, dest), dest)
        self.assertEqual(game.rename.call_count, 2)
        dest.exists.return_value = True
        game.rename.side_effect = busy
        with self.assertRaises(PermissionError):
            pack.publish(game, dest)
        dest.exists.return_value = False
        game.rename.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            pack.publish(game, dest)
        pause.assert_called_once_with(0.1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_roundtrip_offsets_and_damage(self):
        files = []
        for n in range(3):
            path = self.root / str(n)
            path.write_bytes(bytes([n]) * (3 + n))
            files.append((f"meshes\\file_{n}.ogf".encode(), path))
        first, second = pack.groups(files, budget=8)
        self.assertEqual(list(map(len, (first, second))), [2, 1])
        archive = self.root / "sample.db0"
        pack.write_archive(archive, first)
        pack.verify(archive, first)
        with archive.open("r+b") as output:
            output.seek(-1, 2)
            output.write(b"X")
        with self.assertRaises(ValueError):
            pack.verify(archive, first)
        with self.assertRaises(FileExistsError):
            pack.write_archive(archive, first)

    def test_refuse_to_mix_existing_and_new_media_layouts(self):
        source, root = self.root / "source", self.root / "qa"
        source.mkdir()
        game = root / "maps/cordon"
        game.mkdir(parents=True)
        (root / "world.json").write_text(json.dumps(dict(port=28000, maps=[dict(level="cordon")])))
        (game / "s3-headless-only.txt").touch()
        (source / "s3-packed-source.txt").touch()
        with self.assertRaisesRegex(SystemExit, "loose and packed"):
            provision.prepare_world(source, root, None, 0, headless_only=True)
        (source / "s3-packed-source.txt").unlink()
        (game / "db/s3").mkdir(parents=True)
        (game / "db/s3/s3_001.db0").touch()
        with self.assertRaisesRegex(SystemExit, "loose and packed"):
            provision.prepare_world(source, root, None, 0, headless_only=True)

    def test_donor_preserves_data_and_never_takes_profiles(self):
        source, dest = self.root / "source", self.root / "private"
        files = {"appdata/user.ltx": b"test", "appdata/logs/private.log": b"private",
                 "bin/GameNetworkingSockets.dll": b"network", "bin/soft_oal.dll": b"unused",
                 "db/files.db0": b"shared", "gamedata/scripts/zcc_casual_coop.script": b"game",
                 "gamedata/meshes/x.OGF": b"geometry", "gamedata/sounds/y.ogg": b"source",
                 "gamedata/textures/z.dds": b"skip", "gamedata/configs/example.xml": b"xml",
                 "fsgame.ltx": b"$fs_root$ = root\r\n$game_data$ = path\r\n"}
        for name, value in files.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value)
        pack.build(source, dest)
        for name in ("appdata/logs/private.log", "bin/soft_oal.dll", "gamedata/meshes/x.OGF",
                     "gamedata/sounds/y.ogg", "gamedata/textures/z.dds"):
            self.assertFalse((dest / name).exists())
        self.assertTrue((source / "db/files.db0").samefile(dest / "db/files.db0"))
        self.assertEqual((dest / "gamedata/configs/example.xml").read_bytes(), b"xml")
        self.assertTrue((dest / "s3-packed-source.txt").is_file())
        self.assertEqual((dest / "fsgame.ltx").read_bytes(),
                         b"$fs_root$ = root\r\n" + pack.MOUNT + b"$game_data$ = path\r\n")
        # Follow the same offsets as LoadArchive without using the writer.
        data = (dest / "db/s3/s3_001.db0").read_bytes()
        header_id, size = struct.unpack_from("<II", data)
        self.assertEqual(header_id, 666)
        header = data[8:8+size].decode("ascii").splitlines()
        self.assertIn("level_name = s3_media", header)
        self.assertIn("level_ver = 1.0", header)
        self.assertIn("auto_load = true", header)
        self.assertIn("entry_point = $fs_root$\\gamedata\\", header)
        kind, length = struct.unpack_from("<II", data, size + 8)
        self.assertEqual(kind, 1)
        pos, end, seen = size + 16, size + 16 + length, set()
        while pos < end:
            n, real, stored, _ = struct.unpack_from("<HIII", data, pos)
            name = data[pos+14:pos+n-2].decode("ascii").replace("\\", "/")
            offset, = struct.unpack_from("<I", data, pos + n - 2)
            self.assertEqual(real, stored)
            self.assertEqual(data[offset:offset+real], files["gamedata/" + name])
            seen.add(name)
            pos += n + 2
        self.assertEqual(seen, {"meshes/x.OGF", "sounds/y.ogg"})
        with self.assertRaises(ValueError):
            pack.build(source, dest)
        with self.assertRaises(ValueError):
            pack.build(source, source / "inside")
        for name, value in files.items():
            self.assertEqual((source / name).read_bytes(), value)

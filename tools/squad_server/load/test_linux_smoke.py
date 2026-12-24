"""Check Docker inputs with fake directories. Never start Docker or a game."""
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test"))
from linux import run


class LinuxSmokeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "new"
        self.config = dict(database="isolated-qa", server_flags=["-s3_loopback"],
                           maps=[dict(level=run.CORDON)], port=28790)

    def launch(self, **kw):
        (self.root / "world.json").write_text(json.dumps(self.config))
        with patch.object(run.subprocess, "call", return_value=0) as docker:
            self.assertEqual(run.run(self.root, self.out, **kw), 0)
        return docker.call_args.args[0]

    def test_refuse_real_or_active_world(self):
        self.config["database"] = "production"
        with self.assertRaises(ValueError):
            self.launch()
        self.config["database"] = "isolated-qa"
        (self.root / "live.json").touch()
        with self.assertRaises(ValueError):
            self.launch()
        self.assertFalse(self.out.exists())

    def fixture(self):
        for role, name in (("peer1", "peer1"), ("server", "maps/" + run.CORDON)):
            game = self.root / name
            for sub in ("bin", "db", "gamedata", "appdata"):
                (game / sub).mkdir(parents=True)
            (game / "fsgame.ltx").touch()
            (game / "appdata/user.ltx").touch()
            (game / "appdata/xrrazom_lan_id.bin").touch()
            (game / "s3-instance.txt").write_text(role + "\nonline\n")
        saves = self.root / "pristine" / run.CORDON
        saves.mkdir(parents=True)
        for ext in ("scoc", "scop", "xrr_peers"):
            (saves / f"s3_world.{ext}").touch()

    def test_only_output_is_writable(self):
        self.fixture()
        cmd = self.launch()
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        mounts = [arg for arg in cmd if arg.startswith("type=bind,")]
        self.assertEqual([m.split("target=")[1] for m in mounts if not m.endswith(",readonly")], ["/out"])
        self.assertNotIn("xrr_peers", str(cmd))
        self.assertNotIn("lan_id", str(cmd))
        self.assertNotIn("xvfb-run", cmd)
        with self.assertRaises(FileExistsError):
            self.launch()

    def test_runtime_is_limited_to_four_readonly_files(self):
        self.fixture()
        for name in (*run.RUNTIME, "unrelated"):
            (self.root / (name + ".dll")).touch()
        cmd = self.launch(runtime=self.root)
        mounts = [arg for arg in cmd if "target=/qa/crt/" in arg]
        self.assertEqual(len(mounts), 4)
        self.assertTrue(all(arg.endswith(",readonly") for arg in mounts))
        self.assertNotIn("unrelated", str(cmd))

    def test_round_trip_has_two_pristine_pairs_and_an_isolated_database(self):
        self.fixture()
        with self.assertRaises(ValueError):
            self.launch(round_trip=True)
        self.config["maps"].append(dict(level=run.BAR))
        for section in ("maps", "pristine"):
            shutil.copytree(self.root / section / run.CORDON, self.root / section / run.BAR)
        cmd = self.launch(round_trip=True, restart=True)
        self.assertIn(run.TRAVEL_IMAGE, cmd)
        self.assertIn("--round-trip", cmd)
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        mounts = [arg for arg in cmd if arg.startswith("type=bind,")]
        self.assertEqual([m.split("target=")[1] for m in mounts if not m.endswith(",readonly")], ["/out"])
        self.assertEqual(len([s for s in mounts if s.endswith((".scoc,readonly", ".scop,readonly"))]), 4)
        self.assertTrue(any("target=/qa/travel/schema.sql," in s for s in mounts))
        self.assertTrue(any("target=/qa/travel/migrations/" in s for s in mounts))
        for omitted in ("xrr_peers", "lan_id", "world.json", "docker.sock", self.config["database"]):
            self.assertNotIn(omitted, str(cmd))

    def test_stricter_memory_limit_includes_swap(self):
        self.fixture()
        for value in (0, -1, 12289):
            with self.assertRaises(ValueError):
                self.launch(limit_mib=value)
        cmd = self.launch(limit_mib=4096)
        self.assertEqual(cmd[cmd.index("--memory") + 1], "4096m")
        self.assertEqual(cmd[cmd.index("--memory-swap") + 1], "4096m")

    def test_packed_staging_compares_identical_paths_byte_for_byte(self):
        games = []
        for role, content in (("server", b"host"), ("bar", b"host"), ("peer1", b"peer")):
            game = self.root / role
            folder = game / "gamedata/configs"
            folder.mkdir(parents=True)
            (folder / "common.ltx").write_bytes(b"identical")
            (folder / "role.ltx").write_bytes(content)
            games.append((role, game))
        stream = io.BytesIO()
        run.stream_data(stream, games, direct=run.BULK)
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            self.assertTrue(archive.getmember("server/configs/common.ltx").isfile())
            self.assertEqual(archive.getmember("peer1/configs/common.ltx").linkname, "server/configs/common.ltx")
            self.assertEqual(archive.getmember("bar/configs/role.ltx").linkname, "server/configs/role.ltx")
            self.assertTrue(archive.getmember("peer1/configs/role.ltx").isfile())
            self.assertEqual(archive.extractfile("peer1/configs/role.ltx").read(), b"peer")

    def test_stage_only_compact_assets_and_deduplicate_hard_links(self):
        self.fixture()
        with self.assertRaises(ValueError):
            self.launch(local_data=True)
        self.assertFalse(self.out.exists())
        games = (("server", self.root / "maps" / run.CORDON), ("peer1", self.root / "peer1"))
        first, second = [game / "gamedata" / "test.ogf" for _, game in games]
        first.write_bytes(b"fixture")
        os.link(first, second)
        stream = io.BytesIO()
        run.stream_data(stream, games)
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            self.assertEqual(archive.getnames(), ["server/test.ogf", "peer1/test.ogf"])
            self.assertEqual(archive.getmember("peer1/test.ogf").linkname, "server/test.ogf")
            self.assertEqual(archive.extractfile("peer1/test.ogf").read(), b"fixture")

    def test_staged_archives_are_transferred_once_and_not_mounted(self):
        self.fixture()
        games = [self.root / "maps" / run.CORDON, self.root / "peer1"]
        (self.root / "world.json").write_text(json.dumps(self.config))
        with self.assertRaises(ValueError):
            run.run(self.root, self.out, local_data=True, stage_archives=True)
        for game in games:
            (game / "s3-headless-only.txt").touch()
            (game / "s3-media.txt").write_text("S3 v1 models and waves\n")
            (game / "db/s3").mkdir()
            (game / "gamedata/db").mkdir()
            (game / "gamedata/db/other").write_bytes(b"loose")
        src, dst = [g / "db/s3/s3_001.db0" for g in games]
        src.write_bytes(b"archive")
        os.link(src, dst)
        with self.assertRaises(ValueError):
            run.run(self.root, self.out, local_data=True, stage_archives=True, limit_mib=4096)
        with patch.object(run.subprocess, "Popen") as docker, patch.object(run, "stream_data") as stage:
            docker.return_value.__enter__.return_value.wait.return_value = 0
            self.assertEqual(run.run(self.root, self.out, local_data=True, stage_archives=True), 0)
        cmd = docker.call_args.args[0]
        self.assertIn("--stage-archives", cmd)
        self.assertEqual(cmd[cmd.index("--memory") + 1], "36g")
        self.assertFalse(any(s.endswith(("/db,readonly", "/gamedata,readonly")) for s in cmd))
        stream = io.BytesIO()
        run.stream_data(stream, *stage.call_args.args[1:])
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            self.assertEqual(archive.getmember("peer1/db/s3/s3_001.db0").linkname, "server/db/s3/s3_001.db0")
            self.assertEqual(archive.extractfile("peer1/gamedata/db/other").read(), b"loose")
            self.assertEqual(archive.extractfile("peer1/db/s3/s3_001.db0").read(), b"archive")

    def test_packed_media_stay_readonly_outside_the_small_tmpfs(self):
        self.fixture()
        for game in (self.root / "peer1", self.root / "maps" / run.CORDON):
            (game / "s3-headless-only.txt").touch()
            (game / "db/s3").mkdir()
            (game / "db/s3/s3_001.db0").touch()
            (game / "gamedata/spawns").mkdir()
            (game / "gamedata/spawns/all.spawn").touch()
            (game / "gamedata/scripts").mkdir()
            (game / "gamedata/scripts/test.script").touch()
        (self.root / "world.json").write_text(json.dumps(self.config))
        with patch.object(run.subprocess, "Popen") as docker, patch.object(run, "stream_data") as stage:
            docker.return_value.__enter__.return_value.wait.return_value = 0
            self.assertEqual(run.run(self.root, self.out, local_data=True, restart=True), 0)
        cmd = docker.call_args.args[0]
        self.assertIn("--restart", cmd)
        self.assertEqual(cmd[cmd.index("--memory") + 1], "12g")
        self.assertIn("size=3g", cmd[cmd.index("--tmpfs") + 1])
        self.assertEqual(stage.call_args.args[2], 2)
        self.assertEqual(len([s for s in cmd if s.endswith("/direct/spawns,readonly")]), 2)
        self.assertEqual(len([s for s in cmd if s.endswith("/db,readonly")]), 2)
        self.assertFalse(any(s.endswith("/gamedata,readonly") for s in cmd))
        stream = io.BytesIO()
        run.stream_data(stream, *stage.call_args.args[1:])
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            self.assertIn("server/scripts/test.script", archive.getnames())
            self.assertNotIn("peer1/spawns/all.spawn", archive.getnames())

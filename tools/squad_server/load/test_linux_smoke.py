"""Check Docker inputs with fake directories. Never start Docker or a game."""
import io
import json
import os
from pathlib import Path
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

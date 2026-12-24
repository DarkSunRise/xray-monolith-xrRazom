"""Synthetic installation paths. No game required."""
import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from headless_assets import keep, needs_graphics
from headless_size import measure


class HeadlessFiles(unittest.TestCase):
    def test_sizes_count_a_shared_file_once_and_exclude_existing_donor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            donor = root / "donor"
            donor.write_bytes(b"three")
            for role in ("maps/l01_escape", "maps/l05_bar", "peer1"):
                for name in ("bin", "db", "gamedata"):
                    (root / role / name).mkdir(parents=True)
                os.link(donor, root / role / "db/base.db0")
                (root / role / "bin/S3Load.exe").write_bytes(b"excluded load tool")
                (root / role / "gamedata/local.ltx").write_bytes(b"ab")
            total = measure(root)["three_roles"]
            self.assertEqual(total["files"], 6)
            self.assertEqual(total["logical_bytes"], 21)
            self.assertEqual(total["distinct_bytes"], 11)
            self.assertEqual(total["exclusive_bytes"], 6)

    def test_compare_with_renderer_only_on_complete_copies(self):
        for flag in ("-s3_stock_loading", "-s3_render_precache", "-s3_stage_0", "-s3_stage_5"):
            self.assertTrue(needs_graphics(["-s3_loopback", flag]))
        self.assertFalse(needs_graphics(["-s3_stage_6", "-s3_profile"]))

    def test_keep_gameplay_data(self):
        for path in ("gamedata/levels/one/level", "gamedata/levels/one/level.cform",
                     "gamedata/levels/one/level.som", "gamedata/textures/ui/font.INI",
                     "gamedata/textures/shared.ltx", "db/textures/textures_ui.db0",
                     "gamedata/meshes/actor.ogf", "gamedata/meshes/actor.omf",
                     "gamedata/sounds/step.ogg", "gamedata/configs/ui/textures_descr/icons.xml",
                     "db/levels/one.db0", "db/sounds/sounds.db0", "bin/GameNetworkingSockets.dll"):
            self.assertTrue(keep(PureWindowsPath(path)), path)

    def test_leave_visuals_out(self):
        for path in ("GAMEDATA/LEVELS/One/level.GeomX", "gamedata/levels/one/level.geom",
                     "gamedata/textures/ui/one.dds", "gamedata/textures/two.THM",
                     "gamedata/shaders/one.h", "db/textures/textures_sky.db0",
                     "bin/sl.interposer.dll", "bin/NVNGX_dlss.dll", "bin/discord_game_sdk.dll",
                     "bin/steam_api64.dll", "bin/soft_oal.dll", "bin/icuuc65.dll",
                     "gamedata/levels/one/level.snd_static"):
            self.assertFalse(keep(PureWindowsPath(path)), path)

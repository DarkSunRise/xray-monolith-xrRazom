"""Synthetic log checks. No database or game."""
from datetime import datetime
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test"))
from load_profile import Samples, client, server, summary
from run_crowd import ticks
from headless_results import BAR, CORDON, FIELDS, MEMORY, TRAVEL, summarize, verified_trial, visit_series


class HeadlessTests(unittest.TestCase):
    def test_summary_excludes_private_data_and_keeps_each_run(self):
        def trial(value):
            return {level: {role: dict.fromkeys(names, value) | {"identity": "private"}
                            for role, names in roles.items()} for level, roles in FIELDS.items()}
        result = summarize([trial(value) for value in (7, 5, 6)])
        self.assertNotIn("identity", str(result))
        self.assertEqual(result[BAR]["server"]["starting_to_running_s"], dict(median=6, runs=[7, 5, 6]))
        self.assertNotIn("launch_to_answer_s", result[BAR]["client"])
        self.assertIn("launch_to_answer_s", result[CORDON]["client"])
        with self.assertRaises(ValueError):
            summarize([trial(float("nan"))])
        with self.assertRaises(KeyError):
            summarize([{CORDON: trial(1)[CORDON]}])

    def test_visits_keep_route_order_and_only_process_numbers(self):
        rows = [dict(level=level, server=dict.fromkeys(MEMORY, n),
                     client=dict.fromkeys(MEMORY + TRAVEL, n) | {"identity": "private"})
                for n, level in enumerate((BAR, CORDON) * 2, 1)]
        result = visit_series(rows)
        self.assertNotIn("identity", str(result))
        self.assertEqual(result[BAR]["server"]["private_mib"], [1, 3])
        self.assertEqual(result[CORDON]["client"]["request_to_answer_s"], [2, 4])
        for invalid in ([], rows[:3], list(reversed(rows))):
            with self.assertRaises(ValueError):
                visit_series(invalid)
        for invalid in (float("inf"), True, -2, "private"):
            rows[2]["client"]["working_mib"] = invalid
            with self.assertRaises(ValueError):
                visit_series(rows)

    def test_reject_mixed_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (CORDON, BAR, "peer1-until-8"):
                (root / (name + ".log")).write_text("[s3headless] stage=3 CPU models\n"
                                                    "[s3headless] no render window\n")
            (root / "result.json").write_text("{}")
            self.assertEqual(verified_trial(root, 3), {})
            (root / "peer1-until-8.log").write_text("[s3headless] stage=2 CPU models\n")
            with self.assertRaises(ValueError):
                verified_trial(root, 3)

    def test_require_null_renderer_hearing_and_empty_draw_resources(self):
        data = ("[s3headless] stage=6 CPU models\n[s3headless] no render window\n"
                "[s3headless] sound events only\n[s3headless] NPC hearing callback delivered\n"
                "[s3headless] UI logic only\n[s3headless] NullRenderer\n")
        data += "[s3server] render world_ticks=1 paused_ticks=0 submitted=0 paused=0 visible=0\n"
        counters = ("textures", "rtargets", "vs", "ps", "dcl", "v_shaders")
        data += "".join(f"RM_Dump: {key} : 0\n" for key in counters)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (CORDON, BAR, "peer1-until-8"):
                (root / (name + ".log")).write_text(data)
            (root / "result.json").write_text("{}")
            self.assertEqual(verified_trial(root, 6), {})
            for bad in (data.replace("NPC hearing", ""), data.replace("v_shaders", "unknown"),
                        data.replace("world_ticks=1", "world_ticks=0"), data.replace("visible=0", "visible=1"),
                        data.replace("submitted=0", "submitted=1") + data,
                        "RM_Dump: textures : 2\n" + data, data + "-s3_stage_0", data + "OpenAL: enumerate"):
                (root / (BAR + ".log")).write_text(bad)
                with self.assertRaises(ValueError):
                    verified_trial(root, 6)


class PerformanceTests(unittest.TestCase):
    def test_only_complete_crossings(self):
        samples = Samples()
        client(["[23:59:54.001] [s3travel] requested", "[23:59:55.001] [s3travel] denied",
                "[23:59:56.001] [s3travel] requested", "[23:59:57.001] [s3travel] approved",
                "[23:59:58.001] [s3travel] connect port=1", "[23:59:59.001] [xrRazom][phase] entry Idle -> Booting/Fresh",
                "[00:00:02.001] ClientReady sent:",
                "[00:00:04.001] -> Live (world ready)", "[00:00:04.251] S3_TRAVEL map=one",
                "[00:00:04.501] S3_TRAVEL map=one", "[00:00:09.001] [s3travel] requested"], samples)
        self.assertEqual(samples.data["client"]["request_to_answer"], [8.25])
        self.assertEqual(samples.data["client"]["live_to_answer"], [0.25])
        self.assertEqual(samples.data["client"]["connect_to_boot"], [1])
        self.assertEqual(samples.data["client"]["boot_to_spawn"], [3])
        self.assertEqual(samples.incomplete, 1)

    def test_server_phases(self):
        samples = Samples()
        server(["* [01:00:00.001] [x-ray]: Starting Main Loop", "[01:00:02.001] [s3server] loading s3_world",
                "[01:00:03.001] [x-ray]: Prefetching Data", "[01:00:03.002] [s3load] unlocal_us=500 script=task",
                "[01:00:03.301] [x-ray]: Prefetched Data", "[01:00:04.001] phase time: 1000 ms",
                "[01:00:05.001] [s3server] ready", "[01:00:05.002] [s3server] ready",
                "[01:00:06.001] [s3load] phase=precache wall_us=1500000 cpu_us=900000"], samples)
        self.assertEqual(samples.data["server"]["precache_wall"], [1.5])
        self.assertEqual(samples.data["server"]["prefetch"], [0.3])
        self.assertEqual(samples.data["server"]["load_to_ready"], [3])
        self.assertEqual(samples.report()["top_unlocalizer_ms_total"], {"server/task": 0.5})

    def test_cpu_is_not_wall_time(self):
        samples = Samples()
        server(["[12:00:00.001] [s3load] phase=materials wall_us=250000 cpu_us=400000"], samples)
        self.assertEqual(samples.data["server"], {"materials_wall": [0.25], "materials_cpu": [0.4]})

    def test_lua_vm_totals_and_peak(self):
        samples = Samples()
        client(["[01:00:00.001] [s3load] lua_hits=0 misses=12 hit_us=0 miss_us=100 cached_bytes=12500",
                "[01:00:01.001] [s3load] lua_hits=9 misses=3 hit_us=20 miss_us=30 cached_bytes=12000"], samples)
        self.assertEqual(samples.report()["finished_lua_vms"]["client"],
                         dict(hits=9, misses=15, hit_us=20, miss_us=130, peak_bytes=12500))

    def test_old_log_in_a_restarted_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "world.log").write_text("2025-01-01 01:00:01 foo QA preload\n"
                                            "2025-01-01 01:00:01 foo starting\n2025-01-01 01:00:08 foo running\n")
            old = root / "maps/foo/appdata/logs-old/old.log"
            old.parent.mkdir(parents=True)
            old.write_text("[01:00:01.100] [s3server] loading old\n[01:00:04.000] [s3server] ready")
            os.utime(old, (10, 10))
            samples = Samples()
            samples.read(root)
            self.assertEqual(samples.hints, 1)
            self.assertEqual(samples.data["server"], {"process_to_running": [7]})

    def test_full_hold_across_midnight(self):
        lines = ["[23:59:45.000] render world_ticks=105", "[23:59:59.000] render world_ticks=200",
                 # 25 ms from the start boundary, then 9 ms work before logging.
                 "[23:59:59.034] [s3bench] samples 80000/60000 25000/9000",
                 "[00:00:09.000] render world_ticks=600", "[00:00:10.000] [s3bench] samples 25000/3000"]
        report = ticks(lines, datetime(2026, 1, 1, 23, 59, 59), datetime(2026, 1, 2, 0, 0, 10))
        self.assertEqual(report["ticks_per_second"], 40)
        self.assertEqual(report["work_ms"], summary([9, 3]))
        self.assertEqual(report["interval_ms"]["p99"], 25)

    def test_no_samples_is_not_a_pass(self):
        with self.assertRaises(RuntimeError):
            ticks([], datetime.now(), datetime.now())

    def test_slow_intervals_overlap_confirmed_saves(self):
        lines = ["[11:59:59.950] [s3server] saving s3_world", "[12:00:00.000] render world_ticks=100",
                 "[12:00:00.045] [s3server] saved s3_world",
                 "[12:00:00.400] [s3bench] samples 200000/3000 100000/9000 120000/180000",
                 "[12:00:00.500] [s3server] saving s3_world",
                 "[12:00:00.620] [s3bench] samples 100000/2000 25000/8000",
                 "[12:00:10.000] render world_ticks=500"]
        report = ticks(lines, datetime(2026, 1, 1, 12), datetime(2026, 1, 1, 12, 0, 10))
        self.assertEqual(report["interval_ms"]["n"], 4)
        self.assertEqual(report["intervals_ge_100_ms"], 3)
        self.assertEqual(report["slow_intervals_overlapping_saves"], 1)
        self.assertEqual(report["save_peak_interval_ms"], {"n": 0})

    def test_one_peak_per_complete_save(self):
        lines = ["[12:00:00.000] render world_ticks=100",
                 "[12:00:00.030] [s3server] saving s3_world",
                 "[12:00:00.170] [s3bench] samples 25000/9000 120000/25000",
                 "[12:00:00.190] [s3server] saved s3_world",
                 "[12:00:00.215] [s3server] saving s3_world",
                 "[12:00:00.235] [s3server] saved s3_world",
                 "[12:00:00.250] [s3server] saving s3_world",
                 "[12:00:00.280] [s3bench] samples 70000/9000 25000/8000 30000/10000",
                 "[12:00:00.340] [s3server] saved s3_world",
                 "[12:00:10.000] render world_ticks=500"]
        peaks = [45]
        report = ticks(lines, datetime(2026, 1, 1, 12), datetime(2026, 1, 1, 12, 0, 10), peaks)
        self.assertEqual(report["save_peak_interval_ms"], summary([120, 25]))
        self.assertEqual(peaks, [45, 120, 25])

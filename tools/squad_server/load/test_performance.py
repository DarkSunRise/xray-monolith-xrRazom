"""Synthetic log checks. No database or game."""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test"))
from headless_profile import destinations, startup
from load_profile import Samples, client, server, summary
from run_crowd import ticks
from headless_results import (BAR, CORDON, FIELDS, MEMORY, TRAVEL, cform_reports, compare_data, face_report, module_counts,
                              linux_level_loads, motion_report, summarize, unload_reports, verified_linux, verified_trial,
                              verify_backend, verify_log, visit_series, wine_driver_counts, wine_media_modules)


class HeadlessTests(unittest.TestCase):
    def test_require_one_sweep_between_each_pair_of_loaded_levels(self):
        joined = b"[s3headless] shared_blocks_bytes=64000\n"
        freed = b"[s3headless] unloaded_shared_bytes=24000 sweep_us=57\n"
        trip = joined + freed + joined
        self.assertEqual(unload_reports(trip, 1), [{"unloaded_shared_bytes": 24000, "sweep_us": 57}])
        self.assertEqual(unload_reports(trip + freed, 1), unload_reports(trip, 1))
        self.assertEqual(unload_reports(joined * 2, 1, sweep=False), [])
        with self.assertRaises(ValueError):
            unload_reports(trip, 1, sweep=False)
        for bad in (b"", joined * 2, freed + joined * 2, joined + freed * 2 + joined, trip * 2,
                    trip.replace(b"24000", b"0")):
            with self.assertRaises(ValueError):
                unload_reports(bad, 1)

    def test_require_complete_static_tree_on_every_visit(self):
        complete = b"[s3headless] cform faces=51 nodes=50 direct=1 build_us=298 verified=50\n"
        timed = complete.replace(b"verified=50", b"verified=0")
        control = timed.replace(b"direct=1", b"direct=0")
        self.assertEqual(len(cform_reports(complete * 3, 3, verify=True)), 3)
        self.assertEqual(cform_reports(timed, 1)[0]["verified"], 0)
        self.assertEqual(cform_reports(control, 1, direct=False)[0]["faces"], 51)
        for bad in (timed, control, b"", complete * 2, complete.replace(b"51", b"50"),
                    complete.replace(b"verified=50", b"verified=49"), complete.replace(b"298", b"0")):
            with self.assertRaises(ValueError):
                cform_reports(bad, 1, verify=True)

    def test_destination_start_sections_in_config_order(self):
        maps = [{"level": CORDON, "start": "camp"}, {"level": "l11_pripyat", "start": "center"},
                {"level": "pripyat", "start": "port"}]
        lab = Mock()
        lab.lua.return_value = "1.5,2,-3|4,5,6"
        self.assertEqual(destinations(lab, maps), [("l11_pripyat", (1.5, 2, -3)), ("pripyat", (4, 5, 6))])
        self.assertIn("{'center','port'}", lab.lua.call_args.args[0])
        for bad in ("1,2,3", "1,2,3|inf,1,1", "1,2|4,5,6"):
            lab.lua.return_value = bad
            with self.assertRaises(RuntimeError):
                destinations(lab, maps)

    def test_do_not_time_pripyat_from_the_earlier_l11_pripyat(self):
        lab = Mock()
        lab.lines.side_effect = [["01 l11_pripyat running"], ["01 l11_pripyat running", "02 pripyat running"]]
        with patch("headless_profile.time.sleep"):
            startup(lab, "pripyat")
        lab.said.assert_called_once_with(" pripyat starting", timeout=100)
        self.assertEqual(lab.lines.call_count, 2)

    def test_empty_underground_still_needs_backend_checks(self):
        quiet = self.null_log().replace("NPC hearing", "").encode()
        verify_backend(quiet, 6, "underground")
        with self.assertRaises(ValueError):
            verify_backend(quiet.replace(b"submitted=0", b"submitted=1"), 6, "underground")
        with self.assertRaises(ValueError):
            verify_log(quiet, 6, CORDON)

    def test_check_both_wine_and_unix_graphics_libraries(self):
        names = ["WINED3D.dll", "LIBGL.so.1", "libGL.so.1", "libvulkan.so.1.3", "libopenal.so",
                 "nvngx_dlss.dll (deleted)", "kernel32.dll", "libglib-2.0.so", "gl.dll.config"]
        self.assertEqual(wine_media_modules(["00-01 r--p /temp/" + n for n in names] + ["[heap]"]),
                         ["libgl.so.1", "libopenal.so", "libvulkan.so.1.3", "nvngx_dlss.dll", "wined3d.dll"])

    def test_wine_driver_counts_do_not_imply_a_graphics_device(self):
        names = ["winex11.drv", "WINEX11.DRV", "libX11.so.6.4.0", "libwayland-client.so.0",
                 "winealsa.drv", "libasound.so.2 (deleted)", "win32u.dll", "winepulse.drv.config"]
        rows = ["00-01 r--p /temp/" + n for n in names]
        self.assertEqual(wine_driver_counts(rows),
                         dict(display_drivers=1, display_libraries=2, audio_drivers=1, audio_libraries=1))
        self.assertEqual(wine_media_modules(rows), [])

    def test_require_complete_motion_verification(self):
        partial = b"[s3headless] clips=5 decoded=1 indexed_bytes=100 decoded_bytes=20 verified_tracks=0\n"
        full = b"[s3headless] clips=6 decoded=6 indexed_bytes=120 decoded_bytes=120 verified_tracks=12\n"
        self.assertEqual(motion_report(partial)["decoded"], 1)
        self.assertEqual(motion_report(partial + full, True)["verified_tracks"], 12)
        for bad in (b"", partial, full.replace(b"tracks=12", b"tracks=0"), full.replace(b"decoded=6", b"decoded=7")):
            with self.assertRaises(ValueError):
                motion_report(bad, True)

    def test_require_all_collision_triangles(self):
        row = b"[s3headless] progressive_indices=18 collision_indices=12 verified_triangles=4\n"
        partial = row.replace(b"triangles=4", b"triangles=1")
        self.assertEqual(face_report(partial + row, True)["verified_triangles"], 4)
        self.assertEqual(face_report(partial)["collision_indices"], 12)
        for bad in (b"", partial, row.replace(b"=12", b"=0"), row.replace(b"=18", b"=9")):
            with self.assertRaises(ValueError):
                face_report(bad, True)

    def test_invalid_map_mode_rejected_before_lab_reset(self):
        from run_online import OnlineLab
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / "maps" / CORDON
            game.mkdir(parents=True)
            (game / "s3-headless-only.txt").touch()
            (root / "world.json").write_text(json.dumps({"database": "world-qa", "maps": [{"level": CORDON}],
                                                        "server_flags": ["-s3_loopback", "-s3_render_precache"]}))
            (root / "sync").mkdir()
            marker = root / "sync/marker"
            marker.touch()
            with self.assertRaisesRegex(ValueError, "complete installation"):
                OnlineLab(root)
            self.assertTrue(marker.exists())

    def test_only_complete_installations_can_draw(self):
        from run_online import check_client_mode
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "peer2").mkdir()
            check_client_mode(root, True)
            (root / "peer2/s3-headless-only.txt").touch()
            check_client_mode(root, False)
            with self.assertRaises(SystemExit):
                check_client_mode(root, True)

    def test_validate_both_alternate_qa_worlds_before_reset(self):
        from checks import validate_labs
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worlds = ["lab-online", "lab-full"]

            def write(name, database, flags):
                (root / name).mkdir(exist_ok=True)
                config = dict(database=database, server_flags=flags)
                (root / name / "world.json").write_text(json.dumps(config), encoding="utf-8")

            local = ["-s3_loopback"]
            write(worlds[0], "first-qa", local)
            for database, flags in (("live", local), ("first-qa", local), ("second-qa", [])):
                write(worlds[1], database, flags)
                with self.assertRaises(ValueError):
                    validate_labs(root, worlds)
            write(worlds[1], "second-qa", local)
            validate_labs(root, worlds)

    def test_compare_common_media_without_exporting_filenames_or_checksums(self):
        first = (b"[s3media] sound=abc channels=1 bytes=25 type=2 timing_volume_distances=ff77\r\n"
                 b"[s3media] geometry=cafe links=2 count=10\n")
        extra = first.replace(b"abc", b"def").replace(b"cafe", b"1234")
        report = compare_data(first, first + extra)
        self.assertEqual(report["sounds_matched"], 1)
        self.assertEqual(report["shapes_after"], 2)
        self.assertNotIn("cafe", str(report))
        for wrong in (b"", extra, first.replace(b"ff77", b"ffff"), first.replace(b"type=2", b"type=0")):
            with self.assertRaises(ValueError):
                compare_data(first, wrong)

    def test_module_report_only_counts_known_groups(self):
        counts = module_counts(["D3D11.DLL", "d3d11.dll", "dxgi.dll", "soft_oal.dll", "steam_api64.dll",
                                "dinput8.dll", "LOCAL-DATA.dll", "d3d.log"])
        self.assertEqual(counts, {"graphics": 2, "input": 1, "mixer": 1, "services": 1})
        trial = {level: {role: dict.fromkeys(names, 1) | {"modules": counts | {"private": "do not export"}}
                         for role, names in roles.items()} for level, roles in FIELDS.items()}
        result = summarize([trial])
        self.assertNotIn("do not export", str(result))
        self.assertEqual(result[BAR]["server"]["modules"]["graphics"], [2])
        trial[BAR]["server"]["handles"] = 392
        self.assertEqual(summarize([trial])[BAR]["server"]["handles"], dict(median=392, runs=[392]))
        for bad in (False, 0, 39.5):
            trial[BAR]["server"]["handles"] = bad
            with self.assertRaises(ValueError):
                summarize([trial])
        del trial[BAR]["server"]["handles"]
        trial[CORDON]["client"]["modules"]["graphics"] = True
        with self.assertRaises(ValueError):
            summarize([trial])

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
        for n, row in enumerate(rows):
            row["client"]["handles"] = 100 + n
        self.assertEqual(visit_series(rows)[BAR]["client"]["handles"], [100, 102])
        rows[0]["client"]["handles"] = "private"
        with self.assertRaises(ValueError):
            visit_series(rows)
        rows[0]["client"]["handles"] = 100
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

    @staticmethod
    def null_log():
        data = ("[s3headless] stage=6 CPU models\n[s3headless] no render window\n"
                "[s3headless] sound events only\n[s3headless] NPC hearing callback delivered\n"
                "[s3headless] UI logic only\n[s3headless] NullRenderer\n")
        data += "[s3server] render world_ticks=1 paused_ticks=0 submitted=0 paused=0 visible=0\n"
        counters = ("textures", "rtargets", "vs", "ps", "dcl", "v_shaders")
        data += "".join(f"RM_Dump: {key} : 0\n" for key in counters)
        return data

    def test_linux_level_sequence_and_model_release(self):
        def loaded(nodes):
            return (f"[s3headless] cform faces={nodes + 1} nodes={nodes} direct=1 build_us=92 verified=0\n"
                    "[s3headless] shared_blocks_bytes=64000\n")

        freed = "[s3headless] unloaded_shared_bytes=12000 sweep_us=87\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role in ("server.first", "server", "peer1", "peer1.first"):
                (root / f"{role}.log").write_text(loaded(654))
            self.assertNotIn("unloads", linux_level_loads(root, False))
            (root / "bar.log").write_text(loaded(321))
            player = root / "peer1.first.log"
            trip = loaded(654) + freed + loaded(321) + freed + loaded(654)
            player.write_text(trip)
            self.assertEqual(len(linux_level_loads(root, True)["unloads"]), 2)
            for bad in (trip.replace(freed, ""), trip.replace(loaded(321), loaded(654))):
                player.write_text(bad)
                with self.assertRaises(ValueError):
                    linux_level_loads(root, True)
            player.write_text(trip)
            (root / "peer1.log").write_text(loaded(321))
            with self.assertRaises(ValueError):
                linux_level_loads(root, True)

    def test_only_export_complete_linux_restarts(self):
        data = dict(display=False, inventory=True, save=True, clean_exit=True, restored=True,
                    server_start_s=2.1, client_start_s=3.1, server_restart_s=2, client_restart_s=3,
                    private_path="unused")
        for prefix in ("", "restarted_"):
            data[prefix + "optional_modules"] = {"server": [], "peer1": []}
            data[prefix + "processes"] = {r: dict(threads=1, rss_mib=2, peak_rss_mib=3, file_descriptors=16,
                                                 mapped_omf_files=0, secret="unused")
                                          for r in ("server", "peer1")}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for suffix in ("", ".first"):
                (root / f"server{suffix}.log").write_text(self.null_log())
                (root / f"peer1{suffix}.log").write_text(self.null_log() + "leave confirmed=1\nDONE ok failures=0")
            (root / "server.wine.log").write_text("ODE Message 3: LCP internal error")
            record = root / "result.json"
            data["cgroup"] = dict(anon_mib=2, max_events=18, pgmajfault=1, oom_kill_events=0, secret="unused")
            record.write_text(json.dumps(data))
            result = verified_linux(root)
            self.assertEqual(result["cgroup"]["max_events"], 18)
            self.assertEqual(result["cgroup"]["pgmajfault"], 1)
            self.assertNotIn("unused", json.dumps(result))
            self.assertEqual(result["ode_lcp_messages"], 1)
            self.assertEqual(result["processes"]["peer1"]["file_descriptors"], 16)
            self.assertEqual(result["restarted_processes"]["server"]["mapped_omf_files"], 0)
            bad = data["processes"] | {"peer1": data["processes"]["peer1"] | {"file_descriptors": 1.5}}
            record.write_text(json.dumps(data | {"processes": bad}))
            with self.assertRaises(ValueError):
                verified_linux(root)
            for invalid in (dict(display=True), dict(restored=False), dict(server_restart_s=-1),
                            dict(cgroup={"oom_kill_events": 1}), dict(cgroup={"oom_events": 1}),
                            dict(cgroup={"pgmajfault": 1.5}), dict(cgroup={"max_events": -1}),
                            dict(ode_lcp_messages=0), dict(round_trip=True, postgres_owner_checked=True),
                            dict(restarted_optional_modules={"server": [], "peer1": ["dxgi.dll"]})):
                record.write_text(json.dumps(data | invalid))
                with self.assertRaises(ValueError):
                    verified_linux(root)
            record.write_text(json.dumps(data))
            (root / "peer1.first.log").write_text(self.null_log())
            with self.assertRaises(ValueError):
                verified_linux(root)

    def test_require_null_renderer_hearing_and_empty_draw_resources(self):
        data = self.null_log()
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

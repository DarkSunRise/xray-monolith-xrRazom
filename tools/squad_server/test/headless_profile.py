"""Reproduce the Windows headless measurements on an isolated loopback QA world.

Restore the pristine maps, start Cordon, enter with one full client, move to
a cold Bar and return. The client must keep the same inventory on both trips.
Only aggregate numbers go into result.json. The lab retains its own logs.
"""
import argparse
import ctypes
import json
import math
from pathlib import Path
import re
import shutil
import statistics
import time

from load_profile import Samples, client as read_client
from run_online import BARRACKS, CORDON, OnlineLab
from run_travel import log_for, require, same_character, wait_for
from travel.processes import Memory
from walk import protect
from load.headless_results import (cform_reports, face_report, module_counts, motion_report, unload_reports,
                                   verify_backend, verify_log)


BAR = "l05_bar"


def memory(pid, handles=False):
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))
    require(handle.value, "game process not available")
    try:
        info = Memory(ctypes.sizeof(Memory))
        require(psapi.GetProcessMemoryInfo(handle, ctypes.byref(info), info.size), "memory counters unavailable")
        result = {key + "_mib": getattr(info, key) / 2**20 for key in ("private", "working", "peak_working")}
        if handles:
            count = ctypes.c_ulong()
            require(kernel.GetProcessHandleCount(handle, ctypes.byref(count)), "process handle count unavailable")
            result["handles"] = count.value
        return result
    finally:
        kernel.CloseHandle(handle)


def modules(pid):
    """Only inspect the two child processes of this trial. Do not retain paths or names."""
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x410, False, pid))  # query information, read modules
    require(handle.value, "cannot inspect game modules")
    try:
        needed = ctypes.c_ulong()
        entries = (ctypes.c_void_p * 1024)()
        require(psapi.EnumProcessModules(handle, entries, ctypes.sizeof(entries), ctypes.byref(needed))
                and needed.value <= ctypes.sizeof(entries), "module list unavailable")
        count = needed.value // ctypes.sizeof(ctypes.c_void_p)
        name = ctypes.create_unicode_buffer(512)
        names = []
        for address in entries[:count]:
            n = psapi.GetModuleBaseNameW(handle, ctypes.c_void_p(address), name, len(name))
            require(0 < n < len(name), "module name unavailable")
            names.append(name.value)
        return module_counts(names)
    finally:
        kernel.CloseHandle(handle)


def solver_counts(paths):
    return tuple(path.read_bytes().count(b"ODE Message 3: LCP internal error") for path in paths)


def sample(lab, player, level, inspect=False, handles=False):
    # Keep both processes active on the same map. Give the join, precache and
    # server-side join guard time to finish, then sample over a full second.
    time.sleep(5)
    require(player.do("observe")["map"] == level, "wrong level")
    pids = {"server": lab.server(level).pid, "client": player.process.pid}
    readings = []
    for _ in range(5):
        lab.all_alive()
        readings.append({role: memory(pid, handles or inspect) for role, pid in pids.items()})
        time.sleep(0.2)
    result = {role: {k: round(statistics.median(r[role][k] for r in readings), 2)
                     for k in readings[0][role]} for role in pids}
    if inspect:
        for role, pid in pids.items():
            result[role]["modules"] = modules(pid)
    if "-s3_qa_stderr" in lab.client_flags:
        # Totals at the end of each sample. Map processes share a stream and
        # an idle map can still be closing during the next client's visit.
        maps, client = solver_counts((lab.sync / "world-1.out", lab.sync / "peer1-stderr.log"))
        result["server"]["ode_all_maps_cumulative"] = maps
        result["client"]["ode_cumulative"] = client
    print(level, result, flush=True)
    return result


def startup(lab, level):
    # "pripyat" and "l11_pripyat" are different levels in the same log.
    prefix = " " + level + " "
    lab.said(prefix + "starting", timeout=100)
    began = time.monotonic()

    def ready():
        lab.all_alive()
        lines = lab.lines()
        require(not any(prefix + "failed:" in line for line in lines), "map failed during measured start")
        return any(prefix + "running" in line for line in lines)

    wait_for(ready, level + " running", 80, 0.1)
    return round(time.monotonic() - began, 3)


def check_sound_info(lab, player):
    """GAMMA effects on a silent map. Exercise getters, concatenation and an emitter."""
    expression = """(function()
        local a = sound_object('ak_unjam')
        local b = sound_object('ar_unjam')
        local ab = sound_object('ak_unjam')
        ab:attach_tail('ar_unjam')
        local n = ab:length()
        local c = sound_object('handgun_unjam')
        c:play_at_pos(db.actor, db.actor:position())
        assert(c:playing(), "no simulated emitter")
        local t = c:length()
        c:stop()
        assert(not c:playing(), "emitter survived stop")
        return table.concat({a:length(), b:length(), n, t, c:length()}, ',')
    end)()"""
    results = []
    for role, run in (("server", lab.lua), ("client", player.lua)):
        a, b, both, during, after = map(int, run(expression).split(","))
        require(min(a, b, during) > 0 and during == after, f"{role} invalid duration")
        require(abs(a + b - both) <= 1, f"{role} lost the attached sound")
        results.append((a, b, both, during))
    require(results[0] == results[1], "the server and client see different sound metadata")
    print("GAMMA effect lengths in ms, server and client", results[0], flush=True)


def check_file_lifetime(lab, player):
    """Keep live references across GC, mix explicit close and implicit cleanup."""
    expression = """(function()
        local fs = getFS()
        local dir = '$game_config$'
        local flags = bit_or(FS.FS_ListFiles, FS.FS_RootOnly)
        local hold = assert(fs:r_open(dir, 'system.ltx'))
        local size = hold:r_elapsed()
        local list = fs:file_list_open(dir, flags)
        local entries = list:Size()
        assert(size > 1 and entries > 0 and list:GetAt(0))
        local full = fs:update_path(dir, 'system.ltx')
        for i = 1, 24 do
            local f = assert(fs:r_open(full))
            local names = fs:file_list_open(dir, flags)
            assert(f:r_elapsed() == size and names:Size() == entries)
            if i % 2 == 0 then
                fs:r_close(f)
                names:Free()
                names:Free()
                assert(names:Size() == 0 and names:GetAt(0) == nil)
            end
        end
        collectgarbage('collect')
        assert(hold:r_elapsed() == size and list:Size() == entries)
        hold:r_u8()
        assert(hold:r_elapsed() == size - 1 and list:GetAt(0))
        fs:r_close(hold)
        list:Free()
        collectgarbage('collect')
        return 'files-ok'
    end)()"""
    for role, run in (("server", lab.lua), ("client", player.lua)):
        require(run(expression) == "files-ok", f"{role} file ownership check failed")
    print("GAMMA file lifetime checked on server and client", flush=True)


def destinations(lab, maps):
    """Only the host loads the additional GAMMA sections for maps with no starting faction."""
    starts = ",".join("'" + one["start"] + "'" for one in maps[1:])
    rows = lab.lua(r"""(function()
        local ini = ini_file([[plugins\new_game_start_locations.ltx]])
        local result = {}
        for _, name in ipairs({""" + starts + """}) do
            assert(ini:section_exist(name), name)
            local p = {}
            for i, axis in ipairs({'x', 'y', 'z'}) do
                p[i] = assert(ini:r_float_ex(name, axis), name)
            end
            result[#result+1] = table.concat(p, ',')
        end
        return table.concat(result, '|')
    end)()""").split("|")
    require(len(rows) == len(maps) - 1, "missing map starts")
    route = []
    for one, row in zip(maps[1:], rows):
        pos = tuple(map(float, row.split(",")))
        require(len(pos) == 3 and all(map(math.isfinite, pos)), "invalid point for " + one["level"])
        route.append((one["level"], pos))
    return route


def profile(lab, stage=None, quick=False, laps=1, gpu=False, extra=(), check_sounds=False, check_files=False,
            inspect=False, all_maps=False):
    require(lab.pristine.is_dir(), "need a prepared QA world")
    lab.prepare(False)
    if all_maps:
        # start_with writes these temporary values, close restores the original settings.
        # Leave space for the next destination instead of retaining 33 active maps.
        lab.config.update(adaptive_idle=False, idle_seconds=36)
        for one in lab.config["maps"]:
            one.pop("idle_seconds", None)
    flags = ["-s3_profile", *extra]
    if stage is not None:
        flags.append(f"-s3_stage_{stage}")
    lab.start_with("-s3_bench", *flags)
    if gpu:
        lab.client_flags = []
    lab.client_flags.extend(flags)
    lab.serve()
    first = startup(lab, CORDON)
    began = time.monotonic()
    player = lab.client("peer1")
    require(player.result(timeout=100, fresh=True)["map"] == CORDON, "wrong initial map")
    join = round(time.monotonic() - began, 3)
    player.do("seed", 10000, 0.91, 1)
    protect(player)
    if check_sounds:
        check_sound_info(lab, player)
    if check_files:
        check_file_lifetime(lab, player)
    result = {CORDON: sample(lab, player, CORDON, inspect, laps > 1 or all_maps)}
    result[CORDON]["server"]["starting_to_running_s"] = first
    result[CORDON]["client"]["launch_to_answer_s"] = join
    visits = []
    moves = 0
    if not quick:
        require(lab.server(BAR) is None, "Bar must be cold")
        itinerary = (destinations(lab, lab.config["maps"]) if all_maps
                     else ((BAR, BARRACKS), (CORDON, (-221, -20, -168))) * laps)
        before = None if all_maps else player.do("observe")
        moves = len(itinerary)
        for index, (level, pos) in enumerate(itinerary):
            if all_maps:
                require(lab.server(level) is None, "map already running before visit to " + level)
                before = player.do("observe")
            player.send("guide", level, *pos, "crowd")
            if index == 0 or all_maps:
                second = startup(lab, level)
            after = player.result(timeout=100)
            require(after["map"] == level, "guide went to a different map")
            same_character(before, after)
            if index == 0 or laps > 1 or all_maps:
                reading = sample(lab, player, level, inspect and (index == 0 or all_maps), laps > 1 or all_maps)
                visits.append(dict(level=level, **reading))
            if index == 0 or all_maps:
                result[level] = reading
                result[level]["server"]["starting_to_running_s"] = second
    log = player.release(sessions=1 + moves)
    lab.stop()
    if not gpu and moves and stage in (None, 6):
        sweep = "-s3_keep_models" not in flags and "-s3_keep_shared" not in flags
        releases = unload_reports(log, moves, sweep=sweep)
        if releases:
            for visit, record in zip(visits, releases):
                visit["client"].update(record)
            print("Model unloads", len(releases), "payload bytes released",
                  sum(row["unloaded_shared_bytes"] for row in releases), flush=True)
    if all_maps:
        verify_log(log, 6, "client")
        for level, record in result.items():
            path = log_for(lab.root / "maps" / level / "appdata")
            data = path.read_bytes()
            # Some underground levels have no nearby NPCs during the sample.
            check = verify_log if level in (CORDON, BAR) else verify_backend
            check(data, 6, path)
            record["server"]["hearing_callback"] = int(b"NPC hearing callback delivered" in data)
            for role in record.values():
                require(not any(role["modules"].values()), "optional DLLs loaded on " + level)
    if any(flag in flags for flag in ("-s3_verify_motions", "-s3_verify_lods", "-s3_verify_cform")):
        audits = {k: log_for(lab.root / "maps" / k / "appdata").read_bytes() for k in result}
        audits["client"] = log
        for role, data in audits.items():
            if "-s3_verify_motions" in flags:
                print("Verified motions", role, motion_report(data, verify=True), flush=True)
            if "-s3_verify_lods" in flags:
                print("Verified collision", role, face_report(data, verify=True), flush=True)
            if "-s3_verify_cform" in flags:
                trees = cform_reports(data, 1 + moves if role == "client" else 1, verify=True)
                print("Verified OPCODE nodes", role, sum(row["verified"] for row in trees), flush=True)
    if not quick:
        samples = Samples()
        read_client(log.decode("cp1251", "replace").splitlines(), samples)
        for name in ("approved_to_live", "request_to_answer"):
            times = samples.data["client"][name]
            require(len(times) == moves and not samples.incomplete, "missing client transition timings")
            order = (v["level"] for v in visits) if all_maps else (BAR, CORDON)
            for level, seconds in zip(order, times):
                result[level]["client"][name + "_s"] = round(seconds, 3)
            for visit, seconds in zip(visits, times):
                visit["client"][name + "_s"] = round(seconds, 3)
        if laps > 1:
            (lab.sync / "visits.json").write_text(json.dumps(visits, indent=2) + "\n", encoding="utf-8")
    return result


def trial(root, stage, quick, archive=None, laps=1, gpu=False, extra=(), check_sounds=False, check_files=False,
          inspect=False, all_maps=False):
    if archive:
        archive.mkdir(parents=True)
    lab = OnlineLab(root)
    try:
        report = profile(lab, stage, quick, laps, gpu, extra, check_sounds, check_files, inspect, all_maps)
        stderr_logs = ()
        if "-s3_qa_stderr" in extra:
            stderr_logs = (lab.sync / "world-1.out", lab.sync / "peer1-stderr.log")
            maps, client = solver_counts(stderr_logs)
            print("ODE LCP messages, all maps and client", maps, client, flush=True)
        path = lab.sync / "result.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if archive:
            for level in report:
                shutil.copyfile(log_for(root / "maps" / level / "appdata"), archive / f"{level}.log")
            client_log, = lab.sync.glob("peer1-until-*.log")
            for source in (path, client_log, root / "world.log", *stderr_logs):
                shutil.copyfile(source, archive / source.name)
            if laps > 1:
                shutil.copyfile(lab.sync / "visits.json", archive / "visits.json")
        print("PASS", json.dumps(report), flush=True)
    finally:
        lab.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--stage", type=int, choices=range(7))
    modes.add_argument("--series", type=Path, help="all seven modes, save private logs in a new directory")
    modes.add_argument("--all-maps", action="store_true", help="visit each QA map once in order, including DLL counts")
    parser.add_argument("--archive", type=Path, help="save a single trial with private logs outside the lab")
    parser.add_argument("--repeats", type=int, default=3, help="trials per stage with --series")
    parser.add_argument("--laps", type=int, default=1, help="round trips in one client, measure each visit")
    parser.add_argument("--quick", action="store_true", help="Cordon only")
    parser.add_argument("--gpu", action="store_true", help="run a drawing client in the hidden QA window")
    parser.add_argument("--modules", action="store_true", help="count handles and optional DLLs on the first visit")
    parser.add_argument("--capture-stderr", action="store_true", help="retain QA stderr and count ODE messages")
    parser.add_argument("--verify-vertices", action="store_true", help="compare every packed bone vertex with the OGF")
    parser.add_argument("--full-vertices", action="store_true", help="retain the original layout of CPU vertices")
    lods = parser.add_mutually_exclusive_group()
    lods.add_argument("--full-lods", action="store_true", help="keep every progressive drawing mesh in memory")
    lods.add_argument("--verify-lods", action="store_true", help="compare collision triangles with full index buffers")
    cform = parser.add_mutually_exclusive_group()
    cform.add_argument("--stock-cform", action="store_true", help="build the intermediate OPCODE tree as well")
    cform.add_argument("--verify-cform", action="store_true", help="compare every static collision node with OPCODE")
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--keep-models", action="store_true", help="retain unused model bases between levels")
    models.add_argument("--keep-shared", action="store_true", help="free model bases but retain unused shared data")
    parser.add_argument("--eager-particles", action="store_true", help="load the whole particle library up front")
    parser.add_argument("--verify-xml", action="store_true", help="compare expanded XML bytes with stock includes")
    parser.add_argument("--repeat-xml", action="store_true", help="read repeated XML includes individually")
    parser.add_argument("--eager-sounds", action="store_true", help="read every source's metadata at creation")
    parser.add_argument("--eager-dialogs", action="store_true", help="create the menu error boxes at startup")
    motions = parser.add_mutually_exclusive_group()
    motions.add_argument("--eager-motions", action="store_true", help="load all external bone tracks at startup")
    motions.add_argument("--verify-motions", action="store_true", help="compare indexed tracks with the eager loader")
    parser.add_argument("--check-sounds", action="store_true", help="compare GAMMA source lengths on both roles")
    parser.add_argument("--eager-lua-pool", action="store_true", help="commit the entire Lua address pool at startup")
    parser.add_argument("--heap-profile", action="store_true", help="profile the process heap at level changes")
    parser.add_argument("--check-files", action="store_true", help="check the lifetime of Lua readers and file lists")
    parser.add_argument("--media-profile", action="store_true", help="log checksums of CPU geometry and sound fields")
    parser.add_argument("--keep-heap", action="store_true", help="do not release idle heap pages after a transfer")
    args = parser.parse_args()
    if (args.check_sounds or args.check_files) and (args.series or args.gpu or args.stage not in (6, None)):
        parser.error("inline game checks need one silent NullRenderer trial")
    extra = []
    if args.verify_vertices:
        extra.append("-s3_verify_vertices")
    if args.full_vertices:
        extra.append("-s3_full_vertices")
    if args.full_lods:
        extra.append("-s3_full_lods")
    if args.verify_lods:
        extra.append("-s3_verify_lods")
    if args.stock_cform:
        extra.append("-s3_stock_cform")
    if args.verify_cform:
        extra.append("-s3_verify_cform")
    if args.keep_models:
        extra.append("-s3_keep_models")
    if args.keep_shared:
        extra.append("-s3_keep_shared")
    if args.eager_particles:
        extra.append("-s3_eager_particles")
    if args.verify_xml and args.repeat_xml:
        parser.error("--verify-xml and --repeat-xml cannot be combined")
    if args.verify_xml:
        extra.append("-s3_verify_xml")
    if args.repeat_xml:
        extra.append("-s3_repeat_xml")
    if args.eager_sounds:
        extra.append("-s3_eager_sounds")
    if args.eager_dialogs:
        extra.append("-s3_eager_dialogs")
    if args.eager_motions:
        extra.append("-s3_eager_motions")
    if args.verify_motions:
        extra.append("-s3_verify_motions")
    if args.eager_lua_pool:
        extra.append("-s3_eager_lua_pool")
    if args.heap_profile:
        extra.append("-s3_heap_profile")
    if args.keep_heap:
        extra.append("-s3_keep_heap")
    if args.media_profile:
        extra.append("-s3_media_profile")
    if (args.gpu or extra) and (args.series or args.stage not in (6, None)):
        parser.error("comparison options require a single NullRenderer server trial")
    if args.verify_vertices and args.full_vertices:
        parser.error("the uncompressed reference has no compact vertices to verify")
    if args.gpu and args.verify_motions:
        parser.error("motion verification requires a NullRenderer client")
    if args.gpu and args.verify_lods:
        parser.error("triangle verification requires a NullRenderer client")
    if args.gpu and args.verify_cform:
        parser.error("level collision verification requires a NullRenderer client")
    if args.laps < 1 or (args.laps > 1 and (args.quick or args.series)):
        parser.error("--laps requires a single full trial")
    root = args.root.resolve(strict=True)
    config = json.loads((root / "world.json").read_text("utf-8"))
    if ("-s3_loopback" not in config.get("server_flags", []) or not config["database"].endswith("-qa")
            or (root / "live.json").exists() or not (root / "pristine" / CORDON).is_dir()):
        parser.error("use an offline, prepared, isolated loopback QA world")
    levels = [m["level"] for m in config["maps"]]
    if levels[0] != CORDON or (not args.quick and BAR not in levels):
        parser.error("need Cordon as entry and Bar as a separate destination")
    if args.all_maps:
        if args.quick or args.gpu or args.laps != 1 or len(levels) != len(set(levels)):
            parser.error("--all-maps needs distinct maps and a single full headless route")
        if any(not re.fullmatch(r"[a-zA-Z0-9_]+", one.get(key, "")) for one in config["maps"]
               for key in ("level", "start")) or any(not (root / "pristine" / k).is_dir() for k in levels):
            parser.error("need prepared checkpoints and start sections for every map")
    if (args.verify_vertices or args.full_vertices) and (root / "peer1/s3-media.txt").is_file():
        parser.error("vertex comparison requires the original models")
    if args.gpu or args.series or args.stage not in (None, 6):
        games = [root / "peer1", *(root / "maps" / level for level in levels)]
        if any((game / "s3-headless-only.txt").exists() for game in games):
            parser.error("drawing clients and stages 0 to 5 need a complete installation")
    if args.archive and (args.series or args.archive.resolve().is_relative_to(root) or args.archive.exists()):
        parser.error("--archive needs a single trial and a fresh directory outside the lab")
    if args.capture_stderr:
        extra.append("-s3_qa_stderr")
    if args.series:
        archive = args.series.resolve()
        if args.quick or args.repeats < 1 or archive.is_relative_to(root):
            parser.error("series need full journeys and a fresh directory outside the lab")
        archive.mkdir(parents=True)
        for repeat in range(1, args.repeats + 1):
            # Reverse every other pass to reduce the effect of warming up the machine.
            for stage in (range(7) if repeat % 2 else reversed(range(7))):
                print("Stage", stage, "trial", repeat, flush=True)
                trial(root, stage, False, archive / f"stage{stage}-{repeat}", inspect=args.modules, extra=extra)
    else:
        trial(root, args.stage, args.quick, archive=args.archive, laps=args.laps, gpu=args.gpu, extra=extra,
              check_sounds=args.check_sounds, check_files=args.check_files, inspect=args.modules or args.all_maps,
              all_maps=args.all_maps)

"""Summarize repeated headless_profile runs. Only allow-listed numbers leave the lab."""
import argparse
import json
import math
from pathlib import Path
import re
import statistics


CORDON, BAR = "l01_escape", "l05_bar"
MEMORY = ("private_mib", "working_mib", "peak_working_mib")
START = ("starting_to_running_s",)
TRAVEL = ("approved_to_live_s", "request_to_answer_s")
MODULES = {
    "graphics": ("d3d", "dxgi", "opengl", "vulkan", "sl.", "nvngx"),
    "input": ("dinput",),
    "mixer": ("openal", "soft_oal"),
    "services": ("discord", "steam_api", "icuuc", "icudt"),
}
FIELDS = {
    CORDON: {"server": MEMORY + START, "client": MEMORY + ("launch_to_answer_s",) + TRAVEL},
    BAR: {"server": MEMORY + START, "client": MEMORY + TRAVEL},
}


def module_counts(names):
    libraries = {name.lower() for name in names if name.lower().endswith(".dll")}
    return {group: sum(name.startswith(prefixes) for name in libraries)
            for group, prefixes in MODULES.items()}


def wine_mappings(rows):
    return {line.rsplit("/", 1)[-1].lower().removesuffix(" (deleted)") for line in rows if "/" in line}


def wine_driver_counts(rows):
    """Mapping a driver and successfully opening an output device are separate events."""
    names = wine_mappings(rows)
    return dict(display_drivers=len(names & {"winex11.drv", "winewayland.drv"}),
                audio_drivers=len(names & {"winealsa.drv", "winepulse.drv", "wineoss.drv"}),
                display_libraries=sum(bool(re.fullmatch(r"lib(?:x11|wayland-client)\.so(?:\.\d+)*", n))
                                      for n in names),
                audio_libraries=sum(bool(re.fullmatch(r"lib(?:asound|pulse|pipewire-0\.3)\.so(?:\.\d+)*", n))
                                    for n in names))


def wine_media_modules(rows):
    """Names only, from /proc/<wine-pid>/maps in the local diagnostic."""
    prefixes = ("wined3d",) + tuple(p for group in MODULES.values() for p in group)
    names = wine_mappings(rows)
    return sorted(name for name in names if (name.startswith(prefixes) and name.endswith(".dll"))
                  or re.fullmatch(r"lib(?:gl|glx|egl|opengl|glesv[12]|vulkan|openal)\.so(?:\.\d+)*", name))


def motion_report(log, verify=False):
    rows = re.findall(rb"\[s3headless\] clips=(\d+) decoded=(\d+) indexed_bytes=(\d+) "
                      rb"decoded_bytes=(\d+) verified_tracks=(\d+)", log)
    if not rows:
        raise ValueError("no motion samples")
    total, used, size, read, checked = map(int, rows[-1])
    if not total or not size or used > total or read > size:
        raise ValueError("missing or inconsistent motion index")
    if verify and (total != used or read != size or checked < total):
        raise ValueError("not all indexed tracks were verified")
    return dict(clips=total, decoded=used, indexed_bytes=size, decoded_bytes=read, verified_tracks=checked)


def face_report(log, verify=False):
    rows = re.findall(rb"\[s3headless\] progressive_indices=(\d+) collision_indices=(\d+) "
                      rb"verified_triangles=(\d+)", log)
    if not rows:
        raise ValueError("no progressive mesh samples")
    total, used, checked = map(int, rows[-1])
    if not used or used > total or used % 3 or (verify and checked * 3 != used):
        raise ValueError("missing or inconsistent collision triangles")
    return dict(progressive_indices=total, collision_indices=used, verified_triangles=checked)


def cform_reports(log, loads, *, direct=True, verify=False):
    """One final static level tree per load. Count the client and the servers independently."""
    rows = re.findall(rb"\[s3headless\] cform faces=(\d+) nodes=(\d+) direct=(\d+) "
                      rb"build_us=(\d+) verified=(\d+)", log)
    if len(rows) != loads or loads <= 0:
        raise ValueError("unexpected number of level collision trees")
    result = []
    for row in rows:
        faces, nodes, built, micros, checked = map(int, row)
        if (not nodes or nodes + 1 != faces or not micros or built != int(direct)
                or checked not in (0, nodes) or (checked and not built) or (verify and checked != nodes)):
            raise ValueError("invalid level collision tree report")
        result.append(dict(faces=faces, nodes=nodes, direct=built, build_us=micros, verified=checked))
    return result


def unload_reports(log, moves, *, sweep=True):
    """Match one release to each trip. The final quit may also unload the last level."""
    events = re.findall(rb"\[s3headless\] (?:shared_blocks_bytes=(\d+)|"
                        rb"unloaded_shared_bytes=(\d+) sweep_us=(\d+))", log)
    if moves < 1:
        raise ValueError("need a transfer to measure model unloading")
    visits, releases = 0, []
    for shared, size, duration in events:
        if shared:
            if sweep and visits != len(releases):
                raise ValueError("missing model sweep between levels")
            visits += 1
        elif sweep and visits == len(releases) + 1:
            releases.append(dict(unloaded_shared_bytes=int(size), sweep_us=int(duration)))
        else:
            raise ValueError("unexpected model sweep")
    if visits != 1 + moves or (sweep and not any(r["unloaded_shared_bytes"] for r in releases[:moves])):
        raise ValueError("incomplete model unloading report")
    return releases[:moves]


def summarize(trials):
    if not trials:
        raise ValueError("need a complete trial")
    report = {}
    for level, roles in FIELDS.items():
        report[level] = {}
        for role, names in roles.items():
            metrics = report[level][role] = {}
            if any("handles" in trial[level][role] for trial in trials):
                names += ("handles",)
            for name in names:
                values = [trial[level][role][name] for trial in trials]
                if name == "handles" and any(type(x) is not int for x in values):
                    raise ValueError(f"invalid handle count for {level} {role}")
                if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in values):
                    raise ValueError(f"invalid {level} {role} {name}")
                metrics[name] = dict(median=round(statistics.median(values), 3), runs=values)
            if any("modules" in trial[level][role] for trial in trials):
                counts = metrics["modules"] = {}
                for group in MODULES:
                    values = [trial[level][role]["modules"][group] for trial in trials]
                    if any(type(x) is not int or x < 0 for x in values):
                        raise ValueError(f"invalid {level} {role} {group} count")
                    counts[group] = values
    return report


def verify_log(data, stage, path, *, native=False):
    verify_backend(data, stage, path, native=native)
    if stage >= 4 and b"NPC hearing callback delivered" not in data:
        raise ValueError(f"missing NPC hearing event in {path}")


def verify_backend(data, stage, path, *, native=False):
    flags = {int(n) for n in re.findall(rb"-s3_stage_(\d+)", data)}
    if flags and flags != {stage}:
        raise ValueError(f"mismatched stage flags in {path}")
    if stage == 1 and b"-s3_stage_1" not in data:
        raise ValueError(f"stage 1 flag missing in {path}")
    if stage < 2 and b"[s3headless] stage=" in data:
        raise ValueError(f"unexpected scene bypass in {path}")
    if stage >= 2 and f"[s3headless] stage={stage} ".encode() not in data:
        raise ValueError(f"wrong headless stage in {path}")
    if stage >= 3 and b"[s3headless] no render window" not in data:
        raise ValueError(f"windowless mode missing in {path}")
    if stage >= 4 and (b"[s3headless] sound events only" not in data or b"OpenAL: enumerate" in data):
        raise ValueError(f"unexpected mixer in {path}")
    if stage >= 5 and b"[s3headless] UI logic only" not in data:
        raise ValueError(f"unexpected UI backend in {path}")
    renderer = b"[s3native] Linux x86_64 role=" if native else b"[s3headless] NullRenderer"
    if stage >= 6 and (renderer not in data or b"offscreen WARP" in data):
        raise ValueError(f"unexpected renderer in {path}")
    if stage >= 6:
        ticks = re.findall(rb"render world_ticks=(\d+) paused_ticks=\d+ submitted=(\d+) paused=\d+ visible=(\d+)", data)
        if not ticks or any(int(t) <= 0 or int(submits) or int(visible) for t, submits, visible in ticks):
            raise ValueError(f"missing simulation ticks, rendering or visible window in {path}")
        if native:
            # No resource manager is linked. The Linux runner checks the actual
            # executable and loaded modules via /proc for every running map.
            if b"RM_Dump:" in data:
                raise ValueError(f"GPU resource manager on the native host in {path}")
            return
        counts = re.findall(rb"RM_Dump:\s+(\w+)\s*:\s*(\d+)", data)
        expected = {b"textures", b"rtargets", b"vs", b"ps", b"dcl", b"v_shaders"}
        if expected.difference(dict(counts)) or any(int(n) for _, n in counts):
            raise ValueError(f"missing or nonzero render resource counters in {path}")


def verified_trial(directory, stage):
    # Validate both maps and the full client, including automatic stage 6.
    logs = [directory / (level + ".log") for level in FIELDS]
    client, = directory.glob("peer1-until-*.log")
    for path in [*logs, client]:
        verify_log(path.read_bytes(), stage, path)
    report = json.loads((directory / "result.json").read_text(encoding="utf-8"))
    if stage == 6:
        for roles in report.values():
            for data in roles.values():
                if any(data.get("modules", {}).values()):
                    raise ValueError(f"unexpected optional DLL in {directory}")
    return report


def visit_series(visits):
    """Keep process samples in route order. Never copy a path or player field."""
    if not visits or len(visits) % 2:
        raise ValueError("need complete round trips")
    report = {level: {"server": {}, "client": {}} for level in (CORDON, BAR)}
    for index, row in enumerate(visits):
        level = (BAR, CORDON)[index % 2]
        if row["level"] != level:
            raise ValueError("unexpected itinerary")
        for role, names in (("server", MEMORY), ("client", MEMORY + TRAVEL)):
            if "handles" in visits[0][role]:
                handles = row[role]["handles"]
                if type(handles) is not int or handles <= 0:
                    raise ValueError(f"invalid {role} handle count on visit {index}")
                report[level][role].setdefault("handles", []).append(handles)
            for name in names:
                value = row[role][name]
                if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                    raise ValueError(f"invalid {role} {name} on visit {index}")
                report[level][role].setdefault(name, []).append(value)
    return report


def verified_visits(directory, stage):
    initial = summarize([verified_trial(directory, stage)])
    visits = visit_series(json.loads((directory / "visits.json").read_text(encoding="utf-8")))
    for level in (CORDON, BAR):
        for name in TRAVEL:
            if visits[level]["client"][name][0] != initial[level]["client"][name]["median"]:
                raise ValueError("travel data does not belong to this trial")
    return {"stage": stage, "first_trip": initial, "visits": visits}


def compare_data(original, stored):
    """Compare common sources only. A living world can pick different NPCs and effects."""
    def read(data):
        waves = {}
        for key, fields in re.findall(rb"\[s3media\] sound=(\w+) (channels=[^\r\n]+)", data):
            if waves.setdefault(key, fields) != fields:
                raise ValueError("one source produced conflicting metadata")
        shapes = set(re.findall(rb"\[s3media\] geometry=(\w+ links=\d+ count=\d+)", data))
        if not waves or not shapes:
            raise ValueError("need two --media-profile runs")
        return waves, shapes

    before, old = read(original)
    after, new = read(stored)
    shared = before.keys() & after.keys()
    if not shared or not old & new:
        raise ValueError("no matching sources or geometry")
    if any(before[key] != after[key] for key in shared):
        raise ValueError("source duration, channels, AI type, volume or distances changed")
    return {"sounds_before": len(before), "sounds_after": len(after), "sounds_matched": len(shared),
            "shapes_before": len(old), "shapes_after": len(new), "shapes_matched": len(old & new)}


def compare_media(before, after):
    def logs(root):
        verified_trial(root, 6)
        client, = root.glob("peer1-until-*.log")
        return {level: (root / f"{level}.log").read_bytes() for level in FIELDS} | {"client": client.read_bytes()}

    original, stored = logs(before), logs(after)
    return {key: compare_data(original[key], stored[key]) for key in original}


def linux_level_loads(root, round_trip):
    """Recheck the physical map order independently of the QA client's reports."""
    def log(role):
        return (root / f"{role}.log").read_bytes()

    client = log("peer1.first")
    maps = ["server.first", "bar", "server.first"] if round_trip else ["server.first"]
    first = cform_reports(client, len(maps))
    server = {role: cform_reports(log(role), 1)[0] for role in dict.fromkeys(maps)}
    for role, tree in zip(maps, first):
        if tree["nodes"] != server[role]["nodes"]:
            raise ValueError("client loaded different level geometry")
    restart = {role: cform_reports(log(role), 1)[0] for role in ("server", "peer1")}
    if any(tree["nodes"] != first[0]["nodes"] for tree in restart.values()):
        raise ValueError("level geometry changed on restart")
    result = dict(first=first, maps={k.split(".")[0]: v for k, v in server.items()}, restart=restart)
    if round_trip:
        result["unloads"] = unload_reports(client, 2)
    return result


def verified_linux(root):
    """Recheck a display-free --restart run. Never export names or log strings."""
    data = json.loads((root / "result.json").read_text(encoding="utf-8"))
    result = {}

    def number(x, positive=False):
        if type(x) not in (int, float) or not math.isfinite(x) or x < 0 or (positive and not x):
            raise ValueError("invalid Linux measurement")
        return x

    def success(key, expected=True):
        if data.get(key) is not expected:
            raise ValueError(f"unverified Linux run: {key}")
        result[key] = expected

    for key in ("inventory", "save", "clean_exit", "restored"):
        success(key)
    success("display", False)
    for suffix in ("", ".first"):
        for role in ("server", "peer1"):
            log = root / (role + suffix + ".log")
            buf = log.read_bytes()
            verify_log(buf, 6, log)
            if b"[s3headless] clips=" in buf:
                result.setdefault(("first_" if suffix else "restart_") + "motions", {})[role] = motion_report(buf)
            if role == "peer1" and (b"leave confirmed=1" not in buf or b"DONE ok failures=0" not in buf):
                raise ValueError("unconfirmed leave")

    phases = ["", "restarted_"]
    times = ["server_start_s", "client_start_s", "server_restart_s", "client_restart_s"]
    if "stage_mib" in data:
        times.extend(("stage_mib", "stage_s"))
    if data.get("archives_in_tmpfs"):
        success("archives_in_tmpfs")
    if data.get("round_trip"):
        for key in ("round_trip", "postgres_owner_checked", "postgres_reconciled"):
            success(key)
        buf = (root / "bar.log").read_bytes()
        verify_log(buf, 6, "bar")
        if b"[s3headless] clips=" in buf:
            result.setdefault("first_motions", {})["bar"] = motion_report(buf)
        phases.extend(("bar_", "return_"))
        times.extend(("bar_start_s", "bar_request_to_answer_s", "return_request_to_answer_s"))
    result.update({k: number(data[k], True) for k in times})
    # Older, archived builds predate the static tree and unload markers.
    if b"[s3headless] cform faces=" in (root / "server.first.log").read_bytes():
        result["level_loads"] = linux_level_loads(root, bool(data.get("round_trip")))
    for prefix in phases:
        roles = ("server", "peer1", "bar") if prefix in ("bar_", "return_") else ("server", "peer1")
        if data[prefix + "optional_modules"] != {role: [] for role in roles}:
            raise ValueError("unexpected optional DLL in Linux run")
        result[prefix + "optional_module_count"] = 0
        rows = result[prefix + "processes"] = {}
        for role in roles:
            row = data[prefix + "processes"][role]
            rows[role] = {k: number(row[k], True) for k in ("rss_mib", "peak_rss_mib", "threads")}
            for name in ("file_descriptors", "mapped_omf_files", "display_drivers", "audio_drivers",
                         "display_libraries", "audio_libraries"):
                if name in row:
                    if type(row[name]) is not int:
                        raise ValueError(f"invalid Linux count for {name}")
                    rows[role][name] = number(row[name])
            for name in ("private_resident_mib", "pss_mib"):
                if name in row:
                    rows[role][name] = number(row[name])
        if prefix + "cgroup" in data:
            group = data[prefix + "cgroup"]
            fields = ("current_mib", "max_mib", "peak_mib", "anon_mib", "file_mib", "shmem_mib",
                      "swap_current_mib", "swap_max_mib", "swap_peak_mib")
            usage = result[prefix + "cgroup"] = {k: number(group[k]) for k in fields if k in group}
            for key in ("pgmajfault", "workingset_refault_file", "max_events", "oom_events", "oom_kill_events"):
                if key in group:
                    if type(group[key]) is not int or (key.startswith("oom") and group[key]):
                        raise ValueError(f"invalid Linux memory event count for {key}")
                    usage[key] = number(group[key])
    warnings = sum(p.read_bytes().count(b"ODE Message 3: LCP internal error") for p in root.glob("*.wine.log"))
    if data.get("ode_lcp_messages", warnings) != warnings:
        raise ValueError("inconsistent ODE warning count")
    result["ode_lcp_messages"] = warnings
    return result


def series(root, labels, repeats, variants=()):
    def collect(label, stage):
        return summarize([verified_trial(root / f"{label}-{run}", stage) for run in range(1, repeats + 1)])

    report = {str(stage): collect(label, stage) for stage, label in enumerate(labels)}
    for index, variant in enumerate(variants, start=1):
        report[f"extra_{index}"] = collect(variant, 6)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("labels", nargs="*", help="directory prefixes in order from stage 0 through 6")
    parser.add_argument("--visits", nargs=2, action="append", metavar=("STAGE", "DIRECTORY"),
                        help="report a multi-lap trial instead of a stage series")
    parser.add_argument("--compare-media", nargs=2, metavar=("ORIGINAL", "STORED"),
                        help="compare two private --media-profile directories")
    parser.add_argument("--linux", nargs=2, action="append", metavar=("LABEL", "DIRECTORY"),
                        help="verify a Linux --restart run and export its metrics under a public label")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--extra", action="append", default=[], help="another NullRenderer trial prefix")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.linux:
        if args.visits or args.labels or args.extra or args.compare_media:
            parser.error("--linux needs only pairs of labels and directories")
        result = {}
        for label, directory in args.linux:
            if not re.fullmatch("[a-z][a-z0-9_]*", label) or label in result:
                parser.error("use distinct lowercase public labels")
            result[label] = verified_linux(args.root / directory)
    elif args.compare_media:
        if args.visits or args.labels or args.extra:
            parser.error("--compare-media needs only the two profile directories")
        result = compare_media(*(args.root / label for label in args.compare_media))
    elif args.visits:
        if args.labels or args.extra or any(stage not in tuple(map(str, range(7))) for stage, _ in args.visits):
            parser.error("--visits needs a stage from 0 to 6 and a trial folder, without series labels")
        result = [verified_visits(args.root / label, int(stage)) for stage, label in args.visits]
    else:
        if len(args.labels) != 7:
            parser.error("supply seven directory prefixes or --visits")
        result = series(args.root, args.labels, args.repeats, args.extra)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

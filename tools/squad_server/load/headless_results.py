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
FIELDS = {
    CORDON: {"server": MEMORY + START, "client": MEMORY + ("launch_to_answer_s",) + TRAVEL},
    BAR: {"server": MEMORY + START, "client": MEMORY + TRAVEL},
}


def summarize(trials):
    if not trials:
        raise ValueError("need a complete trial")
    report = {}
    for level, roles in FIELDS.items():
        report[level] = {}
        for role, names in roles.items():
            metrics = report[level][role] = {}
            for name in names:
                values = [trial[level][role][name] for trial in trials]
                if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in values):
                    raise ValueError(f"invalid {level} {role} {name}")
                metrics[name] = dict(median=round(statistics.median(values), 3), runs=values)
    return report


def verify_log(data, stage, path):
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
    if stage >= 4 and b"NPC hearing callback delivered" not in data:
        raise ValueError(f"missing NPC hearing event in {path}")
    if stage >= 5 and b"[s3headless] UI logic only" not in data:
        raise ValueError(f"unexpected UI backend in {path}")
    if stage >= 6 and (b"[s3headless] NullRenderer" not in data or b"offscreen WARP" in data):
        raise ValueError(f"unexpected renderer in {path}")
    if stage >= 6:
        ticks = re.findall(rb"render world_ticks=(\d+) paused_ticks=\d+ submitted=(\d+) paused=\d+ visible=(\d+)", data)
        if not ticks or any(int(t) <= 0 or int(submits) or int(visible) for t, submits, visible in ticks):
            raise ValueError(f"missing simulation ticks, rendering or visible window in {path}")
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
    return json.loads((directory / "result.json").read_text(encoding="utf-8"))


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
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--extra", action="append", default=[], help="another NullRenderer trial prefix")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.visits:
        if args.labels or args.extra or any(stage not in tuple(map(str, range(7))) for stage, _ in args.visits):
            parser.error("--visits needs a stage from 0 to 6 and a trial folder, without series labels")
        result = [verified_visits(args.root / label, int(stage)) for stage, label in args.visits]
    else:
        if len(args.labels) != 7:
            parser.error("supply seven directory prefixes or --visits")
        result = series(args.root, args.labels, args.repeats, args.extra)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

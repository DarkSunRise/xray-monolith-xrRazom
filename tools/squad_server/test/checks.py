"""One command for the short checks: Lua first, then the worlds, then a table.

  python checks.py                  all of them, half in each of two worlds at the same time
  python checks.py zones story      only these
  python checks.py --keep           leaves the worlds open for live.py
  python checks.py --labs PATH      use a separate pair of provisioned QA worlds

Opens each QA world with the current scripts and builds and with new characters, or reloads
one that is open. The answers of each world are in its checks.out.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import lua_check
from travel.processes import HIDDEN

BUILD = HERE.parents[3] / "build"
# Neighbours leave the players where the next one needs them. The first world saves every
# 20 seconds, and "errand", "news_crash" and "owner" wait for that. "zones" shows both players
# the road that "underground" wants to be unknown. "trust" is the last: it asks whether the server has
# refused an honest player in any check before it.
WORLDS = {
    "lab-online": ["errand", "same_step", "story", "news", "news_crash", "scopes", "calls", "magazine", "unlocks", "owner", "menu", "cut_talk", "boxes", "relapse",
                   "daily", "care", "loot", "bag", "share", "leftover", "parting", "hired", "close_up", "unstuck", "put_down", "cancel",
                   "broken_talk", "own_stories", "actions", "restock", "old_numbers", "last_words", "no_free_box", "outlived", "trust"],
    "lab-full": ["switches", "story_mode", "story_task", "far_task", "people", "story_squads", "companions", "pvp", "underground", "doorstep", "papers", "zones", "scene",
                 "arena", "ambush", "wishes", "copies"],
}
# Three scripts of this GAMMA want modules that are not in it. Windows only names them.
BAD = re.compile(r"LUA error|FATAL ERROR|^! \[[\d:.]+\] +\[s3(?!native\] Lua error: \S*scripts\\(?!s3_))|stack trace")


def live(*args, out):
    with out.open("a", encoding="utf-8") as text:
        return subprocess.run([sys.executable, "-B", "-u", HERE / "live.py", *args],
                              stdout=text, stderr=subprocess.STDOUT).returncode == 0


def is_open(root):
    """A world whose process was killed leaves its address behind."""
    try:
        socket.create_connection(("127.0.0.1", json.loads((root / "live.json").read_text())[0]), 5).close()
        return True
    except (OSError, ValueError):
        (root / "live.json").unlink(missing_ok=True)
        return False


def open_world(root, out, plan):
    if is_open(root):
        return live("reload", root, "--new", "--clients", "--plan", plan, out=out)
    if "copies" in plan.split():  # so that the world has to make its first dungeon again, as a new one does
        for copies in root.glob("maps/*/copies"):
            shutil.rmtree(copies)
    with (root / "live.out").open("w", encoding="utf-8") as text:
        world = subprocess.Popen([sys.executable, "-B", "-u", HERE / "live.py", "start", root, "--plan", plan],
                                 stdout=text, stderr=subprocess.STDOUT, **HIDDEN)
    while world.poll() is None:
        if (root / "live.json").exists():
            return True
        time.sleep(0.5)
    out.write_text((root / "live.out").read_text("utf-8"), "utf-8")
    return False


def run(world, names, keep, cold, labs=BUILD):
    root, out, table = labs / world, labs / world / "checks.out", []
    was_open = is_open(root)
    out.write_text("", "utf-8")
    began = time.monotonic()
    good = open_world(root, out, "" if cold else " ".join(names))
    table.append((world, "opened" if good else "FAILED to open", time.monotonic() - began))
    for name in names if good else []:
        began = time.monotonic()
        good = live("run", root, HERE / f"checks/{name}.py", out=out)
        table.append((name, "ok" if good else "FAILED", time.monotonic() - began))
        print(f"{table[-1][1]:7}{name} {table[-1][2]:.0f} s", flush=True)
        if not good:
            break  # the players may be anywhere now
    bad = {line.split("] ", 1)[-1].strip()[:200] for name in ("xray_*.log", "s3-crash.txt")
           for log in [*root.glob("maps/*/appdata/logs/" + name), *root.glob("maps/*/copies/*/appdata/logs/" + name)]
           for line in log.read_text("cp1251", "replace").splitlines() if BAD.search(line)}
    if "trust" in names:  # it forges messages, and has looked at the earlier refusals itself
        bad = {line for line in bad if "[s3server] refused" not in line}
    if (root / "live.json").exists() and not (keep or was_open):
        live("stop", root, out=out)
    return good, table, sorted(bad)


def validate_labs(labs, worlds):
    """Validate both QA configurations before either one resets its characters."""
    seen = set()
    for world in worlds:
        config = json.loads((labs / world / "world.json").read_text("utf-8"))
        database = config["database"]
        if not database.endswith("-qa") or "-s3_loopback" not in config.get("server_flags", []):
            raise ValueError(f"{world} needs a loopback QA world with a -qa database")
        if database in seen:
            raise ValueError("use a separate QA database for each world")
        seen.add(database)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--labs", type=Path, default=BUILD, help="directory containing lab-online and lab-full")
    parser.add_argument("--cold", action="store_true", help="disable speculative map starts")
    args = parser.parse_args()
    known = [name for names in WORLDS.values() for name in names]
    if wrong := set(args.names) - set(known):
        parser.error(f"no such check: {', '.join(sorted(wrong))}. There are {', '.join(known)}")
    count, problems = lua_check.check([])
    if problems:
        sys.exit("\n".join(problems))
    print(f"ok     Lua, {count} files", flush=True)
    plan = {world: [name for name in names if not args.names or name in args.names]
            for world, names in WORLDS.items()}
    plan = {world: names for world, names in plan.items() if names}
    labs = args.labs.resolve()
    try:
        validate_labs(labs, plan)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))
    began = time.monotonic()
    with ThreadPoolExecutor() as pool:
        results = dict(zip(plan, pool.map(lambda one: run(*one, args.keep, args.cold, labs), plan.items())))
    for world, (good, table, bad) in results.items():
        print(f"\n{world}: " + ", ".join(f"{name} {state} {seconds:.0f} s" for name, state, seconds in table))
        for line in bad:
            print("  log:", line)
        if not good:
            print(*(labs / world / "checks.out").read_text("utf-8").splitlines()[-12:], sep="\n")
    good = all(result[0] for result in results.values())
    print(f"\n{'PASS' if good else 'FAILED'} in {time.monotonic() - began:.0f} s")
    sys.exit(not good)


if __name__ == "__main__":
    main()

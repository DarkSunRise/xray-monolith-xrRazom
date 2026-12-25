"""Run, stop or inspect an online world that provision.py --role online has prepared.

  python online.py run E:\\world
  python online.py status E:\\world
  python online.py emission E:\\world  the next emission begins in a minute, on all maps
  python online.py say E:\\world "Text"  a message to every player
  python online.py stop E:\\world      saves everything, then stops all maps
  python online.py stop E:\\world --minutes 5   the same, after a warning to the players
  python online.py restart E:\\world --minutes 5   stops and continues. The players come back by themselves.
"""
import argparse
from contextlib import suppress
from datetime import datetime, timedelta
import json
from pathlib import Path
import signal
import sys
import time

from travel.common import insist, wait_for
from travel.copies import Settings
from travel.database import Database, DatabaseLost
from travel.host import publish
from travel.online import FAULTS, World
from travel.router import Doors


REQUESTS = "stop.txt", "restart.txt", "emission.txt", "say.txt"
WARN_MINUTES = 5


class Log:
    """The console and a file, with the time of each line."""
    def __init__(self, path):
        self.file, self.console, self.fresh = path.open("a", buffering=1, encoding="utf-8"), sys.stdout, True
        self.console.reconfigure(errors="replace")  # not every console knows every letter

    def write(self, text):
        for line in text.splitlines(True):
            if self.fresh:
                line = time.strftime("%Y-%m-%d %H:%M:%S ") + line
            self.fresh = line.endswith("\n")
            for out in (self.file, self.console):
                out.write(line)

    def flush(self):
        self.file.flush()
        self.console.flush()


def next_time(clock):
    """The next moment when a wall clock shows it, such as 05:00."""
    now = datetime.now()
    due = now.replace(hour=int(clock[:2]), minute=int(clock[3:]), second=0, microsecond=0)
    return due if due > now else due + timedelta(days=1)


def serve(root, database, daily, asked):
    """Run the world until its end. Returns whether it should continue afterwards."""
    stop, restart, emission, say = (root / name for name in REQUESTS)
    status = root / "status.json"
    world = World(root, database)
    world.resume()
    due = daily and next_time(daily) - timedelta(minutes=WARN_MINUTES)
    written, ending, again, warnings = 0, None, False, []

    def close_in(minutes):
        return time.monotonic() + minutes * 60, \
            [one for one in sorted({minutes, 5, 1}, reverse=True) if 0 < one <= minutes]
    while not asked:
        if stop.exists() and (ending is None or again):
            again, (ending, warnings) = False, close_in(int(stop.read_text("ascii")))
        elif ending is None and restart.exists():
            again, (ending, warnings) = True, close_in(int(restart.read_text("ascii")))
        elif ending is None and due and datetime.now() >= due:
            again, (ending, warnings) = True, close_in(WARN_MINUTES)
        now = time.monotonic()
        while warnings and now >= ending - warnings[0] * 60:
            world.say(f"{'st_s3_restarting' if again else 'st_s3_closing'} {warnings.pop(0)}")
        if ending is not None and now >= ending:
            break
        if say.exists():
            text = say.read_text("utf-8")
            insist(say.unlink)
            world.say(text)
        if emission.exists():
            insist(emission.unlink)
            world.emission(60)
        world.step()
        if time.monotonic() >= written + 2:
            written = time.monotonic()
            with suppress(OSError):  # somebody reads it
                publish(status, json.dumps(world.status(), indent=1).encode())
        time.sleep(0.05)
    print("Restarting" if again and not asked else "Stopping", flush=True)
    world.close()
    with suppress(OSError):
        publish(status, json.dumps(world.status(), indent=1).encode())
    insist(lambda: restart.unlink(missing_ok=True))
    print("Everything is saved", flush=True)
    return again and not asked


def ports(config):
    """All that players come to: one of each map, then those of the dungeons."""
    return range(config["port"], Settings(config).ports.stop)


def run(root):
    config = json.loads((root / "world.json").read_text("utf-8"))
    for name in REQUESTS:
        (root / name).unlink(missing_ok=True)
    sys.stdout = Log(root / "world.log")
    asked = []
    for name in ("SIGINT", "SIGBREAK", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):  # each system has its own
            signal.signal(getattr(signal, name), lambda *_: asked.append(1))
    database = Database.of(config)
    doors = Doors(ports(config)).start() if config.get("open_router") else None
    print("Opening the database", flush=True)
    database.open()
    while True:
        try:
            if not serve(root, database, config.get("restart_at"), asked):
                break
        except DatabaseLost as error:  # between two rounds. The maps go on, and resume finds them.
            print(error, flush=True)
        while not asked:
            try:
                database.open()
                break
            except (DatabaseLost, *FAULTS) as error:
                print(error, flush=True)
                time.sleep(5)
        if asked:  # maps that still run are found by the next coordinator
            break
    database.close()
    if doors:
        doors.end()
    (root / "stop.txt").unlink(missing_ok=True)


def status(root):
    state = json.loads((root / "status.json").read_text("utf-8"))
    print(state["time"], " players", sum(one["players"] for one in state["maps"]), " at the door", state["waiting"])
    for one in state["maps"]:
        print(f"  {one['level']:<22} {one['port']}  {one['state']:<9} {one['players']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["run", "status", "emission", "say", "stop", "restart"])
    parser.add_argument("root", type=Path)
    parser.add_argument("text", nargs="?", help="what to say")
    parser.add_argument("--minutes", type=int, default=0, help="how long to warn the players before the stop")
    a = parser.parse_args()
    root = a.root.resolve(strict=True)
    if a.action == "run":
        run(root)
    elif a.action == "status":
        status(root)
    elif a.action == "emission":
        (root / "emission.txt").touch()
    elif a.action == "say":
        if not a.text or len(a.text) > 200:
            parser.error("say what? Up to 200 characters")
        publish(root / "say.txt", a.text.encode("utf-8"))
    else:
        request = root / (a.action + ".txt")
        publish(request, str(a.minutes).encode("ascii"))
        wait_for(lambda: not request.exists(), "the world to " + a.action, 300 + a.minutes * 60)
        status(root)

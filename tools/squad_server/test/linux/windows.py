"""Connect the stock Windows QA client with rendering to a disposable native Linux map."""
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

from bridge import bridge


TEST = Path(__file__).resolve().parents[1]


def validate(game, output):
    if os.name != "nt" or re.search(r"\s", f"{TEST}{game}{output.resolve()}"):
        raise ValueError("use Windows with QA paths without spaces")
    root = game.parent
    config = json.loads((root / "world.json").read_text("utf-8"))
    if (game.name != "peer1" or not config["database"].endswith("-qa")
            or "-s3_loopback" not in config.get("server_flags", []) or (root / "live.json").exists()
            or (game / "s3-headless-only.txt").exists()
            or (game / "s3-instance.txt").read_text("ascii").split() != ["peer1", "online"]
            or b"xrr_player_name SquadQA1" not in (game / "appdata/user.ltx").read_bytes().splitlines()
            or not (game / "bin/AnomalyDX11AVX.exe").is_file()):
        raise ValueError("need the full peer1 (SquadQA1) of a stopped loopback QA world")
    return "s3-qa-" + uuid4().hex


def launch(game, sync, port, run):
    if not re.fullmatch("[a-f0-9]{32}", run):
        raise ValueError("invalid run id")
    binary = game / "bin/AnomalyDX11AVX.exe"
    flags = ["-nointro", "-no_focus", "-silent_error_mode", "-s3_hidden", "-s3_ingame",
             "-xrr_role", "peer1", "-xrr_peers", "2", "-xrr_connect", f"127.0.0.1:{port}",
             "-xrr_test", str(TEST / "travel.lua"), "-s3_run", run, "-s3_sync", str(sync), "-xrr_repl", str(sync)]
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    env = dict(os.environ, ALSOFT_DRIVERS="null", ALSOFT_CONF=str(TEST / "alsoft.ini"))
    return subprocess.Popen([binary, *flags], cwd=binary.parent, startupinfo=startup, env=env)


def client(container, name, game, output, port, count, number):
    sync = output / "sync"
    start = sync / f"launch-{number}"
    while not start.exists():
        if container.poll() is not None:
            raise RuntimeError("Linux stopped before the Windows client launch")
        time.sleep(.1)
    run = start.read_text("ascii").strip()
    app = game / "appdata"
    marker = app / "s3-travel-local.txt"
    if marker.is_file():
        marker.replace(output / f"previous-travel-{number}.txt")
    with bridge(name, port, count) as ended:
        with launch(game, sync, port, run) as child:
            print("Started graphical Windows client", child.pid, flush=True)
            try:
                while child.poll() is None:
                    if ended.wait(.1) or container.poll() is not None:
                        raise RuntimeError("lost Linux container or UDP bridge")
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=30)
        log = max((app / "logs").glob("xray*.log"), key=lambda f: f.stat().st_mtime_ns)
        data = log.read_bytes()
        if (child.returncode or b"DONE ok failures=0" not in data or b"leave confirmed=1" not in data
                or b"[s3headless] stage=" in data or b"NullRenderer" in data
                or b"GPU [vendor:" not in data or run.encode() not in data):
            raise RuntimeError(f"Windows client failed, check the peer1 QA log (exit {child.returncode})")
        (output / f"windows-{number}.log").write_bytes(data)
    # The Linux driver waits for this acknowledgement after the game exits.
    (sync / f"finished-{number}").touch(exist_ok=False)


def supervise(container, name, game, output, port, round_trip, restart):
    try:
        for index in range(1 + int(restart)):
            client(container, name, game, output.resolve(), port, 2 if round_trip else 1, index)
        return container.wait(timeout=150)
    finally:
        if container.poll() is None:
            subprocess.run(["docker", "stop", "-t", "5", name], timeout=30, check=False)

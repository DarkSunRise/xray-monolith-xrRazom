"""Runs inside a disposable, offline Linux container. Windows binaries via Wine."""
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tarfile
import time
from uuid import uuid4

from roster import parse_roster


HOME, OUT, QA = Path.home(), Path("/out"), Path("/qa")
SYNC = HOME / "sync"
SERVER, CLIENT = "server", "peer1"
APP = HOME / SERVER / "appdata"
RUN = uuid4().hex
WINE = "/usr/lib/wine/wine64"
EXE = {SERVER: "Squad3Server.exe", CLIENT: "AnomalyDX11AVX.exe"}
processes = {}
LOCAL = Path("/content") if "--local-data" in sys.argv else None


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def publish(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="ascii")
    tmp.replace(path)


def prepare(role):
    source, game = QA / role, HOME / role
    app = game / "appdata"
    for subdir in ("logs", "savedgames", "screenshots", "shaders_cache"):
        (app / subdir).mkdir(parents=True)
    for name in ("db", "gamedata"):
        target = LOCAL / role if LOCAL and name == "gamedata" else source / name
        (game / name).symlink_to(target, target_is_directory=True)
    (game / "bin").mkdir()
    for name in ("fsgame.ltx", "appdata/user.ltx"):
        shutil.copyfile(source / name, game / name)
    for f in (source / "bin").iterdir():
        if f.name == EXE[role] or f.suffix.lower() in (".dll", ".ini", ".txt"):
            shutil.copyfile(f, game / "bin" / f.name)
    for f in (QA / "crt").glob("*.dll"):
        shutil.copyfile(f, game / "bin" / f.name)
    if role == SERVER:
        for ext in ("scoc", "scop"):
            name = "s3_world." + ext
            shutil.copyfile(QA / name, app / "savedgames" / name)
        publish(app / "s3-command.txt", "")


def launch(role, flags):
    print("Starting", role, flush=True)
    start = time.monotonic()
    with (OUT / f"{role}.wine.log").open("wb") as stream:
        processes[role] = subprocess.Popen(
            [WINE, EXE[role], "-nointro", "-no_focus", "-silent_error_mode", "-s3_profile", *flags],
            cwd=HOME / role / "bin", stdout=stream, stderr=subprocess.STDOUT)
    return start


def wait_for(test, what, seconds=300):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = test()
        if result:
            return result
        for role, child in processes.items():
            check(child.poll() is None, f"{role} exited early ({child.returncode}) during {what}")
        time.sleep(0.1)
    raise TimeoutError(what)


def read(path):
    return path.read_text("cp1251", errors="replace") if path.exists() else ""


def server(command, response):
    status = APP / "s3-status.txt"
    previous = len(read(status))
    if command:
        publish(APP / "s3-command.txt", command)
    wait_for(lambda: response in read(status)[previous if command else 0:].splitlines(), response)


def client(number, command=None):
    prefix = SYNC / f"peer1-{number}"
    if command:
        publish(prefix.with_suffix(".cmd"), command)

    def answer():
        text = read(prefix.with_suffix(".out"))
        if text.endswith("end=\n"):
            return dict(line.split("=", 1) for line in text.splitlines())
    result = wait_for(answer, command or "join")
    check("error" not in result and result["map"] == "l01_escape", "failed QA command")
    return result


def finish(role):
    check(processes[role].wait(timeout=90) == 0, f"{role} failed at exit")
    del processes[role]
    log, = (HOME / role / "appdata/logs").glob("xray*.log")
    data = log.read_bytes()
    for marker in (b"NullRenderer", b"no render window", b"sound events only", b"NPC hearing callback delivered"):
        check(marker in data, f"missing {marker!r} in {role}")
    return data


def sample():
    # Linux RSS and private resident pages differ from Windows PrivateUsage.
    # Exclude wineserver, the Python driver and the prefix setup processes.
    samples = {role: [] for role in EXE}
    for _ in range(5):
        for role, child in processes.items():
            check(child.poll() is None, f"{role} exited when sampling")
            proc = Path("/proc") / str(child.pid)
            status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
            reading = {"rss_mib": int(status["VmRSS"].split()[0]) / 1024,
                       "peak_rss_mib": int(status["VmHWM"].split()[0]) / 1024,
                       "threads": int(status["Threads"])}
            try:
                pages = (proc / "smaps_rollup").read_text()
            except (FileNotFoundError, PermissionError):
                pass
            else:
                private = sum(int(line.split()[1]) for line in pages.splitlines()
                              if line.startswith(("Private_Clean:", "Private_Dirty:")))
                reading["private_resident_mib"] = private / 1024
            samples[role].append(reading)
        time.sleep(0.2)
    return {role: {k: round(statistics.median(r[k] for r in rows), 2)
                   for k in set.intersection(*(set(r) for r in rows))}
            for role, rows in samples.items()}


def loaded_modules():
    prefixes = ("d3d", "dxgi", "dinput", "opengl", "vulkan", "sl.", "discord", "steam_api", "soft_oal", "openal")
    result = {}
    for role, child in processes.items():
        rows = (Path("/proc") / str(child.pid) / "maps").read_text(errors="replace").splitlines()
        names = {line.rsplit("/", 1)[-1].lower() for line in rows if "/" in line}
        result[role] = sorted(name for name in names if name.startswith(prefixes) and name.endswith(".dll"))
    return result


def smoke(port):
    setup = {}
    if LOCAL:
        start = time.monotonic()
        with tarfile.open(fileobj=sys.stdin.buffer, mode="r|", bufsize=1024**2) as archive:
            archive.extractall(LOCAL, filter="data")
        while sys.stdin.buffer.read(1024**2):
            pass
        setup = dict(stage_s=round(time.monotonic() - start, 3),
                     stage_mib=round(shutil.disk_usage(LOCAL).used / 2**20, 2))
        print("Temporary Linux data", setup)
    SYNC.mkdir()
    for role in EXE:
        prepare(role)
    wine = subprocess.check_output([WINE, "--version"], text=True).strip()
    print(wine, "display", bool(os.getenv("DISPLAY")))
    with (OUT / "prefix.log").open("wb") as stream:
        subprocess.run([WINE, "wineboot.exe", "-i"], stdout=stream, stderr=subprocess.STDOUT, timeout=100, check=True)
    host = ["-s3_server", "-s3_bench", "-s3_travel", "-s3_ingame", "-s3_loopback", "-s3_load", "s3_world"]
    start = launch(SERVER, host)
    server(None, "travel level l01_escape")
    server(None, "connected 0")
    result = {**setup, "wine": wine, "display": bool(os.getenv("DISPLAY")),
              "server_start_s": round(time.monotonic() - start, 3)}
    print("Cordon ready", result["server_start_s"])
    publish(APP / "s3-squads.txt", "")
    server("squads", "squads ok")
    server("travel seed SquadQA1 0", "travel seed ok")
    publish(SYNC / "join", RUN)
    sync = "Z:" + str(SYNC).replace("/", "\\")
    peer = ["-s3_hidden", "-s3_headless", "-s3_ingame", "-xrr_role", CLIENT,
            "-xrr_peers", "2", "-xrr_connect", f"127.0.0.1:{port}",
            "-xrr_test", r"Z:\qa\travel.lua", "-s3_run", RUN, "-s3_sync", sync, "-xrr_repl", sync]
    start = launch(CLIENT, peer)
    initial = client(0)
    check(initial["marker"] == "false", "expected a new character")
    result["client_start_s"] = round(time.monotonic() - start, 3)
    print("Client entered Cordon", result["client_start_s"])
    client(1, "seed 10000 0.91 1")
    time.sleep(5)
    observed = client(2, "observe")
    check(observed["marker"] == "true" and float(observed["cash"]) == float(initial["cash"]) + 10000
          and float(observed["rounds"]) == 5, "seed not applied")
    result["processes"] = sample()
    result["optional_modules"] = loaded_modules()
    server("save", "saved s3_world")
    after = client(3, "done")
    check(observed["items"] == after["items"], "inventory changed during save")
    data = finish(CLIENT)
    check(b"DONE ok failures=0" in data and b"leave confirmed=1" in data, "unclean leave")
    server("stop", "stopping")
    finish(SERVER)
    result.update(save=True, inventory=True, clean_exit=True)
    if "--restart" in sys.argv:
        print("Restarting both games from the new checkpoint")
        for role in EXE:
            log, = (HOME / role / "appdata/logs").glob("xray*.log")
            shutil.copyfile(log, OUT / f"{role}.first.log")
            log.rename(HOME / role / "first.log")
            (OUT / f"{role}.wine.log").rename(OUT / f"{role}.first.wine.log")
        (APP / "s3-status.txt").rename(APP / "first-status.txt")
        publish(APP / "s3-command.txt", "")
        identity = parse_roster((APP / "savedgames/s3_world.xrr_peers").read_bytes())["SquadQA1"].netid
        start = launch(SERVER, host)
        server(None, "travel level l01_escape")
        server(None, "connected 0")
        result["server_restart_s"] = round(time.monotonic() - start, 3)
        server(f"travel open SquadQA1 {identity}", "travel open ok")
        publish(APP / "s3-squads.txt", "")
        server("squads", "squads ok")
        publish(SYNC / "peer1.seq", "4")
        publish(SYNC / "join", RUN)
        start = launch(CLIENT, peer)
        restored = client(4)
        result["client_restart_s"] = round(time.monotonic() - start, 3)
        for field in ("cash", "items", "rounds", "marker"):
            check(after[field] == restored[field], f"{field} changed across restart")
        for field, tolerance in (("wear", 0.002), ("hp", 0.02)):
            check(abs(float(after[field]) - float(restored[field])) <= tolerance, f"{field} changed across restart")
        time.sleep(5)
        result["restarted_processes"] = sample()
        client(5, "done")
        data = finish(CLIENT)
        check(b"DONE ok failures=0" in data and b"leave confirmed=1" in data, "unclean second leave")
        server("stop", "stopping")
        finish(SERVER)
        result["restored"] = True
    (OUT / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS", result)


if __name__ == "__main__":
    try:
        smoke(int(sys.argv[1]))
    finally:
        for child in processes.values():
            if child.poll() is None:
                child.terminate()
        if (APP / "s3-status.txt").is_file():
            shutil.copyfile(APP / "s3-status.txt", OUT / "s3-status.txt")
        for role in EXE:
            for path in (HOME / role / "appdata/logs").glob("xray*.log"):
                shutil.copyfile(path, OUT / f"{role}.log")

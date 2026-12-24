"""Exercise the same game and checkpoint contract under Wine and on native Linux."""
import json
import os
from pathlib import Path
import shutil
import stat
import statistics
import subprocess
import sys
import tarfile
import time
from uuid import uuid4

from travel.roster import parse_roster
from headless_results import verify_log, wine_driver_counts, wine_media_modules


HOME, OUT, QA = Path.home(), Path("/out"), Path("/qa")
WINDOWS_CLIENT = "--windows-client" in sys.argv
SYNC = (OUT if WINDOWS_CLIENT else HOME) / "sync"
SERVER, CLIENT = "server", "peer1"
APP = HOME / SERVER / "appdata"
RUN = uuid4().hex
WINE = "/usr/lib/wine/wine64"
NATIVE = "--native-engine" in sys.argv
BACKEND = "native" if NATIVE else "wine"
EXE = {SERVER: "Squad3Server.exe", CLIENT: "AnomalyDX11AVX.exe"}
if WINDOWS_CLIENT:
    del EXE[CLIENT]
if "--round-trip" in sys.argv:
    import roundtrip
    EXE["bar"] = EXE[SERVER]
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
    if LOCAL and (source / "direct").is_dir():
        for folder in (source / "direct").iterdir():
            (LOCAL / role / folder.name).symlink_to(folder, target_is_directory=True)
    for name in ("db", "gamedata"):
        target = LOCAL / role if LOCAL and name == "gamedata" else source / name
        if LOCAL and "--stage-archives" in sys.argv:
            target = LOCAL / role / name
            check(target.is_dir(), f"missing staged {name}")
        (game / name).symlink_to(target, target_is_directory=True)
    (game / "bin").mkdir()
    for name in ("fsgame.ltx", "appdata/user.ltx"):
        shutil.copyfile(source / name, game / name)
    if NATIVE:
        binary = game / "bin/s3_sim"
        shutil.copyfile(QA / "engine/s3_sim", binary)
        binary.chmod(0o700)
        with binary.open("rb") as stream:
            check(stream.read(5) == b"\x7fELF\x02", "expected a native ELF64 engine")
    else:
        for f in (source / "bin").iterdir():
            if f.name == EXE[role] or f.suffix.lower() in (".dll", ".ini", ".txt"):
                shutil.copyfile(f, game / "bin" / f.name)
        for f in (QA / "crt").glob("*.dll"):
            shutil.copyfile(f, game / "bin" / f.name)
    if role != CLIENT:
        pristine = QA if role == SERVER else source
        for ext in ("scoc", "scop"):
            name = "s3_world." + ext
            shutil.copyfile(pristine / name, app / "savedgames" / name)
        publish(app / "s3-command.txt", "")


class WindowsClient:
    """The host driver owns the process and verifies the DX11 and leave records."""
    started = 0

    def __init__(self):
        number = WindowsClient.started
        WindowsClient.started += 1
        self.finished = SYNC / f"finished-{number}"
        self.returncode = None
        publish(SYNC / f"launch-{number}", RUN)

    def poll(self):
        if self.finished.exists():
            self.returncode = 0
        return self.returncode

    def wait(self, timeout):
        until = time.monotonic() + timeout
        while self.poll() is None:
            if time.monotonic() >= until:
                raise TimeoutError("Windows client exit")
            time.sleep(.1)
        return self.returncode


def launch(role, flags):
    print("Starting", role, flush=True)
    start = time.monotonic()
    if WINDOWS_CLIENT and role == CLIENT:
        processes[role] = WindowsClient()
        return start
    program = ["./s3_sim"] if NATIVE else [WINE, EXE[role]]
    env = dict(os.environ, LD_LIBRARY_PATH="/qa/engine") if NATIVE else None
    with (OUT / f"{role}.{BACKEND}.log").open("wb") as stream:
        processes[role] = subprocess.Popen(
            [*program, "-nointro", "-no_focus", "-silent_error_mode", "-s3_profile", *flags], env=env,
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


def client(number, command=None, level="l01_escape"):
    prefix = SYNC / f"peer1-{number}"
    if command:
        publish(prefix.with_suffix(".cmd"), command)

    def answer():
        text = read(prefix.with_suffix(".out"))
        if text.endswith("end=\n"):
            return dict(line.split("=", 1) for line in text.splitlines())
    result = wait_for(answer, command or "join")
    check("error" not in result and result["map"] == level, "failed QA command on " + level)
    return result


def finish(role):
    check(processes[role].wait(timeout=90) == 0, f"{role} failed at exit")
    del processes[role]
    if WINDOWS_CLIENT and role == CLIENT:
        return None
    log, = (HOME / role / "appdata/logs").glob("xray*.log")
    data = log.read_bytes()
    verify_log(data, 6, role, native=NATIVE)
    return data


def sample():
    # Linux RSS and private resident pages differ from Windows PrivateUsage.
    # Exclude wineserver, the Python driver and the prefix setup processes.
    samples = {role: [] for role in processes if role in EXE}
    for _ in range(5):
        for role, child in processes.items():
            check(child.poll() is None, f"{role} exited when sampling")
            if role not in samples:
                continue
            proc = Path("/proc") / str(child.pid)
            status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
            reading = {"rss_mib": int(status["VmRSS"].split()[0]) / 1024,
                       "peak_rss_mib": int(status["VmHWM"].split()[0]) / 1024,
                       "threads": int(status["Threads"])}
            # A mapping can outlive the file descriptor. These are local Linux
            # counts for the Wine child, without the separate wineserver process.
            reading["file_descriptors"] = sum(1 for _ in (proc / "fd").iterdir())
            mappings = (proc / "maps").read_text(errors="replace").splitlines()
            if NATIVE:
                check((proc / "exe").resolve().name == "s3_sim", "wrong game executable")
            else:
                reading.update(wine_driver_counts(mappings))
            names = (line.split(None, 5) for line in mappings)
            reading["mapped_omf_files"] = len({fields[5] for fields in names
                                               if len(fields) == 6 and fields[5].lower().endswith(".omf")})
            try:
                pages = (proc / "smaps_rollup").read_text()
            except (FileNotFoundError, PermissionError):
                pass
            else:
                private = sum(int(line.split()[1]) for line in pages.splitlines()
                              if line.startswith(("Private_Clean:", "Private_Dirty:")))
                reading["private_resident_mib"] = private / 1024
                for line in pages.splitlines():
                    if line.startswith("Pss:"):
                        reading["pss_mib"] = int(line.split()[1]) / 1024
            samples[role].append(reading)
        time.sleep(0.2)
    return {role: {k: round(statistics.median(r[k] for r in rows), 2)
                   for k in set.intersection(*(set(r) for r in rows))}
            for role, rows in samples.items()}


def loaded_modules():
    result = {}
    for role, child in processes.items():
        if role not in EXE:
            continue
        rows = (Path("/proc") / str(child.pid) / "maps").read_text(errors="replace").splitlines()
        if NATIVE:
            names = {Path(row.split(None, 5)[5]).name.lower() for row in rows if len(row.split(None, 5)) == 6}
            result[role] = sorted(n for n in names if n.startswith(
                ("wine", "libx11.", "libwayland", "libgl.", "libegl.", "libvulkan", "libopenal", "libasound"))
                or n.endswith((".dll", ".exe")))
        else:
            result[role] = wine_media_modules(rows)
    return result


def container_memory():
    # Cgroup v2 in the container's own namespace. current covers all tasks,
    # kernel overhead and file cache. shmem is part of file, not additive.
    root = Path("/sys/fs/cgroup")
    try:
        if "0::/" not in Path("/proc/self/cgroup").read_text().splitlines():
            return {}
        values = {k: (root / ("memory." + k)).read_text().strip() for k in ("current", "max")}
        for key in ("peak", "swap.current", "swap.max", "swap.peak"):
            path = root / ("memory." + key)
            if path.is_file():
                values[key.replace(".", "_")] = path.read_text().strip()
        counts = {}
        for line in (root / "memory.stat").read_text().splitlines():
            key, value = line.split()
            if key in ("anon", "file", "shmem"):
                values[key] = value
            if key in ("pgmajfault", "workingset_refault_file"):
                counts[key] = int(value)
        events = root / "memory.events"
        if events.is_file():
            for line in events.read_text().splitlines():
                key, value = line.split()
                if key in ("max", "oom", "oom_kill"):
                    counts[key + "_events"] = int(value)
        sizes = {key + "_mib": round(int(value) / 2**20, 2) for key, value in values.items() if value.isdecimal()}
        return sizes | counts
    except OSError:
        return {}


def check_processes(result, prefix=""):
    result[prefix + "processes"] = sample()
    modules = loaded_modules()
    result[prefix + "optional_modules"] = modules
    check(not any(modules.values()), "a simulation loaded an optional media or graphics DLL")
    group = result[prefix + "cgroup"] = container_memory()
    check(not group.get("oom_events") and not group.get("oom_kill_events"), "out of memory in QA container")


def same_character(before, after):
    for field in ("cash", "items", "rounds", "marker"):
        check(before[field] == after[field], f"{field} changed")
    for field, tolerance in (("wear", 0.002), ("hp", 0.02)):
        check(abs(float(before[field]) - float(after[field])) <= tolerance, f"{field} changed")


def visit_bar(world, port, host_flags, observed, result):
    started = launch("bar", host_flags)
    bar = roundtrip.attach(world, HOME / "bar/appdata", processes["bar"], "l05_bar", port + 1)
    result["bar_start_s"] = round(time.monotonic() - started, 3)
    print("Bar ready", result["bar_start_s"])
    identities = []
    route = (("l05_bar", "230.95 -3.79 128.78", "bar_"), ("l01_escape", "-221 -20 -168", "return_"))
    for number, (level, xyz, prefix) in enumerate(route, 3):
        started = time.monotonic()
        publish(SYNC / f"peer1-{number}.cmd", f"guide {level} {xyz} crowd")
        identities.append(roundtrip.transfer(world, level, processes[CLIENT]))
        arrived = client(number, level=level)
        result[prefix + "request_to_answer_s"] = round(time.monotonic() - started, 3)
        same_character(observed, arrived)
        print("Travel confirmed", level, result[prefix + "request_to_answer_s"])
        time.sleep(5)
        check_processes(result, prefix)
    check(identities[0] == identities[1], "the returning player has a different identity")
    bar.stop()
    finish("bar")
    result.update(round_trip=True, postgres_owner_checked=True)
    return arrived


def native_load(port):
    """Two protocol-only Linux peers, observed by the full game."""
    for nick in ("S3Bot01", "S3Bot02"):
        server(f"travel seed {nick} 0", "travel seed ok")
    log, = (HOME / CLIENT / "appdata/logs").glob("xray*.log")
    binary = HOME / SERVER / "bin/S3Load"
    shutil.copyfile(QA / "native/S3Load", binary)
    binary.chmod(0o700)
    with binary.open("rb") as stream:
        check(stream.read(5) == b"\x7fELF\x02", "expected a native ELF64 load driver")
    publish(HOME / SERVER / "s3-instance.txt", "server online")
    run = subprocess.run([binary, "--profile", log, "--port", str(port), "--players", "2", "--observers", "1",
                          "--online", "stalker", "--level", "l01_escape", "--home", "-221,-19.9,-168.2",
                          "--seconds", "8", "--tags", "1", "--shots", "1"],
                         cwd=binary.parent, env=dict(os.environ, LD_LIBRARY_PATH="/qa/native"),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    (OUT / "native-load.log").write_bytes(run.stdout)
    check(run.returncode == 0 and b"status=PASS" in run.stdout, "native load driver failed, see native-load.log")
    print("Native ELF64 network peers passed")


def smoke(port, world=None):
    setup = {}
    if LOCAL:
        start = time.monotonic()
        with tarfile.open(fileobj=sys.stdin.buffer, mode="r|", bufsize=1024**2) as archive:
            archive.extractall(LOCAL, filter="data")
        while sys.stdin.buffer.read(1024**2):
            pass
        # Only the new tmpfs exists here. The read-only host directories
        # are linked later by prepare(). Protect shared inodes in the tmpfs
        # just like the originals in the direct-mount test.
        for entry in LOCAL.rglob("*"):
            meta = entry.lstat()
            if stat.S_ISREG(meta.st_mode) and (meta.st_nlink > 1 or "--stage-archives" in sys.argv) and meta.st_mode & 0o222:
                entry.chmod(meta.st_mode & ~0o222)
        setup = dict(stage_s=round(time.monotonic() - start, 3),
                     stage_mib=round(shutil.disk_usage(LOCAL).used / 2**20, 2))
        if "--stage-archives" in sys.argv:
            setup["archives_in_tmpfs"] = True
        print("Temporary Linux data", setup)
    SYNC.mkdir()
    for role in EXE:
        prepare(role)
    if NATIVE:
        setup["engine"] = "linux-x86_64"
        setup["client"] = "windows-dx11" if WINDOWS_CLIENT else "linux-x86_64"
        print("Native Linux", "display", bool(os.getenv("DISPLAY")))
    else:
        setup["wine"] = subprocess.check_output([WINE, "--version"], text=True).strip()
        print(setup["wine"], "display", bool(os.getenv("DISPLAY")))
        with (OUT / "prefix.log").open("wb") as stream:
            subprocess.run([WINE, "wineboot.exe", "-i"], stdout=stream, stderr=subprocess.STDOUT, timeout=100, check=True)
    host = ["-s3_server", "-s3_bench", "-s3_travel", "-s3_ingame", "-s3_loopback", "-s3_load", "s3_world"]
    start = launch(SERVER, host)
    server(None, "travel level l01_escape")
    server(None, "connected 0")
    result = {**setup, "display": bool(os.getenv("DISPLAY")),
              "server_start_s": round(time.monotonic() - start, 3)}
    print("Cordon ready", result["server_start_s"])
    if world is not None:
        roundtrip.attach(world, APP, processes[SERVER], "l01_escape", port)
    else:
        publish(APP / "s3-squads.txt", "")
        server("squads", "squads ok")
    server("travel seed SquadQA1 0", "travel seed ok")
    publish(SYNC / "join", RUN)
    sync = str(SYNC) if NATIVE else "Z:" + str(SYNC).replace("/", "\\")
    script = "/qa/travel.lua" if NATIVE else r"Z:\qa\travel.lua"
    # Headless itself must suppress windows, even without the hidden QA switch.
    peer = ["-s3_headless", "-s3_ingame", "-xrr_role", CLIENT,
            "-xrr_peers", "2", "-xrr_connect", f"127.0.0.1:{port}",
            "-xrr_test", script, "-s3_run", RUN, "-s3_sync", sync, "-xrr_repl", sync]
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
    check_processes(result)
    if "--native-load" in sys.argv:
        native_load(port)
        result["native_network_peers"] = 2
    done = 3
    if world is not None:
        observed = visit_bar(world, port, host, observed, result)
        done += 2
    server("save", "saved s3_world")
    after = client(done, "done")
    check(observed["items"] == after["items"], "inventory changed during save")
    data = finish(CLIENT)
    if data is not None:
        check(b"DONE ok failures=0" in data and b"leave confirmed=1" in data, "unclean leave")
    server("stop", "stopping")
    finish(SERVER)
    result.update(save=True, inventory=True, clean_exit=True)
    if "--restart" in sys.argv:
        print("Restarting both games from the new checkpoint")
        for role in (SERVER, CLIENT):
            if role not in EXE:
                continue
            log, = (HOME / role / "appdata/logs").glob("xray*.log")
            shutil.copyfile(log, OUT / f"{role}.first.log")
            log.rename(HOME / role / "first.log")
            (OUT / f"{role}.{BACKEND}.log").rename(OUT / f"{role}.first.{BACKEND}.log")
        (APP / "s3-status.txt").rename(APP / "first-status.txt")
        publish(APP / "s3-command.txt", "")
        identity = parse_roster((APP / "savedgames/s3_world.xrr_peers").read_bytes())["SquadQA1"].netid
        start = launch(SERVER, host)
        server(None, "travel level l01_escape")
        server(None, "connected 0")
        result["server_restart_s"] = round(time.monotonic() - start, 3)
        if world is not None:
            roundtrip.attach(world, APP, processes[SERVER], "l01_escape", port)
            check(world.store.location(identity) == "l01_escape", "wrong map after reconciliation")
            check(world.store.record(identity).netid == identity, "wrong character after reconciliation")
            result["postgres_reconciled"] = True
        else:
            server(f"travel open SquadQA1 {identity}", "travel open ok")
            publish(APP / "s3-squads.txt", "")
            server("squads", "squads ok")
        publish(SYNC / "peer1.seq", str(done + 1))
        publish(SYNC / "join", RUN)
        start = launch(CLIENT, peer)
        restored = client(done + 1)
        result["client_restart_s"] = round(time.monotonic() - start, 3)
        same_character(after, restored)
        time.sleep(5)
        check_processes(result, "restarted_")
        client(done + 2, "done")
        data = finish(CLIENT)
        if data is not None:
            check(b"DONE ok failures=0" in data and b"leave confirmed=1" in data, "unclean second leave")
        server("stop", "stopping")
        finish(SERVER)
        result["restored"] = True
    result["ode_lcp_messages"] = sum(path.read_bytes().count(b"ODE Message 3: LCP internal error")
                                      for path in OUT.glob(f"*.{BACKEND}.log"))
    (OUT / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS", result)


if __name__ == "__main__":
    try:
        if "--round-trip" in sys.argv:
            # Saved characters continue to occupy slots after a clean disconnect.
            # Both optional network peers stay on Cordon when the player travels.
            capacity = 3 if "--native-load" in sys.argv else 2
            with roundtrip.temporary_world(capacity=capacity) as world:
                smoke(int(sys.argv[1]), world)
        else:
            smoke(int(sys.argv[1]))
    finally:
        for role, child in processes.items():
            if role in EXE and child.poll() is None:
                child.terminate()
        if (APP / "s3-status.txt").is_file():
            shutil.copyfile(APP / "s3-status.txt", OUT / "s3-status.txt")
        for role in EXE:
            for path in (HOME / role / "appdata/logs").glob("xray*.log"):
                shutil.copyfile(path, OUT / f"{role}.log")

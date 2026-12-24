"""Launch an isolated Linux game smoke test from a stopped QA lab."""
import argparse
import json
from pathlib import Path
import subprocess
import tarfile
import time


HERE = Path(__file__).resolve().parent
IMAGE = "squad3-qa-wine:local"
TRAVEL_IMAGE = "squad3-qa-wine-travel:local"
NATIVE_IMAGE = "squad3-qa-native:local"
CORDON = "l01_escape"
BAR = "l05_bar"
RUNTIME = ("concrt140", "msvcp140", "vcruntime140", "vcruntime140_1")
# In a packed installation these directories contain a handful of large
# files. Keep them on read-only mounts, stage the high fan-out trees.
BULK = ("db", "spawns", "levels", "patches", "main")


def mount(source, target, writable=False):
    source = source.resolve(strict=True)
    if "," in str(source):
        raise ValueError("use a path without commas for Docker mounts")
    return ["--mount", f"type=bind,source={source},target={target}" + ("" if writable else ",readonly")]


def stream_data(stream, games, budget_gib=25, direct=(), archives=False):
    """Stream game data without linking or modifying any of the donor files."""
    limit = budget_gib * 2**30
    shared = {}
    with tarfile.open(fileobj=stream, mode="w|", bufsize=1024**2, dereference=False) as archive:
        archive.copybufsize = 1024**2

        def checked(info):
            relative = Path(info.name).relative_to(role)
            source = game / relative if archives else game / "gamedata" / relative
            if info.isdir() and source.is_junction():
                raise ValueError("use a regular installation without junctions")
            if not (info.isfile() or info.isdir() or info.islnk()):
                raise ValueError(f"unexpected link or device under {info.name}")
            # A packed installation still has thousands of separate copies
            # of identical configs and scripts. Link only matching bytes at
            # the same relative path inside the disposable Linux filesystem.
            if (direct or archives) and info.isfile() and info.size <= 8 * 2**20:
                key = (relative, info.size)
                previous = shared.get(key)
                if previous is None:
                    shared[key] = (source, info.name)
                elif previous[0].read_bytes() == source.read_bytes():
                    info.type = tarfile.LNKTYPE
                    info.linkname = previous[1]
                    info.size = 0
            if archive.offset + info.size > limit:
                raise ValueError(f"game data exceed the {budget_gib} GiB staging budget")
            return info

        for role, game in games:
            for name in (("gamedata", "db") if archives else ("gamedata",)):
                data = game / name
                if data.is_junction() or data.is_symlink():
                    raise ValueError("use a regular installation")
                prefix = f"{role}/{name}" if archives else role
                for entry in sorted(data.iterdir()):
                    if entry.name in direct:
                        continue
                    archive.add(entry, arcname=f"{prefix}/{entry.name}", filter=checked)
                    if entry.is_dir():
                        print("Staged", prefix, entry.name, round(archive.offset / 2**30, 2), "GiB", flush=True)


def run(root, output, xvfb=False, runtime=None, local_data=False, restart=False, limit_mib=None, round_trip=False,
        stage_archives=False, native_load=None, native_engine=None, windows_client=None):
    if native_engine and (xvfb or runtime):
        raise ValueError("the native game uses neither Xvfb nor the Windows runtime")
    config = json.loads((root / "world.json").read_text("utf-8"))
    if (not config["database"].endswith("-qa") or "-s3_loopback" not in config.get("server_flags", [])
            or (root / "live.json").exists() or config["maps"][0]["level"] != CORDON):
        raise ValueError("need a stopped, loopback QA world with Cordon as entry")
    port = int(config["port"])
    games = (("server", root / "maps" / CORDON), ("peer1", root / "peer1"))
    if windows_client:
        if not (native_engine and local_data) or native_load:
            raise ValueError("--windows-client needs --native-engine and --local-data and runs without --native-load")
        import windows
        windows_client = windows_client.resolve(strict=True)
        container_name = windows.validate(windows_client, output)
        games = games[:1]
    if round_trip:
        if [m["level"] for m in config["maps"][:2]] != [CORDON, BAR] or not 1 <= port < 65535:
            raise ValueError("the round trip needs Cordon and Bar on consecutive ports")
        games += (("bar", root / "maps" / BAR),)
    packed = all((game / "db/s3/s3_001.db0").is_file() for _, game in games)
    if stage_archives and not (local_data and packed and all((g / "s3-media.txt").is_file() for _, g in games)):
        raise ValueError("--stage-archives requires --local-data and the compact CPU media")
    budget = 2 if packed and not stage_archives else 25
    direct = BULK if packed and local_data and not stage_archives else ()
    memory = 36 if local_data and (not packed or stage_archives) else 12
    if stage_archives and limit_mib is not None and limit_mib < (budget + 1) * 1024:
        raise ValueError("--stage-archives needs room for the archive tmpfs")
    if limit_mib is not None and not 0 < limit_mib <= memory * 1024:
        raise ValueError(f"--limit-mib must be positive and within the default {memory} GiB limit")
    args = ["docker", "run", "--rm", "--init", "--network", "none", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit", "1024", "--shm-size", "512m"]
    if windows_client:
        args += ["--name", container_name] + mount(HERE / "bridge.py", "/qa/bridge.py")
    if limit_mib is None:
        args += ["--memory", f"{memory}g"]
    else:
        # Bound the entire container, including Wine and the temporary files.
        args += ["--memory", f"{limit_mib}m", "--memory-swap", f"{limit_mib}m"]
    if local_data:
        args += ["--interactive", "--tmpfs", f"/content:rw,noexec,nosuid,nodev,size={budget+1}g,mode=1777"]
    for role, game in games:
        expected = "server" if role == "bar" else role
        if (game / "s3-instance.txt").read_text("ascii").split() != [expected, "online"]:
            raise ValueError("invalid QA role")
        if local_data and not (game / "s3-headless-only.txt").is_file():
            raise ValueError("--local-data needs a compact --headless-only lab")
        if direct:
            data = game / "gamedata"
            if data.is_junction() or data.is_symlink():
                raise ValueError("use a regular installation")
            for entry in data.iterdir():
                if entry.name in direct:
                    if not entry.is_dir() or entry.is_junction() or entry.is_symlink():
                        raise ValueError("unexpected link or file in bulk data")
                    args += mount(entry, f"/qa/{role}/direct/{entry.name}")
        # Never pass live profiles, LAN IDs or the world directory into Wine.
        for name in ("bin", "db", "gamedata", "fsgame.ltx", "appdata/user.ltx"):
            if native_engine and name == "bin":
                continue
            if (local_data and name == "gamedata") or (stage_archives and name == "db"):
                continue
            args += mount(game / name, f"/qa/{role}/{name}")
    pristine = root / "pristine" / CORDON
    for ext in ("scoc", "scop"):
        args += mount(pristine / f"s3_world.{ext}", f"/qa/s3_world.{ext}")
        if round_trip:
            args += mount(root / "pristine" / BAR / f"s3_world.{ext}", f"/qa/bar/s3_world.{ext}")
    args += mount(HERE / "smoke.py", "/qa/smoke.py")
    if native_engine:
        # No PE, DLL, LAN ID, profile or Steam SDK is needed.
        for name in ("s3_sim", "libGameNetworkingSockets.so"):
            args += mount(native_engine / name, "/qa/engine/" + name)
    if native_load:
        # Stage a native client and its local dependencies, never an install or profile.
        if not (native_load / "S3Load").is_file():
            raise ValueError("--native-load needs a directory with the Linux S3Load executable")
        for file in native_load.iterdir():
            if file.is_file() and (file.name == "S3Load" or ".so" in file.suffixes):
                args += mount(file, f"/qa/native/{file.name}")
    args += mount(HERE.parents[1] / "load/headless_results.py", "/qa/headless_results.py")
    travel = HERE.parents[1] / "travel"
    args += mount(travel / "roster.py", "/qa/travel/roster.py")
    if round_trip:
        args += mount(HERE / "roundtrip.py", "/qa/roundtrip.py")
        for name in ("common.py", "host.py", "store.py", "coordinator.py", "schema.sql"):
            args += mount(travel / name, "/qa/travel/" + name)
        for migration in sorted((travel / "migrations").glob("*.sql")):
            args += mount(migration, "/qa/travel/migrations/" + migration.name)
    args += mount(HERE.parent / "travel.lua", "/qa/travel.lua")
    if runtime:
        # Wine 10 lacks the TaskCollection constructor in its Concurrency Runtime.
        # Bind just the four locally installed VC redistributables this build imports.
        for name in RUNTIME:
            args += mount(runtime / (name + ".dll"), f"/qa/crt/{name}.dll")
        args += ["--env", "WINEDLLOVERRIDES=mscoree,mshtml=;" + ",".join(RUNTIME) + "=n,b"]
    output.mkdir(parents=True, exist_ok=False)
    args += mount(output, "/out", writable=True)
    args.append(NATIVE_IMAGE if native_engine else TRAVEL_IMAGE if round_trip else IMAGE)
    if xvfb:
        args += ["xvfb-run", "-a"]
    args += ["python3", "-Bu", "/qa/smoke.py", str(port)]
    if native_engine:
        args.append("--native-engine")
    if windows_client:
        args.append("--windows-client")
    if native_load:
        args.append("--native-load")
    if restart:
        args.append("--restart")
    if round_trip:
        args.append("--round-trip")
    if stage_archives:
        args.append("--stage-archives")
    if not local_data:
        return subprocess.call(args)
    start = time.monotonic()
    with subprocess.Popen(args + ["--local-data"], stdin=subprocess.PIPE) as child:
        with child.stdin as stream:
            stream_data(stream, games, budget, direct, stage_archives)
        print("Transferred game data in", round(time.monotonic() - start, 2), "seconds", flush=True)
        if windows_client:
            return windows.supervise(child, container_name, windows_client, output, port, round_trip, restart)
        return child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path, help="new directory for private local logs and results")
    parser.add_argument("--xvfb", action="store_true", help="diagnostics with an image built with --build-arg WITH_XVFB=1")
    parser.add_argument("--runtime", type=Path, help="local x64 Microsoft.VC143.CRT directory")
    parser.add_argument("--restart", action="store_true", help="restart both processes and verify the character")
    parser.add_argument("--native-load", type=Path, help="directory with the native Linux S3Load executable and shared libraries")
    parser.add_argument("--native-engine", type=Path, help="directory with s3_sim and libGameNetworkingSockets.so")
    parser.add_argument("--windows-client", type=Path, help="graphical peer1 of a stopped Windows QA lab")
    parser.add_argument("--round-trip", action="store_true", help="visit Bar and return using an ephemeral PostgreSQL")
    parser.add_argument("--stage-archives", action="store_true",
                        help="include CPU-only archives in the Linux tmpfs for an I/O control, needs 36 GiB")
    parser.add_argument("--limit-mib", type=int, help="lower the container memory limit and disable swap")
    parser.add_argument("--local-data", action="store_true",
                        help="stage loose files in a temporary Linux tmpfs, needs 12 GiB with packed media or 36 GiB otherwise")
    args = parser.parse_args()
    raise SystemExit(run(args.root.resolve(strict=True), args.output, args.xvfb, args.runtime,
                         args.local_data, args.restart, args.limit_mib, args.round_trip, args.stage_archives,
                         args.native_load, args.native_engine, args.windows_client))

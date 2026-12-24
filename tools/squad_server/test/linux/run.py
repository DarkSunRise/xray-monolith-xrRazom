"""Launch one isolated Wine smoke test from a stopped Windows QA lab."""
import argparse
import json
from pathlib import Path
import subprocess
import tarfile
import time


HERE = Path(__file__).resolve().parent
IMAGE = "squad3-qa-wine:local"
CORDON = "l01_escape"
RUNTIME = ("concrt140", "msvcp140", "vcruntime140", "vcruntime140_1")


def mount(source, target, writable=False):
    source = source.resolve(strict=True)
    if "," in str(source):
        raise ValueError("use a path without commas for Docker mounts")
    return ["--mount", f"type=bind,source={source},target={target}" + ("" if writable else ",readonly")]


def stream_data(stream, games):
    """Local Docker Desktop benchmark. Transfer common hard links only once."""
    limit = 25 * 2**30
    with tarfile.open(fileobj=stream, mode="w|", bufsize=1024**2, dereference=False) as archive:
        archive.copybufsize = 1024**2

        def checked(info):
            if info.isdir() and (game / "gamedata" / Path(info.name).relative_to(role)).is_junction():
                raise ValueError("use a regular installation without junctions")
            if not (info.isfile() or info.isdir() or info.islnk()):
                raise ValueError(f"unexpected link or device under {info.name}")
            if archive.offset + info.size > limit:
                raise ValueError("the loose data exceed the optional 25 GiB staging budget")
            return info

        for role, game in games:
            data = game / "gamedata"
            if data.is_junction() or data.is_symlink():
                raise ValueError("use a regular installation")
            for entry in sorted(data.iterdir()):
                archive.add(entry, arcname=f"{role}/{entry.name}", filter=checked)
                if entry.is_dir():
                    print("Staged", role, entry.name, round(archive.offset / 2**30, 2), "GiB", flush=True)


def run(root, output, xvfb=False, runtime=None, local_data=False, restart=False):
    config = json.loads((root / "world.json").read_text("utf-8"))
    if (not config["database"].endswith("-qa") or "-s3_loopback" not in config.get("server_flags", [])
            or (root / "live.json").exists() or config["maps"][0]["level"] != CORDON):
        raise ValueError("need a stopped, loopback QA world with Cordon as entry")
    port = int(config["port"])
    args = ["docker", "run", "--rm", "--init", "--network", "none", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit", "1024", "--memory", "36g" if local_data else "12g",
            "--shm-size", "512m"]
    games = (("server", root / "maps" / CORDON), ("peer1", root / "peer1"))
    if local_data:
        args += ["--interactive", "--tmpfs", "/content:rw,noexec,nosuid,nodev,size=26g,mode=1777"]
    for role, game in games:
        if (game / "s3-instance.txt").read_text("ascii").split() != [role, "online"]:
            raise ValueError("invalid QA role")
        if local_data and not (game / "s3-headless-only.txt").is_file():
            raise ValueError("--local-data needs a compact --headless-only lab")
        # Never pass live profiles, LAN IDs or the world directory into Wine.
        for name in ("bin", "db", "gamedata", "fsgame.ltx", "appdata/user.ltx"):
            if local_data and name == "gamedata":
                continue
            args += mount(game / name, f"/qa/{role}/{name}")
    pristine = root / "pristine" / CORDON
    for ext in ("scoc", "scop"):
        args += mount(pristine / f"s3_world.{ext}", f"/qa/s3_world.{ext}")
    args += mount(HERE / "smoke.py", "/qa/smoke.py")
    args += mount(HERE.parents[1] / "travel/roster.py", "/qa/roster.py")
    args += mount(HERE.parent / "travel.lua", "/qa/travel.lua")
    if runtime:
        # Wine 10 lacks the TaskCollection constructor in its Concurrency Runtime.
        # Bind just the four locally installed VC redistributables this build imports.
        for name in RUNTIME:
            args += mount(runtime / (name + ".dll"), f"/qa/crt/{name}.dll")
        args += ["--env", "WINEDLLOVERRIDES=mscoree,mshtml=;" + ",".join(RUNTIME) + "=n,b"]
    output.mkdir(parents=True, exist_ok=False)
    args += mount(output, "/out", writable=True)
    args.append(IMAGE)
    if xvfb:
        args += ["xvfb-run", "-a"]
    args += ["python3", "-Bu", "/qa/smoke.py", str(port)]
    if restart:
        args.append("--restart")
    if not local_data:
        return subprocess.call(args)
    start = time.monotonic()
    with subprocess.Popen(args + ["--local-data"], stdin=subprocess.PIPE) as child:
        with child.stdin as stream:
            stream_data(stream, games)
        print("Transferred loose data in", round(time.monotonic() - start, 2), "seconds", flush=True)
        return child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path, help="new directory for private local logs and results")
    parser.add_argument("--xvfb", action="store_true", help="diagnose display dependencies")
    parser.add_argument("--runtime", type=Path, help="local x64 Microsoft.VC143.CRT directory")
    parser.add_argument("--restart", action="store_true", help="restart both processes and verify the character")
    parser.add_argument("--local-data", action="store_true",
                        help="stage loose files in a disposable Linux tmpfs, requires 36 GiB Docker memory")
    args = parser.parse_args()
    raise SystemExit(run(args.root.resolve(strict=True), args.output, args.xvfb, args.runtime,
                         args.local_data, args.restart))

"""Packs the server for a Linux computer that has Docker and nothing else, see home/squad3.sh.

  python ship.py OUT              squad3-server.tar: engine, scripts, game files and settings, about 9 GiB
  python ship.py OUT --update     squad3-update.tar: only what a new version changes

Before that, test/linux/lab.py has built the engine and installed the game files for its QA worlds. They come from
there. The game files are for the owner's own computers, never publish them.
"""
import argparse
import io
import json
from pathlib import Path
import subprocess
import tarfile
import time

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parents[1]
BUILD, WORLDS, IMAGE = "squad3-linux-build", "squad3-linux-qa", "squad3-qa-world:local"
SKIP = {"test", "load", "native", "player", "__pycache__"}  # of our tools: not for running a world
OTHERS = [*(f"xrRazom/gamedata/scripts/xrr_patch_{name}.script" for name in ("pda", "quests", "companions", "meet")),
          "gamedata/scripts/dxml_core.script"]  # see provision.py
TEXT = {".sh", ".py", ".sql", ".json", ".service", ""}
ENGINE = "s3_sim", "libGameNetworkingSockets.so", "libtbb.so.12"


def ours():
    for path in sorted(TOOLS.rglob("*")):
        if path.is_file() and path.relative_to(TOOLS).parts[0] not in SKIP and "__pycache__" not in path.parts and \
                path.suffix != ".md" and not path.name.startswith("test_"):
            yield path
    for name in OTHERS:
        yield REPO / name


def add(tar, name, data, mode=0o644):
    entry = tarfile.TarInfo("squad3/" + name)
    entry.size, entry.mode, entry.mtime = len(data), mode, int(time.time())
    tar.addfile(entry, io.BytesIO(data))


def from_volume(tar, volume, folder, target, names=(".",)):
    """What a volume of the Linux lab holds, without a copy of it on Windows."""
    command = ["docker", "run", "--rm", "--network", "none", "-u", "0", "-v", f"{volume}:/from:ro", IMAGE,
               "tar", "-C", "/from/" + folder, "-cf", "-", *names]
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    with tarfile.open(fileobj=process.stdout, mode="r|") as source:
        for one in source:
            one.name = "squad3/" + (target + "/" + one.name.removeprefix("./")).removesuffix("/.")
            one.uid = one.gid = 0
            one.uname = one.gname = ""
            tar.addfile(one, source.extractfile(one) if one.isreg() else None)
    process.stdout.read()  # tar fills up its last block, and docker does not end before somebody takes that
    if process.wait():
        raise SystemExit(f"could not read {folder} of {volume}")


def ship(out, update):
    out.mkdir(parents=True, exist_ok=True)
    path = out / ("squad3-update.tar" if update else "squad3-server.tar")
    part = path.with_suffix(".part")
    with tarfile.open(part, "w", format=tarfile.GNU_FORMAT) as tar:
        for one in ours():
            data = one.read_bytes()
            add(tar, "ds/" + one.relative_to(REPO).as_posix(), data.replace(b"\r\n", b"\n") if one.suffix in TEXT else data)
        add(tar, "squad3.sh", (TOOLS / "home/squad3.sh").read_bytes().replace(b"\r\n", b"\n"), 0o755)
        settings = json.loads((TOOLS / "travel/world.json").read_text("utf-8"))
        settings.update(database_socket="/var/run/postgresql", open_router=True)
        add(tar, "world.json", json.dumps(settings, indent=1).encode())
        add(tar, "version", time.strftime("%Y-%m-%d %H:%M:%S\n").encode())
        from_volume(tar, BUILD, "portable", "build/native-linux/portable", ENGINE)
        # An update brings the text of the mods too: a player whose mods differ from the server's is refused.
        from_volume(tar, WORLDS, "source", "donor", ("gamedata/configs", "gamedata/scripts") if update else (".",))
    part.replace(path)
    print("Packed", path, f"{path.stat().st_size / 2**30:.1f} GiB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path)
    parser.add_argument("--update", action="store_true")
    a = parser.parse_args()
    ship(a.out.resolve(), a.update)

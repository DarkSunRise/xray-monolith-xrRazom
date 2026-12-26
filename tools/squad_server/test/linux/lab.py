"""A Linux computer for QA worlds, on Docker. The same scripts run in it as on Windows.

  python lab.py build                   the engine from this checkout, then its own tests
  python lab.py install SOURCE          the QA worlds from a packed simulation donor, see provision.py
  python lab.py checks [NAMES]          test/checks.py
  python lab.py online [FLAGS]          test/run_online.py on lab-online
  python lab.py crowd [FLAGS]           test/run_crowd.py on lab-crowd, with nothing else running
  python lab.py run COMMAND...          anything else, in ds
  python lab.py down                    removes the computer. The worlds and the build stay in their volumes

The volumes squad3-linux-build and squad3-linux-qa hold what is made here. Nothing on Windows is changed: the
checkout and the donor are mounted for reading. The databases of the worlds end in -qa.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
ROOT = REPO.parent
NAME, IMAGE, TOOLCHAIN = "squad3-linux-qa", "squad3-qa-world:local", "squad3-native:dev"
WORLDS = {"lab-online": (29500, 2), "lab-full": (29550, 2), "lab-crowd": (29600, 4)}  # port, full clients

# Files that changed, and no others: the compiler goes by their time. Line ends differ between two checkouts.
SYNC = r"""
from pathlib import Path
import sys
source, target, count = Path("/project"), Path("/work/code"), 0
plain = lambda path: path.read_bytes().replace(b"\r\n", b"\n")
for top in ("CMakeLists.txt", "CMakePresets.json", "src", "sdk", "tools/squad_server"):
    ours = {p.relative_to(source): p for p in ((source / top).rglob("*") if (source / top).is_dir() else [source / top]) if p.is_file()}
    for name, path in ours.items():
        if path.suffix in (".pyc", ".dll", ".lib", ".obj", ".pdb", ".exe"):
            continue
        copy = target / name
        if not copy.exists() or copy.stat().st_mtime < path.stat().st_mtime and plain(copy) != plain(path) \
                or copy.stat().st_size != path.stat().st_size and plain(copy) != plain(path):
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(path.read_bytes())
            print("changed", name)
            count += 1
    if (target / top).is_dir():
        for copy in [p for p in (target / top).rglob("*") if p.is_file() and p.relative_to(target) not in ours]:
            print("gone", copy.relative_to(target))
            copy.unlink()
print(count, "files changed", flush=True)
"""
BUILD = """set -e
python3 -c "$SYNC"
cmake -S /work/code -B /work/engine >/work/cmake.log || { tail -20 /work/cmake.log; exit 1; }
cmake --build /work/engine -j "$JOBS" >/work/build.log || { grep -E "error|FAILED" -A5 /work/build.log | head -60; exit 1; }
tail -1 /work/build.log
ctest --test-dir /work/engine --output-on-failure | tail -14
mkdir -p /work/portable
for one in s3_sim S3Load s3_lua; do cp "/work/engine/tools/squad_server/native/$one" /work/portable/; done
cp -L /work/prefix/lib/libGameNetworkingSockets.so /work/portable/
# The threads of 2022.1 in Debian 13 stay awake between frames, which doubles what a map costs on 8 threads.
cp -L /usr/lib/x86_64-linux-gnu/libtbb.so.12 /work/portable/
"""
# The donor, with the names that provision.py gives to files on Linux.
COPY = r"""
import os, shutil
from pathlib import Path
source, target = Path("/donor"), Path("/squad3/build/source")
part = target.with_name("source-new")
shutil.rmtree(part, ignore_errors=True)
for folder, _, names in os.walk(source):
    here = Path(folder).relative_to(source)
    out = part / str(here).lower()
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        assert not (out / name.lower()).exists(), here / name
        shutil.copyfile(Path(folder) / name, out / name.lower())
shutil.rmtree(target, ignore_errors=True)
part.rename(target)
print("Copied", sum(len(names) for *_, names in os.walk(target)), "files", flush=True)
"""


def docker(*args, **options):
    if (code := subprocess.run(["docker", *map(str, args)], **options).returncode):
        raise SystemExit(f"docker {args[0]} ended with {code}")


def shown(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True).stdout.strip()


def bind(path, target):
    return ["--mount", f"type=bind,source={path},target={target},readonly"]


def build(jobs):
    docker("run", "--rm", "--network", "none", "-u", "1000:1000", "-e", "HOME=/work", "-e", "SYNC=" + SYNC,
           "-e", f"JOBS={jobs}", *bind(REPO, "/project"), "-v", "squad3-linux-build:/work", TOOLCHAIN, "bash", "-c", BUILD)


def up():
    if shown("ps", "-q", "--filter", f"name=^/{NAME}$"):
        return
    if not shown("images", "-q", IMAGE):
        docker("build", "-t", IMAGE, "-", input=(HERE / "Dockerfile.world").read_bytes())
    shown("rm", "-f", NAME)
    game = ROOT / "GAMMA-MT/Game/gamedata/scripts"
    # Players and maps meet inside. The socket of Docker is for the containers of PostgreSQL.
    docker("run", "--detach", "--init", "--name", NAME, "--network", "none", "--shm-size", "1g", "--ulimit", "nofile=65536",
           "--memory", "28g",  # with the files it reads, which would fill all that Docker has
           "-v", "/var/run/docker.sock:/var/run/docker.sock", *bind(REPO, "/squad3/ds"),
           *(bind(game, "/squad3/GAMMA-MT/Game/gamedata/scripts") if game.is_dir() else ()),
           "-v", NAME + ":/squad3/build", "-v", "squad3-linux-build:/squad3/build/native-linux:ro", IMAGE, "sleep", "infinity")


def inside(*command, **options):
    up()
    return subprocess.run(["docker", "exec", "-i", NAME, *map(str, command)], **options).returncode


def install(source):
    if not (source / "s3-packed-source.txt").is_file():
        raise SystemExit("SOURCE has to be a packed simulation donor, see HEADLESS.md")
    up()
    if inside("test", "-f", "/squad3/build/source/fsgame.ltx"):
        docker("run", "--rm", "--network", "none", "-u", "0", *bind(source, "/donor"), "-v", NAME + ":/squad3/build", IMAGE,
               "python3", "-c", COPY)
    for world, (port, clients) in WORLDS.items():
        config = json.loads((ROOT / "build" / world / "world.json").read_text("utf-8"))
        config.update(port=port, database=f"squad3-linux-{world[4:]}-qa")
        config.pop("docker_context", None)
        text = json.dumps(config, indent=1).encode()
        if inside("sh", "-c", f"cat > /squad3/build/{world}.json", input=text) or \
                inside("python3", "-B", "tools/squad_server/provision.py", "/squad3/build/source", f"/squad3/build/{world}",
                       "--role", "online", "--headless-only", "--world", f"/squad3/build/{world}.json", "--clients", clients):
            raise SystemExit("could not prepare " + world)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["build", "install", "checks", "online", "crowd", "run", "down"])
    parser.add_argument("--jobs", type=int, default=8, help="of the compiler")
    parser.add_argument("rest", nargs=argparse.REMAINDER)
    a = parser.parse_args()
    test = ["python3", "-B", "-u"]
    if a.action == "build":
        build(a.jobs)
    elif a.action == "install":
        install(Path(a.rest[0]).resolve(strict=True))
    elif a.action == "down":
        docker("rm", "-f", NAME)
    else:
        sys.exit(inside(*{"checks": [*test, "tools/squad_server/test/checks.py"], "run": [],
                          "online": [*test, "tools/squad_server/test/run_online.py", "/squad3/build/lab-online"],
                          "crowd": [*test, "tools/squad_server/test/run_crowd.py", "/squad3/build/lab-crowd"]}[a.action], *a.rest))

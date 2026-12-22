"""Finds in a second what otherwise shows up a minute later in the log of a game.

  python lua_check.py [FILE...]     without names: every script of the server, of the tests and checks

Syntax, a local function used above its definition (Lua then asks for a global of that
name and gets nil), and names that no script of the game knows. Needs build/dscombat-check.exe,
a LuaJIT of the version in the game, in the folder above this repository.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LUA = REPO.parent / "build/dscombat-check.exe"
GAME = REPO.parent / "GAMMA-MT/Game/gamedata/scripts"
WORD = re.compile(rb"[A-Za-z_]\w*")


def own():
    return [path for folder in (HERE, HERE / "test", HERE / "load") for path in sorted(folder.iterdir())
            if path.suffix in (".script", ".lua")]


def globals_of(path):
    """Names that a file reads and writes as globals, or the message of the compiler."""
    env = {**os.environ, "LUA_PATH": str(REPO / "src/3rd party/luajit-2/src/?.lua")}
    done = subprocess.run([LUA, "-bl", path], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=env)
    if done.returncode:
        return None, done.stderr.strip()
    used = {kind: set(re.findall(rf'\bG{kind}\b.*; "(\w+)"', done.stdout)) for kind in ("GET", "SET")}
    return used["GET"], used["SET"]


def known():
    """Every word in the scripts of the game and of the co-op, and what our C++ exports."""
    words = {b"loadfile"}  # only outside the game
    for path in (REPO / "src/xrGame/xrRazom").rglob("*.cpp"):
        words.update(re.findall(rb'"(Xrr\w+)"', path.read_bytes()))
    folders = (GAME, REPO / "gamedata/scripts", REPO / "xrRazom/gamedata/scripts", REPO / "xrRazom/deps")
    files = [path for folder in folders for path in folder.rglob("*.script") if not path.name.startswith("s3_")]
    for path in files:
        words.add(path.stem.encode())
        words.update(WORD.findall(path.read_bytes()))
    return words


def check(paths):
    paths = [Path(path).resolve() for path in paths] or own()
    modules = {path.stem for path in own()}
    with ThreadPoolExecutor() as pool:
        words = pool.submit(known)
        found = list(pool.map(globals_of, paths))
        words = words.result()
    problems = []
    for path, (read, written) in zip(paths, found):
        if read is None:
            problems.append(written)
            continue
        local = set(re.findall(r"^\s*local function (\w+)", path.read_text("cp1251"), re.M))
        for name in sorted(read - written):
            if name in local:
                problems.append(f"{path.name}: {name} is used above its local function")
            elif name not in modules and name.encode() not in words:
                problems.append(f"{path.name}: nothing is called {name}")
    return len(paths), problems


if __name__ == "__main__":
    count, problems = check(sys.argv[1:])
    print(*problems, sep="\n", end="\n" * bool(problems))
    print("FAILED" if problems else "PASS", f"Lua, {count} files")
    sys.exit(bool(problems))

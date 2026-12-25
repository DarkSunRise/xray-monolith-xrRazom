"""Finds in a second what otherwise shows up a minute later in the log of a game.

  python lua_check.py [FILE...]     without names: every script of the server, of the tests and checks

Syntax, a local function used above its definition (Lua then asks for a global of that
name and gets nil), and names that no script of the game knows. Without names also whether
a layer of the server names a script of a layer above it, see "Layers" in ARCHITECTURE.md. Needs a LuaJIT of
the version in the game in the folder above this repository: build/dscombat-check.exe, on Linux lab.py build makes it.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LUA = REPO.parent / ("build/dscombat-check.exe" if os.name == "nt" else "build/native-linux/portable/s3_lua")
# Where the scripts of a game lie. Names in the adapter of one that is not on this computer go unchecked.
GAME = {"gamma": REPO.parent / "GAMMA-MT/Game/gamedata/scripts",
        "raid": REPO.parent / "build/grim-raid/game-flat/gamedata/scripts"}
WORD = re.compile(rb"[A-Za-z_]\w*")
LAYERS = HERE / "core", HERE / "anomaly"  # each one may name the scripts of those before it
GAMES = sorted(path for path in (HERE / "games").iterdir() if path.is_dir())
PORT = "s3_game"  # what every game brings, and the only way up


def own():
    return [path for folder in (*LAYERS, *GAMES, HERE / "test", HERE / "load") for path in sorted(folder.iterdir())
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


def known(game):
    """Every word in the scripts of a game and of the co-op, and what our C++ exports."""
    words = {b"loadfile"}  # only outside the game
    for path in (REPO / "src/xrGame/xrRazom").rglob("*.cpp"):
        words.update(re.findall(rb'"(Xrr\w+)"', path.read_bytes()))
    folders = (GAME[game], REPO / "gamedata/scripts", REPO / "xrRazom/gamedata/scripts", REPO / "xrRazom/deps")
    files = [path for folder in folders for path in folder.rglob("*.script") if not path.name.startswith("s3_")]
    for path in files:
        words.add(path.stem.encode())
        words.update(WORD.findall(path.read_bytes()))
    return words


def upwards():
    """Names of a higher layer in a lower one, and what a game has left out."""
    scripts = {folder: {path.stem: re.sub(r"--[^\n]*", "", path.read_text("cp1251")) for path in folder.glob("*.script")}
               for folder in (*LAYERS, *GAMES)}
    asked = set()
    for game in GAMES:
        order = *LAYERS, game
        for i, folder in enumerate(order[:-1]):
            above = {name for later in order[i + 1:] for name in scripts[later]} - {PORT}
            for name, text in scripts[folder].items():
                asked.update(re.findall(rf"\b{PORT}\.(\w+)", text))
                for other in sorted(above & set(re.findall(r"\w+", text))):
                    yield f"{folder.name}/{name}: names {other} of a higher layer"
    asked.add("arrive")  # by the engine, see xrr_squad_arrive
    for game in GAMES:
        given = set(re.findall(r"^function (\w+)", scripts[game].get(PORT, ""), re.M))
        for name in sorted(asked - given):
            yield f"{game.name}/{PORT}: has no {name}"


def check(paths):
    layers = [] if paths else sorted(set(upwards()))
    paths = [Path(path).resolve() for path in paths] or own()
    modules = {path.stem for path in own()}
    with ThreadPoolExecutor() as pool:
        games = {path.parent.name if path.parent in GAMES else "gamma" for path in paths}
        words = {game: pool.submit(known, game) for game in games if GAME[game].is_dir()}
        found = list(pool.map(globals_of, paths))
        words = {game: one.result() for game, one in words.items()}
    problems = []
    for path, (read, written) in zip(paths, found):
        if read is None:
            problems.append(written)
            continue
        here = words.get(path.parent.name if path.parent in GAMES else "gamma")
        local = set(re.findall(r"^\s*local function (\w+)", path.read_text("cp1251"), re.M))
        for name in sorted(read - written):
            if name in local:
                problems.append(f"{path.name}: {name} is used above its local function")
            elif here and name not in modules and name.encode() not in here:
                problems.append(f"{path.name}: nothing is called {name}")
    return len(paths), layers + problems


if __name__ == "__main__":
    count, problems = check(sys.argv[1:])
    print(*problems, sep="\n", end="\n" * bool(problems))
    print("FAILED" if problems else "PASS", f"Lua, {count} files")
    sys.exit(bool(problems))

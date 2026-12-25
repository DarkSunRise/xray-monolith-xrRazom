"""One map of an online world: its installation, process and confirmed saves."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import time

from . import processes
from .common import insist, require
from .host import WORLD, Host, HostFailed, publish
from .roster import parse_roster

SAVE = [WORLD + extension for extension in (".scop", ".scoc", ".xrr_peers")]
DAY = 24 * 3600
TRIES = 2  # starts of a save in a row that may fail before an older world takes its place
MAIL = "s3-login-*.txt", "s3-exit-*.txt", "s3-squad-*.txt", "s3-squads.txt", "s3-news*.txt"


class MapServer(Host):
    """A process and everything it needs to continue after any failure.

    The engine overwrites its save in place. Only a copy of a confirmed save is
    ever loaded, so a crash while saving costs the time since the one before.

    A save can be confirmed and still not load, and nobody here can choose another one. So
    there is also a world of a day ago. It gets the characters of the newest save.
    """
    def __init__(self, folder: Path, level: str, port: int, process=None, boot=None, name=None):
        super().__init__(self.home(folder, level, name) / "appdata", process, level, port, name)
        self.folder = folder
        self.boot = boot or self.boot
        self.players = 0

    # Copies of a dungeon, see copies.py. They share an installation, and each has its own data.
    @staticmethod
    def home(folder, level, name):
        return folder if name in (None, level) else folder / "copies" / name

    def furnish(self, first: "MapServer"):
        """What the engine wants to find in the data of a copy. A new one begins as the first save of another."""
        own, installed = self.app, self.folder / "appdata"
        for sub in ("logs", "savedgames", "screenshots"):
            (own / sub).mkdir(parents=True, exist_ok=True)
        for path in installed.glob("*.ltx"):
            shutil.copyfile(path, own / path.name)
        settings = own / "user.ltx"
        text, count = re.subn(rb"(?m)^xrr_host_lan_port [0-9]+", b"xrr_host_lan_port %d" % self.port, settings.read_bytes())
        require(count == 1, "user.ltx has no port")
        settings.write_bytes(text)
        text, count = re.subn(rb"(?m)^(\$app_data_root\$[^\r\n]*\|\s*)appdata\\",
                              lambda line: line[1] + b"copies\\" + self.name.encode("ascii") + b"\\appdata\\",
                              (self.folder / "fsgame.ltx").read_bytes())
        require(count == 1, "fsgame.ltx has no folder for data")
        (self.folder / f"fsgame-{self.name}.ltx").write_bytes(text)
        if first and not self.known():
            new = own / "checkpoint-new"
            shutil.rmtree(new, ignore_errors=True)
            shutil.copytree(first._checkpoint(), new, ignore=shutil.ignore_patterns("complete"))
            (new / "complete").touch()

    def discard(self):
        """The whole copy, with its world."""
        require(self.name != self.level, "not a copy")
        home = self.home(self.folder, self.level, self.name)
        if home.exists():
            shutil.rmtree(home)
        (self.folder / f"fsgame-{self.name}.ltx").unlink(missing_ok=True)

    # Confirmed saves.
    @staticmethod
    def _complete(folder):
        return (folder / "complete").exists()

    def _checkpoint(self):
        """The last confirmed save. A new one replaces it in two steps."""
        for name in ("checkpoint-new", "checkpoint"):
            if self._complete(self.app / name):
                return self.app / name

    def known(self):
        """Whether this map has been played or prepared before."""
        return self._checkpoint() is not None

    def commit(self):
        """Keep the save that the server has just confirmed."""
        self.characters()  # a file that cannot be read must not replace a good one
        new, old = self.app / "checkpoint-new", self.app / "checkpoint"

        def replace():
            aged = self.app / "checkpoint-old"
            if self._complete(old) and (not self._complete(aged) or
                                        time.time() - (aged / "complete").stat().st_mtime >= DAY):
                shutil.rmtree(aged, ignore_errors=True)
                old.rename(aged)
            shutil.rmtree(old, ignore_errors=True)
            new.rename(old)

        def clear():
            shutil.rmtree(new, ignore_errors=True)
            new.mkdir()
        if self._complete(new):
            insist(replace)
        insist(clear)
        for name in SAVE:
            if (self.saves / name).exists():
                shutil.copyfile(self.saves / name, new / name)
        (new / "complete").touch()
        insist(replace)

    def saved(self):
        """Whether the server has confirmed a save that commit has not seen."""
        return f"saved {WORLD}" in self._fresh("saves")

    def save(self):
        super().save()
        self.saved()
        self.commit()

    # The process.
    @classmethod
    def adopt(cls, folder, level, port, name=None):
        """Continue with a server that outlived its coordinator."""
        try:
            state = json.loads((cls.home(folder, level, name) / "appdata/s3-process.json").read_text("ascii"))
        except (OSError, ValueError):
            return None
        process = processes.find(state["pid"], folder / "bin" / processes.SERVER)
        return process and cls(folder, level, state.get("port", port), process, state["boot"], name)

    def launch(self, start: str, extra=(), rules=b""):
        """Start from the confirmed save, or as a new world."""
        require(self.process is None, "already launched")

        def clear():
            for pattern in MAIL:
                for path in self.app.glob(pattern):
                    path.unlink()
            (self.app / "s3-status.txt").unlink(missing_ok=True)
            self._keep_log()
            for path in self.saves.iterdir():
                path.unlink()
        insist(clear, 10)  # the previous process has only just ended
        publish(self.app / "s3-command.txt", b"")
        publish(self.app / "s3-rules.txt", rules)
        source = self._checkpoint()
        tries, aged = self.app / "s3-tries.txt", self.app / "checkpoint-old"
        failed = len(tries.read_bytes()) if tries.exists() else 0
        with tries.open("ab") as file:
            file.write(b".")
        older = source and failed >= TRIES and self._complete(aged)
        if older:
            print(self.name, "does not load, so it continues from an older world", flush=True)
        if source:
            for name in SAVE:
                chosen = aged if older and name != SAVE[2] else source
                if (chosen / name).exists():
                    shutil.copyfile(chosen / name, self.saves / name)
        world = ["-s3_load", WORLD] if source else ["-s3_new", "-s3_start", start]
        if self.name != self.level:
            world += ["-fsltx", f"../fsgame-{self.name}.ltx"]
        # Send solver diagnostics to the coordinator's private QA output only on request.
        trace = "-s3_qa_stderr" in extra and "-s3_loopback" in extra
        # By default the engine pins itself to the fastest cores. Every map would crowd onto the same few.
        # On Windows a crash writes its stack into the engine's own log, on Linux into S3_CRASH.
        self.process = processes.start(
            self.folder / "bin" / processes.SERVER, ["-no_cpu_affinity", "-s3_server", "-s3_online", *world, *extra],
            settings=dict(S3_CRASH=str(self.app / "logs/s3-crash.txt")), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=None if trace else subprocess.DEVNULL, **processes.APART)
        (self.app / "s3-process.json").write_text(json.dumps({"pid": self.process.pid, "boot": self.boot, "port": self.port}),
                                                   "ascii")
        return bool(source)

    def _keep_log(self, keep=10):
        """The engine empties its log at every start."""
        old = self.app / "logs-old"
        old.mkdir(exist_ok=True)
        for log in (self.app / "logs").glob("xray*.log"):
            name = time.strftime("%Y%m%d-%H%M%S", time.localtime(log.stat().st_mtime))
            log.replace(old / (name + ".log"))
            crash = self.app / "logs/s3-crash.txt"
            if crash.exists() and crash.stat().st_size:
                crash.replace(old / (name + "-crash.log"))
        for log in sorted(old.glob("*.log"))[:-keep]:
            log.unlink()

    def started(self):
        """Without waiting. The world has loaded and answers commands."""
        lines = self.events()
        if any(line.startswith("error ") for line in lines):
            raise HostFailed(self, self.level + " could not load its world")
        ready = "travel level " + self.level in lines and "connected 0" in lines
        if ready:
            (self.app / "s3-tries.txt").unlink(missing_ok=True)
        return ready

    def clock_report(self):
        """The latest one that nobody has read, see WorldClock."""
        reports = [line for line in self._fresh("clock") if line.startswith("clock 2")]
        return reports[-1] if reports else None

    def set_clock(self, command):
        self.send(command, "clock ok")

    def say(self, text):
        publish(self.app / "s3-say.txt", text.encode("cp1251", "replace"))
        self.send("say", "say ok")

    def count_players(self):
        for line in self._fresh("players"):
            match = re.fullmatch(r"connected ([0-9]+)", line)
            if match:
                self.players = int(match[1])
        return self.players

    def ask_to_stop(self):
        self.send("stop", "stopping")

    def finish(self, timeout=60):
        """After its last save. Returns whether the process ended by itself."""
        try:
            clean = self.process.wait(timeout=timeout) == 0
        except subprocess.TimeoutExpired:
            self.kill()
            clean = False
        if self.saved():
            self.commit()
        return clean

    def kill(self):
        if self.alive():
            self.process.kill()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                print(self.level, "does not end yet", flush=True)

    def last_characters(self):
        source = self._checkpoint()
        path = source and source / SAVE[2]
        return parse_roster(path.read_bytes()) if path and path.exists() else {}

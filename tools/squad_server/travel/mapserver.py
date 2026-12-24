"""One map of an online world: its installation, process and confirmed saves."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from .common import insist, require
from .host import WORLD, Host, HostFailed, publish
from .roster import parse_roster

SAVE = [WORLD + extension for extension in (".scop", ".scoc", ".xrr_peers")]
EXE = "Squad3Server.exe"
MAIL = "s3-login-*.txt", "s3-exit-*.txt", "s3-squad-*.txt", "s3-squads.txt", "s3-news*.txt"


class RunningProcess:
    """A map server that an earlier coordinator started."""
    def __init__(self, handle, pid):
        self.handle, self.pid = handle, pid

    @classmethod
    def find(cls, pid, exe: Path):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        # Query, terminate and synchronize.
        handle = kernel.OpenProcess(0x101001, False, pid)
        if not handle:
            return None
        cls.kernel, handle = kernel, wintypes.HANDLE(handle)
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))
        found = cls(handle, pid)
        # Windows reuses process numbers.
        same = name.value and os.path.normcase(name.value) == os.path.normcase(str(exe))
        return found if same and found.poll() is None else None

    def poll(self):
        code = wintypes.DWORD()
        self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code))
        return None if self.kernel.WaitForSingleObject(self.handle, 0) else code.value

    def wait(self, timeout):
        if self.kernel.WaitForSingleObject(self.handle, int(timeout * 1000)):
            raise subprocess.TimeoutExpired(EXE, timeout)
        return self.poll()

    def kill(self):
        self.kernel.TerminateProcess(self.handle, 1)


class MapServer(Host):
    """A process and everything it needs to continue after any failure.

    The engine overwrites its save in place. Only a copy of a confirmed save is
    ever loaded, so a crash while saving costs the time since the one before.
    """
    def __init__(self, folder: Path, level: str, port: int, process=None, boot=None):
        super().__init__(folder / "appdata", process, level, port)
        self.folder = folder
        self.boot = boot or self.boot
        self.players = 0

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
    def adopt(cls, folder, level, port):
        """Continue with a server that outlived its coordinator."""
        try:
            state = json.loads((folder / "appdata/s3-process.json").read_text("ascii"))
        except (OSError, ValueError):
            return None
        process = RunningProcess.find(state["pid"], folder / "bin" / EXE)
        return process and cls(folder, level, port, process, state["boot"])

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
        if source:
            for name in SAVE:
                if (source / name).exists():
                    shutil.copyfile(source / name, self.saves / name)
        world = ["-s3_load", WORLD] if source else ["-s3_new", "-s3_start", start]
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        exe = self.folder / "bin" / EXE
        # Send solver diagnostics to the coordinator's private QA output only on request.
        trace = "-s3_qa_stderr" in extra and "-s3_loopback" in extra
        # By default the engine pins itself to the fastest cores. Every map would crowd onto the same few.
        # A group of its own: Ctrl+C in the console is for the coordinator, which saves first.
        self.process = subprocess.Popen(
            [str(exe), "-nointro", "-no_focus", "-silent_error_mode", "-no_cpu_affinity", "-s3_server", "-s3_online",
             *world, *extra],
            cwd=exe.parent, env=dict(os.environ, ALSOFT_DRIVERS="null"), startupinfo=startup,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=None if trace else subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        (self.app / "s3-process.json").write_text(json.dumps({"pid": self.process.pid, "boot": self.boot}), "ascii")
        return bool(source)

    def _keep_log(self, keep=10):
        """The engine empties its log at every start."""
        old = self.app / "logs-old"
        old.mkdir(exist_ok=True)
        for log in (self.app / "logs").glob("xray*.log"):
            log.replace(old / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(log.stat().st_mtime))}.log")
        for log in sorted(old.glob("*.log"))[:-keep]:
            log.unlink()

    def started(self):
        """Without waiting. The world has loaded and answers commands."""
        lines = self.events()
        if any(line.startswith("error ") for line in lines):
            raise HostFailed(self, self.level + " could not load its world")
        return "travel level " + self.level in lines and "connected 0" in lines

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

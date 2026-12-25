"""The only place that knows how Windows and Linux differ in running the processes of a game."""
import ctypes
import os
from pathlib import Path
import select
import signal
import subprocess
import sys

WINDOWS = sys.platform == "win32"
# One executable on Linux: it has no window, and its flags make it a server or a client.
SERVER, CLIENT = ("Squad3Server.exe", "AnomalyDX11AVX.exe") if WINDOWS else ("s3_sim", "s3_sim")
LOAD = "S3Load.exe" if WINDOWS else "S3Load"  # only in QA worlds for a crowd
DOCKER_CONTEXT = "desktop-linux" if WINDOWS else "default"
HIDDEN = dict(creationflags=subprocess.CREATE_NO_WINDOW) if WINDOWS else {}
# Ctrl+C in the console is for the coordinator, which saves first.
APART = dict(creationflags=subprocess.CREATE_NEW_PROCESS_GROUP) if WINDOWS else dict(start_new_session=True)


def start(exe: Path, flags, visible=False, **options):
    """A game in its own folder, without a window and without sound."""
    if WINDOWS and not visible:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        options["startupinfo"] = startup
    if not visible:
        options["env"] = dict(os.environ, ALSOFT_DRIVERS="null", **options.pop("settings", {}))
    return subprocess.Popen([str(exe), "-nointro", "-no_focus", "-silent_error_mode", *flags], cwd=exe.parent, **options)


class WindowsProcess:
    def __init__(self, handle, pid):
        self.handle, self.pid = handle, pid

    @classmethod
    def find(cls, pid, exe: Path):
        from ctypes import wintypes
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
        same = name.value and os.path.normcase(name.value) == os.path.normcase(str(exe))
        return found if same and found.poll() is None else None

    def poll(self):
        code = ctypes.c_uint32()
        self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code))
        return None if self.kernel.WaitForSingleObject(self.handle, 0) else code.value

    def wait(self, timeout):
        if self.kernel.WaitForSingleObject(self.handle, int(timeout * 1000)):
            raise subprocess.TimeoutExpired(str(self.pid), timeout)
        return self.poll()

    def kill(self):
        self.kernel.TerminateProcess(self.handle, 1)


class LinuxProcess:
    def __init__(self, handle, pid):
        self.handle, self.pid, self.code = handle, pid, None

    @classmethod
    def find(cls, pid, exe: Path):
        try:
            found = cls(os.pidfd_open(pid), pid)
            # An executable that has been replaced since is still the one of this map.
            name = os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")
        except OSError:
            return None
        return found if name == str(exe.resolve()) and found.poll() is None else None

    def _ended(self, timeout):
        ready = select.poll()  # select() takes no numbers above 1023
        ready.register(self.handle, select.POLLIN)
        return bool(ready.poll(timeout * 1000))

    def poll(self):
        if self.code is None and self._ended(0):
            try:
                self.code = os.waitstatus_to_exitcode(os.waitpid(self.pid, 0)[1])
            except ChildProcessError:
                self.code = 0  # only its parent learns more
        return self.code

    def wait(self, timeout):
        if self.code is None and not self._ended(timeout):
            raise subprocess.TimeoutExpired(str(self.pid), timeout)
        return self.poll()

    def kill(self):
        try:
            signal.pidfd_send_signal(self.handle, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def __del__(self):
        os.close(self.handle)


def find(pid, exe: Path):
    """A process that somebody else started, if it still runs this file. Both systems reuse the numbers."""
    return (WindowsProcess if WINDOWS else LinuxProcess).find(pid, exe)


class Memory(ctypes.Structure):
    """What Windows counts for one process."""
    _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + \
        [(name, ctypes.c_size_t) for name in ("peak_working", "working", "peak_paged", "paged", "peak_nonpaged",
                                              "nonpaged", "pagefile", "peak_pagefile", "private")]


def _windows_usage(pid):
    kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))
    if not handle.value:
        raise ProcessLookupError(pid)
    try:
        times, memory = [ctypes.c_ulonglong() for _ in range(4)], Memory(ctypes.sizeof(Memory))
        kernel.GetProcessTimes(handle, *map(ctypes.byref, times))
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.size)
        return (times[2].value + times[3].value) / 1e7, memory.private
    finally:
        kernel.CloseHandle(handle)


def _linux_usage(pid, proc=Path("/proc")):
    words = (proc / str(pid) / "stat").read_text().rpartition(")")[2].split()  # the name before it may have spaces
    status = dict(line.split(":", 1) for line in (proc / str(pid) / "status").read_text().splitlines())
    private = sum(int(status[name].split()[0]) for name in ("RssAnon", "VmSwap")) * 1024
    return (int(words[11]) + int(words[12])) / os.sysconf("SC_CLK_TCK"), private


def usage(pid):
    """CPU seconds since the start, and private GiB. Windows counts what is promised, Linux what has been touched."""
    seconds, private = (_windows_usage if WINDOWS else _linux_usage)(pid)
    return seconds, private / 2**30


def _windows_available():
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                    ("rest", ctypes.c_uint64 * 5)]

    report = Status(ctypes.sizeof(Status))
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(report)):
        return report.available


def _linux_available(proc=Path("/proc"), groups=Path("/sys/fs/cgroup")):
    """What the system has, and no more than what is left to a container or a service with a limit."""
    fields = dict(line.split(":", 1) for line in (proc / "meminfo").read_text("ascii").splitlines())
    free = int(fields["MemAvailable"].split()[0]) * 1024
    own = [line[3:].strip("/") for line in (proc / "self/cgroup").read_text("ascii").splitlines() if line.startswith("0::")]
    group = groups / own[0] if own else groups
    while group.is_relative_to(groups):
        try:
            limit = (group / "memory.max").read_text("ascii").strip()
            if limit != "max":
                stat = dict(line.split() for line in (group / "memory.stat").read_text("ascii").splitlines())
                used = int((group / "memory.current").read_text("ascii"))
                free = min(free, max(0, int(limit) - used + int(stat["inactive_file"]) + int(stat["active_file"])))
        except (OSError, KeyError, ValueError):
            pass  # the root of the groups has none of these
        group = group.parent
    return free


def available_mib():
    try:
        free = _windows_available() if WINDOWS else _linux_available()
    except (OSError, KeyError, ValueError):
        return None
    return None if free is None else free // (1024 * 1024)

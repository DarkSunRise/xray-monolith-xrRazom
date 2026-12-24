"""Choosing a free map to retire. The coordinator alone decides whether it is safe."""
import ctypes
import re
import sys

from .common import require


def available_mib():
    if sys.platform != "win32":
        return None

    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                    ("rest", ctypes.c_uint64 * 5)]

    report = Memory(ctypes.sizeof(Memory))
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(report)):
        return report.available // (1024 * 1024)


class Capacity:
    """idle_seconds remains the upper bound. Repeated visits buy a longer stay."""
    def __init__(self, config):
        self.idle = config.get("idle_seconds", 900)
        self.adaptive = config.get("adaptive_idle", False)
        self.reserve = config.get("reserve_mib", 0)
        self.overrides = {one["level"]: one["idle_seconds"] for one in config["maps"] if "idle_seconds" in one}
        require(type(self.adaptive) is bool and all(type(n) is int and n >= 0
                for n in (self.idle, self.reserve, *self.overrides.values())), "invalid map capacity settings")
        self.next_sample, self.low = 0, False

    def seconds(self, one):
        if one.level in self.overrides:
            return self.overrides[one.level]
        if not self.adaptive:
            return self.idle
        below = one.level in ("jupiter_underground", "labx8") or re.match(r"l\d+u_", one.level)
        base = 75 if below else 240
        return min(self.idle, base * (1 + min(3, max(0, one.visits - 1))))

    def expiry(self, one):
        return one.empty_since + self.seconds(one)

    def pressure(self, now):
        if self.reserve and now >= self.next_sample:
            self.next_sample = now + 5
            free = available_mib()
            self.low = free is not None and free < self.reserve
        return self.low

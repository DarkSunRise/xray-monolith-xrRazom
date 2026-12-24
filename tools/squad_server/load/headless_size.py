"""Measure the payload of two Cordon/Bar QA labs. Read-only, no profiles or logs."""
import argparse
import ctypes
import json
import os
from pathlib import Path


class StandardInfo(ctypes.Structure):
    _fields_ = [("allocated", ctypes.c_int64), ("size", ctypes.c_int64),
                ("links", ctypes.c_uint32), ("deleted", ctypes.c_ubyte), ("directory", ctypes.c_ubyte)]


def allocation(path, stat):
    if os.name != "nt":
        return stat.st_blocks * 512
    import msvcrt
    with path.open("rb") as file:
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(file.fileno()))
        info = StandardInfo()
        if not ctypes.windll.kernel32.GetFileInformationByHandleEx(
                handle, 1, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError()
        if (info.size, info.links) != (stat.st_size, stat.st_nlink):
            raise RuntimeError("installation changed during measurement")
        return info.allocated


def payload(game):
    def failed(error):
        raise error

    for subdir in ("bin", "gamedata", "db"):
        folder = game / subdir
        if not folder.is_dir():
            raise ValueError(f"missing game folder {subdir}")
        for directory, _, filenames in os.walk(folder, onerror=failed):
            for name in filenames:
                # The separate network load tool and its symbols are only in the crowd lab.
                if subdir != "bin" or not name.lower().startswith("s3load."):
                    yield Path(directory) / name
    for name in ("fsgame.ltx", "default-44100.mhr", "default-48000.mhr"):
        if (game / name).is_file():
            yield game / name


def measure(root):
    report, identities = {}, {}
    for role in ("maps/l01_escape", "maps/l05_bar", "peer1"):
        logical = files = 0
        for path in payload(root / role):
            stat = path.stat()
            if not stat.st_ino:
                raise ValueError("the filesystem needs stable file identities")
            key = stat.st_dev, stat.st_ino
            entry = identities.setdefault(key, [path, stat, 0])
            entry[2] += 1
            logical += stat.st_size
            files += 1
        report[Path(role).name] = dict(files=files, logical_bytes=logical)
    distinct = exclusive = allocated = 0
    for path, stat, copies in identities.values():
        distinct += stat.st_size
        if copies == stat.st_nlink:  # no hard links outside the measured set
            exclusive += stat.st_size
            allocated += allocation(path, stat)
    report["three_roles"] = dict(files=sum(row["files"] for row in report.values()),
                                 logical_bytes=sum(row["logical_bytes"] for row in report.values()),
                                 distinct_bytes=distinct, exclusive_bytes=exclusive, exclusive_allocated=allocated)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("complete", type=Path)
    parser.add_argument("compact", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = {"complete": measure(args.complete), "compact": measure(args.compact)}
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

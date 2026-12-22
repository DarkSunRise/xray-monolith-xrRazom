"""Read a stopped QA server's v20 .xrr_peers copy and print aggregate counts."""

import argparse
import json
import mmap
import os
from pathlib import Path
import re
import stat
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel.roster import InvalidProfiles, scan


def check(data, bots=0, grid=0, observer=False, *, on_profile=None, on_item=None, unique_items=False):
    """Validate a file and require the QA names. See travel.roster.scan for the callbacks."""
    seen = set()

    def named(ordinal, start, end):
        seen.add(bytes(data[start:data.find(b"\0", start)]).lower())
        if on_profile is not None:
            on_profile(ordinal, start, end)

    totals = scan(data, on_profile=named, on_item=on_item, unique_items=unique_items)

    def missing(prefix, expected):
        return sum(f"{prefix}{i:02d}".encode("ascii") not in seen for i in range(1, expected + 1))

    missing_bots = missing("s3bot", bots)
    missing_grid = missing("s3grid", grid)
    missing_observer = int(observer and b"squadqa1" not in seen)
    if missing_bots or missing_grid or missing_observer:
        raise InvalidProfiles(
            f"missing QA profiles (bots={missing_bots}, grid={missing_grid}, observer={missing_observer})")
    return totals


def confirmed_drop(witness):
    events = witness.splitlines()
    proofs = [re.fullmatch(rb"PASS count=(\d+) item=(\d+) owner=(\d+) section=([A-Za-z0-9_]+)", line)
              for line in events if line.startswith(b"PASS ")]
    if len(proofs) != 1 or not proofs[0] or any(line.startswith(b"FAIL ") for line in events):
        raise InvalidProfiles("missing or ambiguous encounter confirmation")
    count, item, owner, section = proofs[0].groups()
    return int(count), int(item), int(owner), section


def check_loot(data, witness, bots=0, grid=0, second=None):
    """Witnesses must be in peer1, peer2 order for split combat."""
    count, item, owner, section = confirmed_drop(witness)
    expected = {item: (b"squadqa1", section)}
    if second is not None:
        peers, other, avatar, kind = confirmed_drop(second)
        if count != peers or item == other or owner == avatar:
            raise InvalidProfiles("inconsistent split combat confirmations")
        expected[other] = b"squadqa2", kind
    owners = {}

    def inspect(owner, identity, saved_section):
        if identity in expected:
            owners[identity] = owner, saved_section

    totals = check(data, bots, grid, True, on_item=inspect, unique_items=True)
    if totals["profiles"] != count or owners != expected:
        raise InvalidProfiles("expected one copy of each confirmed drop on its QA owner")
    totals["drops_verified"] = len(expected)
    return dict(totals, saved_loot_verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sidecar", type=Path)
    parser.add_argument("--bots", type=int, default=0, help="require S3Bot01 through N")
    parser.add_argument("--grid", type=int, default=0, help="require S3Grid01 through N")
    parser.add_argument("--observer", action="store_true", help="require the provisioned QA observer")
    parser.add_argument("--combat-log", type=Path, nargs="+", help="Combat.ps1 logs in peer1, peer2 order")
    parser.add_argument("--unique-items", action="store_true", help="reject duplicate IDs across saved inventories")
    args = parser.parse_args()
    if args.combat_log and len(args.combat_log) > 2:
        parser.error("expected one combat log or a pair from a split encounter")
    if not (0 <= args.bots <= 256 and 0 <= args.grid <= 256):
        parser.error("expected counts must be between 0 and 256")
    try:
        with args.sidecar.open("rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size < 12:
                raise InvalidProfiles("expected a regular file with a complete 12-byte header")
            with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
                if args.combat_log:
                    logs = [path.read_bytes() for path in args.combat_log]
                    result = check_loot(data, logs[0], args.bots, args.grid, logs[1] if len(logs) == 2 else None)
                else:
                    result = check(data, args.bots, args.grid, args.observer, unique_items=args.unique_items)
    except InvalidProfiles as error:
        print(f"Profile check failed. {error}", file=sys.stderr)
        return 1
    except (OSError, OverflowError, ValueError):
        print("Profile check failed. Cannot read the supplied files.", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

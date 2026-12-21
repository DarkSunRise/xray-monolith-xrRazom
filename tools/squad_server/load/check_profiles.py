"""Read a stopped QA server's v20 .xrr_peers copy and print aggregate counts."""

import argparse
import json
import mmap
import os
from pathlib import Path
import re
import stat
import struct
import sys


class InvalidProfiles(ValueError):
    """Diagnostics must never contain a path or any player-supplied value."""


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def skip(self, size):
        start = self.pos
        if size > len(self.data) - start:
            raise InvalidProfiles(f"truncated field at byte {start}")
        self.pos += size
        return start

    def u8(self):
        return self.data[self.skip(1)]

    def u16(self):
        return struct.unpack_from("<H", self.data, self.skip(2))[0]

    def string(self, limit=None):
        # Engine strings are NUL-terminated bytes. Only copy the nickname.
        start = self.pos
        end = self.data.find(b"\0", start)
        if end == -1:
            raise InvalidProfiles(f"unterminated string at byte {start}")
        if limit is not None and end - start > limit:
            raise InvalidProfiles(f"oversized string at byte {start}")
        self.pos = end + 1
        return start

    def strings(self, count):
        for _ in range(count):
            self.string()

    def bucket(self, value_max):
        # xrr_peer_pstor.h and xrr_peer_mdata.h
        count = self.u16()
        if count > 256:
            raise InvalidProfiles("too many key-value entries in a profile bucket")
        for _ in range(count):
            self.string(limit=64)
            size = self.u16()
            if size > value_max:
                raise InvalidProfiles("profile value exceeds its size limit")
            self.skip(size)
        return count

    def item(self, owner, on_item):
        item = self.skip(4)
        section = self.string()
        if on_item is not None:
            on_item(owner, struct.unpack_from("<I", self.data, item)[0], self.data[section:self.pos - 1])
        self.skip(2 + 4 + 2 + 5)  # count, condition, ammo, five byte fields
        self.strings(self.u8())  # upgrades
        has_blob = self.u8()
        if has_blob > 1:
            raise InvalidProfiles("invalid item data flag")
        if has_blob:
            self.skip(self.u16())
        self.skip(4)  # grenades, scope index, fire mode, launcher mode
        self.string()  # v20 scope section

    def profile(self, seen, totals, on_item):
        # Mirror XrrPeerDb::save, whose item order differs from WORLD_CREATE.
        start = self.string(limit=63)
        key = self.data[start:self.pos - 1].lower()
        if not key:
            raise InvalidProfiles("empty nickname")
        if key in seen:
            raise InvalidProfiles("duplicate nickname after case folding")
        seen.add(key)
        self.skip(8)  # netid
        self.strings(6)  # faction, visual and equipment
        self.skip(2)  # active slot, addons
        self.string()  # level
        self.skip(7 * 4 + 4)  # position, angles, health, radiation, money
        self.strings(4)  # quick slots
        if self.u8() != 1:
            raise InvalidProfiles("record has no saved character")
        items = self.u16()
        totals["inventory_entries"] += items
        for _ in range(items):
            self.item(key, on_item)
        self.skip(8)  # reputation and rank
        self.skip(self.u16() * 5)  # community goodwill
        self.skip(self.u16() * 6)  # personal goodwill
        self.strings(3)  # statistics, condition, disguise
        self.strings(self.u16() * 2)  # custom variables
        totals["pstor_entries"] += self.bucket(4096)
        totals["mdata_entries"] += self.bucket(32 * 1024)
        self.skip(8 + 8 + 2)  # mdata time, last seen, lights, palette


def check(data, bots=0, grid=0, observer=False, *, on_profile=None, on_item=None, unique_items=False):
    """Optionally report (ordinal, start, end) slices. Trust them only after a successful return."""
    r = Reader(data)
    magic, version, count = struct.unpack_from("<4sII", data, r.skip(12))
    if magic != b"XPRR":
        raise InvalidProfiles("invalid XPRR header")
    if version != 20:
        raise InvalidProfiles(f"unsupported version {version}, expected v20")
    if count > 256:
        raise InvalidProfiles(f"{count} profiles exceed the engine load limit of 256")

    totals = dict(version=version, bytes=len(data), profiles=count,
                  inventory_entries=0, pstor_entries=0, mdata_entries=0)
    seen = set()
    item_ids = set()

    def checked_item(owner, identity, section):
        if identity in item_ids:
            raise InvalidProfiles("duplicate item ID in saved inventories")
        item_ids.add(identity)
        if on_item is not None:
            on_item(owner, identity, section)

    for ordinal in range(count):
        start = r.pos
        r.profile(seen, totals, checked_item if unique_items else on_item)
        if on_profile is not None:
            on_profile(ordinal, start, r.pos)
    if unique_items:
        totals['unique_item_ids'] = len(item_ids)

    # Optional host passenger seat is the only extension accepted after v20.
    if r.pos != len(data):
        if len(data) - r.pos != 7 or data[r.pos:r.pos + 4] != b"SEAT":
            raise InvalidProfiles("truncated seat trailer or unexpected trailing bytes")
        r.skip(6)
        if not r.u8():
            raise InvalidProfiles("invalid passenger seat trailer")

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

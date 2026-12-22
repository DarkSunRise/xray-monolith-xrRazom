"""The v20 .xrr_peers format, one character's record and inventory comparison.

Mirrors XrrPeerDb::save. A record is opaque outside this module.
"""
import re
import struct
from typing import NamedTuple

VERSION = 20
PROFILE_LIMIT = 256
# The same temporary namespace as new gear in xrr_rpc_join.cpp. The receiving
# server replaces every one of these with an ID from its own allocator.
SYNTHETIC_ID = 0x10000


class InvalidProfiles(ValueError):
    """Diagnostics must never contain a path or any player-supplied value."""


class Item(NamedTuple):
    section: bytes
    count: int
    condition: float
    rounds: int
    layout: bytes  # ammo type, addons, slot, place, uses, upgrades
    modes: bytes   # grenades, scope, fire mode, launcher mode, scope section
    blob: bytes    # mod-owned SE bytes, no cross-world schema

    def gameplay(self):
        """Fields that must survive travel, without two that a rejoin normalizes.

        The count is the size of an ammo box. For any other item the engine
        writes 1 or leaves 0. An unstated launcher mode (0xFF) keeps the mode of
        the restored weapon, which starts with the launcher off.
        """
        count, modes = self.count, self.modes
        if count == 0 and not self.section.startswith(b"ammo_"):
            count = 1
        if modes[3] == 0xFF:
            modes = modes[:3] + b"\0" + modes[4:]
        return self._replace(count=count, modes=modes, blob=b"")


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

    def unpack(self, layout):
        return struct.unpack_from(layout, self.data, self.skip(struct.calcsize(layout)))

    def u8(self):
        return self.data[self.skip(1)]

    def u16(self):
        return self.unpack("<H")[0]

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

    def text(self):
        start = self.string()
        return bytes(self.data[start:self.pos - 1])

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

    def item(self):
        """Return the engine ID and the start of the fields that follow the section."""
        identity, = self.unpack("<I")
        section = self.string()
        end = self.pos - 1
        self.skip(2 + 4 + 2 + 5)  # count, condition, rounds, five byte fields
        self.strings(self.u8())  # upgrades
        has_blob = self.u8()
        if has_blob > 1:
            raise InvalidProfiles("invalid item data flag")
        if has_blob:
            self.skip(self.u16())
        self.skip(4)  # grenades, scope index, fire mode, launcher mode
        self.string()  # v20 scope section
        return identity, (section, end)

    def profile(self, seen, totals, on_item):
        # Item order differs from WORLD_CREATE.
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
            identity, (first, last) = self.item()
            if on_item is not None:
                on_item(key, identity, self.data[first:last])
        self.skip(8)  # reputation and rank
        self.skip(self.u16() * 5)  # community goodwill
        self.skip(self.u16() * 6)  # personal goodwill
        self.strings(3)  # statistics, condition, disguise
        self.strings(self.u16() * 2)  # custom variables
        totals["pstor_entries"] += self.bucket(4096)
        totals["mdata_entries"] += self.bucket(32 * 1024)
        self.skip(8 + 8 + 2)  # mdata time, last seen, lights, palette


def scan(data, *, on_profile=None, on_item=None, unique_items=False):
    """Validate a whole file. Optionally report (ordinal, start, end) slices.

    Trust reported slices only after a successful return.
    """
    r = Reader(data)
    magic, version, count = r.unpack("<4sII")
    if magic != b"XPRR":
        raise InvalidProfiles("invalid XPRR header")
    if version != VERSION:
        raise InvalidProfiles(f"unsupported version {version}, expected v{VERSION}")
    if count > PROFILE_LIMIT:
        raise InvalidProfiles(f"{count} profiles exceed the engine load limit of {PROFILE_LIMIT}")

    totals = dict(version=version, bytes=len(data), profiles=count,
                  inventory_entries=0, pstor_entries=0, mdata_entries=0)
    seen, item_ids = set(), set()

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
        totals["unique_item_ids"] = len(item_ids)

    # Optional host passenger seat is the only extension accepted after v20.
    if r.pos != len(data):
        if len(data) - r.pos != 7 or data[r.pos:r.pos + 4] != b"SEAT":
            raise InvalidProfiles("truncated seat trailer or unexpected trailing bytes")
        r.skip(6)
        if not r.u8():
            raise InvalidProfiles("invalid passenger seat trailer")
    return totals


def account(netid):
    """The u64 LAN identity as PostgreSQL's signed bigint, bit for bit."""
    return int.from_bytes(netid.to_bytes(8, "little"), "little", signed=True)


class Profile:
    """One validated record, exactly as the server saved it."""
    def __init__(self, record):
        self.record = bytes(record)
        r = Reader(self.record)
        self.nickname = r.text().decode("ascii")
        self.netid, = r.unpack("<Q")
        r.strings(6)
        r.skip(2)
        self._level_at = r.pos
        self.level = r.text().decode("ascii")
        self.position = r.unpack("<3f")
        self.health, self.cash = r.unpack("<8xf4xI")
        r.strings(4)
        r.skip(1)
        self.items = {}
        self._offsets = []
        for _ in range(r.u16()):
            start = r.pos
            identity, _ = r.item()
            self._offsets.append(start)
            self.items[identity] = self.record[start + 4:r.pos]
        r.skip(8)  # as in Reader.profile
        r.skip(r.u16() * 5)
        r.skip(r.u16() * 6)
        r.strings(3)
        self.vars = {r.text(): r.text() for _ in range(r.u16())}

    @property
    def heard(self):
        """The last news of the squad that this record has, see s3_news_host.script."""
        number = self.vars.get(b"s3_news", b"0")
        return int(number) if re.fullmatch(rb"[0-9]{1,15}", number) else 0

    @property
    def account(self):
        return account(self.netid)

    def item(self, identity):
        r = Reader(self.items[identity])
        section = r.text()
        count, condition, rounds = r.unpack("<HfH")
        layout = r.skip(5)
        r.strings(r.u8())
        blob = r.pos
        if r.u8():
            r.skip(r.u16())
        return Item(section, count, condition, rounds, r.data[layout:blob], r.data[r.pos:],
                    r.data[blob:r.pos])

    def for_transfer(self, level=None, arrival=None):
        """A one-character file for the destination, with synthetic item IDs.

        With an arrival point the record already stands there. Without one the
        destination ignores the old position and uses its own entry point.
        """
        data = bytearray(self.record)
        for synthetic, offset in enumerate(self._offsets, SYNTHETIC_ID):
            struct.pack_into("<I", data, offset, synthetic)
        if arrival:
            end = self._level_at + len(self.level) + 1
            data[self._level_at:end + 12] = level.encode("ascii") + b"\0" + struct.pack("<3f", *arrival)
        return struct.pack("<4sII", b"XPRR", VERSION, 1) + data


def parse_roster(data):
    """Profiles by exact nickname. Never copies the SEAT trailer of a world."""
    slices = []
    scan(data, on_profile=lambda _, start, end: slices.append((start, end)), unique_items=True)
    profiles = [Profile(data[start:end]) for start, end in slices]
    return {profile.nickname: profile for profile in profiles}


def gear_mappings(log):
    """Synthetic to local item IDs for every staged character in a server log."""
    stages = []
    for synthetic, local in re.findall(rb"\[s3travel\] gear synth=(\d+) local=(\d+)", log):
        synthetic = int(synthetic)
        if synthetic == SYNTHETIC_ID:
            stages.append({})
        if not stages or synthetic in stages[-1]:
            raise InvalidProfiles("item mapping does not start at the first record")
        stages[-1][synthetic] = int(local)
    return stages


class Comparison(NamedTuple):
    added: list    # items without a counterpart before travel
    removed: list
    changed: list  # (before, after) pairs with different gameplay fields
    kept: int
    blob_changes: int
    normalized: int


def compare(before, after, mapping):
    """Follow each item of a transferred record to its new local ID."""
    if (mapping.keys() != set(range(SYNTHETIC_ID, SYNTHETIC_ID + len(before.items))) or
            len(set(mapping.values())) != len(mapping) or
            not all(0 < local < 0xFFFF for local in mapping.values())):
        raise InvalidProfiles("incomplete or duplicate gear mapping")
    removed, changed = [], []
    kept = blob_changes = normalized = 0
    for synthetic, identity in enumerate(before.items, SYNTHETIC_ID):
        old, local = before.item(identity), mapping[synthetic]
        if local not in after.items:
            removed.append(old)
            continue
        new = after.item(local)
        if old.gameplay() != new.gameplay():
            changed.append((old, new))
            continue
        kept += 1
        blob_changes += old.blob != new.blob
        normalized += old != new and old.blob == new.blob
    added = [after.item(identity) for identity in after.items.keys() - set(mapping.values())]
    return Comparison(added, removed, changed, kept, blob_changes, normalized)

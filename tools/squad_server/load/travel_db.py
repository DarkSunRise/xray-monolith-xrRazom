"""Trusted local coordinator for one crossing from a one- or two-player world.

The servers own live gameplay. Only a frozen Cordon roster enters this
disposable PostgreSQL instance. A cancelled attempt reuses the same snapshot.
"""
import re
import struct
from uuid import UUID

from check_profiles import Reader, check
from probe_handoff import Lab, require


class DestinationFull(RuntimeError):
    """The database refused a reservation without changing ownership."""


def _profiles(data):
    """Validate before using record boundaries. Never copy a world SEAT trailer."""
    records = {}

    def collect(_, start, end):
        record = data[start:end]
        records[record.split(b"\0", 1)[0]] = record

    check(data, on_profile=collect, unique_items=True)
    return {name: Profile(record) for name, record in records.items()}


def _roster(data, expected):
    """Only the fixed two-client regression test assigns identities by QA name."""
    records = {name.lower(): profile for name, profile in _profiles(data).items()}
    require(records.keys() == {b"squadqa%d" % n for n in expected}, "unexpected QA roster")
    return {n: records[b"squadqa%d" % n] for n in expected}


class Profile:
    def __init__(self, record):
        self.record = record
        r = Reader(record)
        r.string()
        self.netid, = struct.unpack_from("<Q", record, r.skip(8))
        r.strings(6)
        r.skip(2)
        self.level = record[r.string():r.pos - 1]
        self.health, self.cash = struct.unpack_from("<f4xI", record, r.skip(32) + 20)
        r.strings(4)
        r.skip(1)
        self.items = {}
        self.offsets = []
        for _ in range(r.u16()):
            start = r.pos
            r.item(None, None)
            identity, = struct.unpack_from("<I", record, start)
            self.items[identity] = record[start + 4:r.pos]
            self.offsets.append(start)

    def transfer(self):
        # Same temporary namespace as new gear in xrr_rpc_join.cpp.
        data = bytearray(self.record)
        for synthetic, offset in enumerate(self.offsets, 65536):
            struct.pack_into("<I", data, offset, synthetic)
        return struct.pack("<4sII", b"XPRR", 20, 1) + data


def _gear(data):
    """Compare v20 gameplay fields separately from mod-owned SE bytes."""
    r = Reader(data)
    r.string()
    section = data[:r.pos - 1]
    count = r.u16()
    start = r.skip(4 + 2 + 5)  # condition, loaded rounds, ammo type, addons, slot, place, uses
    r.strings(r.u8())
    fixed = data[start:r.pos]
    blob = r.pos
    if r.u8():
        r.skip(r.u16())
    modes = data[r.pos:]
    # On a normal v20 rejoin the PM's spare ammo-box field can be 0 or 1,
    # and the knife's inapplicable grenade-launcher mode can be unstated.
    if section == b"wpn_pm" and count == 0:
        count = 1
    if section == b"wpn_knife" and modes[3] == 255:
        modes = modes[:3] + b"\0" + modes[4:]
    return (section, count, fixed, modes), data[blob:r.pos]


def _verify_items(before, after, log):
    pairs = re.findall(rb"\[s3travel\] gear synth=(\d+) local=(\d+)", log)
    mapping = {int(s): int(local) for s, local in pairs}
    require(len(pairs) == len(mapping) == len(before.items) > 0
            and mapping.keys() == set(range(65536, 65536 + len(mapping)))
            and len(set(mapping.values())) == len(mapping)
            and set(mapping.values()) == after.items.keys()
            and all(0 < i < 65535 for i in mapping.values()), "incomplete or duplicate gear mapping")
    metadata_changes = normalized = 0
    for synthetic, item in enumerate(before.items.values(), 65536):
        restored = after.items[mapping[synthetic]]
        old_fields, old_blob = _gear(item)
        new_fields, new_blob = _gear(restored)
        require(old_fields == new_fields, f"inventory mismatch at transfer ordinal {synthetic - 65536}")
        metadata_changes += old_blob != new_blob
        normalized += item != restored and old_blob == new_blob
    return dict(items_verified=len(mapping), se_blob_changes=metadata_changes,
                normalized_only=normalized)


class TravelDB:
    def __init__(self, context="desktop-linux"):
        self._lab = Lab(context).running()

    def __enter__(self):
        self.pg = self._lab.__enter__()
        return self

    def __exit__(self, *exc):
        return self._lab.__exit__(*exc)

    def _sql(self, statement):
        try:
            return self.pg.sql(statement)
        except RuntimeError:
            # psql errors can include the player's ID or the full payload.
            raise RuntimeError("travel database request failed") from None

    def register(self, boot: int, level: str, capacity: int):
        require(re.fullmatch(r"[a-z0-9_]+", level), "invalid QA level")
        self._sql(f"INSERT INTO s3_lab.instance VALUES ({int(boot)},'{level}',{int(capacity)});")

    def seed(self, boot: int, roster: bytes, nickname: str, netid: int = 0):
        # Actor 1 in this disposable database is the traveller, irrespective
        # of roster order. The original scripted crossing has no ID until save.
        profiles = _profiles(roster)
        require(1 <= len(profiles) <= 2, "expected one or two saved characters")
        traveller = profiles.pop(nickname.encode("ascii"), None)
        require(traveller and (not netid or traveller.netid == netid), "traveller identity mismatch")
        statements = ["BEGIN; ALTER TABLE s3_lab.avatar ADD COLUMN v20 bytea NOT NULL;"]
        for actor, profile in enumerate((traveller, *profiles.values()), 1):
            require(profile.netid and profile.items and 0 < profile.health <= 1, "invalid QA avatar")
            # Preserve the full u64 bit pattern in PostgreSQL's signed bigint.
            account = int.from_bytes(profile.netid.to_bytes(8, "little"), "little", signed=True)
            statements.append(f"INSERT INTO s3_lab.avatar(character_id,account_id,owner_boot,cash,v20) "
                              f"VALUES ({actor},{account},{int(boot)},{profile.cash},"
                              f"decode('{profile.record.hex()}','hex'));")
            for ordinal, item in enumerate(profile.items.values(), 1):
                section = item.split(b"\0", 1)[0]
                # GAMMA includes e.g. mag_mp7_5.7x28_default and wpn_mp7_c-more.
                require(re.fullmatch(rb"[A-Za-z0-9_.-]+", section), "unsupported item section")
                # Identity stays with this immutable inventory across retries.
                statements.append(f"INSERT INTO s3_lab.item VALUES "
                                  f"({actor * 65536 + ordinal},{actor},'{section.decode('ascii')}');")
        self._sql("\n".join(statements) + "\nCOMMIT;")
        self.netid = traveller.netid
        self.source = int(boot)

    def prepare(self, ticket: str, source: int, target: int) -> bytes:
        ticket = UUID(str(ticket))
        state = self._sql(f"SELECT s3_lab.prepare_move('{ticket}',1,{int(source)},{int(target)},"
                          f"coalesce((SELECT source_epoch FROM s3_lab.handoff WHERE ticket='{ticket}'),"
                          "epoch),revision) FROM s3_lab.avatar WHERE character_id=1;")
        if state == "full":
            raise DestinationFull("no free destination slot")
        require(state in ("prepared", "replay-prepared"), f"cannot reserve destination ({state})")
        record = self._sql(f"SELECT encode(v20,'hex') FROM s3_lab.avatar "
                           f"WHERE character_id=1 AND pending='{ticket}';")
        require(record, "reservation no longer pending")
        return Profile(bytes.fromhex(record)).transfer()

    def finish(self, ticket: str, target: int, accept: bool) -> str:
        state = self._sql(f"SELECT s3_lab.finish_move('{UUID(str(ticket))}',{int(target)},"
                          f"{'true' if accept else 'false'});")
        if state in ("accepted", "replay-accepted"):
            self.target = int(target)
        return state

    def verify(self, source_roster: bytes, target_roster: bytes, target_log: bytes) -> dict:
        source = _roster(source_roster, (2,))[2]
        target = _roster(target_roster, (1,))[1]
        frozen = self._sql("SELECT encode(v20,'hex') FROM s3_lab.avatar "
                           "WHERE pending IS NULL AND ("
                           f"(character_id=1 AND owner_boot={self.target}) OR "
                           f"(character_id=2 AND owner_boot={self.source})) ORDER BY character_id;")
        require(len(frozen.splitlines()) == 2, "unexpected final owners")
        original, stayed = (Profile(bytes.fromhex(line)) for line in frozen.splitlines())
        require(original.netid == target.netid and stayed.netid == source.netid, "wrong account")
        require(original.level == stayed.level == source.level == b"l01_escape"
                and target.level == b"l02_garbage", "unexpected saved level")
        # Match the full-client check. GAMMA can tick between measurements.
        require(original.cash == target.cash and abs(original.health - target.health) <= 0.02,
                "money or health mismatch")
        summary = _verify_items(original, target, target_log)
        stale = self._sql(f"BEGIN; SELECT s3_lab.save_cash(1,{self.source},1,0,0) IS NULL; ROLLBACK;")
        require(stale == "t", "stale write accepted")
        return dict(**summary, money=target.cash, health_before=original.health, health_after=target.health,
                    source_items=len(source.items), stale_write_rejected=True)

"""Character ownership in PostgreSQL for one trusted coordinator.

The store holds the write lease (epoch and revision) for every character it has
seen. It never re-reads a lease before a write, so a write based on an older
state is rejected by SQL. A coordinator without a lease cannot take one over.
"""
from pathlib import Path
import re
from typing import NamedTuple
from uuid import UUID

from .common import require
from .roster import Profile

SCHEMA = Path(__file__).with_name("schema.sql")


class DestinationFull(RuntimeError):
    """The database refused a reservation without changing ownership."""


class StaleOwner(RuntimeError):
    """This world no longer owns the character it tried to write."""


class Lease(NamedTuple):
    character: int
    epoch: int
    revision: int


def _bytea(data):
    return f"decode('{bytes(data).hex()}','hex')"


class CharacterStore:
    def __init__(self, execute):
        """execute(sql) runs one script and returns unaligned, tuples-only text."""
        self._execute = execute
        self._leases = {}

    def _sql(self, statement):
        try:
            return self._execute(statement)
        except RuntimeError:
            # psql errors can include the player's ID or the full payload.
            raise RuntimeError("travel database request failed") from None

    def register(self, boot: int, level: str, capacity: int):
        require(re.fullmatch(r"[a-z0-9_]+", level), "invalid level name")
        self._sql(f"INSERT INTO s3.instance VALUES ({int(boot)},'{level}',{int(capacity)});")

    def lease(self, netid: int) -> Lease:
        return self._leases[netid]

    def checkpoint(self, boot: int, profile: Profile):
        """Store what the owning world saved. The first checkpoint enrolls a character."""
        require(re.fullmatch(r"[A-Za-z0-9_]{1,20}", profile.nickname) and profile.netid,
                "invalid character identity")
        lease = self._leases.get(profile.netid)
        if lease is None:
            row = self._sql(f"SELECT * FROM s3.enroll({profile.account},'{profile.nickname}',"
                            f"{int(boot)},{_bytea(profile.record)});")
            if not row:
                raise StaleOwner("character already exists in another world")
            lease = Lease(*map(int, row.split("|")))
        else:
            revision = self._sql(f"SELECT s3.save_record({lease.character},{int(boot)},{lease.epoch},"
                                 f"{lease.revision},{_bytea(profile.record)});")
            if not revision:
                raise StaleOwner("character belongs to another world")
            lease = lease._replace(revision=int(revision))
        self._leases[profile.netid] = lease

    def prepare(self, ticket: UUID, netid: int, source: int, target: int) -> Profile:
        lease = self._leases[netid]
        state = self._sql(f"SELECT s3.prepare_move('{ticket}',{lease.character},{int(source)},"
                          f"{int(target)},{lease.epoch},{lease.revision});")
        if state == "full":
            raise DestinationFull("no free destination slot")
        require(state in ("prepared", "replay-prepared"), f"cannot reserve destination ({state})")
        record = self._sql(f"SELECT encode(record,'hex') FROM s3.character "
                           f"WHERE character_id={lease.character} AND pending='{ticket}';")
        require(record, "reservation no longer pending")
        return Profile(bytes.fromhex(record))

    def finish(self, ticket: UUID, netid: int, target: int, accept: bool) -> str:
        state = self._sql(f"SELECT s3.finish_move('{ticket}',{int(target)},{'true' if accept else 'false'});")
        # Only the lease created by this decision. A replay after a later
        # crossing must not pick up the lease of a newer owner.
        row = self._sql("SELECT c.character_id,c.epoch,c.revision FROM s3.handoff h "
                        "JOIN s3.character c USING (character_id) WHERE "
                        f"h.ticket='{ticket}' AND c.epoch=h.source_epoch+2 AND c.pending IS NULL;")
        if row and state in ("accepted", "cancelled"):
            self._leases[netid] = Lease(*map(int, row.split("|")))
        return state

    def owner(self, netid: int) -> tuple[int, Profile]:
        lease = self._leases[netid]
        boot, record = self._sql("SELECT owner_boot,encode(record,'hex') FROM s3.character "
                                 f"WHERE character_id={lease.character} AND pending IS NULL;").split("|")
        return int(boot), Profile(bytes.fromhex(record))

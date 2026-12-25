"""Character ownership in PostgreSQL for one trusted coordinator.

The store holds the write lease (epoch and revision) for every character it has
seen. It never re-reads a lease before a write, so a write based on an older
state is rejected by SQL. Only take_over replaces leases, with a higher epoch.
"""
import hashlib
from pathlib import Path
import re
from typing import NamedTuple
from uuid import UUID

from .common import require
from .roster import Profile, account

# By version. A new database goes through all of them, so there is one way to each.
SCHEMAS = [Path(__file__).with_name("schema.sql"),
           *sorted(Path(__file__).with_name("migrations").glob("*.sql"))]


class DestinationFull(RuntimeError):
    """The database refused a reservation without changing ownership."""


class StaleOwner(RuntimeError):
    """This world no longer owns the character it tried to write."""


class Lease(NamedTuple):
    character: int
    epoch: int
    revision: int


class News(NamedTuple):
    number: int
    to: int | str  # a player, or "@map"
    words: str


class Member(NamedTuple):
    netid: int
    nickname: str
    squad: int


def _identity(netid, nickname):
    require(re.fullmatch(r"[A-Za-z0-9_]{1,20}", nickname) and netid, "invalid character identity")
    return f"{account(netid)},'{nickname}'"


def _old(hours, grace):
    return f"(c.made<now()-interval '{float(hours)} hours' AND c.seen<now()-interval '{float(grace)} hours')"


def _bytea(data):
    return f"decode('{bytes(data).hex()}','hex')"


class CharacterStore:
    def __init__(self, execute):
        """execute(sql) runs one script and returns unaligned, tuples-only text."""
        self._execute = execute
        self._leases = {}
        self._stored = {}  # netid -> the lease and record of the last checkpoint
        self._heard = {}  # netid -> the last news in that record

    def _sql(self, statement):
        try:
            return self._execute(statement)
        except RuntimeError:
            # psql errors can include the player's ID or the full payload.
            raise RuntimeError("travel database request failed") from None

    def register(self, boot: int, level: str, capacity: int):
        require(re.fullmatch(r"[a-z0-9_]+", level), "invalid level name")
        self._sql(f"INSERT INTO s3.instance VALUES ({int(boot)},'{level}',{int(capacity)});")

    def take_over(self, boot: int) -> dict[int, bool]:
        """Give this process whoever belongs to its map. False marks a character that no
        save of the map has yet, so its only copy is the record here."""
        rows = [row.split("|") for row in self._sql(f"SELECT * FROM s3.take_over({int(boot)});").splitlines()]
        for netid, *lease, _ in rows:
            self._leases[int(netid) % 2**64] = Lease(*map(int, lease))
        return {int(row[0]) % 2**64: row[4] == "t" for row in rows}

    def settle(self, boot: int):
        """The owner has saved every character that it has accepted."""
        self._sql(f"UPDATE s3.character SET settled=true WHERE owner_boot={int(boot)} AND NOT settled;")

    def cancel_moves(self):
        """Nobody finishes the moves of a coordinator that is gone. The source still has them."""
        self._sql("SELECT s3.finish_move(ticket,target_boot,false) FROM s3.handoff WHERE state='prepared';")

    def login(self, netid: int, nickname: str, key: str) -> str:
        digest = hashlib.sha256(bytes.fromhex(key)).digest()
        return self._sql(f"SELECT s3.login({_identity(netid, nickname)},{_bytea(digest)});")

    def location(self, netid: int) -> str:
        """The map of a character, or nothing for a new one."""
        return self._sql("SELECT i.location FROM s3.character c JOIN s3.instance i ON i.boot_id=c.owner_boot "
                         f"WHERE c.account_id={account(netid)};")

    def record(self, netid: int) -> Profile:
        return Profile(bytes.fromhex(self._sql("SELECT encode(record,'hex') FROM s3.character "
                                               f"WHERE account_id={account(netid)};")))

    def lease(self, netid: int) -> Lease:
        return self._leases[netid]

    def checkpoint(self, boot: int, profile: Profile):
        """Store what the owning world saved. The first checkpoint enrolls a character."""
        identity = _identity(profile.netid, profile.nickname)
        lease = self._leases.get(profile.netid)
        if lease and self._stored.get(profile.netid) == (lease, profile.record):
            return
        if lease is None:
            row = self._sql(f"SELECT * FROM s3.enroll({identity},{int(boot)},{_bytea(profile.record)});")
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
        self._stored[profile.netid] = lease, profile.record
        if profile.heard > self._heard.get(profile.netid, 0):
            self._sql(f"DELETE FROM s3.news WHERE account_id={account(profile.netid)} AND news_id<={profile.heard};")
            self._heard[profile.netid] = profile.heard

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

    # Squads. Independent of leases: membership moves nobody and saves nothing.
    def join_squad(self, netid, nickname, leader, leader_nickname, limit) -> str:
        return self._sql(f"SELECT s3.join_squad({_identity(netid, nickname)},"
                         f"{_identity(leader, leader_nickname)},{int(limit)});")

    def leave_squad(self, netid) -> str:
        return self._sql(f"SELECT s3.leave_squad({account(netid)});")

    def squads(self) -> list[Member]:
        rows = self._sql("SELECT account_id,nickname,squad_id FROM s3.squad_member ORDER BY squad_id,account_id;")
        return [Member(int(netid) % 2**64, nickname, int(squad))
                for netid, nickname, squad in (row.split("|") for row in rows.splitlines())]

    # News for squadmates who were not there. checkpoint forgets what they have heard.
    def add_news(self, netid, words) -> News:
        require(re.fullmatch(r"[A-Za-z0-9_., -]+", words), "invalid news")
        number = self._sql(f"INSERT INTO s3.news (account_id,words) VALUES ({account(netid)},'{words}') "
                           "RETURNING news_id;")
        return News(int(number), netid, words)

    def news(self, netid) -> list[News]:
        rows = self._sql(f"SELECT news_id,words FROM s3.news WHERE account_id={account(netid)} ORDER BY news_id;")
        return [News(int(number), netid, words) for number, words in (row.split("|") for row in rows.splitlines())]

    def add_errand(self, level, words) -> News:
        require(re.fullmatch(r"@[a-z0-9_]+", level) and re.fullmatch(r"[A-Za-z0-9_., -]+", words), "invalid errand")
        number = self._sql(f"INSERT INTO s3.errand (level,words) VALUES ('{level}','{words}') RETURNING errand_id;")
        return News(int(number), level, words)

    def errands(self, level, done) -> list[News]:
        """The save that this map has started from contains everything up to done."""
        require(re.fullmatch(r"@[a-z0-9_]+", level), "invalid map")
        self._sql(f"DELETE FROM s3.errand WHERE level='{level}' AND errand_id<={int(done)};")
        rows = self._sql(f"SELECT errand_id,words FROM s3.errand WHERE level='{level}' ORDER BY errand_id;")
        return [News(int(number), level, words) for number, words in (row.split("|") for row in rows.splitlines())]

    # Copies of dungeons, see copies.py.
    def copies(self) -> list[tuple[str, str]]:
        """Name and level of each one."""
        return [tuple(row.split("|")) for row in self._sql("SELECT name,level FROM s3.copy ORDER BY number;").splitlines()]

    def make_copy(self, level) -> str:
        require(re.fullmatch(r"[a-z0-9_]+", level), "invalid level name")
        return self._sql(f"INSERT INTO s3.copy (level) VALUES ('{level}') RETURNING name;")

    def find_copy(self, level, netid, squad, hours, grace) -> str:
        """Where this squad has been, or else this player, unless that was too long ago."""
        ours = f"coalesce(v.squad_id={int(squad or 0)},false)"  # no squad has this number
        return self._sql("SELECT c.name FROM s3.copy c JOIN s3.copy_visit v USING (name) "
                         f"WHERE c.level='{level}' AND ({ours} OR v.account_id={account(netid)}) AND NOT {_old(hours, grace)} "
                         f"ORDER BY {ours} DESC, v.visited DESC LIMIT 1;")

    def visit_copy(self, name, netid, squad):
        self._sql(f"INSERT INTO s3.copy_visit VALUES ('{name}',{account(netid)},{int(squad) if squad else 'NULL'}) "
                  "ON CONFLICT (name,account_id) DO UPDATE SET squad_id=excluded.squad_id,visited=now();")
        self.see_copy(name)

    def see_copy(self, name):
        self._sql(f"UPDATE s3.copy SET seen=now() WHERE name='{name}';")

    def old_copies(self, hours, grace) -> list[str]:
        """Those that nobody will enter again, and where no character has stayed."""
        return self._sql(f"SELECT c.name FROM s3.copy c WHERE {_old(hours, grace)} AND NOT EXISTS (SELECT 1 "
                         "FROM s3.instance i WHERE i.location=c.name AND (EXISTS (SELECT 1 FROM s3.character "
                         "WHERE owner_boot=i.boot_id) OR EXISTS (SELECT 1 FROM s3.handoff WHERE target_boot=i.boot_id "
                         "AND state='prepared'))) ORDER BY c.number;").splitlines()

    def forget_copy(self, name):
        self._sql(f"DELETE FROM s3.errand WHERE level='@{name}';")
        self._sql(f"DELETE FROM s3.copy WHERE name='{name}';")

    def add_wish(self, level, netid, words, done_in=None):
        """For every copy of this level that the player enters, except one where it is already done."""
        require(re.fullmatch(r"[a-z0-9_]+", level) and re.fullmatch(r"[A-Za-z0-9_., -]+", words), "invalid wish")
        self.drop_wish(level, netid, words)
        number = self._sql(f"INSERT INTO s3.copy_wish (level,account_id,words) VALUES ('{level}',{account(netid)},'{words}') "
                           "RETURNING wish_id;")
        if done_in:
            self._sql(f"INSERT INTO s3.copy_granted VALUES ('{done_in}',{int(number)});")

    def drop_wish(self, level, netid, words):
        require(re.fullmatch(r"[a-z0-9_]+", level) and re.fullmatch(r"[A-Za-z0-9_., -]+", words), "invalid wish")
        self._sql(f"DELETE FROM s3.copy_wish WHERE level='{level}' AND account_id={account(netid)} AND words='{words}';")

    def grant_wishes(self, name, netids) -> list[News]:
        """What this copy has not been asked yet for these players."""
        accounts = ",".join(str(account(one)) for one in netids)
        rows = self._sql(f"SELECT * FROM s3.grant_wishes('{name}',ARRAY[{accounts}]::bigint[]);")
        return [News(int(number), "@" + name, words) for number, words in (row.split("|") for row in rows.splitlines())]

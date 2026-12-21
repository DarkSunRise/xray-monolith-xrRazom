"""Pass one private, stopped v20 checkpoint (directory or .xrr_peers) or two in order.

One checkpoint replays itself for the rollback checks. Two also test committing
the second after both interrupted writes and recovering both generations.
Ordinal is a position in one snapshot, never a persistent player identity.
No export or installation. The database and its journal are temporary.
"""

from contextlib import closing
import hashlib
import json
import mmap
import multiprocessing
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
from typing import NamedTuple

from check_profiles import check, InvalidProfiles


SCHEMA = """
CREATE TABLE generation (
    id INTEGER PRIMARY KEY,
    header BLOB NOT NULL,
    trailer BLOB NOT NULL,
    scop_sha256 BLOB NOT NULL,
    scoc_sha256 BLOB NOT NULL
);
CREATE TABLE profile (
    generation INTEGER NOT NULL REFERENCES generation(id),
    ordinal INTEGER NOT NULL,
    payload BLOB NOT NULL,
    PRIMARY KEY (generation, ordinal)
);
CREATE TABLE active (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    generation INTEGER NOT NULL REFERENCES generation(id)
);
"""
INTERRUPTED = 81


def require(condition):
    if not condition:
        raise ValueError("checkpoint verification failed")


def world_hashes(sidecar):
    for extension in (".scop", ".scoc"):
        digest = hashlib.sha256()
        with sidecar.with_suffix(extension).open("rb") as source:
            info = os.fstat(source.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size > 0)
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        yield digest.digest()


def open_db(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys=ON")
    require(db.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",))
    db.execute("PRAGMA synchronous=FULL")
    return db


class Snapshot(NamedTuple):
    metadata: tuple
    records: tuple
    stats: dict


def read_snapshot(source):
    if source.is_dir():
        candidates = list(source.glob("*.xrr_peers"))
        require(len(candidates) == 1)
        source = candidates[0]
    require(source.suffix.lower() == ".xrr_peers")
    with source.open("rb") as file:
        info = os.fstat(file.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size >= 12)
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            bounds = []
            stats = check(data, on_profile=lambda *span: bounds.append(span))
            require(len(bounds) == stats["profiles"])
            pos = 12
            records = []
            for i, start, end in bounds:
                require(i == len(records) and start == pos)
                records.append(data[start:end])
                pos = end
            stats.update(header_bytes=12, trailer_bytes=len(data) - pos, profile_bytes=pos - 12)
            return Snapshot((data[:12], data[pos:], *world_hashes(source)), tuple(records), stats)


def stage(db, generation, snapshot, partial=False):
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO generation VALUES(?, ?, ?, ?, ?)", (generation, *snapshot.metadata))
    count = len(snapshot.records)
    if partial:
        count //= 2
    db.executemany("INSERT INTO profile VALUES(?, ?, ?)",
                   ((generation, i, snapshot.records[i]) for i in range(count)))
    require(db.execute("SELECT COUNT(*) FROM profile WHERE generation=?", (generation,)).fetchone() == (count,))
    if not partial:
        db.execute("INSERT OR REPLACE INTO active VALUES(1, ?)", (generation,))
        require(db.execute("SELECT generation FROM active").fetchone() == (generation,))


def interrupt_writer(path, snapshot, partial):
    # Only the temporary database path and in-memory records reach this child.
    # Exit before COMMIT without Python cleanup or SQLite close.
    try:
        db = open_db(path)
        db.execute("PRAGMA cache_size=8")  # encourage spills to disk on real fixtures
        stage(db, 2, snapshot, partial)
        os._exit(INTERRUPTED)
    except Exception:
        os._exit(1)


def verify(path, snapshots):
    with closing(open_db(path)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        require(not db.execute("PRAGMA foreign_key_check").fetchall())
        require(db.execute("SELECT COUNT(*) FROM generation").fetchone() == (len(snapshots),))
        require(db.execute("SELECT generation FROM active").fetchall() == [(len(snapshots),)])
        for generation, snapshot in enumerate(snapshots, 1):
            meta = db.execute("SELECT header, trailer, scop_sha256, scoc_sha256 FROM generation WHERE id=?",
                              (generation,)).fetchone()
            require(meta == snapshot.metadata)
            rows = db.execute("SELECT ordinal, payload FROM profile WHERE generation=? ORDER BY ordinal",
                              (generation,))
            # Contiguous byte slices, including opaque fields. Check boundaries too.
            for expected in enumerate(snapshot.records):
                require(next(rows, None) == expected)
            require(next(rows, None) is None)


def probe(source, update=None):
    sources = [source] if update is None else [source, update]
    snapshots = [read_snapshot(s) for s in sources]
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe.sqlite"
        with closing(open_db(path)) as db:
            db.executescript(SCHEMA)
            stage(db, 1, snapshots[0])
            db.commit()
        verify(path, snapshots[:1])
        for partial in (True, False):
            writer = multiprocessing.get_context("spawn").Process(
                target=interrupt_writer, args=(path, snapshots[-1], partial))
            writer.start()
            writer.join(30)
            if writer.is_alive():
                writer.terminate()
                writer.join()
            require(writer.exitcode == INTERRUPTED)
            writer.close()
            verify(path, snapshots[:1])
        if update is not None:
            with closing(open_db(path)) as db:
                stage(db, 2, snapshots[1])
                db.commit()
            verify(path, snapshots)
        for original, snapshot in zip(sources, snapshots):
            require(read_snapshot(original) == snapshot)
        result = dict(snapshots[0].stats) if update is None else dict(
            generations=[s.stats for s in snapshots], profile_rows=sum(len(s.records) for s in snapshots))
        result.update(database_bytes=path.stat().st_size, world_hashes_verified=2 * len(snapshots),
                      active_generation=len(snapshots), rollback_checks=2, byte_exact=True, integrity_ok=True)
        return result


def main(args):
    if len(args) == 1 and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        require(len(args) in (1, 2))
        result = probe(*map(Path, args))
    except InvalidProfiles:
        print("Invalid v20 character data.", file=sys.stderr)
        return 1
    except Exception:
        # OS and SQLite exceptions may include private paths or supplied names.
        print("SQLite probe failed. Check the snapshot triplet and temporary storage.", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

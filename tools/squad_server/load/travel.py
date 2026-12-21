"""Local game-thread adapter and one-character transfer for trusted QA hosts."""
from pathlib import Path
import re
import time
from uuid import uuid4

from probe_handoff import require
from travel_db import DestinationFull


class Refused(RuntimeError):
    """Explicit refusal by the game thread, distinct from a missing response."""


class DepartureDeclined(Refused):
    """Source declined before GOODBYE. The player can enter the exit again."""


class WaitTimeout(RuntimeError):
    """No reply. Only an unclaimed connection hold is safe to forget."""


def wait_for(predicate, label, timeout=90):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(0.25)
    raise WaitTimeout("timeout waiting for " + label)


def publish(path, data):
    # The paused engine wakes as soon as the command becomes nonempty.
    temp = path.with_suffix("." + uuid4().hex)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Host:
    def __init__(self, app: Path, process, level):
        self.app, self.process, self.level = app, process, level
        self.boot = uuid4().int >> 65
        self.saves = self.app / "savedgames"

    def events(self):
        path = self.app / "s3-status.txt"
        return path.read_text("ascii").splitlines() if path.exists() else []

    def expect(self, event, offset=0, timeout=90):
        def received():
            lines = self.events()[offset:]
            if any(line.endswith(" refused") for line in lines):
                raise Refused(f"{self.level} rejected request waiting for {event}")
            if any(line.startswith("error ") for line in lines):
                raise RuntimeError(f"{self.level} failed while waiting for {event}")
            if event in lines:
                return True
            require(self.process.poll() is None, self.level + " stopped unexpectedly")
            return False
        wait_for(received, self.level + " " + event, timeout)
        print(self.level, event)

    def ready(self):
        self.expect("travel level " + self.level, timeout=300)
        self.expect("connected 0")

    def send(self, command, response):
        path = self.app / "s3-command.txt"
        require(self.process.poll() is None and not path.read_bytes(), "host busy or stopped")
        before = len(self.events())
        publish(path, command.encode("ascii"))
        self.expect(response, before)

    def gate(self, operation, nickname, netid):
        self.send(f"travel {operation} {nickname} {netid}", f"travel {operation} ok")

    def save(self):
        self.send("save", "saved s3_world")

    def roster(self):
        return (self.saves / "s3_world.xrr_peers").read_bytes()

    def stage(self, nickname, netid, payload):
        path = self.saves / "s3_incoming.xrr_peers"
        require(not path.exists(), "an incoming profile is still pending")
        publish(path, payload)
        try:
            self.gate("stage", nickname, netid)
        finally:
            path.unlink(missing_ok=True)

    def stop(self):
        self.send("stop", "stopping")
        require(self.process.wait(timeout=60) == 0, "unclean host stop")


class Crossing:
    """One frozen snapshot, one pending ticket at a time, no client-provided payload."""
    def __init__(self, db, source, nickname, netid=0):
        self.db, self.source, self.nickname = db, source, nickname
        self.closed = False
        self.target = None
        # freeze refuses a connected player. The test waits for GOODBYE first.
        source.gate("freeze", nickname, netid)
        source.save()
        self.frozen = source.roster()
        db.seed(source.boot, self.frozen, nickname, netid)
        self.netid = db.netid

    def prepare(self, target):
        require(not self.closed and self.target is None, "crossing already in progress or closed")
        self.ticket = str(uuid4())
        try:
            payload = self.db.prepare(self.ticket, self.source.boot, target.boot)
        except DestinationFull:
            self.resume_source()
            raise
        self.target = target
        try:
            target.stage(self.nickname, self.netid, payload)
        except Refused:
            self._cancel()
            self.resume_source()
            raise

    def resume_source(self):
        require(not self.closed and self.target is None, "reservation not released")
        self.closed = True
        self.source.gate("open", self.nickname, self.netid)

    def _cancel(self):
        require(self.db.finish(self.ticket, self.target.boot, False) == "cancelled",
                "cannot cancel reservation")
        self.target = None

    def cancel_dead_target(self):
        # A dead process cannot serve the staged record. Keep the source frozen
        # for retry, so no gameplay can make the original snapshot stale.
        require(self.target.process.poll() is not None, "target still alive")
        self._cancel()

    def accept(self):
        # SQL is the decision point. Both gates stay shut on any error until
        # the accepted profile is checkpointed and the old one is retired.
        target = self.target
        require(not self.closed and target is not None and target.process.poll() is None,
                "destination not available")
        require(self.db.finish(self.ticket, target.boot, True) == "accepted", "accept failed")
        self.closed = True
        target.save()
        self.source.gate("drop", self.nickname, self.netid)
        self.source.save()
        target.gate("open", self.nickname, self.netid)


class InGameCrossing:
    """Serve one server-authorized exit. The coordinator never signals a client."""
    def __init__(self, db, source, target):
        self.db, self.source, self.target = db, source, target

    def service(self, offset=0, timeout=420, check=None) -> Crossing:
        source, target = self.source, self.target
        require(offset >= 0 and source.level == "l01_escape" and target.level == "l02_garbage",
                "invalid travel route")

        def events(start):
            if check:
                check()
            require(source.process.poll() is None and target.process.poll() is None,
                    "travel host stopped")
            return source.events()[start:]

        def requested():
            return any(line.startswith("travel requested ") for line in events(offset))

        wait_for(requested, "authorized departure request", timeout)
        path = source.app / "s3-exit.txt"
        try:
            match = re.fullmatch(rb"([A-Za-z0-9_]{1,20}) ([0-9]{1,20}) ([0-9]{1,12})(?:\r?\n)?",
                                 path.read_bytes())
            require(match, "invalid private departure record")
            nick, netid, nonce = match.groups()
            nick, netid, nonce = nick.decode("ascii"), int(netid), nonce.decode("ascii")
            require(0 < netid < 2**64 and f"travel requested {nick} {nonce}" in events(offset),
                    "departure request does not match server record")
        finally:
            path.unlink(missing_ok=True)

        def departed():
            lines = events(start)
            if f"travel denied {nick} {nonce}" in lines:
                raise Refused("source refused departure")
            return f"travel departed {nick} {nonce}" in lines

        target.gate("expect", nick, netid)
        try:
            # The GOODBYE can arrive before Python reads the grant acknowledgement.
            start = len(source.events())
            source.gate("grant", nick, netid)
            wait_for(departed, "confirmed traveller departure", timeout)
        except Refused as exc:
            target.gate("forget", nick, netid)
            raise DepartureDeclined("source declined departure") from exc
        except WaitTimeout:
            target.gate("forget", nick, netid)
            raise

        crossing = Crossing(self.db, source, nick, netid)
        try:
            crossing.prepare(target)
        except (DestinationFull, Refused):
            # An explicit rejection reopens the source. Never undo a stage
            # with a missing acknowledgement or an uncertain SQL result.
            target.gate("forget", nick, netid)
            raise
        crossing.accept()
        return crossing

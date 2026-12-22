"""Command and event files of one map server. Commands run on its game thread."""
from pathlib import Path
import re
from typing import NamedTuple
from uuid import uuid4

from .common import require, wait_for

WORLD = "s3_world"


class Refused(RuntimeError):
    """Explicit refusal by the game thread, distinct from a missing response."""


class Departure(NamedTuple):
    nickname: str
    netid: int
    nonce: str
    level: str
    arrival: tuple = None  # on that level


def publish(path, data):
    # The paused engine wakes as soon as the command becomes nonempty.
    temp = path.with_suffix("." + uuid4().hex)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Host:
    def __init__(self, app: Path, process, level: str, port: int):
        self.app, self.process, self.level, self.port = app, process, level, port
        self.boot = uuid4().int >> 65
        self.saves = app / "savedgames"
        self._seen = 0  # events already searched for departures

    def alive(self):
        return self.process.poll() is None

    def events(self):
        path = self.app / "s3-status.txt"
        # Without the last line while the server is still writing it.
        return path.read_text("ascii").split("\n")[:-1] if path.exists() else []

    def expect(self, event, offset=0, timeout=90, refusal=None):
        def received():
            lines = self.events()[offset:]
            if refusal and refusal in lines:
                raise Refused(f"{self.level} answered {refusal}")
            if any(line.startswith("error ") for line in lines):
                raise RuntimeError(f"{self.level} failed while waiting for {event}")
            if event in lines:
                return True
            require(self.alive(), self.level + " stopped unexpectedly")
            return False
        wait_for(received, self.level + " " + event, timeout)
        print(self.level, event)

    def ready(self):
        self.expect("travel level " + self.level, timeout=300)
        self.expect("connected 0")

    def send(self, command, response, refusal=None):
        path = self.app / "s3-command.txt"
        require(self.alive() and not path.read_bytes(), "host busy or stopped")
        before = len(self.events())
        publish(path, command.encode("ascii"))
        self.expect(response, before, refusal=refusal)

    def gate(self, operation, nickname, netid, *extra):
        words = " ".join(map(str, ("travel", operation, nickname, netid, *extra)))
        self.send(words, f"travel {operation} ok", f"travel {operation} refused")

    def save(self):
        self.send("save", "saved " + WORLD)

    def roster(self):
        return (self.saves / (WORLD + ".xrr_peers")).read_bytes()

    def stage(self, nickname, netid, payload):
        path = self.saves / "s3_incoming.xrr_peers"
        require(not path.exists(), "an incoming profile is still pending")
        publish(path, payload)
        try:
            self.gate("stage", nickname, netid)
        finally:
            path.unlink(missing_ok=True)

    def departures(self):
        """Exits that this server has validated and not yet denied, each once."""
        lines = self.events()
        fresh, self._seen = lines[self._seen:], len(lines)
        found = []
        for line in fresh:
            match = re.fullmatch(r"travel requested ([A-Za-z0-9_]{1,20}) ([0-9]{1,12})", line)
            if not match:
                continue
            nickname, nonce = match.groups()
            path = self.app / f"s3-exit-{nickname}-{nonce}.txt"
            if f"travel denied {nickname} {nonce}" in fresh or not path.exists():
                path.unlink(missing_ok=True)
                continue
            text = path.read_text("ascii")
            path.unlink()
            number = r" (-?[0-9]+\.[0-9]+)"
            exit_ = re.fullmatch(r"([0-9]{1,20}) ([a-z0-9_]+)(?:" + number * 3 + r")?\s*", text)
            require(exit_ and 0 < int(exit_[1]) < 2**64, "invalid departure record")
            arrival = tuple(map(float, exit_.groups()[2:])) if exit_[3] else None
            found.append(Departure(nickname, int(exit_[1]), nonce, exit_[2], arrival))
        return found

    def stop(self):
        self.send("stop", "stopping")
        require(self.process.wait(timeout=60) == 0, "unclean host stop")

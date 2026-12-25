"""Command and event files of one map server. Commands run on its game thread."""
from pathlib import Path
import re
import time
from typing import NamedTuple
from uuid import uuid4

from .common import WaitTimeout, insist, require, wait_for
from .roster import parse_roster

WORLD = "s3_world"
# Everybody at an exit or a door waits for a map that does not answer, and they have 170 s.
TAKE_SECONDS, ANSWER_SECONDS = 30, 45


class Refused(RuntimeError):
    """Explicit refusal by the game thread, distinct from a missing response."""


class HostFailed(RuntimeError):
    """This server gave no usable answer. It may still have acted."""
    def __init__(self, host, message):
        super().__init__(message)
        self.host = host


class Departure(NamedTuple):
    nickname: str
    netid: int
    nonce: str
    level: str
    arrival: tuple = None  # on that level


class Login(NamedTuple):
    """A connection that the engine holds until answer_login."""
    connection: int
    netid: int
    nickname: str
    key: str


class SquadRequest(NamedTuple):
    """Join the leader's squad, or leave the own one without a leader."""
    netid: int
    nickname: str
    leader: int = None
    leader_nickname: str = None


def publish(path, data):
    # The paused engine wakes as soon as the command becomes nonempty.
    temp = path.with_suffix("." + uuid4().hex)
    try:
        temp.write_bytes(data)
        insist(lambda: temp.replace(path))
    finally:
        temp.unlink(missing_ok=True)


class Host:
    def __init__(self, app: Path, process, level: str, port: int, name: str = None):
        self.app, self.process, self.level, self.port = app, process, level, port
        self.name = name or level  # a copy of a dungeon has its own, see copies.py
        self.boot = uuid4().int >> 65
        self.saves = app / "savedgames"
        self._seen = {}  # reader -> events already searched
        self._lines, self._read = [], 0

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def events(self):
        path = self.app / "s3-status.txt"
        if path.exists():
            with path.open("rb") as file:
                file.seek(self._read)
                # Without the last line while the server is still writing it.
                fresh = file.read().rpartition(b"\n")
            self._read += len(fresh[0]) + len(fresh[1])
            if fresh[1]:
                self._lines += fresh[0].decode("ascii").replace("\r", "").split("\n")
        return self._lines

    def expect(self, event, offset=0, timeout=ANSWER_SECONDS, refusal=None):
        def received():
            lines = self.events()[offset:]
            if refusal and refusal in lines:
                raise Refused(f"{self.level} answered {refusal}")
            if any(line.startswith("error ") for line in lines):
                raise HostFailed(self, f"{self.level} failed while waiting for {event}")
            if event in lines:
                return True
            if not self.alive():
                raise HostFailed(self, self.level + " stopped unexpectedly")
            return False
        try:
            wait_for(received, self.level + " " + event, timeout, 0.05)
        except WaitTimeout as late:
            raise HostFailed(self, str(late)) from None
        print(self.level, event)

    def ready(self):
        self.expect("travel level " + self.level, timeout=300)
        self.expect("connected 0")

    def send(self, command, response, refusal=None):
        path = self.app / "s3-command.txt"
        if not self.alive() or path.read_bytes():
            raise HostFailed(self, self.level + " is busy or stopped")
        before = len(self.events())
        publish(path, command.encode("ascii"))
        # The server also saves by itself. Only what it says after taking the command is the answer.
        until = time.monotonic() + TAKE_SECONDS
        while self.alive():
            count = len(self.events())
            if not path.read_bytes():
                break
            if time.monotonic() >= until:
                raise HostFailed(self, f"{self.level} does not take commands")
            before = count
            time.sleep(0.02)
        self.expect(response, before, refusal=refusal)

    def gate(self, operation, nickname, netid, *extra):
        words = " ".join(map(str, ("travel", operation, nickname, netid, *extra)))
        self.send(words, f"travel {operation} ok", f"travel {operation} refused")

    def save(self):
        self.send("save", "saved " + WORLD)

    def roster(self):
        return (self.saves / (WORLD + ".xrr_peers")).read_bytes()

    def characters(self):
        """Everybody in the last save, which has no roster until somebody has played there."""
        return parse_roster(self.roster()) if (self.saves / (WORLD + ".xrr_peers")).exists() else {}

    def stage(self, nickname, netid, payload):
        path = self.saves / "s3_incoming.xrr_peers"
        require(not path.exists(), "an incoming profile is still pending")
        publish(path, payload)
        try:
            self.gate("stage", nickname, netid)
        finally:
            path.unlink(missing_ok=True)

    def _fresh(self, reader):
        lines = self.events()
        start, self._seen[reader] = self._seen.get(reader, 0), len(lines)
        return lines[start:]

    def _skip(self, what):
        """Part of it comes from a client, so it concerns nobody else."""
        print(self.level, "ignored an invalid", what, flush=True)

    def logins(self):
        """Players who wait at the door of this map, each once."""
        found = []
        for line in self._fresh("logins"):
            match = re.fullmatch(r"login requested ([0-9]{1,10})", line)
            path = match and self.app / f"s3-login-{match[1]}.txt"
            if not path or not path.exists():
                continue
            text = path.read_text("ascii")
            path.unlink()
            login = re.fullmatch(r"([0-9]{1,20}) ([A-Za-z0-9_]{1,20}) ([0-9a-f]{64})\s*", text)
            if not login or not 0 < int(login[1]) < 2**64:
                self._skip("login")
                continue
            found.append(Login(int(match[1]), int(login[1]), login[2], login[3]))
        return found

    def answer_login(self, connection, verdict):
        """Whether the engine carried it out. It does not when the player has gone."""
        try:
            self.send(f"login {connection} {verdict}", "login ok", "login refused")
            return True
        except Refused:
            return False

    def squad_requests(self):
        """Changes that players of this map have agreed on, each once."""
        found = []
        for line in self._fresh("squads"):
            match = re.fullmatch(r"squad requested ([0-9]{1,9})", line)
            path = match and self.app / f"s3-squad-{match[1]}.txt"
            if not path or not path.exists():
                continue
            text = path.read_text("ascii")
            path.unlink()
            player = r" ([0-9]{1,20}) ([A-Za-z0-9_]{1,20})"
            request = re.fullmatch("join" + player + player + r"\s*", text) or \
                re.fullmatch("leave" + player + r"\s*", text)
            words = request.groups() if request else ()
            if not words or not all(0 < int(one) < 2**64 for one in words[::2]):
                self._skip("squad request")
                continue
            found.append(SquadRequest(*(one if at % 2 else int(one) for at, one in enumerate(words))))
        return found

    def share_squads(self, members):
        """Replace the membership this server knows, for all maps and also for offline players."""
        path = self.app / "s3-squads.txt"
        publish(path, "".join(f"{one.netid} {one.nickname} {one.squad}\n" for one in members).encode("ascii"))
        try:
            self.send("squads", "squads ok", "squads refused")
        finally:
            path.unlink(missing_ok=True)

    def news(self):
        """What squadmates elsewhere should hear, as (netid, words), each once.
        "want" comes from a player who has just arrived here. "@map" instead of
        the player is an errand for a map, which itself wants what it has not done."""
        found = []
        for line in self._fresh("news"):
            match = re.fullmatch(r"news told ([0-9]{1,9})", line)
            path = match and self.app / f"s3-news-{match[1]}.txt"
            if not path or not path.exists():
                continue
            text = path.read_text("ascii")
            path.unlink()
            for one in text.splitlines():
                told = re.fullmatch(r"(@[a-z0-9_]{1,64}|[0-9]{1,20}) (want|[a-z0-9_]+(?: [A-Za-z0-9_.,-]{1,200}){1,9})", one)
                if told and told[1][0] == "@":
                    found.append((told[1], told[2]))
                elif told and 0 < int(told[1]) < 2**64:
                    found.append((int(told[1]), told[2]))
                else:
                    self._skip("news")
        return found

    def share_news(self, news):
        """The server keeps what is for itself and its own players, and ignores the rest. It knows itself
        only by its level, so it must not hear what is for another copy."""
        path = self.app / "s3-news.txt"
        lines = [f"{one.number} {'@' + self.level if one.to == '@' + self.name else one.to} {one.words}\n"
                 for one in news if isinstance(one.to, int) or one.to == "@" + self.name]
        publish(path, "".join(lines).encode("ascii"))
        try:
            self.send("news", "news ok")
        finally:
            path.unlink(missing_ok=True)

    def departures(self):
        """Exits that this server has validated and not yet denied, each once."""
        fresh, found = self._fresh("departures"), []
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
            if not exit_ or not 0 < int(exit_[1]) < 2**64:
                self._skip("departure")
                continue
            arrival = tuple(map(float, exit_.groups()[2:])) if exit_[3] else None
            found.append(Departure(nickname, int(exit_[1]), nonce, exit_[2], arrival))
        return found

    def stop(self):
        self.send("stop", "stopping")
        require(self.process.wait(timeout=60) == 0, "unclean host stop")

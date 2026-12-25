"""The lasting PostgreSQL 17 of an online world, in a named local container.

It has no network. SQL goes through one psql session inside the container, whose
advisory lock also keeps a second coordinator out.

With "database_socket" in world.json somebody else runs PostgreSQL, and psql here reaches
it through that folder. So a world that is in a container itself needs no access to Docker.
"""
from pathlib import Path
import queue
import secrets
import subprocess
import threading
import time
from uuid import uuid4

from .common import require, wait_for
from .processes import DOCKER_CONTEXT, HIDDEN
from .store import SCHEMAS

IMAGE = "postgres:17-alpine"
PSQL = ["psql", "-XqAt", "-U", "postgres", "-d", "postgres"]
LOCK = 0x5333  # one coordinator per database


class DatabaseLost(Exception):
    """The session ended. Whether its last statement took effect is unknown."""


class Database:
    def __init__(self, name, context=DOCKER_CONTEXT, socket=None):
        self.cli, self.name, self.session = ["docker", "--context", context], name, None
        self.socket = socket

    @classmethod
    def of(cls, config):
        """The one that world.json names."""
        return cls(config["database"], config.get("docker_context", DOCKER_CONTEXT), config.get("database_socket"))

    def docker(self, *args, **options):
        return self._run(self.cli + list(args), **options)

    def _tool(self, name, *args):
        """A program of PostgreSQL, beside the server or connected to it."""
        if self.socket:
            return [name, "-h", self.socket, *args]
        return [*self.cli, "exec", "-i", "-u", "postgres", self.name, name, *args]

    @staticmethod
    def _run(command, timeout=60, stdout=subprocess.PIPE):
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stdout,
                                    stderr=subprocess.PIPE, timeout=timeout, check=False, **HIDDEN)
        except subprocess.TimeoutExpired:
            raise DatabaseLost(command[0] + " does not answer") from None
        if result.returncode:
            raise DatabaseLost(command[0] + ": " + result.stderr.decode("utf-8", "replace").strip()[:300])
        return (result.stdout or b"").decode("utf-8", "replace").strip()

    def open(self):
        """Create or start the container, and take the coordinator's lock."""
        self.close()
        if not self.socket:
            self._start()
        wait_for(self._ready, "PostgreSQL", 90)
        self.session = subprocess.Popen(self._tool(*PSQL), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, **HIDDEN)
        self._answers = queue.Queue()
        threading.Thread(target=self._pump, args=(self.session, self._answers), daemon=True).start()
        # A coordinator that was just killed can hold the lock until its session ends.
        wait_for(lambda: self.sql(f"SELECT pg_try_advisory_lock({LOCK});") == "t",
                 "the other coordinator of this world to stop", 20)
        new = self.sql("SELECT to_regnamespace('s3') IS NULL;") == "t"
        version = 0 if new else int(self.sql("SELECT number FROM s3.version;"))
        require(version <= len(SCHEMAS), "this database belongs to a newer version of the server")
        for step in SCHEMAS[version:]:
            self.sql(step.read_text(encoding="utf-8"))
        # A script that fails halfway ends with a COMMIT that undoes it, and psql calls that a success.
        require(int(self.sql("SELECT number FROM s3.version;")) == len(SCHEMAS), "the database could not be updated")

    def _start(self):
        if not self.docker("ps", "-aq", "--filter", f"name=^/{self.name}$"):
            self.docker("run", "--pull=never", "--detach", "--name", self.name, "--restart", "unless-stopped",
                        "--network", "none", "--memory", "1g", "--volume", self.name + ":/var/lib/postgresql/data",
                        "-e", "POSTGRES_PASSWORD=" + secrets.token_urlsafe(24), IMAGE,
                        "postgres", "-c", "listen_addresses=")
        self.docker("start", self.name)

    def _ready(self):
        # The image runs a temporary server while it creates the cluster. Through a socket nobody can tell the two
        # apart. If the session hits the first one, it ends, and the coordinator opens the database again.
        try:
            return (self.socket or self.docker("exec", self.name, "cat", "/proc/1/comm") == "postgres") and \
                self._run(self._tool("pg_isready", "-q", "-U", "postgres")) == ""
        except DatabaseLost:
            return False

    @staticmethod
    def _pump(session, answers):
        for line in session.stdout:
            answers.put(line.decode("utf-8").rstrip("\r\n"))
        answers.put(None)

    def sql(self, text, timeout=30):
        """Run one statement. A script with its own transaction also counts as one."""
        end = uuid4().hex
        try:
            self.session.stdin.write(f"{text}\n\\echo {end} :ERROR\n".encode("utf-8"))
            self.session.stdin.flush()
            lines, until = [], time.monotonic() + timeout
            while True:
                line = self._answers.get(timeout=max(0, until - time.monotonic()))
                if line is None:
                    raise OSError
                if line.startswith(end):
                    require(line.endswith("false"), "SQL failed")
                    return "\n".join(lines)
                lines.append(line)
        except (OSError, ValueError, queue.Empty):
            self.close()
            raise DatabaseLost("the database session ended") from None

    def backup(self, folder: Path, keep=14):
        folder.mkdir(exist_ok=True)
        path = folder / time.strftime("characters-%Y%m%d-%H%M%S.dump")
        part = folder / "unfinished.tmp"
        with part.open("wb") as file:
            self._run(self._tool("pg_dump", "-U", "postgres", "-Fc", "postgres"), stdout=file, timeout=300)
        part.replace(path)
        for old in sorted(folder.glob("characters-*.dump"))[:-keep]:
            old.unlink()

    def close(self):
        if self.session and self.session.poll() is None:
            self.session.kill()
            self.session.wait()

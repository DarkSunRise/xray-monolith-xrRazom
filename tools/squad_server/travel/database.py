"""The lasting PostgreSQL 17 of an online world, in a named local container.

It has no network. SQL goes through one psql session inside the container, whose
advisory lock also keeps a second coordinator out.
"""
from pathlib import Path
import queue
import secrets
import subprocess
import threading
import time
from uuid import uuid4

from .common import require, wait_for
from .store import SCHEMAS

IMAGE = "postgres:17-alpine"
PSQL = ["psql", "-XqAt", "-U", "postgres", "-d", "postgres"]
LOCK = 0x5333  # one coordinator per database
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DatabaseLost(Exception):
    """The session ended. Whether its last statement took effect is unknown."""


class Database:
    def __init__(self, name, context="desktop-linux"):
        self.cli, self.name, self.session = ["docker", "--context", context], name, None

    def docker(self, *args, timeout=60, stdout=subprocess.PIPE):
        try:
            result = subprocess.run(self.cli + list(args), stdin=subprocess.DEVNULL, stdout=stdout,
                                    stderr=subprocess.PIPE, timeout=timeout, check=False, creationflags=HIDDEN)
        except subprocess.TimeoutExpired:
            raise DatabaseLost("docker does not answer") from None
        if result.returncode:
            raise DatabaseLost("docker: " + result.stderr.decode("utf-8", "replace").strip()[:300])
        return (result.stdout or b"").decode("utf-8", "replace").strip()

    def open(self):
        """Create or start the container, and take the coordinator's lock."""
        self.close()
        if not self.docker("ps", "-aq", "--filter", f"name=^/{self.name}$"):
            self.docker("run", "--pull=never", "--detach", "--name", self.name, "--restart", "unless-stopped",
                        "--network", "none", "--memory", "1g", "--volume", self.name + ":/var/lib/postgresql/data",
                        "-e", "POSTGRES_PASSWORD=" + secrets.token_urlsafe(24), IMAGE,
                        "postgres", "-c", "listen_addresses=")
        self.docker("start", self.name)

        def ready():
            # The image runs a temporary server while it creates the cluster.
            try:
                return self.docker("exec", self.name, "cat", "/proc/1/comm") == "postgres" and \
                    self.docker("exec", self.name, "pg_isready", "-q", "-U", "postgres") == ""
            except DatabaseLost:
                return False
        wait_for(ready, "PostgreSQL", 90)
        self.session = subprocess.Popen(self.cli + ["exec", "-i", "-u", "postgres", self.name] + PSQL,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        creationflags=HIDDEN)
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
            self.docker("exec", "-u", "postgres", self.name, "pg_dump", "-U", "postgres", "-Fc", "postgres",
                        stdout=file, timeout=300)
        part.replace(path)
        for old in sorted(folder.glob("characters-*.dump"))[:-keep]:
            old.unlink()

    def close(self):
        if self.session and self.session.poll() is None:
            self.session.kill()
            self.session.wait()

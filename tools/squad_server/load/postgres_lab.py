"""Disposable local PostgreSQL 17 for travel tests.

No network, host mounts or real checkpoint. Requires a local postgres:17-alpine
image and only Python's standard library. Never connects to an existing database.
"""
from contextlib import contextmanager
from pathlib import Path
import re
import secrets
import subprocess
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel.common import require, wait_for
from travel.store import SCHEMAS

IMAGE = "postgres:17-alpine"
PSQL = ["psql", "-XqAt", "-U", "postgres", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]


class PostgresLab:
    def __init__(self, context):
        self.cli = ["docker", "--context", context]
        endpoint = self.run("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
        require(endpoint.startswith(("npipe:////./pipe/", "unix:///")), "use a local Docker context")
        self.name = "s3-travel-" + uuid4().hex

    def run(self, *args, sql=None, timeout=30):
        result = subprocess.run(self.cli + list(args), input=sql, text=True, capture_output=True,
                                timeout=timeout, check=False)
        require(result.returncode == 0, "Docker or SQL failed: " + result.stderr.strip()[:600])
        return result.stdout.strip()

    def sql(self, text):
        return self.run(*self.session, sql=text)

    def expect(self, statement, wanted):
        actual = self.sql(statement)
        require(actual == wanted, f"{statement} gave {actual!r}, expected {wanted!r}")

    @contextmanager
    def running(self):
        """Start an isolated instance with the ownership schema. Nothing outlives it."""
        cid = self.run("run", "--pull=never", "--rm", "--detach", "--name", self.name,
                       "--network", "none", "--memory", "384m", "--cpus", "1",
                       "--tmpfs", "/var/lib/postgresql/data:rw,nosuid,nodev,size=160m",
                       "-e", "POSTGRES_PASSWORD=" + secrets.token_urlsafe(24), IMAGE,
                       "postgres", "-c", "listen_addresses=")
        require(re.fullmatch(r"[a-f0-9]{64}", cid), "unexpected Docker ID")
        try:
            self.session = ["exec", "-i", "-u", "postgres", cid] + PSQL
            def ready():
                process = self.run("exec", cid, "cat", "/proc/1/comm")
                if process != "postgres":
                    return False
                try:
                    return self.sql("SELECT 1;") == "1"
                except RuntimeError:
                    return False
            wait_for(ready, "PostgreSQL", 60)
            self.expect("SHOW transaction_isolation;", "read committed")
            self.expect("SELECT current_setting('server_version_num')::int/10000;", "17")
            for step in SCHEMAS:
                self.sql(step.read_text(encoding="utf-8"))
            yield self
        finally:
            self.run("stop", "--time", "10", cid)
            wait_for(lambda: not self.run("ps", "-aq", "--filter", "id=" + cid), "container removal")
            print("Temporary PostgreSQL removed")

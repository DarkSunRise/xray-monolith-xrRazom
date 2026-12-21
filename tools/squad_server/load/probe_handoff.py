"""Run handoff.sql on disposable local PostgreSQL 17 with independent sessions.

No network, host mounts or real checkpoint. Requires a local postgres:17-alpine
image and only Python's standard library. The test never connects to an
existing database. A third session observes the actual lock before a race
can pass, so a sequential retry alone cannot look like concurrent success.
"""
import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import secrets
import subprocess
import time
from uuid import UUID, uuid4

IMAGE = "postgres:17-alpine"
PSQL = ["psql", "-XqAt", "-U", "postgres", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def wait_until(predicate, label, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.1)
    raise RuntimeError("timeout waiting for " + label)


class Lab:
    def __init__(self, context):
        self.cli = ["docker", "--context", context]
        endpoint = self.run("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
        require(endpoint.startswith(("npipe:////./pipe/", "unix:///")), "use a local Docker context")
        self.name = "s3-handoff-" + uuid4().hex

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

    def execute(self):
        with self.running():
            exercise(self)

    @contextmanager
    def running(self):
        """One isolated lab, also usable by the two-process travel test."""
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
            wait_until(ready, "PostgreSQL", 60)
            self.expect("SHOW transaction_isolation;", "read committed")
            self.expect("SELECT current_setting('server_version_num')::int/10000;", "17")
            self.sql(Path(__file__).with_name("handoff.sql").read_text(encoding="utf-8"))
            yield self
        finally:
            self.run("stop", "--time", "10", cid)
            wait_until(lambda: not self.run("ps", "-aq", "--filter", "id=" + cid), "container removal")
            print("Temporary PostgreSQL removed")

    def race(self, first, second, expected):
        session = self.cli + self.session
        active = []
        try:
            def begin(label, query):
                process = subprocess.Popen(session, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True)
                active.append(process)
                process.stdin.write(f"SET application_name='s3_{label}'; SET lock_timeout='30s'; "
                                    "SET idle_in_transaction_session_timeout='45s'; BEGIN;\n"
                                    + query + "\n")
                process.stdin.flush()
                return process

            def finish(process):
                result, _ = process.communicate("COMMIT;\n", timeout=15)
                require(process.returncode == 0, result)
                return result.strip()

            holder = begin("holder", first)
            wait_until(lambda: self.sql("SELECT count(*) FROM pg_stat_activity "
                                        "WHERE application_name='s3_holder' "
                                        "AND state='idle in transaction';") == "1", "active holder")
            rival = begin("rival", second)
            wait_until(lambda: self.sql("SELECT count(*) FROM pg_stat_activity r, pg_stat_activity h "
                                        "WHERE r.application_name='s3_rival' AND h.application_name='s3_holder' "
                                        "AND h.pid=ANY(pg_blocking_pids(r.pid));") == "1", "blocked rival")
            observed = finish(holder), finish(rival)
            require(observed == expected, f"race gave {observed!r} instead of {expected!r}")
            print("PASS observed blocking and outcomes", *observed)
        finally:
            for process in active:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


def prepare(ticket, actor, target, epoch=1, revision=0, source=10):
    return (f"SELECT s3_lab.prepare_move('{UUID(int=ticket)}',{actor},{source},"
            f"{target},{epoch},{revision});")


def finish(ticket, target, accept=True):
    return f"SELECT s3_lab.finish_move('{UUID(int=ticket)}',{target},{str(accept).lower()});"


def exercise(lab):
    lab.sql("""
        INSERT INTO s3_lab.instance VALUES (10,'cordon',8),(20,'bar',2),(30,'garbage',1);
        INSERT INTO s3_lab.avatar(character_id,account_id,owner_boot,cash)
            SELECT n,100+n,10,1000*n FROM generate_series(1,3) n;
        INSERT INTO s3_lab.item VALUES (41,1,'pistol'),(42,1,'ammo'),(43,2,'rifle'),(44,3,'bandage');
    """)
    items = "SELECT persistent_id,character_id,section FROM s3_lab.item ORDER BY 1;"
    original = lab.sql(items)
    lab.race(prepare(1, 1, 20), prepare(2, 1, 30), ("prepared", "stale"))
    lab.expect(prepare(1, 1, 20), "replay-prepared")
    lab.expect(prepare(1, 1, 30), "ticket-conflict")
    lab.expect("SELECT s3_lab.save_cash(1,10,1,0,9999) IS NULL;", "t")
    lab.expect("SELECT s3_lab.save_cash(1,10,2,0,9999) IS NULL;", "t")
    lab.expect(finish(1, 30), "stale")
    lab.race(finish(1, 20), finish(1, 20, False), ("accepted", "replay-accepted"))
    lab.expect(finish(1, 20), "replay-accepted")
    lab.expect("SELECT s3_lab.save_cash(1,10,1,0,9999) IS NULL;", "t")
    lab.expect("SELECT s3_lab.save_cash(1,20,3,0,860);", "1")
    lab.expect("SELECT s3_lab.save_cash(1,20,3,0,740) IS NULL;", "t")
    lab.race(prepare(3, 2, 20), prepare(4, 3, 20), ("prepared", "full"))
    lab.expect("SELECT used FROM s3_lab.slots WHERE boot_id=20;", "2")
    lab.expect(finish(3, 20, False), "cancelled")
    lab.expect(finish(3, 20), "replay-cancelled")
    lab.expect("SELECT s3_lab.save_cash(2,10,1,0,0) IS NULL;", "t")
    lab.expect("BEGIN;\n" + prepare(4, 3, 20) + "\nROLLBACK;", "prepared")
    lab.expect("SELECT count(*) FROM s3_lab.handoff WHERE state='prepared';", "0")
    lab.expect("SELECT used FROM s3_lab.slots WHERE boot_id=20;", "1")
    lab.expect(prepare(5, 1, 10, 3, 1, 20), "prepared")
    lab.expect(finish(5, 10), "accepted")
    lab.expect(finish(1, 20), "replay-accepted")
    lab.expect("SELECT character_id,owner_boot,epoch,revision,cash,pending IS NULL "
               "FROM s3_lab.avatar ORDER BY 1;", "1|10|5|1|860|t\n2|10|3|0|2000|t\n3|10|1|0|3000|t")
    lab.expect(items, original)
    print("PASS return trip, stale saves, retries, cancellation, rollback, balances and item ownership")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", default="default", help="local Docker context")
    Lab(parser.parse_args().context).execute()

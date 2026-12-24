"""Use the game coordinator with a fresh, private PostgreSQL server on loopback QA."""
from contextlib import contextmanager
from pathlib import Path
import subprocess

from travel.common import require
from travel.coordinator import Coordinator
from travel.host import Host
from travel.store import CharacterStore, SCHEMAS


@contextmanager
def temporary_world(capacity=2):
    # Run as the container's unprivileged user. The cluster lives in the
    # disposable overlay. No TCP listener, host login or persistent volume.
    data = Path.home() / "cluster"
    data.mkdir(mode=0o700)
    db = "squad3-linux-qa"
    socket = ["-h", str(data)]
    with (data.parent / "postgres.log").open("wb") as log:
        def execute(*args, statement=None):
            run = subprocess.run(args, input=(statement or "").encode("utf-8"), stdout=subprocess.PIPE,
                                 stderr=log, timeout=60, check=True)
            return run.stdout.decode("utf-8").strip()

        def sql(statement):
            return execute("psql", *socket, "-XqAt", "-d", db, "-v", "ON_ERROR_STOP=1", statement=statement)

        execute("initdb", "-D", str(data), "-E", "UTF8", "--no-locale", "--auth-local=peer", "--auth-host=reject")
        ctl = ["pg_ctl", "-D", str(data), "-w"]
        execute(*ctl, "start", "-l", str(data.parent / "server.log"), "-o",
                f"-c listen_addresses='' -k {data} -c shared_buffers=32MB")
        try:
            execute("createdb", *socket, db)
            for step in SCHEMAS:
                sql(step.read_text(encoding="utf-8"))
            require(int(sql("SELECT number FROM s3.version;")) == len(SCHEMAS), "incomplete QA schema")
            print("Local PostgreSQL", sql("SHOW server_version;"), "schema", len(SCHEMAS))
            yield Coordinator(CharacterStore(sql), capacity=capacity)
        finally:
            execute(*ctl, "stop", "-m", "fast")


def attach(world, app, child, level, port):
    host = Host(app, child, level, port)
    world.attach(host)
    return host


def transfer(world, level, client):
    def alive():
        require(client.poll() is None, "lost client during crossing")
        require(all(host.alive() for host in world.hosts.values()), "lost map during crossing")

    crossed = world.serve(timeout=150, check=alive)
    require(len(crossed.travellers) == 1 and not crossed.returned, "travel declined")
    one, = crossed.travellers
    require(one.nickname == "SquadQA1" and crossed.target.level == level, "wrong traveller or destination")
    require(world.store.location(one.netid) == level, "database still owns the player on the wrong map")
    require(one.nickname not in crossed.source.characters(), "stale player on the origin map")
    require(crossed.target.characters()[one.nickname].netid == one.netid, "wrong identity in destination save")
    return one.netid

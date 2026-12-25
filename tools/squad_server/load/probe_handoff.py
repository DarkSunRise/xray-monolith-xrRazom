"""Race the ownership rules on disposable PostgreSQL 17 with independent sessions.

A third session observes the actual lock before a race can pass, so a
sequential retry alone cannot look like concurrent success.
"""
import argparse
import subprocess
from uuid import UUID

from postgres_lab import PostgresLab, require, wait_for
from travel.store import CharacterStore


def race(lab, first, second, expected):
    session = lab.cli + lab.session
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
        wait_for(lambda: lab.sql("SELECT count(*) FROM pg_stat_activity "
                                    "WHERE application_name='s3_holder' "
                                    "AND state='idle in transaction';") == "1", "active holder")
        rival = begin("rival", second)
        wait_for(lambda: lab.sql("SELECT count(*) FROM pg_stat_activity r, pg_stat_activity h "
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
    return (f"SELECT s3.prepare_move('{UUID(int=ticket)}',{actor},{source},"
            f"{target},{epoch},{revision});")


def finish(ticket, target, accept=True):
    return f"SELECT s3.finish_move('{UUID(int=ticket)}',{target},{str(accept).lower()});"


def save(actor, boot, epoch, revision, record):
    return f"SELECT coalesce(s3.save_record({actor},{boot},{epoch},{revision},'{record}'),-1);"


def join(account, leader, limit=3):
    return f"SELECT s3.join_squad({account},'P{account}',{leader},'P{leader}',{limit});"


def copies(lab):
    """Dungeons of a squad: who finds which one, how long, and what their tasks want there."""
    store, level = CharacterStore(lab.sql), "l04u_labx18"
    big = 2**64 - 5  # a negative number for SQL
    require(store.find_copy(level, big, None, 24, 1) == "", "a copy out of nothing")
    first = store.make_copy(level)
    require(first == level + "_1" and store.copies() == [(first, level)], "no copy")
    store.visit_copy(first, big, None)
    require(store.find_copy(level, big, None, 24, 1) == first and store.find_copy(level, 6, None, 24, 1) == "" and
            store.find_copy("labx8", big, None, 24, 1) == "", "a wrong copy")
    second = store.make_copy(level)
    store.visit_copy(second, 6, 3)
    require(store.find_copy(level, big, 3, 24, 1) == second, "the squad does not come first")
    require(store.find_copy(level, big, 4, 24, 1) == first, "no own copy in another squad")
    for wish in ("create_squad 6 boars camp", "spawn_object 6 notes path", "spawn_object 6 notes path"):
        store.add_wish(level, 6, wish)
    store.add_wish(level, big, "spawn_object 5 notes path", second)
    news = store.grant_wishes(second, [6, big])
    require([one.words for one in news] == ["create_squad 6 boars camp", "spawn_object 6 notes path"] and
            store.errands("@" + second, 0) == news and not store.grant_wishes(second, [6, big]), "wishes are not granted once")
    store.drop_wish(level, 6, "spawn_object 6 notes path")
    require([one.words for one in store.grant_wishes(first, [6, big])] ==
            ["create_squad 6 boars camp", "spawn_object 5 notes path"], "a new copy has other wishes")
    lab.sql("UPDATE s3.copy SET made=now()-interval '25 hours';")
    require(store.find_copy(level, big, None, 24, 1) == first and store.old_copies(24, 1) == [], "old too soon")
    lab.sql("UPDATE s3.copy SET seen=now()-interval '2 hours';")
    require(store.find_copy(level, big, None, 24, 1) == "" and store.old_copies(24, 1) == [first, second], "never old")
    store.register(60, first, 8)
    lab.expect("SELECT count(*) FROM s3.enroll(90,'Sleeper',60,'x');", "1")
    require(store.old_copies(24, 1) == [second], "the place of a character would go")
    store.forget_copy(second)
    require(store.copies() == [(first, level)] and store.errands("@" + second, 0) == [], "a copy was not forgotten")
    lab.expect("SELECT count(*) FROM s3.copy_visit;", "1")
    store.see_copy(first)
    require(store.find_copy(level, big, None, 24, 1) == first, "somebody has just been there")
    require(store.make_copy(level) == level + "_3", "a number was used again")
    print("PASS copies of dungeons")


def logins(lab):
    store, key, other = CharacterStore(lab.sql), "0a" * 32, "0b" * 32
    require(store.login(2**64 - 7, "Newcomer", key) == "ok", "first login")
    require(store.login(2**64 - 7, "Newcomer", other) == "key", "a stolen account number is enough")
    require(store.login(70, "nEWCOMER", key) == "taken", "a name was given twice")
    require(store.login(2**64 - 7, "Renamed", key) == "ok", "a free name was refused")
    require(store.login(70, "Newcomer", other) == "ok", "a released name stayed taken")
    require(store.login(70, "Renamed", other) == "taken", "renamed to a taken name")
    lab.sql("INSERT INTO s3.instance VALUES (40,'bar',8);")
    lab.expect("SELECT count(*) FROM s3.enroll(70,'Newcomer',40,'x');", "1")
    require(store.login(70, "Another", other) == "renamed", "a character changed its name")
    # The map may save the character only after the player has tried another name.
    require(store.login(71, "First", key) == "ok" and store.login(71, "Second", key) == "ok", "a free name was refused")
    lab.expect("SELECT count(*) FROM s3.enroll(71,'First',40,'x');", "1")
    require(store.login(71, "Second", key) == "renamed", "a character changed its name")
    require(store.login(71, "First", key) == "ok", "a character lost its player")
    lab.expect("SELECT count(*) FROM s3.account WHERE encode(key_hash,'hex') IN "
               f"('{key}','{other}');", "0")
    print("PASS logins need the key of the account, and names stay unique")


def squads(lab):
    """None of these accounts has a character yet. Membership does not need one."""
    everybody = "SELECT string_agg(account_id::text, ',' ORDER BY account_id) FROM s3.squad_member GROUP BY squad_id ORDER BY 1;"
    lab.expect(join(1, 1), "same-player")
    # Two people accept invitations of the same lone player at once.
    race(lab, join(2, 1), join(3, 1), ("joined", "joined"))
    lab.expect(everybody, "1,2,3")
    lab.expect(join(4, 1), "full")
    lab.expect(join(4, -5), "joined")
    lab.expect(join(3, 4), "member")
    lab.expect(everybody, "-5,4\n1,2,3")
    lab.expect("SELECT s3.leave_squad(3);", "left")
    lab.expect("SELECT s3.leave_squad(3);", "alone")
    # The last place.
    race(lab, join(3, 2), join(6, 1), ("joined", "full"))
    lab.expect("SELECT s3.leave_squad(4);", "left")
    lab.expect(everybody, "1,2,3")
    lab.expect("SELECT count(*) FROM s3.squad;", "1")
    print("PASS squads: concurrent joins, limit, one squad each, and no squad of one")


def exercise(lab):
    lab.sql("INSERT INTO s3.instance VALUES (10,'cordon',8),(20,'bar',2),(30,'garbage',1);")
    for n in (1, 2, 3):
        lab.expect(f"SELECT * FROM s3.enroll({100 + n},'Player{n}',10,'start{n}');", f"{n}|1|0")
    # Neither a known account nor a known name can appear in a second world.
    lab.expect("SELECT count(*) FROM s3.enroll(101,'Other',20,'copy');", "0")
    lab.expect("SELECT count(*) FROM s3.enroll(999,'pLAYER1',20,'copy');", "0")
    race(lab, prepare(1, 1, 20), prepare(2, 1, 30), ("prepared", "stale"))
    lab.expect(prepare(1, 1, 20), "replay-prepared")
    lab.expect(prepare(1, 1, 30), "ticket-conflict")
    lab.expect(save(1, 10, 1, 0, "late"), "-1")
    lab.expect(save(1, 10, 2, 0, "late"), "-1")
    lab.expect(finish(1, 30), "stale")
    race(lab, finish(1, 20), finish(1, 20, False), ("accepted", "replay-accepted"))
    lab.expect(finish(1, 20), "replay-accepted")
    lab.expect(save(1, 10, 1, 0, "late"), "-1")
    lab.expect(save(1, 20, 3, 0, "played"), "1")
    lab.expect(save(1, 20, 3, 0, "again"), "-1")
    race(lab, prepare(3, 2, 20), prepare(4, 3, 20), ("prepared", "full"))
    lab.expect("SELECT used FROM s3.slots WHERE boot_id=20;", "2")
    lab.expect(finish(3, 20, False), "cancelled")
    lab.expect(finish(3, 20), "replay-cancelled")
    lab.expect(save(2, 10, 1, 0, "late"), "-1")
    lab.expect("BEGIN;\n" + prepare(4, 3, 20) + "\nROLLBACK;", "prepared")
    lab.expect("SELECT count(*) FROM s3.handoff WHERE state='prepared';", "0")
    lab.expect("SELECT used FROM s3.slots WHERE boot_id=20;", "1")
    # The return trip carries the state played on the other map. A write from
    # the first stay fails, although the character is back on the same server.
    lab.expect(prepare(5, 1, 10, 3, 0, 20), "stale")
    lab.expect(prepare(5, 1, 10, 3, 1, 20), "prepared")
    lab.expect(finish(5, 10), "accepted")
    lab.expect(finish(1, 20), "replay-accepted")
    lab.expect(save(1, 10, 1, 0, "late"), "-1")
    lab.expect("SELECT character_id,owner_boot,epoch,revision,encode(record,'escape'),pending IS NULL "
               "FROM s3.character ORDER BY 1;",
               "1|10|5|1|played|t\n2|10|3|0|start2|t\n3|10|1|0|start3|t")
    # Cordon stops and starts again, while one of its players is on the way.
    lab.sql("INSERT INTO s3.instance VALUES (11,'cordon',8);")
    lab.expect(prepare(6, 3, 20), "prepared")
    lab.expect("SELECT character_id,epoch,revision,settled FROM s3.take_over(11) ORDER BY 1;", "1|6|1|f\n2|4|0|t")
    lab.expect(save(1, 10, 5, 1, "late"), "-1")
    lab.expect(save(1, 11, 6, 1, "restarted"), "2")
    # Its last save still has the player who is on the way, or has arrived elsewhere.
    store = CharacterStore(lab.sql)
    lab.expect(finish(6, 20), "accepted")
    accounts = [int(row) % 2**64 for row in lab.sql("SELECT account_id FROM s3.character ORDER BY character_id;").split()]
    require([store.location(one) for one in accounts] == ["cordon", "cordon", lab.sql("SELECT location FROM s3.instance WHERE boot_id=20;")]
            and store.location(2**63 + 5) == "", "wrong map for a character")
    # The accepted characters have no save yet. Their record is the only copy.
    require(store.take_over(20) == {accounts[2]: False}, "an unsaved arrival looks saved")
    store.settle(20)
    require(store.take_over(20) == {accounts[2]: True} and store.take_over(11) ==
            {accounts[0]: False, accounts[1]: True}, "settled the wrong map")
    lab.expect(prepare(7, 2, 20, 4, 0, 11), "stale")
    lab.expect(prepare(7, 2, 20, 5, 0, 11), "prepared")
    store.cancel_moves()
    lab.expect("SELECT count(*) FROM s3.handoff WHERE state='prepared';", "0")
    require(set(store.take_over(11)) == set(accounts[:2]), "a cancelled move lost its character")
    print("PASS a restarted map takes over its own characters only")
    print("PASS return trip, duplicates, stale saves, retries, cancellation, rollback and capacity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", default="default", help="local Docker context")
    with PostgresLab(parser.parse_args().context).running() as database:
        exercise(database)
        squads(database)
        logins(database)
        copies(database)

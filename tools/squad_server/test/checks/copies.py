"""Laboratory X18 belongs to whoever goes down: strangers have a copy each, a squad has one, it stays as they have
left it, and a day later it is new. An empty copy leaves the memory, an old one the disk."""
import walk

LAB, DOOR, PAPERS = "l04u_labx18", (-3.906, 9.396, -7.347), "drx_x18_documents"
GAME = lab.root / "maps" / LAB
COUNT = """(function()
    local living, papers = 0, 0
    for id = 1, 65534 do
        local one = alife_object(id)
        if one and IsMonster(nil, one:clsid()) and one:alive() and
            alife():level_name(game_graph():vertex(one.m_game_vertex_id):level_id()) == level.name() then living = living + 1 end
        if one and one:section_name() == '%s' and one.parent_id == 65535 then papers = papers + 1 end
    end
    return living .. ' ' .. papers .. ' ' .. XrrPlayers():GetPeerCount()
end)()""" % PAPERS
KILL = """(function()
    for id = 1, 65534 do
        local body = alife_object(id) and level.object_by_id(id)
        if body and IsMonster(body) and body:alive() then body:kill(body) return true end
    end
    return false
end)()"""
database = Database(lab.config["database"])


class Below(Walk):
    """In this copy, and not in the one of the others."""
    place = CORDON

    def server(self, code, *values):
        return lab.lua(walk.FOR_PLAYER.format(self.client.nickname, code.format(*values)), self.place)


def sql(text):
    """The coordinator has the only session, so this goes past it."""
    return database.docker("exec", "-u", "postgres", database.name, "psql", "-XqAt", "-U", "postgres", "-c", text)


def home(client):
    return sql("SELECT i.location FROM s3.character c JOIN s3.instance i ON i.boot_id=c.owner_boot "
               f"WHERE c.nickname='{client.nickname}';")


def count(name):
    """Living mutants, papers on the ground, players."""
    return tuple(map(int, lab.lua(COUNT, name).split()))


def process(name):
    return lab.runs(GAME / "copies" / name / "appdata", GAME)


def go(level, place, *clients):
    for client in clients:
        client.send("guide", level, *place)
    for client in clients:
        require(client.result()["map"] == level, "wrong map")


CAMP = -221.0, -19.9, -168.2
lab.gather()
alice = Below(lab, first)
protect(second)
alice.server(f"xr_effects.spawn_item_at_pos(db.actor, db.actor, {{{{'{PAPERS}'}}}})")  # a task taken here, for a place below
go(LAB, DOOR, first, second)
mine, other = home(first), home(second)
require(mine != other and all(name.startswith(LAB + "_") for name in (mine, other)), f"strangers are in {mine} and {other}")
wait_for(lambda: count(mine)[1:] == (1, 1), "the papers and one player", 20)
living, papers, players = count(other)
print("two copies,", living, "mutants in the other one", flush=True)
require((papers, players) == (0, 1) and living > 0, f"the other one has {living} mutants, {papers} papers, {players} players")

first.send("outage")
process(mine).kill()
require(first.result()["map"] == LAB and home(first) == mine, "came back elsewhere after a crash")
wait_for(lambda: count(mine)[1:] == (1, 1), "the papers after a crash", 20)
print("back after a crash", flush=True)

before = count(mine)[0]
wait_for(lambda: lab.lua(KILL, mine) == "true", "a mutant to come near", 20)
alice.place = mine
alice.pick_up(PAPERS)
wait_for(lambda: sql("SELECT count(*) FROM s3.copy_wish;") == "0", "the task to be over", 20)
wait_for(lambda: count(mine)[0] == before - 1, "one mutant less", 20)
require(count(other)[0] == living, "it fell in both")

go(CORDON, CAMP, first, second)
lab.gather(squad=True)
go(LAB, DOOR, first)
require(home(first) == mine, "the way back leads elsewhere")
go(LAB, DOOR, second)
require(home(second) == mine and count(mine)[2] == 2, "a squad is not together")
require(count(mine)[:2] == (before - 1, 0), f"it is not as they left it: {count(mine)} of {before}")
print("the squad is in the first copy", flush=True)

go(CORDON, CAMP, first, second)
wait_for(lambda: not process(mine) and not process(other), "both copies to leave the memory", 90)
require((GAME / "copies" / mine / "appdata/checkpoint/complete").exists(), "it was not saved")
sql("UPDATE s3.copy SET made=now()-interval '25 hours',seen=now()-interval '2 hours';")
wait_for(lambda: not any((GAME / "copies" / name).exists() for name in (mine, other)), "both copies to leave the disk", 90)
require(sql("SELECT count(*) FROM s3.copy;") == "0", "a copy without a folder")
go(LAB, DOOR, first)
new = home(first)
require(new not in (mine, other) and count(new)[1:] == (0, 1), f"{new} has {count(new)}")
print("a day later there is a new one,", count(new)[0], "mutants", flush=True)
go(CORDON, CAMP, first)
for client in (first, second):
    protect(client, False)

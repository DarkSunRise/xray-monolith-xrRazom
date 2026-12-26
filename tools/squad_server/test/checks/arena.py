"""The arena of the Bar: a loser gets their own things back and can try again, a winner has won alone, and
the next squad begins with the first fight."""
from stash import identity
from walk import PLACE

BAR, FIGHT = "l05_bar", "bar_arena_fight_1"
DOORS = "(function() local p = patrol('t_walk_2'):point(0) return p.x .. ' ' .. p.y .. ' ' .. p.z end)()"
MINE = "db.actor:object('bread') ~= nil and db.actor:object('bread'):id() or 0"
IN_ARENA = "(XrrPlayers():GetPeerVar('arena_deposit') or '') ~= '' and db.actor:object('wpn_colt1911_duty') ~= nil"
COLTS = """(function()
    local n = 0
    db.actor:iterate_inventory(function(_, one) if one:section() == 'wpn_colt1911_duty' then n = n + 1 end end, db.actor)
    return n
end)()"""
ENEMY = """(function()
    for id, st in pairs(db.storage) do
        local one = st.object
        if type(one) == 'userdata' and one:section() == 'bar_arena_stalker_1' and one:alive() then return id end
    end
    return 0
end)()"""


def fight(client):
    client.lua(f"do db.actor:give_info_portion('{FIGHT}') db.actor:give_info_portion('bar_arena_fight') end")
    wait_for(lambda: client.lua(IN_ARENA) == "true", "the arena", 40)
    wait_for(lambda: lab.lua(ENEMY, BAR) != "0", "an enemy", 20)


def is_out(client, thing):
    wait_for(lambda: client.lua(IN_ARENA) == "false" and client.lua(MINE) == thing, "their own things again", 60)
    require(client.lua(COLTS) == colts[client], "a weapon of the arena outside")


def win(client):
    enemy = lab.lua(ENEMY, BAR)
    wait_for(lambda: lab.lua(f"has_alife_info('bar_arena_fight_begin')", BAR) == "true", "the start", 60)
    lab.lua(f"level.object_by_id({enemy}):kill(level.object_by_id({enemy}))", BAR)
    wait_for(lambda: client.lua(f"db.actor:has_info('{FIGHT}_done') and db.actor:has_info('{FIGHT}_reward')") == "true", "the victory", 20)


lab.gather()
lab.warm(BAR)
walks = {client: Walk(lab, client) for client in (first, second)}
level, *inside = lab.lua(PLACE.format("bar_visitors")).split()
require(level == BAR, "bar_visitors is on " + level)
for client in (first, second):
    client.send("guide", BAR, *inside)
for client in (first, second):
    require(client.result()["map"] == BAR, "wrong map")
doors = lab.lua(DOORS, BAR).split()
things = {}
for client, walk in walks.items():
    walk.move(*doors)
    walk.give("bread")
    things[client] = client.lua(MINE)
for client in things:  # the game offers nobody a fight that they have won, on some evening before
    for info in (f"{FIGHT}_done", f"{FIGHT}_reward"):
        client.lua(f"do if db.actor:has_info('{info}') then db.actor:disable_info_portion('{info}') end end")
colts = {client: client.lua(COLTS) for client in things}  # of their own
time.sleep(3)

fight(first)
require(second.lua(IN_ARENA) == "false" and second.lua(MINE) == things[second], "a stranger was taken along")
require(float(second.lua(f"db.actor:position():distance_to(vector():set({', '.join(doors)}))")) < 5, "the camera has taken a stranger along")
print("in the arena", flush=True)
protect(first, False)
first.lua("db.actor:kill(db.actor)")
is_out(first, things[first])
protect(first)
require(first.lua(f"db.actor:has_info('{FIGHT}_done')") == "false", "lost and won at once")
wait_for(lambda: first.lua(f"db.actor:has_info('{FIGHT}')") == "false" and lab.lua(ENEMY, BAR) == "0", "the end of the fight", 30)
print("lost, with everything back", flush=True)

fight(first)
win(first)
is_out(first, things[first])
wait_for(lambda: first.lua(f"db.actor:has_info('{FIGHT}')") == "false", "the end of the fight", 120)
require(second.lua(f"db.actor:has_info('{FIGHT}_done')") == "false", "a victory of others")
require(lab.lua("s3_arena_host.last()", BAR) == "won", "the server has not seen a victory")
print("won", flush=True)

fight(second)
win(second)
is_out(second, things[second])
print("the next squad has won too", flush=True)
for client in (first, second):
    client.send("guide", CORDON, -221.0, -19.9, -168.2)
for client in (first, second):
    require(client.result()["map"] == CORDON, "wrong map")
    protect(client, False)

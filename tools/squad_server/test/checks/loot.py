"""What was taken from the map comes back on that map, away from the players. The contents of a stash
wait for the squad that has learned of it, and the box is used again after that."""
from market import close, window

MARK = "level.map_has_object_spot({0}, 'treasure') + level.map_has_object_spot({0}, 'treasure_searched') > 0"
CACHE = "tostring(treasure_manager.caches[{0}])"
INSIDE = "(function() local n = 0 level.object_by_id({0}):iterate_inventory_box(function() n = n + 1 end) return n end)()"
PLACE = "(function() local p = alife_object({0}).position return p.x .. ' ' .. p.y .. ' ' .. p.z end)()"
# A box that holds something for a player, other than these
LEARNED = """(function()
    for id, one in pairs(alife_storage_manager.get_state().s3_stashes or {{}}) do
        if one.who['{0}'] and not (' {1} '):find(' ' .. id .. ' ', 1, true) then return id end
    end
    return 0
end)()"""
# Things of game_setup on this map: how many, and those around the village
THINGS = """(function()
    local n, near = 0, {}
    for id, name in pairs(game_setup.world_itm_on) do
        local thing = alife_object(id)
        if thing and thing.parent_id == 65535 and
           alife():level_name(game_graph():vertex(thing.m_game_vertex_id):level_id()) == level.name() then
            n = n + 1
            local p = thing.position
            if p:distance_to(vector():set(-221, -20, -168)) < 150 then near[#near + 1] = id end
        end
    end
    return n .. ' ' .. table.concat(near, ' ')
end)()"""
walks = {first: Walk(lab, first), second: Walk(lab, second)}
ids = {player: lab.lua(f"""(function() for i = 1, XrrPlayers():GetPeerCount() do
    if XrrPlayers():GetPeerNicknameAt(i) == '{nick}' then return XrrPlayers():GetPeerNetidAt(i) end end end)()""")
    for player, nick in ((first, TRAVELLER), (second, PARTNER))}
seen = []


def learn(player):
    """Coordinates from a PDA. The client asks for a box that is none of this map."""
    player.lua("XrrPda():SendPdaStashReveal(65000, '')")
    box = wait_for(lambda: (lambda one: one != "0" and one)(lab.lua(LEARNED.format(ids[player], " ".join(seen)))),
                   "a stash on this map", 10)
    seen.append(box)
    require(lab.lua(f"treasure_manager.box_in_same_map({box})") == "true", "a stash on another map")
    wait_for(lambda: player.lua(MARK.format(box)) == "true", "the mark", 10)
    return box


def look_into(player, box):
    """-> what the server has in the box once this player has opened it"""
    walks[player].move(*lab.lua(PLACE.format(box)).split())
    wait_for(lambda: player.lua(f"level.object_by_id({box}) ~= nil") == "true", "the box", 20)
    player.lua(f"level.object_by_id({box}):use(db.actor)")
    window(player, "loot")
    time.sleep(3)
    return int(lab.lua(INSIDE.format(box)))


def empty(player, box):
    player.lua("ui_inventory.GUI:LMode_TakeAll()")
    wait_for(lambda: lab.lua(INSIDE.format(box)) == "0", "the box to be empty", 10)
    close(player)
    wait_for(lambda: lab.lua(CACHE.format(box)) == "false", "the box to be free again", 10)
    wait_for(lambda: player.lua(MARK.format(box)) == "false", "the mark to go", 10)


lab.gather()
for player in (first, second):
    protect(player)

box = learn(first)
require(second.lua(MARK.format(box)) == "false", "a stranger sees the mark")
require(look_into(second, box) == 0, "a stranger has got the contents")
close(second)
held = look_into(first, box)
require(held > 0, "nothing in the stash")
empty(first, box)
print("a stash of one's own", box, held, flush=True)

box = learn(first)
lab.lua(f"do alife_storage_manager.get_state().s3_stashes[{box}].at = 0 end")
require(look_into(second, box) > 0, "an old stash is still closed")
close(second)
print("an old stash is for everybody", flush=True)

# A body with coordinates, which every twentieth has
walks[first].visit(CORDON, -221.0, -19.9, -168.2)
body = lab.lua("""(function()
    local place = vector():set(-221, -19.9, -168.2)
    grok_stashes_on_corpses.math = setmetatable({ random = function() return 0 end }, { __index = math })
    return alife():create('sim_default_bandit_2', place, level.vertex_id(place), db.actor:game_vertex_id()).id
end)()""")
wait_for(lambda: first.lua(f"level.object_by_id({body}) ~= nil") == "true", "somebody", 20)
lab.lua(f"level.object_by_id({body}):kill(level.object_by_id({body}))")
wait_for(lambda: first.lua(f"level.object_by_id({body}):alive()") == "false", "the body", 10)
first.lua(f"grok_stashes_on_corpses.npc_on_use(level.object_by_id({body}))")
box = wait_for(lambda: (lambda one: one != "0" and one)(lab.lua(LEARNED.format(ids[first], " ".join(seen)))),
               "a stash of the dead", 10)
lab.lua("do grok_stashes_on_corpses.math = nil end")
wait_for(lambda: first.lua(MARK.format(box)) == "true", "the mark", 10)
require(second.lua(MARK.format(box)) == "false", "a stranger sees what the body told")
print("a stash from a body", flush=True)

LYING = "(function() local all = {} for id in pairs(game_setup.world_itm_on) do all[#all + 1] = id end return table.concat(all, ' ') end)()"
before, *near = lab.lua(THINGS).split()
# One of a hundred falls through the floor on a client.
thing = first.lua("""(function()
    for id in ('%s'):gmatch('%%d+') do
        local one, record = level.object_by_id(tonumber(id)), alife_object(tonumber(id))
        if one and not one:parent() and one:position():distance_to(record.position) < 1 then return id end
    end
    return 'none'
end)()""" % " ".join(near))
require(thing != "none", "nothing lies around the village")
walks[first].move(*lab.lua(PLACE.format(thing)).split())
wait_for(lambda: first.lua(f"level.object_by_id({thing}) ~= nil") == "true", "the thing", 20)
known = lab.lua(LYING).split()
# Refused as long as the server has not brought it to life after the jump.
TAKE = f"(function() local one = level.object_by_id({thing}) if one and not one:parent() then db.actor:take_item(one) end return true end)()"
wait_for(lambda: first.lua(TAKE) and lab.lua(f"game_setup.world_itm_on[{thing}] == nil") == "true", "the thing to be taken", 20, 2)
time.sleep(6)
# Somebody of the Zone may have taken another one meanwhile, so the number alone says nothing.
left = lab.lua(LYING).split()
print("lay there", before, "now", lab.lua(THINGS).split()[0], flush=True)
require(set(left) < set(known), "something came back at once")
lab.lua("do s3_loot_host.WAIT = { 0, 0 } s3_loot_host.hurry() end")
wait_for(lambda: int(lab.lua(THINGS).split()[0]) >= int(before), "something else to lie there", 20)
new = [one for one in lab.lua(LYING).split() if one not in known]
require(new, "nothing new")
for one in new:
    away = float(lab.lua(f"s3_player_host.distance(alife_object({one}).position)"))
    require(away >= 150, f"it came back {away:.0f} m from a player")
walks[first].move(*lab.lua(PLACE.format(new[0])).split())
wait_for(lambda: first.lua(f"level.object_by_id({new[0]}) ~= nil") == "true", "the client to see it", 20)
print("came back", before, new, flush=True)
lab.lua("do s3_loot_host.WAIT = { 1800, 3600 } end")
for player in (first, second):
    protect(player, False)

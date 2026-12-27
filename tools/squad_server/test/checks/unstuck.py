"""Ways out: from under the map, by /unstuck, and from a camp where an enemy waits for whoever has died."""
from stash import identity
from travel.common import WaitTimeout

VILLAGE = -221.0, -19.9, -168.2
WHERE = "(function() local p = db.actor:position() return p.x .. ' ' .. p.y .. ' ' .. p.z end)()"
CHAT = "xrr_chat.ChatBox.Send({{ input = {{ GetText = function() return '{0}' end }}, Close = function() end }})"
HEARD = """do if not rawget(_G, 's3_heard') then
    rawset(_G, 's3_heard', {})
    local tell = actor_menu.set_msg
    actor_menu.set_msg = function(kind, text, ...) s3_heard[#s3_heard + 1] = text return tell(kind, text, ...) end
end end"""


def where(client):
    return tuple(map(float, client.lua(WHERE).split()))


def away(one, other):
    return sum((a - b) ** 2 for a, b in zip(one, other)) ** 0.5


lab.gather()
walk = Walk(lab, first)
walk.move(-221, -300, -168)
wait_for(lambda: where(first)[1] > -60, "a way out from under the map", 30)
camp = where(first)
print("fell out of the map, came to", camp, flush=True)

walk.move(-160.3, -29.8, -230.3)
time.sleep(3)  # on its feet
start = where(first)
first.lua(CHAT.format("/unstuck"))
time.sleep(5)
require(away(where(first), start) < 3, "led away at once")
wait_for(lambda: away(where(first), start) > 20, "/unstuck to work", 40)
print("/unstuck led to", where(first), flush=True)
walk.move(-160.3, -29.8, -230.3)
time.sleep(3)
start = where(first)
first.lua(CHAT.format("/unstuck"))
time.sleep(25)
require(away(where(first), start) < 3, "/unstuck works again and again")

# Somebody waits at the camp to which a death leads. Cordon has one more for a loner, and enemies who have come there
# would leave no safe camp on the map. A beast may be far from its herd.
FOES = """(function()
    local other, all, text = SIMBOARD.smarts_by_names.esc_smart_terrain_5_7.position, {}, {}
    for id in pairs(SIMBOARD.squads) do
        local squad = alife_object(id)
        if squad and (is_squad_monster[squad.player_id] or game_relations.is_factions_enemies('stalker', squad.player_id))
           and simulation_objects.is_on_the_same_level(alife():actor(), squad) then
            local near = squad.position:distance_to(other)
            for one in squad:squad_members() do
                local body = alife_object(one.id)
                if body then near = math.min(near, body.position:distance_to(other)) end
            end
            if near < 150 then all[#all + 1], text[#text + 1] = squad, squad:section_name() .. ' ' .. math.floor(near) end
        end
    end
    if %s then for _, squad in ipairs(all) do SIMBOARD:remove_squad(squad) end end
    return table.concat(text, ', ')
end)()"""
print("away from the other camp:", lab.lua(FOES % "true"), flush=True)
ALIVE = "(function() local one = level.object_by_id(s3_foe) return one ~= nil and one:alive() end)()"
for attempt in range(3):
    lab.lua("""do
    local place = vector():set(%f, %f, %f)
    local one = alife():create('sim_default_bandit_2', place, level.vertex_id(place), db.actor:game_vertex_id())
    rawset(_G, 's3_foe', one.id)
end""" % camp)
    wait_for(lambda: lab.lua("level.object_by_id(s3_foe) ~= nil") == "true", "an enemy in the camp", 20)
    lab.lua("level.object_by_id(s3_foe):invulnerable(true)")
    protect(first, False)
    first.do("die")
    protect(first)
    try:
        wait_for(lambda: away(where(first), camp) > 45, "another camp than that of the enemy", 20)
        break
    except WaitTimeout:
        print("near the other camp:", lab.lua(FOES % "false"), flush=True)
        # Loners who walk by do kill it, the damage of GAMMA is a script. Then the camp is safe and the server right.
        if attempt == 2 or lab.lua(ALIVE) == "true":
            raise
        print("somebody has killed the enemy, once more", flush=True)
        lab.lua("safe_release_manager.release(alife_object(s3_foe))")
print("a camp without the enemy:", where(first), flush=True)
lab.lua("safe_release_manager.release(alife_object(s3_foe))")
protect(first, False)
walk.move(*VILLAGE)

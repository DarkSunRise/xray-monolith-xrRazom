"""Whoever gives work is there when a player arrives, and nothing can kill them, whatever the player's faction.
A squad that has found nowhere to go does not sleep for ever."""
from walk import Walk

# In the camps of three factions, next to people whose squads have no name of their own
PLACES = {"zaton": ("zat_tech_mlr", "zat_a2_stalker_barmen"), "l04_darkvalley": ("val_smart_terrain_7_4_bandit_trader_stalker",)}
# Everybody around who gives work: section, invulnerable or not, health
AROUND = """(function()
    local all = {}
    for id, st in pairs(db.storage) do
        local one = st.object
        if type(one) == 'userdata' and IsStalker(one) and one:alive() and get_object_story_id(id)
           and s3_people_host.gives_work(one:section()) then
            all[#all + 1] = one:section() .. ' ' .. tostring(one:invulnerable())
        end
    end
    return table.concat(all, ';')
end)()"""
# The camp of this map that is farthest from them
FAR = """(function()
    local here, graph, most, p = get_story_se_object('{0}').position, game_graph(), 0
    for _, one in pairs(SIMBOARD.smarts_by_names) do
        local away = one.position:distance_to(here)
        if away > most and alife():level_name(graph:vertex(one.m_game_vertex_id):level_id()) == level.name() then
            most, p = away, one.position
        end
    end
    return p.x .. ' ' .. p.y .. ' ' .. p.z
end)()"""
# Nobody may appear in front of a player, says GAMMA. That was in force here when the player came.
FORBID = """(function()
    local n = 0
    for id in pairs(SIMBOARD.squads) do
        local squad = alife_object(id)
        if squad and not squad.online then squad.forced_online_status, n = false, n + 1 end
    end
    return n
end)()"""

# Two squads of people who are asleep, as the game leaves whoever has found no place to go: until the next load.
STUCK = """(function()
    local all, gg, sim = {}, game_graph(), alife()
    for id in pairs(SIMBOARD.squads) do
        local squad = sim:object(id)
        if squad and #all < 2 and not squad.online and not squad.__lock and not is_squad_monster[squad.player_id]
           and squad:get_script_target() == nil and sim:level_name(gg:vertex(squad.m_game_vertex_id):level_id()) == level.name() then
            squad.__lock = true
            all[#all + 1] = id
        end
    end
    return table.concat(all, ' ')
end)()"""
# It has found one, or has slept in again
LOOKED = """(function()
    local squad = alife_object({0})
    if not squad or not squad.__lock then return true end
    squad.s3_was = squad.s3_was or squad.s3_locked
    return squad.s3_was ~= nil and squad.s3_locked ~= squad.s3_was
end)()"""

walk = Walk(lab, first)
stuck = {}
for level, names in PLACES.items():
    if level == "zaton":
        lab.warm("l04_darkvalley")
    walk.go(names[0])
    require(walk.level() == level, names[0] + " is somewhere else")
    walk.move(*lab.lua(FAR.format(names[0]), level).split())
    wait_for(lambda: lab.lua(f"get_story_object('{names[0]}') == nil", level) == "true", f"{names[0]} to be out of sight", 60)
    require(int(lab.lua(FORBID, level)) > 0, "no simulation on " + level)
    walk.go(names[0])
    stuck[level] = lab.lua(STUCK, level).split()
    for name in names:
        wait_for(lambda: lab.lua(f"get_story_object('{name}') ~= nil", level) == "true", f"{name} on {level}", 30)

    def exposed():
        """Their logic starts a moment after they appear."""
        people = [one.split() for one in lab.lua(AROUND, level).split(";") if one]
        return people and all(kept == "true" for _, kept in people) and people
    people = wait_for(exposed, "everybody who gives work to be safe on " + level, 20, 1)
    print(level, len(people), "people give work, none can be killed", flush=True)
    foe = names[0]
    lab.lua(f"""do
        local one, bullet = get_story_object('{foe}'), hit()
        bullet.draftsman, bullet.type, bullet.power, bullet.impulse = one, hit.fire_wound, 100, 1
        bullet.direction = vector():set(0, 0, 1)
        bullet:bone('bip01_head')
        one:hit(bullet)
    end""", level)
    require(lab.lua(f"get_story_object('{foe}'):alive()", level) == "true", foe + " died")
    wait_for(lambda: first.lua(f"get_story_object('{foe}') ~= nil") == "true", f"{foe} to be seen by the player", 20)
    # A client of an enemy faction says that it has hit them, as when a player shoots.
    first.lua(f"""do
        local one, bullet = get_story_object('{foe}'), hit()
        bullet.draftsman, bullet.type, bullet.power, bullet.impulse = db.actor, hit.fire_wound, 100, 1
        bullet.direction = vector():set(0, 0, 1)
        bullet:bone('bip01_head')
        one:set_relation(game_object.enemy, db.actor)
        one:hit(bullet)
    end""")
    lab.lua(f"""do
        local one, p = get_story_object('{foe}'), XrrPlayers()
        for i = 1, p:GetPeerCount() do
            local avatar = level.object_by_id(p:GetPeerLocalIdAt(i))
            if avatar then one:set_relation(game_object.enemy, avatar) end
        end
    end""", level)
    first.lua(f"""do
        local bullet = hit()
        bullet.draftsman, bullet.type, bullet.power, bullet.impulse = db.actor, hit.fire_wound, 100, 1
        bullet.direction = vector():set(0, 0, 1)
        bullet:bone('bip01_head')
        get_story_object('{foe}'):hit(bullet)
    end""")
    time.sleep(3)
    require(lab.lua(f"get_story_object('{foe}'):alive()", level) == "true", foe + " was shot by a player")
    for squad in stuck[level]:
        wait_for(lambda: lab.lua(LOOKED.format(squad), level) == "true", f"squad {squad} on {level} to look for a place again", 240, 2)
    print(level, len(stuck[level]), "squads have looked for a place again", flush=True)
require(any(stuck.values()), "no squad was asleep")

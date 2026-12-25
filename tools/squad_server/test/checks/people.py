"""Whoever gives work is there when a player arrives, and nothing can kill them, whatever the player's faction."""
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
# Nobody may appear in front of a player, says GAMMA. That was in force here when the player came.
FORBID = """(function()
    local n = 0
    for id in pairs(SIMBOARD.squads) do
        local squad = alife_object(id)
        if squad and not squad.online then squad.forced_online_status, n = false, n + 1 end
    end
    return n
end)()"""

walk = Walk(lab, first)
for level, names in PLACES.items():
    if level == "zaton":
        lab.warm("l04_darkvalley")
    walk.go(names[0])
    require(walk.level() == level, names[0] + " is somewhere else")
    require(int(lab.lua(FORBID, level)) >= 0, "no simulation on " + level)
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

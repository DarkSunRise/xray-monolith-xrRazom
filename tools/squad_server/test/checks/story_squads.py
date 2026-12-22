"""A squad of a story belongs to its players, whoever kills it, and other squads cannot ruin the story."""
ENEMY, DEAD = "lim_ecolog_assault_squad", "lim_assault_squad_dead"  # the player has to beat these
GUIDE = "stalker_gatekeeper"  # this one has to live
CAMP_OF_ENEMY, CAMP_OF_GUIDE = "gar_smart_terrain_6_6", "gar_smart_terrain_1_5"  # not next to each other


def netid(name):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{name}' then return p:GetPeerNetidAt(i) end end end)()",
                   (first if name == TRAVELLER else second).do("observe")["map"])


def effect(client, name, *params):
    """An effect of this player's task, on whatever map the player is."""
    player = TRAVELLER if client is first else PARTNER
    words = ",".join(f"'{one}'" for one in params)
    lab.lua(f"s3_player_host.within('{netid(player)}', xr_effects.{name}, db.actor, db.actor, {{{words}}})",
            client.do("observe")["map"])


def member(name):
    """The leader of a named squad on Garbage: section, health and place. Nothing without that squad."""
    seen = lab.lua(f"""(function()
        local squad = get_story_squad('{name}')
        local one = squad and alife_object(squad:commander_id())
        local here = one and level.object_by_id(one.id)
        local at = one and one.position
        return one and table.concat({{one:section_name(), here and here.health or -1, at.x, at.y, at.z}}, ' ') or ''
    end)()""", GARBAGE).split()
    return seen and (seen[0], *map(float, seen[1:]))


def shoot(client, name, power):
    """Fire once at somebody, from far enough to live. Whether the server lets this shot do harm."""
    section, _, x, y, z = wait_for(lambda: member(name), name + " on Garbage", 30)
    client.lua(f"""(function()
        local target = vector():set({x}, {y}, {z})
        local best
        for turn = 0, 7 do
            local direction = vector():setHP(turn * math.pi / 4, 0)
            local spot = level.vertex_position(level.vertex_in_direction(level.vertex_id(target), direction, 80))
            if not best or spot:distance_to(target) > best:distance_to(target) then best = spot end
        end
        db.actor:set_actor_position(best)
    end)()""")
    wait_for(lambda: member(name)[1] > 0, name + " nearby", 30)
    lab.lua("do rawset(_G, 's3_test_hit', nil) end", GARBAGE)

    def verdict():
        client.lua(f"""(function()
            level.iterate_nearest(db.actor:position(), 150, function(one)
                if one:section() ~= '{section}' or not one:alive() then return end
                local bullet = hit()
                bullet.draftsman, bullet.type, bullet.power, bullet.impulse = db.actor, hit.fire_wound, {power}, 1
                bullet.direction = vector():set(0, 0, 1)
                bullet:bone('bip01_spine')
                one:hit(bullet)
            end)
        end)()""")
        time.sleep(0.5)
        return lab.lua("s3_test_hit and tostring(s3_test_hit.ret_value)", GARBAGE).replace("nil", "")
    return wait_for(verdict, "the shot to arrive", 20) == "true"


def count(section):
    return int(lab.lua(f"""(function()
        local n = 0
        for i = 1, 65534 do
            local one = alife():object(i)
            if one and one:section_name() == '{section}' then n = n + 1 end
        end
        return n
    end)()""", GARBAGE))


def may_hurt(client, name):
    """What our own guard says. GAMMA has more rules about friends and armour."""
    return lab.lua(f"s3_story_squads_host.may_hurt('{netid(TRAVELLER if client is first else PARTNER)}', "
                   f"get_story_squad('{name}'))", GARBAGE) == "true"


def beat(client, name):
    """One after another."""
    until = time.monotonic() + 60
    while member(name):
        require(time.monotonic() < until, name + " cannot be beaten")
        shoot(client, name, 100)  # the next one leads the squad then


def shield(client, on):
    """Whoever is shot at shoots back, and this is not about that."""
    client.lua(f"""do
        if not rawget(_G, 's3_shield') then
            RegisterScriptCallback('actor_on_before_hit', function(hit, bone, flags)
                if s3_shield == 'on' then flags.ret_value = false end
            end)
            RegisterScriptCallback('actor_on_update', function()  -- anomalies and radiation around
                if s3_shield == 'on' then db.actor.health, db.actor.radiation = 1, -1 end
            end)
        end
        rawset(_G, 's3_shield', '{'on' if on else 'off'}')
    end""")


def knows(client):
    return client.lua(f"db.actor:has_info('{DEAD}')") == "true"


lab.gather(second=GARBAGE)
# Others live there too, so health does not tell who did it.
lab.lua("""do RegisterScriptCallback('npc_on_before_hit', function(npc, hit, bone, flags)
    if hit.draftsman and XrrPlayers():IsPlayerDummy(hit.draftsman:id()) then rawset(_G, 's3_test_hit', flags) end
end) end""", GARBAGE)
shield(second, True)
require(not knows(first) and not knows(second), "needs new characters")
effect(first, "create_squad", ENEMY, CAMP_OF_ENEMY)
effect(first, "create_squad", GUIDE + "_squad", CAMP_OF_GUIDE)
require(not shoot(second, GUIDE, 0.2), "a stranger hurt somebody whom the story needs")
beat(second, ENEMY)
wait_for(lambda: knows(first), "the owner on Cordon to hear of it", 30)
require(not knows(second), "the stranger got a step of somebody else's story")
first.send("cross", GARBAGE)
require(first.result()["map"] == GARBAGE, "wrong map")
require(may_hurt(first, GUIDE), "the owner cannot hurt their own guide")
shield(first, True)

# The other squad comes to the same step: one guide for both, and a new enemy.
effect(second, "create_squad", GUIDE + "_squad", CAMP_OF_GUIDE)
effect(second, "create_squad", ENEMY, CAMP_OF_ENEMY)
require(count(GUIDE + "_squad") == 1, "two guides with one name")
require(not may_hurt(first, GUIDE) and not may_hurt(second, GUIDE), "one squad can ruin the story of both")
effect(first, "remove_squad", GUIDE)
time.sleep(3)
require(member(GUIDE), "the guide left before the second squad was done")
require(may_hurt(second, GUIDE) and not may_hurt(first, GUIDE), "the guide belongs to the second squad now")
effect(second, "remove_squad", GUIDE)
wait_for(lambda: not member(GUIDE), "the guide to leave", 20)
require(member(ENEMY), "no enemy for the second squad")
beat(first, ENEMY)
wait_for(lambda: knows(second), "the second squad to get its own step", 20)
for client in (first, second):
    shield(client, False)

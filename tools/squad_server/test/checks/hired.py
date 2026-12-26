"""A hired companion goes to the next map with the player who pays: the same person with the same
things. The one of another player stays where they are, and does not listen to strangers."""
GARBAGE = "l02_garbage"
# name | visual | health | things | leader | contract | how far from the avatar of a player
STATE = """(function()
    local npc, players = level.object_by_id(%s), XrrPlayers()
    if not npc then return 'none' end
    local things, away = {}, 'far'
    npc:iterate_inventory(function(_, item)
        if item:section() == 'bolt' then return end  -- they throw them on the way
        local upgrades = 0
        item:iterate_installed_upgrades(function() upgrades = upgrades + 1 end)
        things[#things + 1] = item:section() .. (IsWeapon(item) and string.format(' %%.2f %%d %%d', item:condition(),
            item:get_ammo_in_magazine(), upgrades) or IsAmmo(item) and ' ' .. item:ammo_get_count() or '')
    end, npc)
    table.sort(things)
    for i = 1, players:GetPeerCount() do
        if players:GetPeerNicknameAt(i) == '%s' then
            away = math.floor(level.object_by_id(players:GetPeerLocalIdAt(i)):position():distance_to(npc:position()))
        end
    end
    local contract = txr_paid_companions.paid_companions[get_object_squad(npc).id]
    return table.concat({ npc:character_name(), npc:get_visual_name(), string.format('%%.2f', npc.health),
        table.concat(things, ','), tostring(xrr_patch_companions.leader_of(npc:id())),
        tostring(contract and contract.guard_period), away }, '|')
end)()"""
HEIGHT = "db.actor:position().y"
HIRED = """(function()
    local all = {}
    for id in pairs(axr_companions.non_task_companions) do all[#all + 1] = id end
    return table.concat(all, ' ')
end)()"""


def person(nick):
    """Somebody next to this player, on Cordon."""
    return lab.lua(f"""(function()
        local players = XrrPlayers()
        for i = 1, players:GetPeerCount() do
            if players:GetPeerNicknameAt(i) == '{nick}' then
                local place = alife_object(players:GetPeerLocalIdAt(i))
                local squad = alife_create('stalker_sim_squad_veteran', place.position, place.m_level_vertex_id, place.m_game_vertex_id)
                local id = squad:add_squad_member('sim_default_stalker_2', place.position, place.m_level_vertex_id, place.m_game_vertex_id)
                SIMBOARD:setup_squad_and_group(alife_object(id))
                SIMBOARD:assign_squad_to_smart(squad, nil)
                return id
            end
        end
    end)()""", CORDON)


def hire(walk, npc):
    # The second NPC can walk out of meet range during the first hire.
    # Approach the current position and wait for this specific conversation.
    walk.choose_phrase(int(npc), actions=["dialogs_axr_companion.become_actor_companion(db.actor, s3_partner)"])
    wait_for(lambda: str(npc) in lab.lua(HIRED, CORDON).split(), "them to join", 10)
    walk.client.lua("db.actor:stop_talk()")


def may_talk(npc, nick):
    """What the server answers when this player starts to talk. An error in there means yes to everybody."""
    return lab.lua(f"""(function()
        local players = XrrPlayers()
        for i = 1, players:GetPeerCount() do
            if players:GetPeerNicknameAt(i) == '{nick}' then return xrr_can_peer_talk({npc}, players:GetPeerLocalIdAt(i)) end
        end
    end)()""", CORDON)


def steps(nick, level):
    """How far from this player the companions of a new arrival would stand, for the first eight of them."""
    return [float(one) for one in lab.lua(f"""(function()
        local players, all = XrrPlayers(), {{}}
        for i = 1, players:GetPeerCount() do
            if players:GetPeerNicknameAt(i) == '{nick}' then
                local avatar = level.object_by_id(players:GetPeerLocalIdAt(i))
                for n = 1, 8 do all[n] = s3_hired_host.beside(avatar, n):distance_to(avatar:position()) end
            end
        end
        return table.concat(all, ' ')
    end)()""", level).split()]


def state(npc, nick, level):
    return lab.lua(STATE % (npc, nick), level).split("|")


lab.gather()
lab.warm(GARBAGE)
walks = Walk(lab, first), Walk(lab, second)
for walk in walks:
    walk.visit(CORDON, -221.0, -19.9, -168.2)
lab.lua("axr_companions.release_all_squads()", CORDON)  # of an earlier run
mine, theirs = person(TRAVELLER), person(PARTNER)
wait_for(lambda: may_talk(mine, TRAVELLER) == "true", "them to be ready to talk", 20)
hire(walks[0], mine)
hire(walks[1], theirs)
away = steps(TRAVELLER, CORDON)
require(len(away) == 8 and min(away) > 1.2 and max(away) < 3, f"companions would appear inside their player: {away}")
# An NPC who left and came back has read the same settings again, into another object.
print("settings", lab.lua(f"""(function()
    local st = db.storage[{mine}]
    st.ini = ini_file(st.ini_filename)
    return st.ini_filename
end)()""", CORDON))
def talks():  # only from four metres, and they follow at that
    walks[0].move(*lab.lua(f"(function() local p = level.object_by_id({mine}):position() return p.x .. ' ' .. p.y .. ' ' .. p.z end)()", CORDON).split())
    return may_talk(mine, TRAVELLER) == "true"


wait_for(talks, "a companion to talk to the one who hired them", 20)
lab.lua(f"""do
    local npc = level.object_by_id({mine})
    alife_create_item('medkit', npc)
    npc:iterate_inventory(function(_, item) if IsWeapon(item) then item:set_condition(0.61) end end, npc)
    txr_paid_companions.paid_companions[get_object_squad(npc).id] = {{ members_id = {{ {mine} }}, guard_period = 86400,
        join_time = utils_data.CTime_to_table(game.get_game_time()) }}
end""", CORDON)
MINE = "axr_companions.get_companion_count() .. ' ' .. table.concat(axr_companions.list_actor_squad_by_id(), ' ')"
WAITS = "level.object_by_id({0}):has_info('npcx_beh_wait')"
for client, npc in ((first, mine), (second, theirs)):
    wait_for(lambda: client.lua(MINE) == f"1 {npc}", "each to have a company of one", 10)
second.lua("axr_companions.cycle_companions_move_mode(1)")
wait_for(lambda: lab.lua(WAITS.format(theirs)) == "true", "the second companion to wait", 10)
second.lua(f"axr_companions.set_companion_to_wait_state(level.object_by_id({mine}))")
time.sleep(2)
require(lab.lua(WAITS.format(mine)) == "false", "a stranger orders the companion of somebody else")


def has_left():
    global left
    # ALife detaches the squad before the level removes the NPC. During
    # that interval the departure probe only needs the last health value.
    seen = lab.lua(f"""(function()
        local npc = level.object_by_id({mine})
        return npc and npc.health or 'none'
    end)()""", CORDON)
    if seen == "none":
        return True
    left = float(seen)
    return False


# GAMMA heals 0.1 every ten seconds. A cold destination may take a minute
# to open. Delay the source map's next tick only for this QA transfer so
# restoring the default 1.0 can never pass as a successful health copy.
try:
    lab.lua(f"""do
        ResetTimeEvent('cycle', 'companion_healing', 110)
        level.object_by_id({mine}):set_health_ex(0.4)
    end""", CORDON)
    before = state(mine, TRAVELLER, CORDON)
    print("before", before)
    require(before[4] == TRAVELLER.lower() and before[5] == "86400", "not hired by the first player")
    left = float(before[2])
    first.send("cross", GARBAGE)
    wait_for(has_left, "the companion to leave", 90)
finally:
    lab.lua("ResetTimeEvent('cycle', 'companion_healing', 10)", CORDON)
wait_for(lambda: lab.lua(HIRED, GARBAGE), "the companion on the next map", 30)
new, = lab.lua(HIRED, GARBAGE).split()
health = float(state(new, TRAVELLER, GARBAGE)[2])  # at once, for companions heal themselves in half a minute
require(first.result()["map"] == GARBAGE, "wrong map")
height = float(first.lua(HEIGHT))
time.sleep(3)
height -= float(first.lua(HEIGHT))
require(height < 1, f"the companion has thrown the player {height:.1f} m into the air")
after = state(new, TRAVELLER, GARBAGE)
print("after ", after)
require(after[:2] == before[:2] and after[3:6] == before[3:6], "somebody else has come")
require(left < 0.9 and abs(health - left) < 0.2, f"another health: {left}, then {health}")
wait_for(lambda: int(state(new, TRAVELLER, GARBAGE)[6]) < 12, "the companion next to the player", 30)
require(lab.lua(HIRED, CORDON).split() == [theirs], "the wrong people stay on the first map")
wait_for(lambda: first.lua(f"level.object_by_id({new}):character_name()") == before[0], "the client to see the same person", 20)
walks[0].visit(CORDON, -221.0, -19.9, -168.2)
wait_for(lambda: len(lab.lua(HIRED, CORDON).split()) == 2, "the companion back on the first map", 40)

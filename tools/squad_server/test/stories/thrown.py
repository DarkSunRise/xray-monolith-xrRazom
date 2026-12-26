"""A player with a hired companion goes to Radar and back, six times. The two may not throw each other into the air:
on Radar the player came down in the exit and was led back at once. Needs both maps, as in lab-full."""
RED, RADAR = "l10_red_forest", "l10_radar"
HIRED = """(function() local all = {} for id in pairs(axr_companions.non_task_companions) do all[#all + 1] = id end return table.concat(all, ' ') end)()"""
HEIGHT = "db.actor:position().y"
SOMEBODY = """(function()
    local players = XrrPlayers()
    for i = 1, players:GetPeerCount() do
        if players:GetPeerNicknameAt(i) == '%s' then
            local place = alife_object(players:GetPeerLocalIdAt(i))
            local squad = alife_create('stalker_sim_squad_veteran', place.position, place.m_level_vertex_id, place.m_game_vertex_id)
            local id = squad:add_squad_member('sim_default_stalker_2', place.position, place.m_level_vertex_id, place.m_game_vertex_id)
            SIMBOARD:setup_squad_and_group(alife_object(id))
            SIMBOARD:assign_squad_to_smart(squad, nil)
            return id
        end
    end
end)()""" % TRAVELLER


def cross(level):
    first.send("cross", level)
    require(first.result()["map"] == level, "led to another map")
    seen = []
    until = time.monotonic() + 6
    while time.monotonic() < until:
        seen.append(float(first.lua(HEIGHT)))
        time.sleep(0.1)
    print(level, f"{min(seen):.1f} to {max(seen):.1f} m, with", lab.lua(HIRED, level), flush=True)
    require(max(seen) - min(seen) < 1, f"thrown into the air on {level}")
    require(lab.lua(HIRED, level) != "", f"nobody has come along to {level}")


lab.gather()
walk = Walk(lab, first)
walk.visit(RED, -66.1, 0.0, 59.1)
protect(first)
for way in (("rad", "red"), ("red", "rad")):
    first.do("road", *way)
npc = int(lab.lua(SOMEBODY, RED))
wait_for(lambda: lab.lua(f"tostring(level.object_by_id({npc}) ~= nil and db.storage[{npc}] ~= nil)", RED) == "true", "somebody", 20)
time.sleep(3)
walk.choose_phrase(npc, actions=["dialogs_axr_companion.become_actor_companion(db.actor, s3_partner)"])
wait_for(lambda: str(npc) in lab.lua(HIRED, RED).split(), "them to join", 10)
first.lua("db.actor:stop_talk()")
for _ in range(6):
    cross(RADAR)
    cross(RED)
protect(first, False)

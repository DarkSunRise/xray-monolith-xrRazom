"""Somebody of a story goes to the next map with the player who has called them. For a stranger on
the same step the same person stays where they were."""
GARBAGE = "l02_garbage"
ROGUE, SMART = "stalker_rogue", "esc_smart_terrain_5_7"
# how far from this player's avatar, and whether a companion
NEAR_AVATAR = """(function()
    local squad, players = get_story_squad('%s'), XrrPlayers()
    local npc = squad and level.object_by_id(squad:commander_id())
    if not npc then return 'none' end
    for i = 1, players:GetPeerCount() do
        if players:GetPeerNicknameAt(i) == '%s' then
            local avatar = level.object_by_id(players:GetPeerLocalIdAt(i))
            if not avatar then return 'none' end
            return math.floor(avatar:position():distance_to(npc:position())) .. ' ' ..
                tostring(axr_companions.companion_squads[squad.id] ~= nil) .. ' ' ..
                tostring(xrr_patch_companions.leader_of(npc:id()))
        end
    end
    return 'none'
end)()"""


def netid(nick, level=CORDON):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{nick}' then return p:GetPeerNetidAt(i) end end end)()", level)


def follows(nick, level):
    away = lab.lua(NEAR_AVATAR % (ROGUE, nick), level).split()
    return len(away) == 3 and int(away[0]) < 12 and away[1:] == ["true", nick.lower()]


def call(walk):
    walk.go(ROGUE)
    walk.talk(ROGUE, (), (f"dialogs_lostzone.set_stalker_living_legend_as_companion(db.actor, get_story_object('{ROGUE}'))",))


lab.gather()
walks = Walk(lab, first), Walk(lab, second)
for nick in (TRAVELLER, PARTNER):  # the same step of the story for both
    lab.lua(f"s3_player_host.within('{netid(nick)}', function() "
            f"xr_effects.create_squad(db.actor, db.actor, {{'stalker_rogue_squad', '{SMART}'}}) end)", CORDON)
call(walks[0])
wait_for(lambda: follows(TRAVELLER, CORDON), "Rogue to follow the first player", 30)
first.send("cross", GARBAGE)
require(first.result()["map"] == GARBAGE, "wrong map")
wait_for(lambda: follows(TRAVELLER, GARBAGE), "Rogue next to the first player on the next map", 40)
state = lab.lua(f"(function() local one = get_story_squad('{ROGUE}') return tostring(one and "
                "axr_companions.companion_squads[one.id] == nil) end)()", CORDON)
require(state == "true", "the second player's Rogue is gone or still follows somebody who has left")
walks[0].visit(CORDON, -221.0, -19.9, -168.2)
# The second player can bring the old camp online before the first
# player's returning companion has actually rejoined them. Confirm the
# handover starts with the right leader before opening another dialog.
walks[1].go(ROGUE)
wait_for(lambda: follows(TRAVELLER, CORDON), "Rogue to rejoin the returning player", 30)
call(walks[1])
wait_for(lambda: follows(PARTNER, CORDON), "Rogue to follow the second player", 30)
second.send("cross", GARBAGE)
require(second.result()["map"] == GARBAGE, "wrong map")
wait_for(lambda: follows(PARTNER, GARBAGE), "Rogue next to the second player on the next map", 40)
count = lab.lua("""(function()
    local count = 0
    for i = 1, 65534 do
        local one = alife():object(i)
        if one and one:section_name() == 'stalker_rogue_squad' then count = count + 1 end
    end
    return count
end)()""", GARBAGE)
require(count == "1", f"{count} of them on the next map")
for nick, level in ((TRAVELLER, CORDON), (PARTNER, GARBAGE)):
    lab.lua(f"s3_player_host.within('{netid(nick, level)}', function() "
            f"xr_effects.remove_squad(db.actor, db.actor, {{'{ROGUE}'}}) end)", level)
lab.gather()
for client in (first, second):
    protect(client, False)

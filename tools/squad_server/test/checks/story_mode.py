"""The story is on: Sidorovich offers it, the installations run until somebody stops them, and the north
stays closed for whoever has not opened it. What a faction knows of the story from its start belongs to that player alone.

Needs new characters. The second player is made to begin as Monolith would, without changing faction."""
SWITCHES = "bar_deactivate_radar_done", "yan_labx16_switcher_primary_off", "warlab_deactivate_generators_done"
FOREST = "l10_red_forest", -152.4, 2.3, -26.8        # both are start places of GAMMA
SCORCHER = "l10_radar", 60.3, -2.8, -41.6
LABORATORY = "l13u_warlab"
NORTH = "grok_psy_fields_in_the_north.psy_damage"    # 1 kills in 23 seconds
FIELD = "sr_psy_antenna.psy_antenna and sr_psy_antenna.psy_antenna.hit_intensity or 0"
SECTION = "db.storage[db.zone_by_name['{0}']:id()].active_section"
# The engine asks this for every dialog of the talk window that the player's progress allows.
LISTEN = """do if not rawget(_G, 's3_offered') then
    rawset(_G, 's3_offered', {})
    local ask = dialogs.actor_true_stalker
    dialogs.actor_true_stalker = function(one, other, dialog, ...)
        local good = ask(one, other, dialog, ...)
        if good and dialog then s3_offered[dialog] = true end
        return good
    end
end for name in pairs(s3_offered) do s3_offered[name] = nil end end"""


def knows(client, info):
    return client.lua(f"db.actor:has_info('{info}')") == "true"


def offered():
    first.lua(LISTEN)
    walk.talk("esc_m_trader")
    return first.lua("(function() local all = {} for name in pairs(s3_offered) do all[#all + 1] = name end "
                     "return table.concat(all, ' ') end)()").split()


def blows(client):
    return int(client.lua("rawget(_G, 's3_psy_blows') or 0"))


def both_to(place):
    for client in (first, second):
        client.send("guide", *place)
    for client in (first, second):
        require(client.result()["map"] == place[0], "wrong map")


lab.gather()
require(lab.lua("has_alife_info('story_mode_disabled')") == "false", "this world was created without the story")
require(not any(knows(first, info) for info in SWITCHES), "something is switched off for a new character")
require(knows(first, "drx_sl_start_game_esc_m_trader"), "a loner does not know whom to ask for work")
walk = Walk(lab, first)
walk.go("esc_m_trader")
before = offered()
require("sidorovich_questlines_about_dialog" in before and "sidorovich_living_legend" not in before, f"offers {before}")
first.lua("db.actor:give_info_portion('living_legend_info_about_done')")  # what that dialog gives
after = offered()
require("sidorovich_living_legend" in after, f"does not offer the Living Legend: {after}")
print("Sidorovich offers the Living Legend", flush=True)

other = lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                f"if p:GetPeerNicknameAt(i) == '{PARTNER}' then return p:GetPeerNetidAt(i) end end end)()")
lab.lua(f"s3_player_host.within('{other}', s3_start_host.begin_story, 'monolith')")
wait_for(lambda: all(knows(second, info) for info in SWITCHES), "what Monolith knows from the start", 20)
require(knows(second, "drx_sl_start_game_pri_monolith_monolith_trader_stalker") and
        not knows(second, "drx_sl_start_game_esc_m_trader"), "the wrong person to begin with")
require(not any(knows(first, info) for info in SWITCHES), "a stranger opened the north for everybody")

protect(second)
# The one who has switched it off comes first, and the server's own zone goes out for good.
second.send("guide", *SCORCHER)
lab.warm(FOREST[0])
require(second.result()["map"] == SCORCHER[0], "wrong map")
wait_for(lambda: lab.lua(SECTION.format("rad_psy_zone_1"), SCORCHER[0]) == "nil", "the server's zone to go out", 20)
first.send("guide", *SCORCHER)
require(first.result()["map"] == SCORCHER[0], "wrong map")
wait_for(lambda: float(first.lua(FIELD)) > 0, "the field of the Brain Scorcher", 20)
require(float(second.lua(FIELD)) == 0, "the Brain Scorcher works on somebody who has switched it off")
wait_for(lambda: blows(first) > 0, "a blow of the field", 20)
require(blows(second) == 0, "it has hit somebody who has switched it off")
first.lua(f"db.actor:give_info_portion('{SWITCHES[0]}')")  # what its switch does
wait_for(lambda: float(first.lua(FIELD)) == 0, "the end of the field", 20)
print("The Brain Scorcher works until it is switched off", flush=True)

lab.warm(LABORATORY)
both_to(FOREST)  # the other half, in the laboratory of Yantar, still runs for the first player
north = first.lua(NORTH), second.lua(NORTH)
require(north == ("1", "0"), f"the north is closed for {north}")
print("The north is closed for one and open for the other", flush=True)
lab.gather()     # within those 23 seconds

first.lua(f"db.actor:give_info_portion('{SWITCHES[1]}')")
walk.visit(LABORATORY, *lab.lua("(function() local p = patrol('warlab_jump_gen_walk'):point(0) "
                                "return p.x .. ' ' .. p.y .. ' ' .. p.z end)()").split())
require(first.lua(NORTH) == "0", "the north is still closed after both switches")
lab.warm(GARBAGE, "story_task")
hologram = SECTION.format("warlab_monolith_gen_holo_particle")
require(lab.lua(hologram, LABORATORY) == "sr_particle", "the generators do not work")
first.lua(f"db.actor:give_info_portion('{SWITCHES[2]}')")
wait_for(lambda: lab.lua(hologram, LABORATORY) == "sr_idle@nil", "the generators to stop", 20)
print("The generators work until they are stopped", flush=True)
lab.gather()
for client in (first, second):
    protect(client, False)

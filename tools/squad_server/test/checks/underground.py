"""Down through a manhole of Agroprom and up again, while somebody stays there."""
SURFACE, BELOW = "l03_agroprom", "l03u_agr_underground"
lab.gather()
require(not knows_road(first, "agr", "agr_u"), "needs new characters, new ones do not know the way down")
first.do("road", "agr", "agr_u")  # on Cordon, for another map
lab.lua("xr_effects.spawn_strelok_notes()")  # a story puts its item there, while that map sleeps
for client in (first, second):
    protect(client)  # Agroprom is no quiet place
    client.send("guide", SURFACE, -146.0, 0.0, -140.0)
for client in (first, second):
    require(client.result()["map"] == SURFACE, "the guide led elsewhere")
require(knows_road(first, "agr", "agr_u"), "the road was forgotten on the way")
require(not knows_road(second, "agr", "agr_u"), "a stranger learnt the road")
a = first.do("observe")
first.send("cross", BELOW, "agr_space_restrictor_to_agr_ug_1")
seen = first.result()
require(seen["map"] == BELOW, "not in the underground")
wait_for(lambda: lab.lua("""(function()
    local n = 0
    for i = 1, 65534 do
        local one = alife():object(i)
        if one and one:section_name() == 'strelok_notes' then n = n + 1 end
    end
    return n
end)()""", BELOW) == "1", "the item of the story in the underground", 20)
same_character(a, seen)
require(second.do("observe")["map"] == SURFACE, "the other one was taken along")
second.send("guide", BELOW, 9.5, -8.2, 58.9)
require(second.result()["map"] == BELOW, "wrong map")
second.meet(TRAVELLER)
first.send("step", 83.4, -20.4, -186.7)  # agru_level_changer_to_agroprom_2
up = first.result()
require(up["map"] == SURFACE and distance(up, (70.4, -2.4, -261.3)) < 5, "not at the way out")
same_character(seen, up)
time.sleep(5)  # their game has seen the other one in the exit
require(second.lua("level.name() .. ' ' .. modxml_s3_travel.state()") == BELOW + " idle", "led out after the other player")
for client in (first, second):
    protect(client, False)

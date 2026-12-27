"""An ambush that a zone calls is there for each squad, but not twice at once: a patrol of GAMMA has room for seven,
and one more ended the map. Whoever has fallen comes again for the next squad. Needs new characters."""
from travel.common import WaitTimeout

SARCOPHAGUS, DOOR = "l12u_sarcofag", (26.07, 54.05, -30.64)
LIVING = """(function()
    local all = {}
    for id = 1, 65534 do
        local one = alife_object(id)
        if one and one:section_name():find('^sar_stalker_monolith_') and one:alive() then all[#all + 1] = id end
    end
    return table.concat(all, ' ')
end)()"""


def living():
    return set(lab.lua(LIVING, SARCOPHAGUS).split())


def asleep():
    """Once in many runs nobody of the ambush came near for 35 seconds. -> what holds them back"""
    return lab.lua("""(function()
        local all, player = {}, level.object_by_id(XrrPlayers():GetPeerLocalIdAt(1))
        for id = 1, 65534 do
            local one = alife_object(id)
            if one and one:section_name():find('^sar_stalker_monolith_') then
                all[#all + 1] = string.format('%d online=%s here=%s may=%s/%s at %d m', id, tostring(one.online),
                    tostring(level.object_by_id(id) ~= nil), tostring(one:can_switch_online()), tostring(one:can_switch_offline()),
                    player and player:position():distance_to(one.position) or -1)
            end
        end
        return alife():switch_distance() .. ' m; ' .. table.concat(all, ', ')
    end)()""", SARCOPHAGUS)


for client in (first, second):
    protect(client)
lab.gather()
first.send("guide", SARCOPHAGUS, *DOOR)
require(first.result()["map"] == SARCOPHAGUS, "wrong map")
ambush = wait_for(lambda: len(living()) == 15 and living(), "the ambush", 30)
fallen = sorted(ambush)[0]
try:
    wait_for(lambda: lab.lua(f"level.object_by_id({fallen}) ~= nil", SARCOPHAGUS) == "true", "one of them near", 30)
except WaitTimeout:
    before = asleep()
    time.sleep(60)
    raise RuntimeError(f"nobody near: {before}; a minute later {asleep()}")
lab.lua(f"level.object_by_id({fallen}):kill(level.object_by_id({fallen}))", SARCOPHAGUS)
wait_for(lambda: len(living()) == 14, "one to fall", 20)
print("the first squad has met 15 of them, one has fallen", flush=True)

second.send("guide", SARCOPHAGUS, *DOOR)
require(second.result()["map"] == SARCOPHAGUS, "wrong map")
wait_for(lambda: len(living()) == 15, "the fallen one again", 30)
time.sleep(20)  # they walk their patrols
now = living()
require(len(now) == 15 and len(now & ambush) == 14, f"{len(now)} of them, {len(now & ambush)} from before")
print("the second squad has met the same ones, and one new", flush=True)
for client in (first, second):
    client.send("guide", CORDON, -221.0, -19.9, -168.2)
for client in (first, second):
    require(client.result()["map"] == CORDON, "wrong map")
    protect(client, False)

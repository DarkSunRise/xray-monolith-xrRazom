"""Boxes that are not full are put together when a player comes in, and no round is lost."""
SECTION, COUNTS = "ammo_9x19_pbp", (7, 11, 5)
ROUNDS = """(function()
    local boxes, rounds, owner = 0, 0, %s
    owner:iterate_inventory(function(_, one)
        if one:section() == '{0}' then boxes, rounds = boxes + 1, rounds + one:ammo_get_count() end
    end, owner)
    return boxes .. ' ' .. rounds
end)()""".replace("{0}", SECTION)
AVATAR = """(function()
    for i = 1, XrrPlayers():GetPeerCount() do
        if XrrPlayers():GetPeerNicknameAt(i) == '%s' then return level.object_by_id(XrrPlayers():GetPeerLocalIdAt(i)) end
    end
end)()"""


def rounds():
    here, there = second.lua(ROUNDS % "db.actor"), lab.lua(ROUNDS % (AVATAR % second.nickname))
    print("boxes and rounds:", here, "| on the server:", there, flush=True)
    return int(here.split()[1]), int(there.split()[1])


lab.gather()
had = rounds()[0]
for count in COUNTS:
    second.lua(f"alife_create_item('{SECTION}', db.actor, {{ammo = {count}}})")
    time.sleep(1)
require(rounds()[0] == had + sum(COUNTS), "the boxes are not as they should be")
time.sleep(5)
second.process.kill()
second.process.wait()
lab.client("peer2", lab.factions.get("peer2", "stalker"))
second = lab.second = lab.clients["peer2"]
second.result()
time.sleep(5)
require(rounds() == (had + sum(COUNTS),) * 2, "rounds were lost on the way")

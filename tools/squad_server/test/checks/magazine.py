"""Rounds that a script moves between a box and a magazine reach the server at once."""
GUN = "db.actor:item_in_slot(2)"
BOX = "db.actor:object('ammo_9x18_fmj')"


def on_server(item, method):
    return lab.lua(f"level.object_by_id({item}):{method}()")


if first.lua(f"{BOX} ~= nil") == "false":
    first.lua("alife_create_item('ammo_9x18_fmj', db.actor)")
    wait_for(lambda: first.lua(f"{BOX} ~= nil") == "true", "a box of ammunition", 20)
gun, box = first.lua(GUN + ":id()"), first.lua(BOX + ":id()")
for rounds, left in ((3, 11), (6, 8)):
    first.lua(f"{GUN}:set_ammo_elapsed({rounds}) {BOX}:ammo_set_count({left})")
    wait_for(lambda: (on_server(gun, "get_ammo_in_magazine"), on_server(box, "ammo_get_count")) == (str(rounds), str(left)),
             "the server to count the same rounds", 5)

# An unloaded weapon is empty for the server too. Otherwise its rounds come twice after the next map.
ROUNDS = """(function()
    local loose = 0
    local who = {0}
    who:iterate_inventory(function(_, one)
        if one:section() == 'ammo_9x18_fmj' then loose = loose + one:ammo_get_count() end
    end, who)
    return loose
end)()"""
first.lua(f"{GUN}:unload_magazine(true)")
wait_for(lambda: first.lua(ROUNDS.format("db.actor")) == "14", "the rounds in the backpack", 10)
avatar = lab.lua(f"level.object_by_id({gun}):parent():id()")
wait_for(lambda: (on_server(gun, "get_ammo_in_magazine"), lab.lua(ROUNDS.format(f"level.object_by_id({avatar})"))) ==
         ("0", "14"), "the server to count the unloaded rounds once", 10)

# Of two pistols of one kind the same one is in the hand on the next map.
first.lua("alife_create_item('wpn_pm', db.actor)")
TWIN = """(function()
    local twin
    db.actor:iterate_inventory(function(_, one)
        if one:section() == 'wpn_pm' and one:id() ~= db.actor:item_in_slot(2):id() then twin = one end
    end, db.actor)
    {0}
end)()"""
wait_for(lambda: first.lua(TWIN.format("return twin ~= nil")) == "true", "a second pistol", 20)
first.lua(f"{GUN}:set_condition(0.95) {GUN}:set_ammo_elapsed(2)")
first.lua(TWIN.format("twin:set_condition(0.88) twin:set_ammo_elapsed(7)"))
for level, wear, rounds in ((GARBAGE, 0.88, 7), (CORDON, 0.95, 2)):
    first.lua(TWIN.format("local old = db.actor:item_in_slot(2) db.actor:move_to_ruck(old) db.actor:move_to_slot(twin, 2)"))
    time.sleep(2)
    first.send("cross", level)
    seen = first.result()
    require(seen["map"] == level and abs(seen["wear"] - wear) < 0.01 and seen["rounds"] == rounds,
            f"the other pistol is in the hand: {seen['wear']}, {seen['rounds']} rounds")
first.lua(TWIN.format("alife_release_id(twin:id())"))

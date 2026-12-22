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

"""A scene of Hidden Threat goes on when its camera has landed, for the prisoner alone and not for a stranger."""
from stash import identity
from walk import PLACE

ROOF, PRISONER, NEXT = "pripyat", "pri_a17_prisoner", "dialog_isg_leader_1_flag"
ZONE = """(function()
    for id, st in pairs(db.storage) do
        if st.stype == modules.stype_restrictor and st.ini and st.ini:section_exist('sr_idle@scene_cam_1') then
            local at = st.object:position()
            return at.x .. ' ' .. at.y .. ' ' .. at.z
        end
    end
end)()"""

lab.gather()
lab.warm(ROOF)
level, *near = lab.lua(PLACE.format("pri_a17")).split()
require(level == ROOF, "pri_a17 is on " + level)
for client in (first, second):
    client.send("guide", ROOF, *near)
for client in (first, second):
    require(client.result()["map"] == ROOF, "wrong map")
    protect(client)
walks = {client: Walk(lab, client) for client in (first, second)}
place = lab.lua(ZONE, ROOF).split()
first.lua(f"db.actor:give_info_portion('{PRISONER}')")
for walk in walks.values():
    walk.move(*place)
wait_for(lambda: first.lua(f"db.actor:has_info('{NEXT}')") == "true", "the end of the scene", 120)
require(second.lua(f"db.actor:has_info('{NEXT}')") == "false", "a stranger was in the scene")
print("the camera has landed", flush=True)
first.lua("xr_effects.enable_ui(db.actor, nil)")
for client in (first, second):
    client.send("guide", CORDON, -221.0, -19.9, -168.2)
for client in (first, second):
    require(client.result()["map"] == CORDON, "wrong map")
    protect(client, False)

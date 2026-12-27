"""The game wants somebody away who has gone already. A player's things got such a number, and vanished on arrival."""
lab.gather()
thing = lab.lua("alife():create('bread', vector():set(-221, -19.9, -168.2), db.actor:level_vertex_id(), db.actor:game_vertex_id()).id")
there = lambda: lab.lua(f"alife_object({thing}) ~= nil")
wait_for(lambda: lab.lua(f"level.object_by_id({thing}) ~= nil") == "true", "the thing", 20)
# For a while nobody has this number, and only then the thing
lab.lua(f"""do
    local find = _G.alife_object
    _G.alife_object = function(id, ...) if id ~= {thing} then return find(id, ...) end end
    safe_release_manager.release({{ id = {thing} }})
    CreateTimeEvent('s3_check', 'numbers', 1, function() _G.alife_object = find return true end)
end""")
time.sleep(3)
require(there() == "true", "the thing with an old number was taken away")
lab.lua(f"safe_release_manager.release(alife_object({thing}))")
wait_for(lambda: there() == "false", "the game to take away what is there", 10)
lab.lua(f"xcv_phantoms.spawned_phantoms[{thing}] = true")  # the ghosts of a psi storm are kept in the same way
time.sleep(1)
require(lab.lua(f"xcv_phantoms.spawned_phantoms[{thing}]") == "nil", "a ghost that has gone is still on the list")
print("the one with an old number stayed, the one it wanted away has gone", flush=True)

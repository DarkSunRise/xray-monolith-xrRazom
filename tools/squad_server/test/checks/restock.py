"""A trader falls asleep in the tenth of a second between the order of new goods and their arrival. The map died of it."""
SOMEBODY = """(function()
    local place = vector():set(-221, -19.9, -168.2)
    return alife():create('sim_default_stalker_1', place, level.vertex_id(place), db.actor:game_vertex_id()).id
end)()"""
ORDER = """do
    rawset(_G, 's3_restocked', nil)
    local update = trader_autoinject.update
    trader_autoinject.update = function(npc)
        trader_autoinject.update = update
        update(npc)
        rawset(_G, 's3_restocked', npc:section())
    end
    CreateTimeEvent('s3_restock', 'goods', %s, trader_autoinject.timed_update, level.object_by_id(%s))
end"""

lab.gather()
for leaves in (False, True):
    one = lab.lua(SOMEBODY)
    wait_for(lambda: lab.lua(f"level.object_by_id({one}) ~= nil") == "true", "somebody to trade with", 20)
    lab.lua(ORDER % (12 if leaves else 1, one))
    if leaves:
        lab.lua(f"safe_release_manager.release(alife_object({one}))")
        wait_for(lambda: lab.lua(f"level.object_by_id({one}) == nil") == "true", "them to be gone", 10, 0.2)
    time.sleep(14 if leaves else 3)
    said = lab.lua("tostring(s3_restocked)")
    require(said == ("nil" if leaves else "sim_default_stalker_1"), f"leaves={leaves}, but the goods came to {said}")
    print("gone before the goods" if leaves else "got the goods", flush=True)
    if not leaves:
        lab.lua(f"safe_release_manager.release(alife_object({one}))")

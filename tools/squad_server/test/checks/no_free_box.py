"""After some evenings a stash waits for somebody in every box of a map. A task that hides something still finds a place,
in a box that two squads then share, and the map does not fall."""
from stash import identity

FULL = """(function()
    local manager, n = treasure_manager, 0
    qa_boxes = {}
    for box, inside in pairs(manager.caches) do
        if inside == false then qa_boxes[box], manager.caches[box], n = true, 'bread', n + 1 end
    end
    return n
end)()"""
FREE = "do for box in pairs(qa_boxes) do if treasure_manager.caches[box] == 'bread' then treasure_manager.caches[box] = false end end end"
OFFERS = """s3_player_host.within('{0}', function()
    local ini, places, tasks = task_manager.task_ini, {{}}, 0
    local why
    ini:section_for_each(function(id)
        local kind = (ini:r_string_ex(id, 'on_job_descr') or ''):match('drx_sl_create_quest_stash%([^:]+:(%d+)%)')
        if not kind or why then return end
        local before = load_var(db.actor, id)
        local ok, problem = pcall(xr_effects.drx_sl_create_quest_stash, nil, nil, {{ id, kind }})
        local made = load_var(db.actor, id)
        if ok and made and alife_object(made.target_id) then
            tasks = tasks + 1
            save_var(db.actor, tostring(made.target_id), nil)
        else
            why = id .. ': ' .. tostring(ok and 'no place' or problem)
        end
        save_var(db.actor, id, before)
    end)
    return why or tasks
end)"""
lab.gather()
me = identity(lab, TRAVELLER)
full = int(lab.lua(FULL))
try:
    said = lab.lua(OFFERS.format(me))
finally:
    lab.lua(FREE)
require(said.isdigit() and int(said) > 0, said)
print(full, "boxes were free and are full,", said, "tasks have found a place", flush=True)

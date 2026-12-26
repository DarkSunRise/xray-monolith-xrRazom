"""What a dead player has lost waits for them and their squad, and then for everybody. What a story asks for is
not lost at all. A bag that nobody has fetched goes in the end, and so do bodies that nobody needs."""
from market import close
from stash import MARK, identity, look_into

STORY, THING, ROAD = "bar_case", "bread", (-160.3, -29.8, -230.3)
BAGS = """(function()
    for id, one in pairs(alife_storage_manager.get_state().s3_bags or {{}}) do
        if one.who['{0}'] and alife_object(id) then return id end
    end
    return 0
end)()"""
AGE = "do alife_storage_manager.get_state().s3_bags[{0}].at = os.time() - {1} * 24 * 3600 end"
walks = {first: Walk(lab, first), second: Walk(lab, second)}
me = identity(lab, TRAVELLER)
lab.gather()
lab.lua("do for _, one in pairs(alife_storage_manager.get_state().s3_bags or {}) do one.at = 0 end s3_bags_host.look() end")
wait_for(lambda: lab.lua(BAGS.format(me)) == "0", "the bags of earlier checks to go", 20)
walks[second].move(-221, -19.9, -168.2)
walks[first].move(*ROAD)
for section in (STORY, THING):
    walks[first].give(section)
protect(first, False)  # or nothing can kill them
first.do("die")
protect(first)
require(first.lua(f"db.actor:object('{STORY}') ~= nil and db.actor:object('{THING}') == nil") == "true",
        "a death took the wrong things")
bag = wait_for(lambda: (box := lab.lua(BAGS.format(me))) != "0" and box, "the bag", 20)
wait_for(lambda: first.lua(MARK.format(bag)) == "true", "the mark of the bag", 20)
require(second.lua(MARK.format(bag)) == "false", "a stranger sees where somebody has died")
held = look_into(lab, walks[second], bag)
second.lua("ui_inventory.GUI:LMode_TakeAll()")
time.sleep(3)
require(second.lua(f"db.actor:object('{THING}') ~= nil and db.actor:object('{THING}'):id() or 0") == "0" or
        look_into(lab, walks[first], bag) == held, "a stranger robbed the dead")
close(second)
walks[first].move(*ROAD)
require(look_into(lab, walks[first], bag) > 0, "nothing in the bag")
first.lua("ui_inventory.GUI:LMode_TakeAll()")
walks[first].has(THING)
close(first)
print("the bag was for its owner", flush=True)

lab.lua(AGE.format(bag, 30))
lab.lua("s3_bags_host.look()")
wait_for(lambda: lab.lua(f"alife_object({bag}) == nil") == "true", "the end of the bag", 20)
print("an old bag is gone", flush=True)

# Bodies: when the map starts, those that the game would let go
body = lab.lua("""(function()
    local place = vector():set(-221, -19.9, -168.2)
    return alife():create('sim_default_bandit_2', place, level.vertex_id(place), db.actor:game_vertex_id()).id
end)()""")
walks[first].move(-221, -19.9, -168.2)
wait_for(lambda: lab.lua(f"level.object_by_id({body}) ~= nil") == "true", "somebody", 20)
lab.lua(f"level.object_by_id({body}):kill(level.object_by_id({body}))")
wait_for(lambda: lab.lua(f"(alife_storage_manager.get_state().s3_bodies or {{}})[{body}] == true") == "true", "the game to list the body", 20)
lab.lua("s3_world_host.ready()")
wait_for(lambda: lab.lua(f"alife_object({body}) == nil") == "true", "the body to go", 30)
print("a body is taken away", flush=True)
first.lua(f"alife_release(db.actor:object('{STORY}'))")
for player in (first, second):
    protect(player, False)

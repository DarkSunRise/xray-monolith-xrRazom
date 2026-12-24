"""Tasks with a fixed place on another map are given, go there, do not fail there, and are handed in at home."""
from walk import FOR_PLAYER, protect

AWAY = "y04_pole"

BODY, FIGHT = "esc_m_trader_task_recover_item_on_corpse_pol", "bar_dolg_general_petrenko_stalker_task_hold_the_ground"
STAGES = """(function()
    local all = task_manager.get_task_manager().task_info
    return tostring(all['{0}'] and all['{0}'].stage) .. ' ' .. tostring(all['{1}'] and all['{1}'].stage)
end)()""".format(BODY, FIGHT)
ITEM_LIES = """(function()
    local seen = {}
    tasks_recover_item_on_corpse.save_state(seen)
    local one = seen.tasks_rioc['%s']
    local item = one and one.item_id and alife_object(one.item_id)
    return item and item:section_name() or 'none'
end)()""" % BODY


def mine(code, level):
    return lab.lua(FOR_PLAYER.format(TRAVELLER, code), level)


def stages(level):
    return mine(STAGES, level)


lab.gather()
protect(first)  # beasts live around the body
givers = {}
for task, name in ((BODY, "esc_m_trader"), (FIGHT, "esc_2_12_stalker_wolf")):  # Petrenko himself is not on Cordon
    givers[task] = lab.lua(f"(function() local one = get_story_se_object('{name}') return one and one.id end)()")
    mine(f"task_manager.get_task_manager():give_task('{task}', {givers[task]})", CORDON)
wait_for(lambda: stages(CORDON) == "0 0", "both tasks", 20)
time.sleep(4)
require(stages(CORDON) == "0 0", "it failed at once")
require(mine(ITEM_LIES, CORDON) == "none", "the body lies on the map of the giver")
MARK = "(function() local one = alife_object(task_manager.get_task_manager().task_info['%s'].current_target) " \
       "return alife():level_name(game_graph():vertex(one.m_game_vertex_id):level_id()) .. ' ' .. one.position.x .. ' ' .. " \
       "one.position.y .. ' ' .. one.position.z end)()" % BODY
level, *place = mine(MARK, CORDON).split()
require(level == AWAY, f"the mark is on {level}")
home = lab.lua("(function() local p = get_story_se_object('esc_m_trader').position return p.x .. ' ' .. p.y .. ' ' .. p.z end)()").split()
first.send("guide", AWAY, *place)
require(first.result()["map"] == AWAY, "wrong map")
lab.warm("zaton", "people")
wait_for(lambda: stages(AWAY) == "0 0", "both tasks there", 20)
item = wait_for(lambda: (seen := mine(ITEM_LIES, AWAY)) != "none" and seen, "the body with its item", 20, 0.5)
time.sleep(5)
require(stages(AWAY) == "0 0", "it failed far from its giver")
first.lua(f"alife_create_item('{item}', db.actor)")  # as if out of the body
mine(f"(function() task_manager.get_task_manager().task_info['{FIGHT}'].stage = 2 end)()", AWAY)  # and as if they had won
wait_for(lambda: stages(AWAY) == "1 2", "both to be done", 20)
first.send("guide", CORDON, *home)
require(first.result()["map"] == CORDON, "wrong map")
wait_for(lambda: stages(CORDON) == "1 2", "both tasks at home", 20)
time.sleep(5)
require(stages(CORDON) == "1 2", "it failed at home")
for task, giver in givers.items():
    known = mine(f"task_manager.get_task_manager().task_info['{task}'].task_giver_id", CORDON)
    require(known == giver, f"the giver is {known}")
CASH = "db.actor:money()"
cash = int(first.lua(CASH))
for task in (BODY, FIGHT):
    mine(f"task_manager.get_task_manager():set_task_completed('{task}')", CORDON)
wait_for(lambda: int(first.lua(CASH)) > cash, "the pay", 20)
wait_for(lambda: first.lua(f"db.actor:object('{item}') == nil") == "true", "the item to be handed over", 20)
protect(first, False)
# GAMMA cancels an assault whose target is gone, and returns the reputation. It has to reach the player.
standing = float(first.lua("db.actor:character_reputation()"))
mine("tasks_assault.game_statistics.increment_reputation(25)", CORDON)
wait_for(lambda: float(first.lua("db.actor:character_reputation()")) == standing + 25, "the reputation", 10)

"""A story task goes to another map with its player, can be finished there, and pays once.

Needs new characters: the story step that finishes the task stays with them."""
TASK, DONE, PAID = "lttz_ll_finish_dolg", "voronin_living_legend_finish", 30000
CODED = "lttz_ll_call_north"  # its steps are code of the story


def on_map(level):
    return lab.lua(f"(function() local all = s3_journal_host.taken_by('{player}') "
                   f"return all['{TASK}'] ~= nil and all['{CODED}'] ~= nil end)()", level) == "true"


def shown():
    return first.lua(f"task_manager.get_task_manager().task_info['{TASK}'] ~= nil and "
                     f"db.actor:get_task('{TASK}', true) ~= nil") == "true"


lab.gather()
player = lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                 f"if p:GetPeerNicknameAt(i) == '{TRAVELLER}' then return p:GetPeerNetidAt(i) end end end)()")
for task in (TASK, CODED):
    lab.lua(f"s3_player_host.within('{player}', function() task_manager.get_task_manager():give_task('{task}') end)")
wait_for(shown, "a new task", 20)
require(on_map(CORDON), "nobody took the task")
first.send("cross", GARBAGE)
lab.warm("y04_pole", "far_task")
seen = first.result()
wait_for(shown, "the task on the other map", 20)
require(on_map(GARBAGE) and not on_map(CORDON), "the task is not in one place")
first.lua(f"db.actor:give_info_portion('{DONE}')")
reward = PAID * float(lab.lua("game_difficulties.get_eco_factor('rewards')", GARBAGE))
paid = first.until("paid", cash=lambda cash: cash > seen["cash"])
require(round(paid["cash"] - seen["cash"]) == round(reward) and not shown(), f"got {paid['cash'] - seen['cash']}")
lab.gather()
require(first.do("observe")["cash"] == paid["cash"] and not shown(), "paid or given again")

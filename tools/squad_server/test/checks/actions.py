"""The game ends the scripted actions of people while the thread of the bones looks at them. The map has to stand it."""
CHURN = """do
    qa_churned = 0
    local action = entity_action()
    action:set_action(cond(cond.time_end, 100000))
    qa_churn = function(npc)
        if not npc:alive() then return end
        if not npc:get_script() then npc:script(true, "qa") end
        if npc:get_script_name() ~= "qa" then return end
        for i = 1, 300 do
            npc:command(action, false)
            npc:reset_action_queue()
        end
        npc:command(action, false)  -- stays for the thread to look at until the next turn
        qa_churned = qa_churned + 300
    end
    RegisterScriptCallback("npc_on_update", qa_churn)
end"""
STOP = """do
    UnregisterScriptCallback("npc_on_update", qa_churn)
    for id = 1, 65534 do
        local npc = level.object_by_id(id)
        if npc and IsStalker(npc) and npc:id() ~= 0 and npc:get_script() and npc:get_script_name() == "qa" then
            npc:reset_action_queue()
            npc:script(false, "qa")
        end
    end
end"""
lab.gather()
for player in (first, second):
    protect(player)
lab.lua(CHURN)
time.sleep(25)
ended = int(float(lab.lua("qa_churned")))
lab.lua(STOP)
print(ended, "actions have come and gone", flush=True)
require(ended > 10000, "hardly any action has ended")

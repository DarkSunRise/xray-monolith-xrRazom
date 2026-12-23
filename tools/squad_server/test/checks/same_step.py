"""Two who have come to the same step of a story apart become a squad: one does the step, and both have it,
the pay as well, also after they part. A third step that only one of them has reached counts for both.

Needs new characters."""
TASK, DONE = "lttz_ll_finish_dolg", "voronin_living_legend_finish"
AHEAD = "living_legend_info_about_done"


def knows(client, info):
    return client.lua(f"db.actor:has_info('{info}')") == "true"


def has(client):
    return client.lua(f"task_manager.get_task_manager().task_info['{TASK}'] ~= nil and "
                      f"db.actor:get_task('{TASK}', true) ~= nil") == "true"


def netid(name):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{name}' then return p:GetPeerNetidAt(i) end end end)()")


lab.gather()
require(not any(knows(one, info) for one in (first, second) for info in (DONE, AHEAD)), "needs new characters")
for client, name in ((first, TRAVELLER), (second, PARTNER)):
    lab.lua(f"s3_player_host.within('{netid(name)}', function() "
            f"task_manager.get_task_manager():give_task('{TASK}') end)")
    wait_for(lambda: has(client), "the task of " + name, 20)
first.lua(f"db.actor:give_info_portion('{AHEAD}')")
time.sleep(1)
require(not knows(second, AHEAD), "a stranger got the step")

lab.gather(squad=True)
require(has(first) and has(second), "somebody lost the task by joining")
before = [float(one.lua("db.actor:money()")) for one in (first, second)]
second.lua(f"db.actor:give_info_portion('{DONE}')")
wait_for(lambda: not has(first) and not has(second), "the task to end for both", 20)
wait_for(lambda: all(float(one.lua("db.actor:money()")) > had for one, had in zip((first, second), before)),
         "the pay of both", 20)
require(knows(first, DONE) and knows(second, DONE), "only one has the step")

lab.gather()
for one in (first, second):
    require(knows(one, DONE) and not has(one), "a step was lost with the squad")

"""A task that its player has cancelled leaves nothing behind that keeps them from taking work again."""
from stash import TASK, again, identity, take

NOTE = "drx_sl_quest_item_task_3_started"
IN = "task_manager.get_task_manager()"
HAS = f"db.actor:has_info('{NOTE}')"


def cancel(client):
    client.lua(f"{IN}:set_task_cancelled('{TASK}')")
    wait_for(lambda: client.lua(HAS) == "false", "the note to go", 20)


lab.gather()
ids = {first: identity(lab, TRAVELLER), second: identity(lab, PARTNER)}
for client, player in ids.items():
    take(lab, player)
    wait_for(lambda: client.lua(f"{IN}.task_info['{TASK}'] ~= nil and {HAS}") == "true", "the task with its note", 20)
cancel(first)
require(second.lua(HAS) == "true", "a stranger has lost their note")
cancel(second)
for client, player in ids.items():
    again(lab, client, player)  # the giver would not have it for hours

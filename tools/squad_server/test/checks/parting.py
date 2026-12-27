"""Stashes and one task of two players who join and part: a mate may use what the other one knew before,
only until they part. What both have learned is for both. Of two same tasks one is left."""
from market import close
from stash import CACHE, HAS, INSIDE, ITEM, MARK, STAGE, again, gets, identity, leave, look_into, take, turn_in

# After long evenings both may have their own stash in every box. What waits for no task becomes old enough to go.
FORGET = """do
    for _, shares in pairs(alife_storage_manager.get_state().s3_stashes or {}) do
        for _, one in ipairs(shares) do if not one.task then one.at = one.at - 30 * 24 * 3600 end end
    end
    s3_loot_host.clear_old()
end"""

walks = {first: Walk(lab, first), second: Walk(lab, second)}
lab.gather()
ids = {player: identity(lab, nick) for player, nick in ((first, TRAVELLER), (second, PARTNER))}


def learn(player):
    return gets(lab, ids[player], lambda: player.lua("XrrPda():SendPdaStashReveal(65000, '')"))


def marked(player, box, seen):
    wait_for(lambda: player.lua(MARK.format(box)) == seen, f"{player.role}: the mark to be {seen}", 10)


def look(player, box):
    held = look_into(lab, walks[player], box)
    close(player)
    return held


def collect(player, box):
    held = look_into(lab, walks[player], box)
    player.lua("ui_inventory.GUI:LMode_TakeAll()")
    wait_for(lambda: lab.lua(INSIDE.format(box)) == "0", "the box to be empty", 10)
    close(player)
    return held


for player in (first, second):
    protect(player)
    require(player.lua(STAGE) == "nil" and player.lua(HAS) == "0", "an earlier check has left its task")
lab.lua(FORGET)
time.sleep(3)  # for the marks
box = learn(first)
marked(first, box, "true")
marked(second, box, "false")
lab.gather(squad=True)
marked(second, box, "true")
require(look(second, box) > 0, "nothing for the new mate")
common = learn(first)
marked(second, common, "true")
print("a mate knows it", flush=True)

lab.gather()
marked(second, box, "false")
require(look(second, box) == 0, "a former mate gets what was never theirs")
require(collect(first, box) > 0, "whoever has learned of it has lost it")
marked(second, common, "true")
require(collect(second, common) > 0, "nothing of what both have learned")
marked(first, common, "false")
require(look(first, common) == 0, "it gives twice")
print("they part with a stash", flush=True)

boxes = {take(lab, ids[player]) for player in (first, second)}
lab.gather(squad=True)
owners = [player for player in (first, second) if lab.lua(
    f"s3_player_host.within('{ids[player]}', function() return s3_journal_host.owner_of('esc_2_12_stalker_nimble_task_2') end)") == ids[player]]
require(len(owners) == 1 and first.lua(STAGE) == second.lua(STAGE) == "0", "not one task for both")
for box in boxes:
    require(collect(second, box) > 0, "nothing for the squad")
require(second.lua(HAS) == "2" and first.lua(HAS) == "0", "not the things of both tasks")
wait_for(lambda: first.lua(STAGE) == second.lua(STAGE) == "1", "the task to go on for both", 15)
# Before the reward: it may be a new stash in the same box
for box in boxes:
    wait_for(lambda: lab.lua(CACHE.format(box)) == "false", "the box to be free", 10)
turn_in(lab, first, ids[first])
again(lab, second, ids[second])
wait_for(lambda: second.lua(HAS) == "1", "one thing to be handed in", 15)
second.lua(f"alife_release(db.actor:object('{ITEM}'))")
lab.gather()
for player in (first, second):
    require(player.lua(STAGE) == "nil", "a task has come back")
    protect(player, False)
print("two same tasks become one", flush=True)
leave(walks.values())

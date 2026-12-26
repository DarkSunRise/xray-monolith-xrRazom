"""Two strangers have the same task, which has put their things into one box. Each finds only their own,
and the mark stays for whoever has not been there. A stash that nobody needs is gone after its days."""
from market import close
from stash import AGE, CACHE, HAS, INSIDE, MARK, MARKED, SHARES, STAGE, empty, gets, identity, leave, look_into, take, turn_in

walks = {first: Walk(lab, first), second: Walk(lab, second)}
lab.gather()
ids = {player: identity(lab, nick) for player, nick in ((first, TRAVELLER), (second, PARTNER))}


def marked(player, box, seen):
    wait_for(lambda: player.lua(MARK.format(box)) == seen, f"the mark to be {seen}", 10)


for player in (first, second):
    protect(player)
theirs = second.lua(MARKED).split()
box = take(lab, ids[first])
marked(first, box, "true")
require(box in theirs or second.lua(MARK.format(box)) == "false", "a stranger sees the mark")
require(take(lab, ids[second]) == box and lab.lua(SHARES.format(box)) == "2", "the tasks are not in one box")
marked(second, box, "true")

lab.lua(AGE.format(box, 30))
require(lab.lua(SHARES.format(box)) == "2", "what a task needs has gone")
for number, player in enumerate((first, second)):
    other = second if player is first else first
    held = look_into(lab, walks[player], box)
    require(held > 0, "nothing for the player")
    if number == 0:
        player.lua("ui_inventory.GUI:LMode_TakeAll()")
        wait_for(lambda: lab.lua(INSIDE.format(box)) == "0", "the box to be empty", 10)
        close(player)
        marked(player, box, "false")
        wait_for(lambda: lab.lua(SHARES.format(box)) == "1", "the share to be over", 10)
        require(other.lua(MARK.format(box)) == "true", "the other one has lost the mark")
        require(other.lua(STAGE) == "0", "the thing of a stranger counts")
        require(look_into(lab, walks[player], box) == 0, "it gives a second time, and what is not theirs")
        close(player)
    else:
        empty(lab, player, box)
    require(player.lua(HAS) == "1", f"{player.role} has {player.lua(HAS)} of the task's item")
    wait_for(lambda: player.lua(STAGE) == "1", "the task to go on", 15)
    print("a share", number + 1, held, flush=True)
for player in (first, second):
    turn_in(lab, player, ids[player])


def learn():
    box = gets(lab, ids[first], lambda: first.lua("XrrPda():SendPdaStashReveal(65000, '')"))
    marked(first, box, "true")
    return box


# Somebody who is not here has a share too, and the one of the first player has waited for its two days.
box = learn()
lab.lua(AGE.format(box, 3))
lab.lua(f"""do treasure_manager.set_random_stash(true, '', nil, {box})
    alife_storage_manager.get_state().s3_stashes[{box}][2].who = {{ ['1'] = true }} end""")
require(look_into(lab, walks[second], box) > 0, "an old share is still closed")
second.lua("ui_inventory.GUI:LMode_TakeAll()")
marked(first, box, "false")
close(second)
wait_for(lambda: lab.lua(SHARES.format(box)) == "1", "the old share to be over", 10)
require(lab.lua(CACHE.format(box)) not in ("true", "false"), "the new share has gone too")
lab.lua(AGE.format(box, 8))
require(lab.lua(CACHE.format(box)) == "false", "the box is not free")
print("an old share is for everybody, a new one is not", flush=True)

# As a save from before the shares has it: one owner, or none
for who, stranger in ((f"{{ at = os.time(), who = {{ ['{ids[first]}'] = true }} }}", False), ("nil", True)):
    box = learn()
    lab.lua(f"do alife_storage_manager.get_state().s3_stashes[{box}] = {who} s3_loot_host.adopt() end")
    require((look_into(lab, walks[second], box) > 0) == stranger, "an old save: the wrong player gets it")
    close(second)
    if not stranger:
        require(look_into(lab, walks[first], box) > 0, "an old save: the owner gets nothing")
        close(first)
print("a stash of an older save opens", flush=True)

box = learn()
lab.lua(AGE.format(box, 6.9))
require(lab.lua(SHARES.format(box)) == "1", "gone too early")
lab.lua(AGE.format(box, 0.2))
require(lab.lua(SHARES.format(box)) == "0" and lab.lua(CACHE.format(box)) == "false", "the box is not free")
marked(first, box, "false")
print("an old stash is gone", flush=True)
for player in (first, second):
    protect(player, False)
leave(walks.values())

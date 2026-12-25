"""Two in one stash at the same time, a thing left behind, and squads that part: whose is what.

What somebody has only looked at goes back for them when another squad opens the box, and nobody takes it
from under their nose. The thing of a task never becomes common. A task stays with whoever took it, and
the others can take it anew."""
from market import close
from stash import AGE, CACHE, HAS, INSIDE, ITEM, KIND, MARK, SHARES, STAGE, again, identity, leave, look_into, take, turn_in

BEGUN = f"drx_sl_quest_item_task_{KIND}_started"
# How many of the task's things lie in the box
WANTED = """(function()
    local n = 0
    level.object_by_id({0}):iterate_inventory_box(function(_, one) if one:section() == '%s' then n = n + 1 end end)
    return n
end)()""" % ITEM
TAKE_ONE = """(function()
    local gui = ui_inventory.GUI
    for id in pairs(gui.CC.npc_bag.indx_id) do
        local one = level.object_by_id(id)
        if one and one:section() ~= '%s' then
            gui:Action_Move(one, 'npc_bag')
            return id
        end
    end
end)()""" % ITEM
TAKE_ALL = "ui_inventory.GUI:LMode_TakeAll()"
walks = {first: Walk(lab, first), second: Walk(lab, second)}
lab.gather()
ids = {player: identity(lab, nick) for player, nick in ((first, TRAVELLER), (second, PARTNER))}


def begun(player):
    return lab.lua(f"s3_player_host.within('{ids[player]}', function() return tostring(has_alife_info('{BEGUN}')) end)") == "true"


def stage(player, value):
    wait_for(lambda: player.lua(STAGE) == value, f"{player.role}: the task at {value}", 15)


def collect(player, box):
    """Opens the box and takes everything. -> things of a task in it before"""
    look_into(lab, walks[player], box)
    wanted = lab.lua(WANTED.format(box))
    player.lua(TAKE_ALL)
    wait_for(lambda: lab.lua(INSIDE.format(box)) == "0", "the box to be empty", 10)
    close(player)
    return int(wanted)


for player in (first, second):
    protect(player)
    require(player.lua(STAGE) == "nil" and player.lua(HAS) == "0", "an earlier check has left its task")

# Both at one box
box = take(lab, ids[first])
require(take(lab, ids[second]) == box, "not in one box")
require(look_into(lab, walks[first], box) > 0 and lab.lua(WANTED.format(box)) == "1", "nothing for the first one")
held = look_into(lab, walks[second], box)
require(held > 0 and lab.lua(WANTED.format(box)) == "1", f"the second one sees {lab.lua(WANTED.format(box))} things of the task")
first.lua(TAKE_ALL)  # their window is still open
time.sleep(2)
inside, stolen = lab.lua(INSIDE.format(box)), first.lua(HAS)
require(inside == str(held) and stolen == "0", f"taken from under the nose: {held} things became {inside}, {stolen} of the task")
print("two at one box", held, flush=True)

# The second one takes a trifle and forgets the thing of the task
require(second.lua(TAKE_ONE) != "nil", "nothing to take")
wait_for(lambda: lab.lua(INSIDE.format(box)) == str(held - 1), "one thing to go", 10)
close(first)
close(second)
time.sleep(7)
require(lab.lua(SHARES.format(box)) == "2", "somebody has lost the share")
require(collect(first, box) == 1 and first.lua(HAS) == "1", "not the first one's own thing")
require(collect(second, box) == 1 and second.lua(HAS) == "1", "the forgotten thing has gone")
wait_for(lambda: lab.lua(CACHE.format(box)) == "false", "the box to be free", 10)
for player in (first, second):
    stage(player, "1")
    turn_in(lab, player, ids[player])
    require(player.lua(HAS) == "0" and not begun(player), "the end of the task has left something")
print("a forgotten thing waits", flush=True)

# One of a squad takes the task, the other one brings the thing
lab.gather(squad=True)
box = take(lab, ids[first])
wait_for(lambda: second.lua(MARK.format(box)) == "true", "the mark of the other one", 10)
require(collect(second, box) == 1, "nothing for the squad")
for player in (first, second):
    stage(player, "1")
turn_in(lab, first, ids[first])
wait_for(lambda: second.lua(HAS) == "0", "the thing to be handed in", 15)
wait_for(lambda: second.lua(STAGE) in ("nil", "255"), "the task to end for the mate", 15)
again(lab, second, ids[second])
print("a mate brings it", flush=True)

# They part. The task and its stash stay with the first one, who has let it lie for a month
box = take(lab, ids[first])
stage(second, "0")
require(begun(first) and begun(second), "the squad does not know that it has begun")
lab.gather()
wait_for(lambda: second.lua(STAGE) == "nil", "the task to leave the other one", 15)
require(first.lua(STAGE) == "0" and begun(first), "whoever took the task has lost it")
require(not begun(second), "the other one is never offered the task again")
lab.lua(AGE.format(box, 30))
wait_for(lambda: second.lua(MARK.format(box)) == "false", "the mark of the former mate to go", 10)
require(first.lua(MARK.format(box)) == "true", "the mark has gone for whoever has the task")
require(lab.lua(CACHE.format(box)) == "false", "the box is taken for ever")
require(look_into(lab, walks[second], box) == 0, "the former mate gets what the task needs")
close(second)
other = take(lab, ids[second])
require(collect(second, other) == 1 and second.lua(HAS) == "1", "nothing for the task taken anew")
stage(second, "1")
require(first.lua(STAGE) == "0", "the thing of a former mate counts")
require(collect(first, box) == 1 and first.lua(HAS) == "1", "the old stash has gone")
for player in (first, second):
    stage(player, "1")
    turn_in(lab, player, ids[player])
print("they part, and both finish", flush=True)
for player in (first, second):
    protect(player, False)
leave(walks.values())

"""Stashes for the checks: whose they are, and opening and emptying one through its window."""
import time

from market import close, window
from run_travel import require, wait_for

MARK = "level.map_has_object_spot({0}, 'treasure') + level.map_has_object_spot({0}, 'treasure_searched') > 0"
# After long evenings another squad may wait for its own stash in the same box
MARKED = "(function() local all = {} for id = 1, 65534 do if %s then all[#all + 1] = id end end return table.concat(all, ' ') end)()" % MARK.format("id")
CACHE = "tostring(treasure_manager.caches[{0}])"
INSIDE = "(function() local n = 0 level.object_by_id({0}):iterate_inventory_box(function() n = n + 1 end) return n end)()"
# Releases what lies in the box and is in nobody's share. -> how many. No player may be near the box yet
CLEAN = """(function()
    local theirs, n = {{}}, 0
    for _, share in ipairs(alife_storage_manager.get_state().s3_stashes[{0}] or {{}}) do
        for id in pairs(share.items or {{}}) do theirs[id] = true end
    end
    for id = 1, 65534 do
        local one = alife_object(id)
        if one and one.parent_id == {0} and not theirs[id] then alife_release(one) n = n + 1 end
    end
    return n
end)()"""
PLACE = "(function() local p = alife_object({0}).position return p.x .. ' ' .. p.y .. ' ' .. p.z end)()"
# A box that has got something for a player since SEEN
LEARNED = """(function()
    for id, shares in pairs(alife_storage_manager.get_state().s3_stashes or {{}}) do
        for _, one in ipairs(shares) do
            if one.who['{0}'] and not one.qa_seen then return id end
        end
    end
    return 0
end)()"""
SEEN = """do
    for _, shares in pairs(alife_storage_manager.get_state().s3_stashes or {}) do
        for _, one in ipairs(shares) do one.qa_seen = true end
    end
end"""
# A task may choose the box where the reward of the last one still waits. That is right, and spoils the count too
ALONE = """do
    local all, left = alife_storage_manager.get_state().s3_stashes, {{}}
    for _, one in ipairs(all[{0}]) do
        if one.task or not one.qa_seen then left[#left + 1] = one end
    end
    if #left < #all[{0}] then all[{0}], treasure_manager.caches[{0}] = left, left[#left].things end
end"""

# A task to bring something out of a stash
TASK, KIND = "esc_2_12_stalker_nimble_task_2", 3
ITEM = f"drx_sl_quest_item_{KIND}"
STAGE = f"(function() local one = task_manager.get_task_manager().task_info['{TASK}'] return one and one.stage end)()"
SHARES = "(function() local n = 0 for _ in ipairs(alife_storage_manager.get_state().s3_stashes[{0}] or {{}}) do n = n + 1 end return n end)()"
HAS = "(function() local n = 0 db.actor:iterate_inventory(function(_, one) if one:section() == '%s' then n = n + 1 end end) return n end)()" % ITEM
AGE = "do for _, one in ipairs(alife_storage_manager.get_state().s3_stashes[{0}]) do one.at = one.at - {1} * 24 * 3600 end s3_loot_host.clear_old() end"
TAKE = """s3_player_host.within('{0}', function()
    xr_effects.drx_sl_create_quest_stash(nil, nil, {{ '{1}', '{2}' }})
    task_manager.get_task_manager():give_task('{1}', get_story_se_object('esc_2_12_stalker_wolf').id)
end)"""

MOVED = """s3_player_host.within('{0}', function()
    local one = task_manager.get_task_manager().task_info['%s']
    if one and one.forced_status then
        one.current_target, one.check_time = nil, nil
        one:check_task(task_manager.get_task_manager())
    end
end)""" % TASK


def identity(lab, nick):
    return lab.lua(f"""(function() for i = 1, XrrPlayers():GetPeerCount() do
        if XrrPlayers():GetPeerNicknameAt(i) == '{nick}' then return XrrPlayers():GetPeerNetidAt(i) end end end)()""")


def gets(lab, player_id, how):
    """-> the box that holds something new for the player after how(), whatever earlier checks have left.
    What they have left in this box is for everybody and would spoil the count, so it goes."""
    def new():
        box = lab.lua(LEARNED.format(player_id))
        return box != "0" and box
    lab.lua(SEEN)
    how()
    box = wait_for(new, "a stash", 20)
    lab.lua(ALONE.format(box))
    wait_for(lambda: lab.lua(CLEAN.format(box)) == "0", "the box to be clean", 10)
    return box


def take(lab, player_id):
    """The task, as in a talk: it is described, and then taken. -> its box"""
    return gets(lab, player_id, lambda: lab.lua(TAKE.format(player_id, TASK, KIND)))


def turn_in(lab, player, player_id):
    """What the talk with the giver asks of the server. The giver has the task again after hours, here at once."""
    ended = lambda: player.lua(STAGE) in ("nil", "255")
    lab.lua(f"s3_player_host.within('{player_id}', OnForcedTaskState, '{player_id}', '{TASK}', 2)")
    # Its next look finds that the goal has moved. The clients have ended the task and must not have it again.
    lab.lua(MOVED.format(player_id))
    wait_for(ended, "the task to end", 15)
    # The clients hear of it at once, while the server still fetches the thing from whoever has it.
    wait_for(lambda: lab.lua(f"s3_player_host.within('{player_id}', function() return {STAGE} end)") in ("nil", "255"),
             "the server to take the thing", 15)
    time.sleep(1)
    require(ended(), "an ended task has come back")
    again(lab, player, player_id)


def again(lab, player, player_id):
    forget = f"task_manager.get_task_manager().task_info['{TASK}'] = nil"
    lab.lua(f"s3_player_host.within('{player_id}', function() {forget} end)")
    player.lua(f"(function() {forget} end)()")


def clean_up(lab, player, player_id):
    """Forgets the task and its things, which a check that has failed leaves with the player."""
    again(lab, player, player_id)
    while player.lua(HAS) != "0":
        player.lua(f"alife_release(db.actor:object('{ITEM}'))")
        time.sleep(1)


def look_into(lab, walk, box):
    """-> what the server has in the box once this player has opened it"""
    player = walk.client
    place = lab.lua(PLACE.format(box))
    print(f"{player.role} opens {box} at {place}", flush=True)
    walk.move(*place.split())
    # A walker comes near a box long before opening it. After a jump the server needs a moment to have it too.
    for game in (player, lab):
        wait_for(lambda: game.lua(f"level.object_by_id({box}) ~= nil") == "true", "the box", 20)
    player.lua(f"level.object_by_id({box}):use(db.actor)")
    window(player, "loot")
    time.sleep(3)
    return int(lab.lua(INSIDE.format(box)))


def empty(lab, player, box):
    player.lua("ui_inventory.GUI:LMode_TakeAll()")
    wait_for(lambda: lab.lua(INSIDE.format(box)) == "0", "the box to be empty", 10)
    close(player)
    wait_for(lambda: lab.lua(CACHE.format(box)) == "false", "the box to be free again", 10)
    wait_for(lambda: player.lua(MARK.format(box)) == "false", "the mark to go", 10)


def leave(walks):
    """Back to the village. A stash may lie where nobody can walk, and the next check creates people around the players."""
    for walk in walks:
        walk.move(-221, -19.9, -168.2)
    time.sleep(2)  # for the server to see it

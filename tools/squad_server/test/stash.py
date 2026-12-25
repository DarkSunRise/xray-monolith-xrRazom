"""Stashes for the checks: whose they are, and opening and emptying one through its window."""
import time

from market import close, window
from run_travel import wait_for

MARK = "level.map_has_object_spot({0}, 'treasure') + level.map_has_object_spot({0}, 'treasure_searched') > 0"
CACHE = "tostring(treasure_manager.caches[{0}])"
INSIDE = "(function() local n = 0 level.object_by_id({0}):iterate_inventory_box(function() n = n + 1 end) return n end)()"
PLACE = "(function() local p = alife_object({0}).position return p.x .. ' ' .. p.y .. ' ' .. p.z end)()"
# A box that holds something for a player, other than these
LEARNED = """(function()
    for id, shares in pairs(alife_storage_manager.get_state().s3_stashes or {{}}) do
        for _, one in ipairs(shares) do
            if one.who['{0}'] and not (' {1} '):find(' ' .. id .. ' ', 1, true) then return id end
        end
    end
    return 0
end)()"""


def identity(lab, nick):
    return lab.lua(f"""(function() for i = 1, XrrPlayers():GetPeerCount() do
        if XrrPlayers():GetPeerNicknameAt(i) == '{nick}' then return XrrPlayers():GetPeerNetidAt(i) end end end)()""")


def gets(lab, player_id, how):
    """-> the box that holds something new for the player after how(), whatever earlier checks have left"""
    known = []

    def new():
        box = lab.lua(LEARNED.format(player_id, " ".join(known)))
        return box != "0" and box
    while box := new():
        known.append(box)
    how()
    return wait_for(new, "a stash", 20)


def look_into(lab, walk, box):
    """-> what the server has in the box once this player has opened it"""
    player = walk.client
    walk.move(*lab.lua(PLACE.format(box)).split())
    wait_for(lambda: player.lua(f"level.object_by_id({box}) ~= nil") == "true", "the box", 20)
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

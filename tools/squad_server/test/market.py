"""One real trade, shared by daily and the crowd. Both inventories have to agree."""
import time

from run_travel import require, wait_for

TRADER = "esc_m_trader"
MODE = "(function() local gui = ui_inventory.GUI return gui and gui:IsShown() and gui.mode or 'none' end)()"
# Puts one bandage from a list of the trade window next to the price.
OFFER = """(function()
    local gui = ui_inventory.GUI
    for id, cell in pairs(gui.CC.{0}.indx_id) do
        local one = level.object_by_id(id)
        if one and one:section() == 'bandage' and gui.CC.{0}:GetCell_ID(id) then
            gui:On_CC_Mouse1_DB('{0}', cell)
            return id
        end
    end
    return 0
end)()"""


def window(client, mode):
    wait_for(lambda: client.lua(MODE) == mode, f"the window: {mode}", 15)
    time.sleep(1)  # it fills its lists in the next frames


def close(client):
    client.lua("ui_inventory.GUI:Close()")


def avatar(lab, nick):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{nick}' then return p:GetPeerLocalIdAt(i) end end end)()")


def trade(lab, first, walk, me):
    def bandages(count):
        """The window moves any one of a stack."""
        mine = "(function() local n = 0 %s:iterate_inventory(function(_, i) if i:section() == 'bandage' then n = n + 1 end end, db.actor) return n end)()"
        places = (first, mine % "db.actor"), (lab, mine % f"level.object_by_id({me[1]})")
        if count is None:
            return int(first.lua(places[0][1]))
        wait_for(lambda: all(int(where.lua(ask)) == count for where, ask in places), f"{count} bandages", 10)

    def money():
        return int(first.lua("db.actor:money()"))

    walk.talk(TRADER)
    first.lua(f"do rawset(_G, 's3_trader', get_story_object('{TRADER}') or s3_partner) db.actor:run_talk_dialog(s3_trader, false) end")
    wait_for(lambda: first.lua("db.actor:is_talking()") == "true", "the talk window", 10)
    first.lua("s3_trader:start_trade(db.actor)")
    window(first, "trade")
    cash, had = money(), bandages(None)
    require(first.lua(OFFER.format("npc_trade_bag")) != "0", "the trader has no bandage")
    first.lua("ui_inventory.GUI:TMode_Buy()")
    bandages(had + 1)
    require(money() < cash, "it was free")
    cash = money()
    require(first.lua(OFFER.format("actor_trade_bag")) != "0", "no bandage to sell")
    first.lua("ui_inventory.GUI:TMode_Sell()")
    bandages(had)
    require(money() > cash, "nothing was paid")
    close(first)
    first.lua("db.actor:stop_talk()")

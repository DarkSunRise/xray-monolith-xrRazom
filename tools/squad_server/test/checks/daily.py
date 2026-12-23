"""What everybody does on the first evening: buys and sells, loots, eats, hides things in a stash,
has a gun repaired, fights and is lifted by a mate. All through the windows of the game."""
TRADER = "esc_m_trader"
OWNER = "(function() local one = level.object_by_id({0}) local parent = one and one:parent() return parent and parent:id() or 65535 end)()"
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
STASH = """(function()
    for id = 1, 65534 do
        local one = level.object_by_id(id)
        if one and one:section() == 'inv_backpack' and level.map_has_object_spot(id, 'treasure') ~= 0 then return id end
    end
    return 0
end)()"""


def window(client, mode):
    wait_for(lambda: client.lua(MODE) == mode, f"the window: {mode}", 15)
    time.sleep(1)  # it fills its lists in the next frames


def close(client):
    client.lua("ui_inventory.GUI:Close()")


def bandages(count):
    """The window moves any one of a stack."""
    mine = "(function() local n = 0 %s:iterate_inventory(function(_, i) if i:section() == 'bandage' then n = n + 1 end end, db.actor) return n end)()"
    places = (first, mine % "db.actor"), (lab, mine % f"level.object_by_id({me[1]})")
    if count is None:
        return int(first.lua(places[0][1]))
    wait_for(lambda: all(int(where.lua(ask)) == count for where, ask in places), f"{count} bandages", 10)


def owned(item, by, says):
    """Both the client and the server have to know whose it is now."""
    wait_for(lambda: first.lua(OWNER.format(item)) == by[0] and lab.lua(OWNER.format(item)) == by[1], says, 10)


def money():
    return int(first.lua("db.actor:money()"))


def avatar(nick):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{nick}' then return p:GetPeerLocalIdAt(i) end end end)()")


lab.gather()
walk, mate = Walk(lab, first), Walk(lab, second)
walk.visit(CORDON, -221.0, -19.9, -168.2)
me = "0", avatar(TRAVELLER)
first.lua("db.actor:give_money(5000)")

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
print("traded", flush=True)

walk.visit(CORDON, -221.0, -19.9, -168.2)
place = first.do("observe")
body = lab.lua(f"""(function()
    local place = vector():set({place['x']}, {place['y']}, {place['z']})
    return alife():create('sim_default_bandit_2', place, level.vertex_id(place), db.actor:game_vertex_id()).id
end)()""")
wait_for(lambda: first.lua(f"level.object_by_id({body}) ~= nil") == "true", "somebody", 20)
lab.lua(f"level.object_by_id({body}):kill(level.object_by_id({body}))")
time.sleep(4)
things = "(function() local n = 0 level.object_by_id(%s):iterate_inventory(function() n = n + 1 end, db.actor) return n end)()" % body
had = int(first.lua(things))
require(had > 0, "nothing on the body")
walk.move(*lab.lua(f"(function() local p = level.object_by_id({body}):position() return p.x .. ' ' .. p.y .. ' ' .. p.z end)()").split())
first.lua(f"level.object_by_id({body}):use(db.actor)")
window(first, "loot")
first.lua("ui_inventory.GUI:LMode_TakeAll()")
wait_for(lambda: first.lua(things) == lab.lua(things) == "0", "the body to be empty", 10)
close(first)
print("looted", had, flush=True)

walk.visit(CORDON, -221.0, -19.9, -168.2)
mate.visit(CORDON, -220.0, -19.9, -168.2)
walk.give("equ_military_pack")
first.lua("item_backpack.func_stash(db.actor:object('equ_military_pack'))")
time.sleep(1)
first.lua("item_backpack.GUI:OnAccept()")
stash = wait_for(lambda: (lambda one: one != "0" and one)(first.lua(STASH)), "the stash on the map", 15)
require(second.lua(f"level.map_has_object_spot({stash}, 'treasure')") == "0", "a stranger sees the stash on the map")
first.lua(f"level.object_by_id({stash}):use(db.actor)")
window(first, "loot")
walk.give("conserva")
hidden = first.lua("db.actor:object('conserva'):id()")
first.lua(f"ui_inventory.GUI:Action_Move(level.object_by_id({hidden}), 'actor_bag')")
owned(hidden, (stash, stash), "the tin in the stash")
first.lua("ui_inventory.GUI:LMode_TakeAll()")
owned(hidden, me, "the tin back")
close(first)
print("hidden and found", flush=True)

first.lua("db.actor:eat(db.actor:object('conserva'))")
wait_for(lambda: lab.lua(f"alife():object({hidden}) == nil") == "true", "the tin to be eaten", 15)

gun = first.lua("(function() local gun = db.actor:item_in_slot(2) gun:set_condition(0.6) return gun:id() end)()")
WEAR = f"level.object_by_id({gun}):condition()"
wait_for(lambda: float(lab.lua(WEAR)) < 0.61, "the server to see the wear", 10)
walk.go("army_south_mechan_mlr")
cash = money()
wait_for(lambda: first.lua("get_story_object('army_south_mechan_mlr') ~= nil") == "true", "the mechanic", 20)
first.lua("ui_inventory.start('repair', get_story_object('army_south_mechan_mlr'))")
window(first, "repair")
first.lua(f"do ui_inventory.GUI.upgr.id = {gun} ui_inventory.GUI:RMode_RepairYes() end")
wait_for(lambda: float(first.lua(WEAR)) > 0.99 and float(lab.lua(WEAR)) > 0.99, "the gun to be repaired", 10)
require(money() < cash, "the repair was free")
close(first)
print("repaired", flush=True)

walk.visit(CORDON, -221.0, -19.9, -168.2)
mate.visit(CORDON, -219.8, -19.9, -168.2)
mate.give("medkit")
protect(first, False)
first.lua("db.actor:set_health_ex(0.08)")
DOWN = "XrrPlayers():IsLocalWounded()"
wait_for(lambda: first.lua(DOWN) == "true", "the player to fall", 10)
AIM = """(function()
    local players = XrrPlayers()
    for i = 1, players:GetPeerCount() do
        if players:GetPeerNicknameAt(i) == '%s' then
            local at = level.object_by_id(players:GetPeerLocalIdAt(i)):position()
            local to = vector():sub(vector():set(at.x, at.y + %s, at.z), device().cam_pos)
            db.actor:set_actor_direction(-to:getH(), -to:getP())
        end
    end
end)()"""
for height in (0.5, 0.3, 0.4, 0.15, 0.6):
    second.lua(AIM % (TRAVELLER, height))
    time.sleep(0.4)
    if second.lua("level.get_target_obj() ~= nil and XrrPlayers():RescueKeyDown()") == "true":
        break
else:
    require(False, "the mate cannot reach the fallen player")
wait_for(lambda: first.lua(DOWN) == "false", "the mate's help", 6)
second.lua("XrrPlayers():RescueKeyUp()")
protect(first)
print("lifted", flush=True)

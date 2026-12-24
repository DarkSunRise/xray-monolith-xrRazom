"""Bandages, medkits and stimulants mend limbs for good, painkillers for a while. A mechanic mends suits
and helmets with all their parts, for money, and the server knows it. Each player may want it as in
GAMMA, and the server may decide for everybody."""
from market import close, window

MECHANIC = "army_south_mechan_mlr"
walk = Walk(lab, first)
LEG = "zzz_player_injuries.health.leftleg .. ' ' .. zzz_player_injuries.timedhp.leftleg"
PARTS = """(function()
    local least, n = 100, 0
    for part, left in pairs(item_parts.get_parts_con(level.object_by_id({0}), nil, true) or {{}}) do
        if type(left) == 'number' and IsItem('part', part) then least, n = math.min(least, left), n + 1 end
    end
    return n .. ' ' .. least
end)()"""


def choose(value):
    """What the player ticks in the menu. A choice that the server has made is not theirs to change."""
    for name in "healing", "armour_repair":
        wait_for(lambda: int(first.lua(f"XrrMcm():OverlayTag('s3_rules/{name}/on')")) < 0, "the choice to be the player's", 10)
        first.lua(f"axr_main.config:w_value('mcm', 's3_rules/{name}/on', {value})")
    first.lua("axr_main.config:save()")
    time.sleep(1.5)


def leg():
    return [int(float(number)) for number in first.lua(LEG).split()]


def heal(section):
    """-> the leg and how much of it is borrowed: after the medicine, and after the next minute has passed"""
    first.lua("do for part in pairs(zzz_player_injuries.health) do zzz_player_injuries.health[part] = 1 "
              "zzz_player_injuries.timedhp[part] = 0 end end")
    walk.give(section)
    first.lua(f"db.actor:eat(db.actor:object('{section}'))")
    wait_for(lambda: leg()[0] > 1, f"{section} to help", 15)
    at_once = leg()
    first.lua("do zzz_player_injuries.medkits.lastregen = -1000000 end")
    time.sleep(1)
    print(section, at_once, leg(), flush=True)
    return at_once, leg()


lab.gather()
choose("true")
protect(first)
walk.visit(CORDON, -221.0, -19.9, -168.2)
for section in "bandage", "medkit", "stimpack":
    at_once, later = heal(section)
    require(at_once[1] == 0 and later == at_once, f"{section} heals only for a while")
at_once, later = heal("analgetic")
require(at_once[1] > 0 and later[0] == at_once[0] - 1, "a painkiller heals for good")

walk.go(MECHANIC)
wait_for(lambda: first.lua(f"get_story_object('{MECHANIC}') ~= nil") == "true", "the mechanic", 20)
first.lua("db.actor:give_money(100000)")
for section in "novice_outfit", "helm_respirator":
    walk.give(section)
    item = first.lua(f"db.actor:object('{section}'):id()")
    first.lua(f"""(function()
        local one = level.object_by_id({item})
        one:set_condition(0.5)
        local parts = item_parts.get_parts_con(one) or {{}}
        for part in pairs(parts) do if IsItem('part', part) then parts[part] = 40 end end
        item_parts.set_parts_con({item}, parts)
    end)()""")
    worn = f"level.object_by_id({item}):condition()"
    wait_for(lambda: float(lab.lua(worn)) < 0.51, "the server to see the wear", 10)
    cash = int(first.lua("db.actor:money()"))
    first.lua(f"ui_inventory.start('repair', get_story_object('{MECHANIC}'))")
    window(first, "repair")
    first.lua(f"ui_inventory.GUI:RMode_InitItem(level.object_by_id({item}), 'actor_bag', 1)")
    require(first.lua("ui_inventory.GUI.npc_up_repair:IsEnabled()") == "true", f"the mechanic refuses {section}")
    first.lua("ui_inventory.GUI:RMode_RepairYes()")
    wait_for(lambda: float(first.lua(worn)) > 0.99 and float(lab.lua(worn)) > 0.99, f"{section} to be mended", 10)
    for side in first, lab:
        wait_for(lambda: float(side.lua(PARTS.format(item)).split()[1]) >= 99, f"the parts of {section}", 10)
    paid = cash - int(first.lua("db.actor:money()"))
    require(paid > 0, "the repair was free")
    print(section, "parts", first.lua(PARTS.format(item)), "price", paid, "of", first.lua(f"ini_sys:r_u32('{section}', 'cost')"), flush=True)
    close(first)

MENDS = "inventory_upgrades.can_repair_item('novice_outfit')"
RULE = "s3_rules_mcm.own('{0}')"
choose("false")
require(first.lua(MENDS) == "false", "the mechanic does not ask the player")
require(second.lua(RULE.format("armour_repair")) == "true", "one player has decided for another")
require(heal("medkit")[0][1] > 0, "the medkit does not ask the player")
for name in "healing", "armour_repair":
    lab.lua(f"s3_rules_mcm.decide('{name}', true)")
    wait_for(lambda: first.lua(RULE.format(name)) == "true", "the word of the server", 10)
time.sleep(1.5)
require(first.lua(MENDS) == "true" and heal("medkit")[0][1] == 0, "the server has decided for nothing")
lab.lua("s3_rules_mcm.decide('armour_repair', false)")
wait_for(lambda: second.lua(RULE.format("armour_repair")) == first.lua(MENDS) == "false", "the server to forbid it", 10)
for name in "healing", "armour_repair":
    lab.lua(f"s3_rules_mcm.decide('{name}', 'player')")
choose("true")
require(first.lua(MENDS) == "true", "the choice of the player is not theirs again")
print("rules", flush=True)
require(first.lua("inventory_upgrades.can_repair_item('bandage')") == "false", "the mechanic mends anything")
protect(first, False)

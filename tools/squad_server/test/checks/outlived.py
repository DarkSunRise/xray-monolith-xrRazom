"""A map fell asleep in the middle of an emission and wakes hours later. That emission is long over, the clock of the world comes
at once, and nobody pays for those hours with an open wound."""
CLOCK = """(function()
    local surge = surge_manager.get_surge_manager()
    local Y, M, D, h, m = game.get_game_time():get(0, 0, 0, 0, 0, 0, 0)
    return string.format('%d %s', ((M * 31 + D) * 24 + h) * 60 + m, tostring(surge.started))
end)()"""
WOUND = """do
    local ask = _G.CActor__BeforeHitCallback  -- the clients of a check keep their players from harm there
    _G.CActor__BeforeHitCallback = function() _G.CActor__BeforeHitCallback = ask return true end
    local blow = hit()
    blow.type, blow.power, blow.impulse, blow.direction, blow.draftsman = hit.fire_wound, 0.05, 1, vector():set(0, 0, 1), db.actor
    blow:bone('bip01_spine')
    db.actor:hit(blow)
    qa_lowest = 1
    RegisterScriptCallback('actor_on_update', function() qa_lowest = math.min(qa_lowest, db.actor.health) end)
end"""
START = "do local surge = surge_manager.get_surge_manager(); surge._state_loaded, surge.first_update = true, true; surge:start(true) end"


def clock(level):
    minutes, emission = lab.lua(CLOCK, level).split()
    return int(minutes), emission == "true"


lab.gather()
second.send("guide", "l02_garbage", -152.6, 2.3, -297.3)
require(second.result()["map"] == "l02_garbage", "the guide led elsewhere")
lab.lua(START, "l01_escape")
require(clock("l01_escape")[1], "no emission")
before, _ = clock("l02_garbage")
first.lua(WOUND)
wait_for(lambda: float(first.lua("db.actor.bleeding")) > 0, "a wound", 10)
lab.lua("level.change_game_time(0, 3, 0)", "l02_garbage")
wait_for(lambda: clock("l01_escape")[0] >= before + 175, "the clock of the world", 90, 1)
require(not clock("l01_escape")[1], "the emission goes on")
time.sleep(3)
health = float(first.lua("qa_lowest"))  # who dies comes back healthy
require(health > 0.6, f"three hours of bleeding in one moment, health {health}")
first.lua("do db.actor.bleeding = 1 end")
print("the emission is over, the clock is right, health", health, flush=True)

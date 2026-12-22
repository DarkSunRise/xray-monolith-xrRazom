"""What a task creates on another map appears there, once, also when that map sleeps or is down."""
SQUAD, PLACE = "esc_5_12_boars_training_squad", "gar_smart_terrain_6_6"


def create():
    lab.lua(f"xr_effects.create_squad(db.actor, db.actor, {{'{SQUAD}', '{PLACE}'}})")


def count(level):
    return int(lab.lua(f"""(function()
        local n = 0
        for i = 1, 65534 do
            local one = alife():object(i)
            if one and one:section_name() == '{SQUAD}' then n = n + 1 end
        end
        return n
    end)()""", level))


lab.gather()
require(count(CORDON) == 0, "needs a new world")
create()
first.send("cross", GARBAGE)
require(first.result()["map"] == GARBAGE, "wrong map")
wait_for(lambda: count(GARBAGE) == 1, "the squad of a task on Garbage", 30)
require(count(CORDON) == 0, "it is on Cordon as well")
since = len(lab.lines())
lab.said(GARBAGE + " saved", since)
create()
wait_for(lambda: count(GARBAGE) == 2, "a second one", 30)
first.send("outage")
lab.server(GARBAGE).kill()
create()  # nobody is there to hear it
require(first.result()["map"] == GARBAGE, "came back elsewhere")
wait_for(lambda: count(GARBAGE) == 3, "all three after a crash", 60)
time.sleep(5)
require(count(GARBAGE) == 3, "created again")

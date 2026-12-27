"""A player whom the game has just put somewhere is not hurt by what throws them there.

Two who are put into one place at once are pushed apart at 30 m/s, which used to take up to 60% of
the health. It happens once in twenty times, so here the same two seconds are asked for with a drop.
"""
from walk import protect

OPEN = -207.7, -15.8, -198.2  # nothing above it
HEALTH = "db.actor.health"

lab.gather()
walk = Walk(lab, first)
walk.move(*OPEN)
protect(first, False)
time.sleep(3)
first.lua("db.actor:set_health_ex(1)")
first.lua("db.actor:set_actor_position(vector():set(%s, %s, %s))" % (OPEN[0], OPEN[1] + 10, OPEN[2]))
wait_for(lambda: abs(float(first.lua("db.actor:position().y")) - OPEN[1]) < .5, "the landing", 20)
time.sleep(1)
health = float(first.lua(HEALTH))
require(health > .97, f"hurt by the way it was put down: {health:.2f}")
print("Put down from 10 m, health", health, flush=True)

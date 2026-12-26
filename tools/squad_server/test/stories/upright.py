"""Somebody comes to life on each upright node of the navigation mesh. Such a node has no height above a point, and the
engine read one that nobody had written: the map fell together with the client beside it (X58 in upstream-divergence.md).

ChNPP North has eight of them and the outskirts of Pripyat two (98423, 177203), no other map has any. Needs a world with
the map l12_stancia_2."""
LEVEL, GATE = "l12_stancia_2", (845.0, -0.1, 442.4)
NODES = 134713, 215367, 246691, 285383, 385942, 420249, 534542, 774626
COME = """(function()
    return alife():create('sim_default_bandit_2', level.vertex_position({0}), {0}, db.actor:game_vertex_id()).id
end)()"""
STANDS = """(function()
    local one = level.object_by_id({})
    local at = one and one:position()
    return at and string.format('%.1f %.1f %.1f', at.x, at.y, at.z) or 'nowhere'
end)()"""


def stands(game, node):
    ask = lambda: game(STANDS.format(one))
    wait_for(lambda: ask() != "nowhere", f"the one on node {node}", 20)
    place = ask()
    require("n" not in place, f"node {node}: {place}")  # nan, inf
    return place


if first.do("observe")["map"] != LEVEL:
    first.send("guide", LEVEL, *GATE)
    require(first.result()["map"] == LEVEL, "the guide led elsewhere")
protect(first)
for node in NODES:
    first.lua(f"db.actor:set_actor_position(level.vertex_position({node}))")
    time.sleep(1)
    one = lab.lua(COME.format(node), LEVEL)
    print("node", node, "map", stands(lambda text: lab.lua(text, LEVEL), node), "client", stands(first.lua, node), flush=True)
    lab.lua(f"alife():release(alife_object({one}), true)", LEVEL)

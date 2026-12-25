"""The papers of a laboratory lie there for each squad, though the map holds them once."""
BELOW, PAPER = "l03u_agr_underground", "main_story_1_quest_case"
PLACE = 45.37, 2.52, 80.73
LIE = """(function() local n = 0 level.iterate_nearest(vector():set(45.37, 2.52, 80.73), 8, function(one)
    if one:section() == '%s' and not one:parent() then n = n + 1 end end) return n end)()""" % PAPER

lab.gather()
walks = [Walk(lab, client) for client in (first, second)]
for client in (first, second):
    client.send("guide", BELOW, *PLACE)
for client in (first, second):
    require(client.result()["map"] == BELOW, "wrong map")
for walk in walks:
    wait_for(lambda: int(lab.lua(LIE, BELOW)) == 1, "the papers in their place", 20)
    walk.pick_up(PAPER)
time.sleep(6)
require(int(lab.lua(LIE, BELOW)) == 0, "a third copy, though both squads have theirs")
print("both have the papers", flush=True)
first.lua(f"alife_release(db.actor:object('{PAPER}'))")
time.sleep(6)
require(int(lab.lua(LIE, BELOW)) == 0, "another copy for whoever has had one and is not asked for it")
second.lua(f"alife_release(db.actor:object('{PAPER}'))")
for client in (first, second):
    client.send("guide", CORDON, -221.0, -19.9, -168.2)
for client in (first, second):
    require(client.result()["map"] == CORDON, "wrong map")
    protect(client, False)

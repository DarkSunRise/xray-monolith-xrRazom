"""Two strangers in every private dungeon: a copy for each, all rooms, the papers, out by the real exit and in again
by the real entrance. Nobody fights: this shows that the copies of each dungeon open, live and keep.

Needs the world of all maps with the whole list of travel/world.json under "private", and new characters. The checks
of checks.py want some of these dungeons shared, so give world.json back its own list afterwards."""
import re

# Where one comes in, the native exit and what lies behind it, the road there, and the papers with their place.
DUNGEONS = {
    "l03u_agr_underground": ((81.0, -20.4, -182.0), (83.4, -20.4, -186.7), "l03_agroprom", "agr agr_u",
                             ("main_story_1_quest_case", 45.37, 2.52, 80.73)),
    "l04u_labx18": ((-3.9, 9.4, -7.3), (-2.1, 10.6, -13.9), "l04_darkvalley", "val x18",
                    ("main_story_2_lab_x18_documents", 21.22, -5.64, -18.31)),
    "l08u_brainlab": ((146.5, 36.7, -13.3), (151.1, 39.9, -14.9), "l08_yantar", "yan x16", None),
    "l10u_bunker": ((0.1, -7.4, -82.6), (-0.2, -7.5, -88.2), "l10_radar", "rad x19",
                    ("main_story_4_lab_x10_documents", 8.23, -19.45, 24.21)),
    "labx8": ((-78.0, -7.9, 100.5), (-78.1, 23.8, 100.7), "pripyat", "out x8",
              ("main_story_5_lab_x8_documents", -58.76, -16.65, 100.17)),
    "jupiter_underground": ((80.5, 4.0, -222.6), (-47.4, -2.2, 454.4), "jupiter", "jup jup_u",
                            ("main_story_6_jup_ug_documents", 36.60, 12.13, 1.69)),
    "l12u_sarcofag": ((26.1, 54.1, -30.6), (-25.8, 0.2, 43.8), "l12_stancia", "aes1 sar", None),
    "l12u_control_monolith": ((36.4, -35.0, 19.2), (36.6, -30.7, 27.2), "l12_stancia_2", "aes2 s_lab",
                              ("main_story_7_mon_con_documents", -11.07, -31.60, 23.87)),
    "l13u_warlab": ((5.7, 5.0, 10.7), (5.2, 11.1, 21.5), "l13_generators", "gen w_lab", None),
}
ONLY = globals().get("ONLY") or list(DUNGEONS)
ROOMS = 16
CENSUS = """(function()
    local living, things, graph = 0, 0, game_graph()
    for id = 1, 65534 do
        local one = alife_object(id)
        if one and one.parent_id == 65535 and alife():level_name(graph:vertex(one.m_game_vertex_id):level_id()) == level.name() then
            local class = one:clsid()
            if IsMonster(nil, class) or IsStalker(nil, class) then
                if one:alive() and one:section_name() ~= 'actor' then living = living + 1 end
            else
                things = things + 1
            end
        end
    end
    return living .. ' ' .. things .. ' ' .. XrrPlayers():GetPeerCount()
end)()"""
# Points of the A-Life graph all over the level, each as far as possible from those before it, and no exit near.
SPREAD = """(function()
    local graph, all, doors, chosen, i = game_graph(), {{}}, {{}}, {{}}, 0
    for id = 1, 65534 do
        local one = alife_object(id)
        if one and one:section_name() == 'level_changer' then doors[#doors + 1] = one end
    end
    while graph:valid_vertex_id(i) do
        local vertex = graph:vertex(i)
        if alife():level_name(vertex:level_id()) == level.name() then
            local place, near = vertex:level_point(), false
            for _, door in ipairs(doors) do
                near = near or alife():level_name(graph:vertex(door.m_game_vertex_id):level_id()) == level.name()
                    and door.position:distance_to(place) < 12
            end
            if not near then all[#all + 1] = {{ place = place, far = 1e9 }} end
        end
        i = i + 1
    end
    for _ = 1, math.min({0}, #all) do
        local best = all[1]
        for _, one in ipairs(all) do if one.far > best.far then best = one end end
        if best.far <= 0 then break end
        chosen[#chosen + 1] = string.format('%.2f,%.2f,%.2f', best.place.x, best.place.y, best.place.z)
        for _, one in ipairs(all) do one.far = math.min(one.far, one.place:distance_to(best.place)) end
        best.far = 0
    end
    return table.concat(chosen, ' ')
end)()"""
LIES = """(function() local n = 0 level.iterate_nearest(vector():set({1}, {2}, {3}), 8, function(one)
    if one:section() == '{0}' and not one:parent() then n = n + 1 end end) return n end)()"""
database = Database(lab.config["database"])


def home(client):
    return database.docker("exec", "-u", "postgres", database.name, "psql", "-XqAt", "-U", "postgres", "-c",
                           "SELECT i.location FROM s3.character c JOIN s3.instance i ON i.boot_id=c.owner_boot "
                           f"WHERE c.nickname='{client.nickname}';")


def both(level, *words):
    for client in (first, second):
        client.send(*words)
    for client in (first, second):
        require(client.result()["map"] == level, "wrong map")


def census(name):
    """The living, things that lie or stand there, players."""
    return tuple(map(int, lab.lua(CENSUS, name).split()))


def explore(level, door, exit_, surface, road, paper):
    began = time.monotonic()
    both(level, "guide", level, *door)
    homes = home(first), home(second)
    require(homes[0] != homes[1] and all(re.fullmatch(level + r"_\d+", one) for one in homes), f"strangers are in {homes}")
    seen = [census(one) for one in homes]
    print(f"{level}: {homes[0]} {seen[0]}, {homes[1]} {seen[1]}", flush=True)
    require(all(one[2] == 1 for one in seen), "somebody else is there")
    require(abs(seen[0][1] - seen[1][1]) <= seen[0][1] // 20 + 2, "one of the copies is not as it was made")

    places = first.lua(SPREAD.format(ROOMS)).split()
    require(len(places) >= 8, f"only {len(places)} rooms")
    for place in places:
        for client in (first, second):
            client.lua(f"db.actor:set_actor_position(vector():set({place}))")
        time.sleep(1.5)
        for client in (first, second):
            require(client.lua("db.actor:alive() and level.name()") == level, f"lost at {place}")
    if paper:
        for client in (first, second):
            client.lua("db.actor:set_actor_position(vector():set(%s, %s, %s))" % paper[1:])
        for one in homes:
            wait_for(lambda: lab.lua(LIES.format(*paper), one) == "1", f"the papers in {one}", 20)
        copy_walk = Walk(lab, first)
        copy_walk.level = lambda: homes[0]
        copy_walk.pick_up(paper[0])
        time.sleep(3)
        require(lab.lua(LIES.format(*paper), homes[1]) == "1", "a stranger took the papers of both")
        first.lua(f"alife_release(db.actor:object('{paper[0]}'))")
    print(f"  {len(places)} rooms{', the papers' if paper else ''}, {time.monotonic() - began:.0f} s", flush=True)

    both(surface, "step", *exit_)
    for client in (first, second):
        client.do("road", *road.split())
    for client in (first, second):  # one after the other: two bodies in one door push each other out of it
        client.send("cross", level)
        require(client.result()["map"] == level, "wrong map")
    require((home(first), home(second)) == homes, f"the way back leads to {home(first)} and {home(second)}")
    print(f"  out to {surface} and back, {[census(one) for one in homes]}, {time.monotonic() - began:.0f} s", flush=True)


lab.gather()
for client in (first, second):
    protect(client)
# The copies of an earlier run are not a day old yet, and their papers are taken.
database.docker("exec", "-u", "postgres", database.name, "psql", "-XqAt", "-U", "postgres", "-c",
                "UPDATE s3.copy SET made=now()-interval '25 hours',seen=now()-interval '2 hours';")
for name in ONLY:
    explore(name, *DUNGEONS[name])
lab.gather()
for client in (first, second):
    protect(client, False)

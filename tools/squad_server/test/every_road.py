"""Every road of the surface: through each exit of each map, on foot from the middle of the exit to the next map.

  python live.py run ROOT -c "import every_road; every_road.sweep(lab)"

Two full clients share the maps. The exits of private dungeons are walked by stories/dungeons.py. A result is a line of
roads.jsonl in the world's folder. A second run does what is not there yet or was not ok.
"""
import json
import threading
import time

from run_online import CORDON
from travel.common import WaitTimeout, require
from walk import Walk

EXITS = """(function()
    local all = {}
    for name, to in pairs(s3_routes.exits()) do
        if s3_routes.zone_id(name) then
            all[#all + 1] = table.concat({ name, to, txr_routes.get_map(level.name()), txr_routes.get_map(to) }, ' ')
        end
    end
    table.sort(all)
    return table.concat(all, ',')
end)()"""
PLACES = """(function()
    local all, graph = {}, game_graph()
    for _, smart in pairs(SIMBOARD.smarts_by_names) do
        local p = smart.position
        all[#all + 1] = string.format('%s %.2f %.2f %.2f', alife():level_name(graph:vertex(smart.m_game_vertex_id):level_id()), p.x, p.y, p.z)
    end
    table.sort(all)
    return table.concat(all, ',')
end)()"""


def sweep(lab, only=()):
    path, lock, done = lab.root / "roads.jsonl", threading.Lock(), set()
    if path.exists():
        done = {(one["level"], one["exit"]) for one in map(json.loads, path.read_text("utf-8").splitlines()) if one["result"] == "ok"}
    private = set(lab.config.get("private", {}).get("maps", []))
    world = {one["level"] for one in lab.config["maps"]} - private
    places = {}
    for line in lab.lua(PLACES).split(","):
        level, *place = line.split()
        places.setdefault(level, place)
    work, bad = sorted(set(only or world) & set(places)), []

    def note(**what):
        with lock, path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(what) + "\n")
        print("##", *what.values(), flush=True)

    def run(client):
        walk = Walk(lab, client)
        while True:
            with lock:
                if not work:
                    return
                level = work.pop(0)
            walk.visit(level, *places[level])
            for name, to, here, there in [one.split() for one in client.lua(EXITS).split(",") if one]:
                if to not in world or (level, name) in done:
                    continue
                began = time.monotonic()
                try:
                    walk.visit(level, *places[level])
                    client.do("road", here, there)
                    client.send("cross", to, name)
                    came = client.result()["map"]
                    result = "ok" if came == to else "came to " + came
                except (RuntimeError, WaitTimeout) as error:
                    result = str(error)
                note(level=level, exit=name, to=to, result=result, seconds=round(time.monotonic() - began))
                if result != "ok":
                    bad.append((level, name, to, result))
                    if not client.process or client.process.poll() is not None:
                        return

    lab.gather()
    threads = [threading.Thread(target=run, args=(client,)) for client in (lab.first, lab.second)]
    for one in threads:
        one.start()
    for one in threads:
        one.join()
    require(not work, f"{len(work)} maps were not looked at")
    require(not bad, "\n".join(" ".join(one) for one in bad))

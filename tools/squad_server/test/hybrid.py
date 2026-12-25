"""Four real clients in the walking crowd. Each client owns one command stream."""
from concurrent.futures import ThreadPoolExecutor, wait
from threading import Lock
import time

from market import avatar, trade
from run_online import BARRACKS, CORDON, HERE, OnlineLab
from travel.processes import CLIENT
from run_travel import require, same_character, wait_for
from walk import Walk, protect


class HybridLab(OnlineLab):
    jobs = None

    def __init__(self, root):
        require(all((root / f"peer{i}/bin/{CLIENT}").is_file() for i in range(1, 5)),
                "provision the QA world with --clients 4")
        self.console = Lock()  # one request and answer file per map
        self.round_trips = 0
        super().__init__(root)

    def lua(self, *args, **kwargs):
        with self.console:
            return super().lua(*args, **kwargs)

    def close(self):
        if self.jobs:
            self.jobs.until = 0
        try:
            super().close()
        finally:
            if self.jobs:
                self.jobs.pool.shutdown(wait=True, cancel_futures=True)

    def party(self):
        for i in range(1, 5):
            extra = ["-s3_fight", str(HERE.parent / "load/combat.lua")] if i == 3 else []
            self.client(f"peer{i}", extra=extra)
        for client in self.clients.values():
            require(client.result(fresh=True)["map"] == CORDON, "wrong camp")
            client.do("seed", 10000, 0.91, 1)


def delivery(client):
    # A real GAMMA fetch task. Its input part is supplied by the fixture.
    before = client.do("talk", "fanat")
    client.do("take", "fanat")
    client.until("the fetch task", quests="fanat:0")
    client.do("hang_up")
    client.do("part")
    client.until("the completed order", quests="fanat:1", parts="1")
    client.do("talk", "fanat")
    client.do("hand_in", "fanat")
    client.until("reward and part consumed", quests="", parts="0", cash=lambda cash: cash > before["cash"])
    client.do("hang_up")


def trip(client):
    before = client.do("observe")
    for level, place in (("l05_bar", BARRACKS), (CORDON, (-221, -20, -168))):
        client.send("guide", level, *place, "crowd")
        after = client.result(timeout=100)
        require(after["map"] == level, "wrong destination")
        same_character(before, after)


# The map places a bandit near the shooter, counts only damage by this avatar
# and witnesses the death. No kill command or damage immunity on the shooter.
ENCOUNTER = """(function()
    local id = %s
    local av = level.object_by_id(id)
    if not av or av:position():distance_to(vector():set(-134,-30,-312)) > 10 then return 0 end
    local best, range = nil, 0
    for i = 0,7 do
        local dir = vector():set(math.cos(i*math.pi/4), 0, math.sin(i*math.pi/4))
        local v = level.vertex_in_direction(av:level_vertex_id(), dir, 5)
        if v and v >= 0 and v < 4294967295 then
            local d = level.vertex_position(v):distance_to(av:position())
            if d > range then best, range = v,d end
        end
    end
    assert(best and range > 3 and range < 7, 'no encounter node')
    local foe = alife_create("sim_default_bandit_0", level.vertex_position(best), best, av:game_vertex_id()).id
    rawset(_G, "s3_fight", {target=foe,hits=0})
    RegisterScriptCallback("npc_on_hit_callback", function(npc,amount,dir,who)
        if npc:id() == foe and who and who:id() == id and amount > 0 then s3_fight.hits = s3_fight.hits + 1 end
    end)
    RegisterScriptCallback("npc_on_death_callback", function(npc,who)
        if npc:id() == foe then s3_fight.won = who and who:id() == id end
    end)
    return foe
end)()"""


def fight(lab, client):
    client.do("fight")
    client.lua("db.actor:set_actor_position(level.vertex_position(level.vertex_id(vector():set(-134,-30,-312))))")
    actor = int(avatar(lab, client.nickname))
    target = wait_for(lambda: int(lab.lua(ENCOUNTER % actor)), "fighter to reach the field", 15)
    spent = int(client.do("fight", target)["spent"])
    wait_for(lambda: lab.lua("s3_fight.hits > 0 and s3_fight.won") == "true", "kill confirmed by map", 12)
    client.lua("db.actor:set_actor_position(vector():set(-221,-20,-168))")
    return spent


class Activities:
    def __init__(self, lab, until):
        self.until = until
        buyer, courier, shooter, traveller = lab.clients.values()
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.results = {}
        self.jobs = [
            self.pool.submit(self.market, lab, buyer),
            self.pool.submit(self.measure, "delivery", delivery, courier),
            self.pool.submit(self.measure, "fight", fight, lab, shooter),
            self.pool.submit(self.road, traveller),
        ]

    def measure(self, name, action, *args):
        start = time.monotonic()
        detail = action(*args)
        end = time.monotonic()
        if end <= self.until:
            self.results.setdefault(name, []).append(round(end - start, 3))
            if name == "fight":
                self.results["rounds_spent"] = detail
        print(f"== {name} {end - start:.1f} s", flush=True)

    def market(self, lab, client):
        walk = Walk(lab, client)
        identity = ("0", avatar(lab, client.nickname))
        while time.monotonic() + 20 < self.until:
            self.measure("trade", trade, lab, client, walk, identity)
            time.sleep(3)

    def road(self, client):
        protect(client)
        while time.monotonic() + 55 < self.until:
            self.measure("round_trip", trip, client)
            client.lab.round_trips += 1

    def check(self):
        for job in self.jobs:
            if job.done():
                job.result()

    def finish(self):
        _, pending = wait(self.jobs, timeout=20)
        self.check()
        require(not pending, "hybrid activity did not finish in time")
        for name in ("trade", "delivery", "fight", "round_trip"):
            require(self.results.get(name), name + " did not complete during the measured interval")
        return self.results

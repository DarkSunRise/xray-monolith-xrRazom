"""A long evening of two friends: hours of what players do, in a random order, on a world that nobody puts in order.

  python live.py start ROOT --fight
  python live.py run ROOT -c "import evening; evening.play(lab, hours=6, seed=1)"
  ... evening.play(lab, hours=1, seed=1, only=('fight', 'road'))"

Apart they walk the roads between maps, visit camps, fight mutants, die and fetch their bags, work for whoever has
work, trade and lose the connection. Together they are a squad: a laboratory, a crash of their map, a restart of the
world, and the short checks once more on this world with its history. Players fight and die by the rules. On the
way somewhere nothing hurts them.

After every step the player has what they had, client and server agree about it, and the database knows the player on
the map where they are. A result is a line of evening.jsonl in the world's folder. What goes wrong is written down with
the ends of the logs in evening/NUMBER, the game of that player starts anew, and the evening goes on.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re
import shutil
import threading
import time
import traceback

import every_task
import run_online
import walk
from every_task import GIVERS, Worker
from market import avatar, close, trade
from run_online import CORDON, HERE, PARTNER, TRAVELLER
from run_travel import log_for
from stash import clean_up, identity, look_into
from travel import processes
from travel.common import WaitTimeout, require, wait_for
from travel.database import PSQL, Database
from travel.host import publish
from walk import Walk, protect

CAMP = -221.0, -19.9, -168.2
MUTANTS = ("dog_normal_red", "boar_normal", "flesh_normal", "snork_normal", "bloodsucker_weak", "tushkano_normal", "cat_normal_a",
           "pseudodog_normal", "sim_default_bandit_1", "sim_default_monolith_1", "sim_default_zombied_1")
CHECKS = ("daily", "bag", "care", "unstuck", "hired", "leftover", "parting", "loot", "share", "cancel", "arena", "close_up",
          "people", "calls", "broken_talk", "copies_of_a_squad")
KINDS = "actor_has_fetch_item", "drx_sl_quest_item_task_status", "measure_task", "assault_task_status_functor", "bounty_task"
# Of the player's own things. Bolts come and go by themselves, and only an avatar on the server gets a device_pda.
# Rounds and not boxes: the game puts two boxes that are not full into one when a world loads
THINGS = """(function()
    local all, parts = {}, {}
    local owner = %s
    if not owner then return 'none' end
    owner:iterate_inventory(function(_, one)
        local s = one:section()
        all[s] = (all[s] or 0) + (IsAmmo(one) and one:ammo_get_count() or 1)
    end, owner)
    for s, n in pairs(all) do if s ~= 'bolt' and s ~= 'device_pda' then parts[#parts + 1] = s .. '=' .. n end end
    table.sort(parts)
    return table.concat(parts, ',')
end)()"""
AVATAR = """(function()
    for i = 1, XrrPlayers():GetPeerCount() do
        if XrrPlayers():GetPeerNicknameAt(i) == '%s' then return level.object_by_id(XrrPlayers():GetPeerLocalIdAt(i)) end
    end
end)()"""
ROADS = """(function()
    local all = {}
    for name, to in pairs(s3_routes.exits()) do
        if s3_routes.zone_id(name) then all[to] = true end
    end
    local names = {}
    for to in pairs(all) do names[#names + 1] = to .. ' ' .. txr_routes.get_map(level.name()) .. ' ' .. txr_routes.get_map(to) end
    table.sort(names)
    return table.concat(names, ',')
end)()"""
SMARTS = """(function()
    local all, graph = {}, game_graph()
    for name, smart in pairs(SIMBOARD.smarts_by_names) do
        if alife():level_name(graph:vertex(smart.m_game_vertex_id):level_id()) == level.name() then
            local p = level.vertex_position(smart.m_level_vertex_id)  -- the camp itself may be under the ground
            all[#all + 1] = string.format('%s %.2f %.2f %.2f', name, p.x, p.y, p.z)
        end
    end
    table.sort(all)
    return table.concat(all, ',')
end)()"""
# Somebody a few steps away, where a player can see them
FOE = """(function()
    local av, best, range = %s, nil, 0
    for i = 0, 15 do
        local dir = vector():set(math.cos(i * math.pi / 8), 0, math.sin(i * math.pi / 8))
        local v = level.vertex_in_direction(av:level_vertex_id(), dir, 9)
        if v and v >= 0 and v < 4294967295 then
            local d = level.vertex_position(v):distance_to(av:position())
            if d > range then best, range = v, d end
        end
    end
    if not best or range < 3 then return 0 end
    return alife_create('%s', level.vertex_position(best), best, av:game_vertex_id()).id
end)()"""
BAGS = """(function()
    local all = {}
    for id, one in pairs(alife_storage_manager.get_state().s3_bags or {}) do
        local netid
        for i = 1, XrrPlayers():GetPeerCount() do
            if XrrPlayers():GetPeerNicknameAt(i) == '%s' then netid = XrrPlayers():GetPeerNetidAt(i) end
        end
        if netid and one.who[tostring(netid)] and alife_object(id) then all[#all + 1] = id end
    end
    table.sort(all)
    return table.concat(all, ' ')
end)()"""
DEATHS = "game_statistics.get_statistic_count('deaths')"
UP = "db.actor:alive() and not XrrPlayers():IsLocalWounded() and not db.actor:is_talking()"
BAD = re.compile(r"LUA error|FATAL ERROR|^! \[[\d:.]+\] +\[s3(?!native\] Lua error: \S*scripts\\(?!s3_))|stack trace|s3watch")


class Trouble(RuntimeError):
    """The games go on, but something is not as it should be."""


class Player(Worker):
    def __init__(self, evening, role):
        self.evening, self.role, self.struck = evening, role, Counter()
        super().__init__(evening.here(self), evening.lab.clients[role], lambda task, **what: None)

    def fresh(self):
        """This player's game may be another process by now."""
        self.client = self.evening.lab.clients[self.role]
        return self.client

    def home(self):
        """The map or the copy where the database has them. It learns of a new character with the first save."""
        return self.evening.sql("SELECT i.location FROM s3.character c JOIN s3.instance i ON i.boot_id=c.owner_boot "
                                f"WHERE c.nickname='{self.client.nickname}';") or self.level()

    def server(self, code, *values):
        """In the copy where they are, and not in the one of somebody else."""
        return self.lab.lua(walk.FOR_PLAYER.format(self.client.nickname, code.format(*values)))

    def things(self, server=False):
        if server:
            seen = self.lab.lua(THINGS % (AVATAR % self.client.nickname))
        else:
            seen = self.client.lua(THINGS % "db.actor")
        return Counter({name: int(n) for name, n in (one.split("=") for one in seen.split(",") if "=" in one)})

    def have(self):
        """What is with them, once the client and the server agree about it."""
        seen = []

        def same():
            seen[:] = self.things(), self.things(True)
            return seen[0] == seen[1]
        try:
            wait_for(same, "", 20, 1)
        except WaitTimeout:
            raise Trouble(f"client and server see different things: only here {seen[0] - seen[1]}, only there {seen[1] - seen[0]}") from None
        return seen[0], int(self.client.lua("db.actor:money()"))

    def fine(self, before=None):
        """In the place that the database says, alive, and with the same things as before."""
        wait_for(lambda: self.client.lua(UP) == "true", "the player to be up", 200, 2)
        seen = self.client.do("observe")
        home = wait_for(self.home, "a home", 20)
        if home != seen["map"] and not (seen["map"] in self.evening.private and home.startswith(seen["map"] + "_")):
            raise Trouble(f"on {seen['map']}, and the database says {home}")
        now, held = self.have(), self.struck
        self.struck = Counter(re.findall(r"DROP queued: (wpn_\w+)\(", log_for(self.lab.root / self.role / "appdata").read_text("cp1251", "replace")))
        if before and now[1] == before[1] and not now[0] - before[0] and not before[0] - now[0] - (self.struck - held):
            if now != before:  # a controller or a burer strikes it out of the hands of who is tired. A person picks it up
                print(f"{self.role} dropped {before[0] - now[0]}", flush=True)
            return now
        if before and now != before:
            raise Trouble(f"lost {before[0] - now[0]}, came {now[0] - before[0]}, money {now[1] - before[1]}")
        return now


class Here:
    """The world as this player's helpers ask it: without a name of a map they mean the map of the player."""
    def __init__(self, evening, player):
        self.evening, self.player = evening, player

    def lua(self, text, level=None):
        return self.evening.ask(text, level or self.player.home())

    def __getattr__(self, name):
        return getattr(self.evening.lab, name)


class Evening:
    def __init__(self, lab, hours, seed, only):
        self.lab, self.only, self.until = lab, only, time.monotonic() + hours * 3600
        self.dice = random.Random(seed)
        self.database = Database.of(lab.config)
        self.locks, self.paper, self.own = defaultdict(threading.Lock), threading.Lock(), threading.local()
        self.folder = lab.root / "evening"
        self.troubles = len(list(self.folder.glob("*"))) if self.folder.exists() else 0
        self.lines, self.seen, self.over = {}, set(), False
        self.open = {one["level"] for one in lab.config["maps"]}
        self.private = set(lab.config.get("private", {}).get("maps", []))
        # A player waits for their own game and for the world, and not for the game of the other one.
        lab.all_alive, self.everybody = self.alive, lab.all_alive
        lab.lua, self.plain = self.ask, lab.lua
        lab.first, lab.second = lab.clients["peer1"], lab.clients["peer2"]
        self.players = [Player(self, role) for role in ("peer1", "peer2")]

    def here(self, player):
        return Here(self, player)

    def alive(self):
        require(self.lab.service.poll() is None, "the service ended")
        role = getattr(self.own, "role", None)
        for client in self.lab.clients.values():
            if role in (None, client.role):
                require(client.finished or client.process.poll() is None, client.role + " exited early, see QA log")

    def ask(self, text, level=CORDON):
        with self.locks[level]:
            return self.plain(text, level)

    def sql(self, text):
        return self.database._run(self.database._tool(*PSQL, "-c", text))

    def note(self, what, who, result, seconds=0, **more):
        line = dict(at=time.strftime("%H:%M:%S"), what=what, who=who, result=result, seconds=round(seconds), **more)
        with self.paper, (self.lab.root / "evening.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")
        print("##", *(f"{value}" for value in line.values()), flush=True)

    # What one player does alone. Each of these leaves the player somewhere, alive.

    def camps(self, me):
        """From camp to camp on the same map, with a look around."""
        before = me.fine()
        places = me.lab.lua(SMARTS).split(",")
        for place in me.dice.sample(places, min(6, len(places))):
            me.move(*place.split()[1:])
            time.sleep(me.dice.uniform(1, 5))
        me.fine(before)

    def road(self, me):
        """By a real exit to the next map."""
        before = me.fine()
        roads = [one.split() for one in me.client.lua(ROADS).split(",") if one]
        roads = [one for one in roads if one[0] in self.open and one[0] not in self.private]
        if not roads:
            return self.guide(me)
        to, one, other = me.dice.choice(roads)
        me.client.do("road", one, other)
        me.client.do("road", other, one)
        me.client.send("cross", to)
        seen = me.client.result()
        require(seen["map"] == to, f"came to {seen['map']} instead of {to}")
        me.fine(before)
        return to

    def guide(self, me, to=None):
        """With a guide to any camp of the Zone."""
        before = me.fine()
        level, *place = me.dice.choice(self.places) if not to else to
        me.visit(level, *place)
        me.fine(before)
        return level

    def fight(self, me):
        """Somebody attacks. Whoever loses goes back for the bag."""
        me.client.do("fight")
        before, where = me.fine(), me.home()
        foe, many = me.dice.choice(MUTANTS), me.dice.choice((1, 1, 2, 4))
        all_ = [me.lab.lua(FOE % (AVATAR % me.client.nickname, foe)) for _ in range(many)]
        all_ = [number for number in all_ if number != "0"]
        if not all_:
            return "no room for a fight"
        deaths = me.client.lua(DEATHS)
        protect(me.client, False)
        for number in all_:
            try:
                me.client.do("fight")  # a full magazine
                me.client.do("fight", number)
            except (RuntimeError, WaitTimeout) as end:
                self.alive()
                if "FAIL" not in str(end):
                    raise
        time.sleep(4)
        fell = me.client.lua(UP) != "true"
        if not fell:
            protect(me.client)
        time.sleep(1)
        wait_for(lambda: me.client.lua(UP) == "true", "a return to life", 260, 2)
        protect(me.client)
        if me.home() != where and me.client.lua(DEATHS) == deaths:
            me.fine()  # an exit takes whoever a blow pushes into it. Rounds were spent
            return f"was pushed to {me.level()} by {foe}"
        beaten = sum(me.lab.lua(f"(function() local one = alife_object({number}) local lives = one and one:alive() "
                                f"if one then alife_release(one) end return not lives end)()", where) == "true" for number in all_)
        said = f"{beaten} of {len(all_)} {foe}"
        if me.client.lua(DEATHS) != deaths:
            time.sleep(4)
            return f"lost to {said}, " + self.fetch(me, before, where)
        me.fine()
        return f"beat {said}"

    def die(self, me):
        """Dies somewhere, and goes back for the bag."""
        me.client.lua("alife_create_item('bread', db.actor)")
        me.has("bread")
        before, where = me.fine(), me.home()
        protect(me.client, False)
        me.client.do("die")
        protect(me.client)
        return self.fetch(me, before, where)

    def fetch(self, me, before, where):
        """Back to where they fell. -> what is still missing"""
        level = where if where in self.open else next(one for one in self.private if where.startswith(one + "_"))
        def bags_there():
            if found := self.ask(BAGS % me.client.nickname, where).split():
                return found
            if me.level() != level:
                return ["elsewhere"]
            gone = [one for one in before[0] - me.things() if not one.startswith("ammo_")]
            return not gone and ["nothing lost"]  # who had an empty backpack leaves no bag
        bags = wait_for(bags_there, "the bag", 30, 1)
        if bags == ["nothing lost"]:
            me.fine()
            return "without a loss"
        if bags == ["elsewhere"]:
            me.visit(level, *(self.doors.get(level) or next(one[1:] for one in self.places if one[0] == level)))
            bags = wait_for(lambda: self.ask(BAGS % me.client.nickname, where).split(), "the bag on the map of the death", 30, 1)
        for bag in bags:
            if me.lab.lua(f"alife_object({bag}) ~= nil") == "false":
                continue  # one that was emptied a moment ago. What is missing shows below
            me.move(*me.lab.lua(f"(function() local p = alife_object({bag}).position return p.x .. ' ' .. p.y .. ' ' .. p.z end)()").split())
            time.sleep(2)
            if not look_into(me.lab, me, bag):
                # It lies too far from who fell off the map, and the game leaves them their things after 10 s
                close(me.client)
                require(not [one for one in before[0] - me.things() if not one.startswith("ammo_")], "nothing in the bag")
                continue
            me.client.lua("ui_inventory.GUI:LMode_TakeAll()")
            wait_for(lambda: me.lab.lua(f"(function() local n, one = 0, level.object_by_id({bag}) if one then "
                                        "one:iterate_inventory_box(function() n = n + 1 end) end return n end)()") == "0", "the bag to be empty", 15)
            close(me.client)
        time.sleep(2)
        now = me.fine()
        gone = before[0] - now[0]
        for used in [one for one in gone if one.startswith("ammo_")]:
            del gone[used]  # shot at the enemy
        if gone or now[1] != before[1]:
            raise Trouble(f"after a death and {len(bags)} bags: lost {gone}, came {now[0] - before[0]}, money {now[1] - before[1]}")
        return f"{len(bags)} bags, all there"

    def work(self, me):
        """Asks somebody of this map for work, does it and hands it in."""
        level = me.level()
        if level in self.private:
            return self.guide(me)
        people = [one.split("|") for one in me.lab.lua(GIVERS, level).split(";") if one]
        people = [one for one in people if one[2] == level]
        me.dice.shuffle(people)
        tried = 0
        for who, number, _, x, y, z, _ in people[:12]:
            me.move(x, y, z)
            seen = f"(function() local one = level.object_by_id({number}) return one and (not one.alive or one:alive()) and one:relation(db.actor) or 'none' end)()"
            try:
                relation = wait_for(lambda: (r := me.client.lua(seen)) != "none" and r, "somebody", 8, 0.5)
            except WaitTimeout:
                continue
            if relation == me.client.lua("game_object.enemy"):
                continue
            tried += 1
            try:
                me.open(int(number), level)
                offers = [one for one in me.offers(int(number)) if self.tasks.get(one) in KINDS]
            except (RuntimeError, WaitTimeout) as why:  # busy, or has walked away
                self.alive()
                me.hang_up()
                continue
            if not offers:
                me.hang_up()
                continue
            task = me.dice.choice(offers)
            try:
                result = me.one(int(number), task, self.tasks[task], who == "simulation", level)
            except (RuntimeError, WaitTimeout):
                self.alive()
                if me.lab.lua(f"(function() local one = alife_object({number}) return one ~= nil and (not one.alive or one:alive()) end)()") == "true":
                    raise
                me.hang_up()
                return f"{task}: whoever gave it has been killed"
            me.hang_up()
            if result["result"] != "ok" and me.lab.lua(f"(function() local one = alife_object({number}) return one ~= nil and (not one.alive or one:alive()) end)()") == "false":
                return f"{task}: whoever gave it has been killed"
            if result["result"] not in ("ok", "taken and cancelled", "taken, leads to another map"):
                raise Trouble(f"{task} on {level}: {result}")
            me.fine()
            return f"{task}: {result['result']}"
        return f"no work from {tried} people"

    def shop(self, me):
        """Buys and sells with Sidorovich."""
        self.guide(me, (CORDON, *CAMP))
        me.client.lua("db.actor:give_money(5000)")
        trade(me.lab, me.client, me, ("0", avatar(me.lab, me.client.nickname)))
        me.fine()

    def cut(self, me):
        """The computer of the player goes off, or their internet."""
        before, where = me.fine(), me.home()
        old = me.client
        old.process.kill()
        old.process.wait()
        time.sleep(me.dice.uniform(0, 20))
        self.start(me)
        home = me.home()
        if home != where:
            raise Trouble(f"was on {where}, came back to {home}")
        me.fine(before)

    def menu(self, me):
        """To the main menu and back."""
        before = me.fine()
        app = self.lab.root / me.role / "appdata"
        me.client.send("leave")

        def in_menu(code):
            answer = app / "s3-menu-answer.txt"
            answer.unlink(missing_ok=True)
            publish(app / "s3-menu.lua", code.encode())
            wait_for(answer.exists, "the main menu to answer", 60)
        in_menu("level.present()")
        time.sleep(me.dice.uniform(1, 30))
        in_menu("modxml_s3_qa_menu.buttons.btn_multiplayer()")
        me.client.result()
        me.fine(before)

    def start(self, me):
        """A new process of the same character."""
        faction = self.lab.factions.get(me.role, "stalker")
        self.lab.client(me.role, faction)
        me.fresh().result()
        self.lab.first, self.lab.second = self.lab.clients["peer1"], self.lab.clients["peer2"]
        protect(me.client)

    # What both do together. Nobody else plays at that time.

    def laboratory(self):
        """A squad goes down, looks around, fights there, one of them goes out and comes back, and they leave."""
        level = self.dice.choice(sorted(self.private))
        self.lab.gather(squad=True)
        for me in self.players:  # whoever enters the depth of X16 without it dies at once
            if me.client.lua("db.actor:object('good_psy_helmet') == nil") == "true":
                me.client.lua("alife_create_item('good_psy_helmet', db.actor)")
                me.has("good_psy_helmet")
        before = [me.fine() for me in self.players]
        door = self.doors[level]
        for me in self.players:
            me.client.send("guide", level, *door)
        for me in self.players:
            require(me.client.result()["map"] == level, "wrong map")
        homes = {me.home() for me in self.players}
        if len(homes) != 1:
            raise Trouble(f"a squad is in {homes}")
        for me, had in zip(self.players, before):
            me.fine(had)
        places = self.players[0].lab.lua(SPREAD.format(10)).split()
        for place in places:
            for me in self.players:
                me.client.lua(f"db.actor:set_actor_position(vector():set({place}))")
            time.sleep(self.dice.uniform(1, 4))
        said = [self.fight(self.players[0])]
        wait_for(lambda: self.players[1].client.lua(UP) == "true", "the mate to be up", 200)
        self.guide(self.players[1], (CORDON, *CAMP))
        time.sleep(self.dice.choice((1, 40)))
        self.players[1].visit(level, *door)
        if self.players[0].level() == level and {me.home() for me in self.players} != homes:
            raise Trouble(f"{homes} became {[me.home() for me in self.players]}")
        self.lab.gather()
        return f"{level}, {said[0]}"

    def crash(self):
        """The map of both dies under them."""
        self.lab.gather(squad=self.dice.random() < 0.5)
        level = self.dice.choice([CORDON, "l02_garbage", "k00_marsh"])  # one way from Cordon
        self.lab.place(level)
        for me in self.players:
            me.fine()
        for me in self.players:
            me.client.send("outage")
        self.lab.server(CORDON).kill()
        if level != CORDON:
            self.lab.server(level).kill()
        for me in self.players:
            me.client.result(200)  # nobody waits longer for a map that has fallen
        for me in self.players:
            me.fine()
        return level

    def restart(self):
        """The world is stopped with a save, and started again, as after a restart of the laptop."""
        self.lab.gather()
        before = [me.fine() for me in self.players]
        time.sleep(1)
        for me in self.players:
            me.client.send("outage")
        self.lab.stop()
        time.sleep(3)
        since = len(self.lab.lines())
        self.lab.serve()
        self.lab.said(CORDON + " running", since, 300)
        for me in self.players:
            me.client.result()
        for me, had in zip(self.players, before):
            me.fine(had)

    def check(self):
        """One of the short checks, on a world with a history."""
        name = self.dice.choice(self.checks)
        if name == "arena":
            self.checks.remove(name)  # a won fight is not offered again
        self.lab.gather()
        space = {**vars(run_online), "lab": self.lab, "first": self.players[0].client, "second": self.players[1].client,
                 "Walk": Walk, "protect": protect, "press": walk.press, "__name__": "check"}
        try:
            exec(compile((HERE / f"checks/{name}.py").read_text("utf-8"), name, "exec"), space)
        except Exception as error:
            for me in self.players:  # the next check would find what this one has left
                clean_up(self.lab, me.client, identity(self.lab, me.client.nickname))
            if "not in one box" not in str(error):
                raise
            # GAMMA draws the box from the maps that the player's own progress has opened
            self.checks = [one for one in self.checks if one not in ("share", "leftover")]
            name += ": two boxes"
        for me in self.players:
            protect(me.client)
        return name

    # The evening itself

    def stopped(self):
        """Create ROOT/evening-stop.txt to end it after this step."""
        return (self.lab.root / "evening-stop.txt").exists()

    def attempt(self, name, action, who, *args):
        began = time.monotonic()
        try:
            said = action(*args)
            self.note(name, who, "ok", time.monotonic() - began, said=said or "")
            return True
        except Exception as error:
            if self.over:
                return False
            number = self.evidence(name, who, error)
            self.note(name, who, "TROUBLE", time.monotonic() - began, why=str(error)[:600], number=number)
            return False

    def evidence(self, name, who, error):
        with self.paper:
            self.troubles += 1
            number = self.troubles
        folder = self.folder / f"{number:03}-{name}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "why.txt").write_text(f"{time.strftime('%H:%M:%S')} {who}\n{traceback.format_exc()}", "utf-8")
        apps = {role: self.lab.root / role / "appdata" for role in ("peer1", "peer2")}
        for path in self.lab.root.glob("maps/*/appdata"), self.lab.root.glob("maps/*/copies/*/appdata"):
            for app in path:
                logs = list((app / "logs").glob("xray*.log"))
                if logs and max(one.stat().st_mtime for one in logs) > time.time() - 300:
                    apps[app.parent.name] = app
        for role, app in apps.items():
            try:
                path = log_for(app)
                with path.open("rb") as log:
                    log.seek(max(0, path.stat().st_size - 600_000))
                    (folder / f"{role}.log").write_bytes(log.read())
            except (OSError, ValueError):
                pass
        (folder / "world.log").write_text("\n".join(self.lab.lines()[-300:]), "utf-8")
        shutil.copy2(self.lab.root / "status.json", folder)
        return number

    def recover(self, me):
        """The game of this player anew. The shield is on before anybody can shoot."""
        for attempt in range(4):
            try:
                if me.client.process.poll() is None:
                    me.client.process.kill()
                    me.client.process.wait()
                for one in self.lab.clients.values():  # the other one may be gone too, and comes back after this one
                    one.finished = one.finished or one.process.poll() is not None
                self.start(me)
                wait_for(lambda: me.client.lua("db.actor:alive() and not XrrPlayers():IsLocalWounded()") == "true", "to be up", 260, 2)
                me.client.lua("do if db.actor:is_talking() then db.actor:stop_talk() end end")
                return
            except Exception as error:
                self.evidence("recover", me.role, error)
                self.note("recover", me.role, "TROUBLE", why=str(error)[:400])
                time.sleep(20)
        raise RuntimeError(me.role + " does not come back")

    def alone(self, me, steps, broken):
        self.own.role = me.role
        acts = dict(camps=3, road=6, guide=4, fight=5, die=2, work=5, shop=2, cut=1, menu=1)
        acts = {name: n for name, n in acts.items() if not self.only or name in self.only}
        try:
            for _ in range(steps):
                if time.monotonic() > self.until or self.stopped():
                    return
                name = me.dice.choices(list(acts), list(acts.values()))[0]
                if not self.attempt(name, getattr(self, name), me.role, me):
                    self.recover(me)
        except Exception as error:
            traceback.print_exc()
            broken.append(error)

    def watch(self):
        """Every minute: memory of every process, what is new in the logs."""
        while not self.over:
            try:
                sizes = {}
                for one in self.lab.config["maps"]:
                    game = self.lab.root / "maps" / one["level"]
                    for app in self.lab.folders(one["level"]):
                        if running := self.lab.runs(app, game):
                            name = app.parent.name if app.parent != game else one["level"]
                            sizes[name] = processes.usage(running.pid)
                for client in self.lab.clients.values():
                    if client.process.poll() is None:
                        sizes[client.role] = processes.usage(client.process.pid)
                with (self.lab.root / "evening-load.jsonl").open("a") as out:
                    out.write(json.dumps(dict(at=time.time(), use={k: str(v) for k, v in sizes.items()})) + "\n")
                self.logs()
            except Exception:
                traceback.print_exc()
            time.sleep(60)

    def logs(self):
        for log in (*self.lab.root.glob("maps/*/appdata/logs/xray*.log"), *self.lab.root.glob("maps/*/copies/*/appdata/logs/xray*.log"),
                    *self.lab.root.glob("peer*/appdata/logs/xray*.log")):
            size, key = log.stat().st_size, (log, log.stat().st_ino)
            if size > self.lines.get(key, 0):
                with log.open("rb") as text:
                    text.seek(self.lines.get(key, 0))
                    new = text.read(size - self.lines.get(key, 0))
                new = new[:new.rfind(b"\n") + 1]  # the last line is still being written
                self.lines[key] = self.lines.get(key, 0) + len(new)
                for line in new.decode("cp1251", "replace").splitlines():
                    if BAD.search(line):
                        said = re.sub(r"\d+", "#", line.split("] ", 1)[-1])[:220]
                        if said not in self.seen:
                            self.seen.add(said)
                            self.note("log", str(log.relative_to(self.lab.root)).split("appdata")[0], "SAID", said=line.strip()[:400])

    def play(self):
        global SPREAD
        text = (HERE / "stories/dungeons.py").read_text("utf-8")
        space = {}
        exec(text[text.index("DUNGEONS = {"):text.index("ONLY = ")], space)
        self.doors = {level: one[0] for level, one in space["DUNGEONS"].items()}
        SPREAD = re.search(r'SPREAD = """(.*?)"""', text, re.S)[1]
        self.checks = [name for name in CHECKS if (HERE / f"checks/{name}.py").is_file()]
        self.logs()  # what is there already
        self.lab.gather()  # an empty map stands still and answers nothing
        self.tasks = {line.split("|")[0]: line.split("|")[1] for line in self.lab.lua(every_task.TASKS).split(";;")}
        self.places = [tuple(one.split()) for one in self.lab.lua(EVERYWHERE).split(",")]
        self.places = [one for one in self.places if one[0] in self.open - self.private]
        for number, me in enumerate(self.players):
            me.dice = random.Random(self.dice.random())
        watcher = threading.Thread(target=self.watch, daemon=True)
        watcher.start()
        together = [(name, n) for name, n in dict(laboratory=4, crash=1, restart=1, check=6).items() if not self.only or name in self.only]
        (self.lab.root / "evening-stop.txt").unlink(missing_ok=True)
        try:
            while time.monotonic() < self.until and not self.stopped():
                broken = []
                threads = [threading.Thread(target=self.alone, args=(me, self.dice.randint(3, 7), broken)) for me in self.players]
                for one in threads:
                    one.start()
                for one in threads:
                    one.join()
                if broken:
                    raise broken[0]
                for _ in range(self.dice.randint(1, 2) if together else 0):
                    if time.monotonic() > self.until:
                        break
                    name = self.dice.choices([one for one, _ in together], [n for _, n in together])[0]
                    if not self.attempt(name, getattr(self, name), "both"):
                        for me in self.players:
                            self.recover(me)
                self.lab.gather()  # a squad would share the pay of what each does alone
        finally:
            self.over = True
            self.lab.all_alive, self.lab.lua = self.everybody, self.plain
        print(self.troubles, "troubles", flush=True)


EVERYWHERE = """(function()
    local all, graph = {}, game_graph()
    for _, smart in pairs(SIMBOARD.smarts_by_names) do
        local p = smart.position
        all[#all + 1] = string.format('%s %.2f %.2f %.2f', alife():level_name(graph:vertex(smart.m_game_vertex_id):level_id()), p.x, p.y, p.z)
    end
    table.sort(all)
    return table.concat(all, ',')
end)()"""


def play(lab, hours=6, seed=1, only=()):
    Evening(lab, hours, seed, only).play()

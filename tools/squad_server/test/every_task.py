"""Takes the ordinary tasks of the game one by one, does them, hands them in and looks at the pay.

  python live.py run ROOT -c "import every_task; every_task.sweep(lab)"
  ... every_task.sweep(lab, levels=['l01_escape'], only='esc_')"
  ... every_task.sweep(lab, factions=('bandit', 'army'))"     # new characters, for what enemies of a loner give
  ... every_task.sweep(lab, squad=True)"     # what went well before, once more: one takes it, the other does it

Two full clients work at once, as strangers on different maps. They ask, accept and hand in through the
functions of the phrases, with the talk window open. The wanted things are created and the wanted people
fall by script, so this is about the task and not about the fight. A result is a line of tasks.jsonl in
the world's folder. A second run goes on where the first one ended; a task that was begun and has no
result there has ended the run.
"""
from collections import defaultdict
import json
import queue
import threading
import time
import traceback

from travel.common import WaitTimeout, require, wait_for
from run_online import CORDON
from walk import FOR_PLAYER, NEAR, STEP_UP, Walk

# Who gives work, wherever they are: tasks|id|level|x|y|z|community
GIVERS = """(function()
    local wanted, all = {}, {}
    for id in pairs(axr_task_manager.CFG_CACHE) do
        local who = id:match('^(.-)_task_')
        if who then wanted[who] = true end
    end
    for i = 1, 65534 do
        local one = alife():object(i)
        if one and (one:clsid() == clsid.script_trader or IsStalker(nil, one:clsid()) and one:alive()) then
            local who = one:section_name() == 'm_trader' and one:name() or one:section_name()
            local sim = who:find('^sim_default_') ~= nil
            if wanted[who] or sim then
                local p = one.position
                all[#all + 1] = table.concat({ sim and 'simulation' or who, i, alife():level_name(
                    game_graph():vertex(one.m_game_vertex_id):level_id()), p.x, p.y, p.z, one.community and one:community() or '-' }, '|')
            end
        end
    end
    return table.concat(all, ';')
end)()"""
# id|kind|communities|precondition|prerequisites of every task that somebody gives in a talk
TASKS = """(function()
    local all, ini = {}, task_manager.task_ini
    for id in pairs(axr_task_manager.CFG_CACHE) do
        if id:find('_task_') and not id:find('^drx_sl_') and not id:find('^sim_default_') then
            all[#all + 1] = table.concat({ id, ini:r_string_ex(id, 'status_functor') or '-',
                ini:r_string_ex(id, 'sim_communities') or '-', ini:r_string_ex(id, 'precondition') or '-',
                ini:r_string_ex(id, 'prerequisites') or '-', ini:r_string_ex(id, 'on_complete') or '-' }, '|')
        end
    end
    return table.concat(all, ';;')
end)()"""
STATE = """(function()
    local task = task_manager.get_task_manager().task_info['{0}']
    if not task then return 'none' end
    local var = load_var(db.actor, '{0}')
    if type(var) ~= 'table' then var = {{}} end
    return table.concat({{ tostring(task.stage), tostring(axr_task_manager.CFG_CACHE['{0}'].stage_complete),
        tostring(task.status), tostring(load_var(db.actor, '{0}_fetch')), tostring(load_var(db.actor, '{0}_fetch_count')),
        tostring(var.squad_id), tostring(axr_task_manager.bounties_by_id['{0}']) }}, '|')
end)()"""
# Whoever a task wants dead, by the number of the person or of the squad. -> how many still live, and where
FELL = """(function()
    local one, all, left = alife():object({0}), {{}}, 0
    if not one then return '0' end
    if one:clsid() == clsid.online_offline_group_s then
        for member in one:squad_members() do all[#all + 1] = member.id end
    else
        all[1] = {0}
    end
    for _, id in ipairs(all) do
        local body, record = level.object_by_id(id), alife():object(id)
        if body and body:alive() then body:kill(body) left = left + 1
        elseif not body and record and record:alive() then left = left + 1 end
    end
    local p = one.position
    return left .. ' ' .. p.x .. ' ' .. p.y .. ' ' .. p.z
end)()"""
BAG = """(function()
    local all, parts = {}, { 'money=' .. db.actor:money() }
    db.actor:iterate_inventory(function(_, one) local s = one:section() all[s] = (all[s] or 0) + 1 end)
    for s, n in pairs(all) do parts[#parts + 1] = s .. '=' .. n end
    return table.concat(parts, ',')
end)()"""
ASK = """do
    rawset(_G, 's3_partner', level.object_by_id({0}))
    if xrr_quest_avail_full then xrr_quest_avail_full[{0}] = nil end
    XrrAlife():SendQuestListRequest({0})
end"""
OFFERS = """(xrr_quest_avail_full and xrr_quest_avail_full[{0}] and
    '+' .. table.concat(xrr_quest_avail_full[{0}], ',') or 'wait')"""


STASH = """(function()
    local var = load_var(db.actor, '{0}')
    local box = var and var.stash_created and alife_object(var.target_id)
    if not box then return 'none' end
    return alife():level_name(game_graph():vertex(box.m_game_vertex_id):level_id()) .. ' drx_sl_quest_item_' .. var.stash_type
end)()"""
TOOL = """(function()
    local var = load_var(db.actor, '{0}')
    return has_alife_info('{0}_quest_item_received') and var and var.item_1_sec
end)()"""
SIGHT = """(function()
    local record, body, me = alife_object({0}), level.object_by_id({0}), db.actor:position()
    local at = body and body:position() or record and record.position
    if not at then return 'no record' end
    return table.concat({{ record and 'online ' .. tostring(record.online) or 'no record', body and 'body, health ' .. body.health or 'no body',
        body and 'talks ' .. tostring(body:is_talking()) .. ' may ' .. tostring(body:is_talk_enabled()) .. ' foe ' .. tostring(body:best_enemy() ~= nil) or '',
        'at', at.x, at.y, at.z, 'from the player', at:distance_to(me) }}, ' ')
end)()"""
LEADS = """(function()
    local task = task_manager.get_task_manager().task_info['{0}']
    if not task then return 'ended by itself' end
    local target = task.current_target and alife_object(task.current_target)
    return target and alife():level_name(game_graph():vertex(target.m_game_vertex_id):level_id()) or 'nowhere'
end)()"""
WHY = """(function()
    local before = task_manager.task_ini:r_string_ex('{0}', 'precondition') or 'true'
    if xr_conditions.has_completed_task_prerequisites(nil, nil, {{ '{0}' }}) then return 'it could be offered' end
    if task_manager.get_task_manager().task_info['{0}'] then return 'taken already' end
    if before == 'false' then return 'never: its precondition is false' end
    local list = xr_logic.parse_condlist(nil, '{0}', 'precondition', before)
    if xr_logic.pick_section_from_condlist(db.actor, nil, list) == 'false' then return 'not now: ' .. before end
    return 'it is about another map'
end)()"""


class Worker(Walk):
    def __init__(self, lab, client, note, mate=None):
        super().__init__(lab, client)
        self.note, self.mate = note, mate

    def within(self, code, level):
        return self.lab.lua(FOR_PLAYER.format(self.client.nickname, code), level)

    def bag(self):
        return {name: int(n) for name, n in (one.split("=") for one in self.client.lua(BAG).split(","))}

    def open(self, giver, level):
        """The talk window with this very person."""
        if self.client.lua("db.actor:is_talking()") == "true":
            return
        where = self.lab.lua(f"(function() local one = level.object_by_id({giver}) or alife():object({giver}) "
                             f"if not one then return 'gone' end local p = one.position if type(p) == 'function' then p = one:position() end "
                             f"return p.x .. ' ' .. p.y .. ' ' .. p.z .. ' ' .. tostring(one.alive == nil or one:alive()) end)()", level).split()
        require(len(where) == 4 and where[3] == "true", "the giver is dead or gone")
        self.client.lua(STEP_UP.format(*where[:3]))
        ask = (f"(function() local one = level.object_by_id({giver}) if one and not db.actor:is_talking() then "
               f"db.actor:run_talk_dialog(one, false) end return db.actor:is_talking() end)()")
        try:
            wait_for(lambda: self.client.lua(ask) == "true", "the giver to talk", 20, 1)
        except WaitTimeout as late:
            raise WaitTimeout(f"{late}: {self.sight(giver, level)}") from None

    def sight(self, number, level):
        """What the server and this player know about somebody who does not answer."""
        return " | ".join(run(SIGHT.format(number)) for run in (lambda code: self.lab.lua(code, level), self.client.lua))

    def hang_up(self):
        self.client.lua("db.actor:stop_talk()")

    def offers(self, giver):
        self.client.lua(ASK.format(giver))
        answer = wait_for(lambda: (seen := self.client.lua(OFFERS.format(giver))) != "wait" and seen, "the list of work", 15, 0.3)
        return [one for one in answer[1:].split(",") if one]

    def state(self, task, level):
        names = "stage", "wanted", "status", "fetch", "count", "squad", "person"
        seen = self.within(STATE.format(task), level)
        return None if seen == "none" else dict(zip(names, seen.split("|")))

    def fulfil(self, task, kind, level):
        """-> whether this robot knows how"""
        seen = self.state(task, level)
        if kind == "actor_has_fetch_item":
            require(seen["fetch"] != "nil", "the server does not know what to bring")
            uses = int(float(self.client.lua(f"IsItem('multiuse', '{seen['fetch']}') or 1")))
            count = int(float(seen["count"])) if seen["count"] != "nil" else 1
            for _ in range(-(-count // uses)):
                self.client.lua(f"alife_create_item('{seen['fetch']}', db.actor)")
        elif kind == "drx_sl_quest_item_task_status":
            box, thing = wait_for(lambda: (seen := self.within(STASH.format(task), level)) != "none" and seen, "a stash", 15, 0.5).split()
            require(box == level, f"the stash is on {box}")
            self.client.lua(f"alife_create_item('{thing}', db.actor)")  # out of the stash that the server has filled
        elif kind == "measure_task":
            tool = wait_for(lambda: (seen := self.within(TOOL.format(task), level)) != "nil" and seen, "the tool to measure with", 15, 0.5)
            wait_for(lambda: self.client.lua(f"db.actor:object('{tool}') ~= nil") == "true", f"{tool} in the backpack", 20, 0.5)
            self.client.lua(f"db.actor:give_info_portion('{task}_measurment_finished')")
        elif kind in ("assault_task_status_functor", "bounty_task"):
            self.hang_up()
            until = time.monotonic() + 100
            while time.monotonic() < until:
                seen = self.state(task, level)
                require(seen and seen["status"] not in ("fail", "completed"), f"it ended by itself: {seen}")
                if float(seen["stage"]) == float(seen["wanted"]):
                    break
                foe = seen["person" if kind == "bounty_task" else "squad"]
                if foe != "nil":
                    left, *place = self.lab.lua(FELL.format(foe), level).split()
                    if int(left) and place:
                        self.move(*place)
                time.sleep(1)
        else:
            return False
        return True

    def ready(self, task):
        return self.client.lua(f"(function() local t = task_manager.get_task_manager().task_info['{task}'] "
                               f"return t ~= nil and t.stage == axr_task_manager.CFG_CACHE['{task}'].stage_complete end)()") == "true"

    def ended(self, task, level):
        """No longer an open task, here and on the server."""
        mine = self.client.lua(f"db.actor:get_task('{task}', true) == nil") == "true"
        theirs = self.state(task, level)
        return mine and (theirs is None or theirs["status"] in ("completed", "fail"))

    def one(self, giver, task, kind, sim, level):
        """Take, do, hand in. -> a result for the table"""
        self.open(giver, level)
        self.client.lua(f"axr_task_manager.available_tasks[{giver}] = {{ '{task}' }}")
        talk = "(function() local one = level.object_by_id(" + str(giver) + ") return {0}(db.actor, one) end)()"
        said = self.client.lua(talk.format("dialogs.text_npc_has_task"))
        time.sleep(0.3)
        self.client.lua(talk.format("dialogs.npc_give_task"))
        wait_for(lambda: self.state(task, level), "the server to give it", 15, 0.3)
        doer = self.mate if self.mate and kind != "measure_task" else self  # the tool is for whoever has taken it
        if self.mate:
            self.hang_up()
            wait_for(lambda: self.mate.client.lua(f"db.actor:get_task('{task}', true) ~= nil") == "true", "the mate to see it", 15, 0.3)
            if kind == "actor_has_fetch_item":  # one of the taker's own, which has to stay theirs
                self.client.lua(f"alife_create_item('{self.state(task, level)['fetch']}', db.actor)")
                time.sleep(1)
        before = doer.bag()
        own = (self if doer is self.mate else self.mate).bag() if self.mate else None
        if not doer.fulfil(task, kind, level):
            time.sleep(4)  # its module looks for a target in its own time
            leads = self.within(LEADS.format(task), level)
            self.client.lua(f"task_manager.get_task_manager():set_task_cancelled('{task}')")
            wait_for(lambda: self.ended(task, level), "it to be cancelled", 20, 0.5)
            return dict(result="taken and cancelled" if leads in ("nowhere", level) else "taken, leads to another map", why=leads, text=said)
        seen = self.state(task, level)
        try:
            wait_for(lambda: doer.ready(task), "it to be done", 20, 0.3)
        except WaitTimeout as late:
            raise WaitTimeout(f"{late}: {self.state(task, level)}") from None
        doer.open(giver, level)
        which = "sim_" if sim else ""
        require(doer.client.lua(talk.format(f"dialogs.actor_{which}has_finished_ordered_task")) == "true", "no phrase to hand it in")
        doer.client.lua(talk.format(f"dialogs.npc_{which}set_finished_task_complete"))
        wait_for(lambda: doer.ended(task, level) and self.ended(task, level), "it to end", 25, 0.5)
        time.sleep(2.5)  # the pay for things comes a second later
        after, change = doer.bag(), {}
        for name in before.keys() | after.keys():
            if after.get(name, 0) != before.get(name, 0):
                change[name] = after.get(name, 0) - before.get(name, 0)
        # Of a kit with several uses the player gets back what is left of it.
        spare = kind == "actor_has_fetch_item" and self.client.lua(f"(IsItem('multiuse', '{seen['fetch']}') or 1) > 1") == "true"
        kept = kind == "actor_has_fetch_item" and change.get(seen["fetch"], 0) > spare
        paid = any(n > 0 for n in change.values()) or not self.promised(task)
        if self.mate:
            doer.hang_up()
            now = (self if doer is self.mate else self.mate).bag()
            share = {name: now.get(name, 0) - own.get(name, 0) for name in now.keys() | own.keys()
                     if now.get(name, 0) != own.get(name, 0)}
            if any(n < 0 for n in share.values()):
                return dict(result="taken from the wrong player", change=change, taker=share)
            if (share.get("money", 0) > 0) != (change.get("money", 0) > 0):  # everybody has a random sum of their own
                return dict(result="only one is paid", change=change, taker=share)
        if kept or not paid:
            return dict(result="not paid" if not kept else "things not taken", change=change, wanted=[seen["fetch"], seen["count"]])
        return dict(result="ok", change=change, wanted=[seen["fetch"], seen["count"]])

    def promised(self, task):
        """Some give only standing, or open upgrades."""
        return self.client.lua(f"(task_manager.task_ini:r_string_ex('{task}', 'on_complete') or ''):find('reward') ~= nil") == "true"

    def attempt(self, giver, task, kind, sim, level):
        began = time.monotonic()
        self.note(task, level=level, kind=kind, result="begun")
        try:
            result = self.one(giver, task, kind, sim, level)
        except Exception as error:  # goes on with the next one, if the games still live
            self.lab.all_alive()
            result = dict(result="FAILED", why=str(error)[:400])
            try:
                self.client.lua(f"do local m = task_manager.get_task_manager() if m.task_info['{task}'] then m:set_task_cancelled('{task}') end end")
                wait_for(lambda: self.ended(task, level), "the rest to be cancelled", 15, 0.5)
            except (RuntimeError, WaitTimeout) as again:
                result["then"] = str(again)[:200]
        self.note(task, level=level, kind=kind, seconds=round(time.monotonic() - began), **result)


AGAIN = "an enemy gives it", "nobody is near"


def sweep(lab, levels=None, only="", kinds=None, factions=None, squad=False):
    if factions:
        lab.factions = dict(zip(("peer1", "peer2"), factions))
        lab.reload(True, True)
    began, path, lock = time.monotonic(), lab.root / "tasks.jsonl", threading.Lock()
    done, noted, good = set(), set(), None
    if squad:
        good = {one["task"] for one in map(json.loads, path.read_text("utf-8").splitlines()) if one["result"] == "ok"}
        path = lab.root / "tasks-squad.jsonl"
    if path.exists():
        last = {one["task"]: one["result"] for one in map(json.loads, path.read_text("utf-8").splitlines())}
        done = {task for task, result in last.items() if result not in AGAIN}

    def note(task, **what):
        with lock, path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(dict(task=task, **what), ensure_ascii=False) + "\n")
        noted.add(task)
        if what["result"] != "begun":
            print(what["result"], task, what.get("why", what.get("change", "")), flush=True)

    lab.gather(squad)
    tasks = {}
    for line in lab.lua(TASKS).split(";;"):
        name, kind, communities, precondition, prerequisites, on_complete = line.split("|", 5)
        if only in name and name not in done and (good is None or name in good) and (not kinds or kind in kinds):
            tasks[name] = kind, set(communities.replace(" ", "").split(",")), precondition, prerequisites
    factions = factions or (None, None)  # then each player goes only to their own people
    work = defaultdict(list)  # level, faction -> [(who, id, tasks, simulation)]
    found, communities = set(), defaultdict(list)
    for line in lab.lua(GIVERS).split(";"):
        who, number, level, *_, community = line.split("|")
        faction = community if community in factions else None
        if levels and level not in levels or factions[0] and not faction:
            continue
        if who == "simulation":
            communities[community, level].append(int(number))
        elif who not in found and (mine := [one for one in tasks if one.startswith(who + "_task_")]):
            found.add(who)
            work[level, faction].append((who, int(number), mine, False))
    for name in tasks:
        who = name.split("_task_")[0]
        if who != "simulation" and who not in found and not levels and not factions[0] and not squad:
            note(name, result="nobody gives it", kind=tasks[name][0], precondition=tasks[name][2])
    # A person of a camp offers one thing at random. Everything for a faction goes to one of its people, on a map with many.
    for community in {one for one, _ in communities}:
        mine = [one for one in tasks if one.startswith("simulation_task_") and community in tasks[one][1]]
        level = max((where for one, where in communities if one == community), key=lambda where: len(communities[community, where]))
        for name in mine:
            tasks[name][1].clear()  # not again for another faction
        if mine:
            work[level, community if factions[0] else None].append((community, communities[community, level], mine, True))
    print(sum(len(mine) for all_ in work.values() for *_, mine, _ in all_), "tasks on", len(work), "maps", flush=True)
    queues = {faction: queue.Queue() for faction in factions}
    for place in sorted(work, key=lambda place: -sum(len(mine) for *_, mine, _ in work[place])):
        queues[place[1]].put(place)
    broken = []

    def run(client, faction):
        worker = Worker(lab, client, note, Worker(lab, lab.second, note) if squad else None)
        while not broken:
            try:
                level = queues[faction].get_nowait()[0]
            except queue.Empty:
                return
            numbers = work[level, faction][0][1]
            for one in filter(None, (worker, worker.mate)):
                one.visit(level, *places[numbers[0] if isinstance(numbers, list) else numbers])
            # Every map numbers its people in its own way.
            here = defaultdict(list)
            for line in lab.lua(GIVERS, level).split(";"):
                one, number, where, x, y, z, community = line.split("|")
                if where == level:
                    here[community if one == "simulation" else one].append(int(number))
                    spots[level, int(number)] = x, y, z
            for who, _, mine, sim in work[level, faction]:
                numbers = here[who] if sim else next(iter(here[who]), None)
                if not numbers:
                    for name in mine:
                        note(name, level=level, result="nobody is near", kind=tasks[name][0])
                    continue
                try:
                    serve(worker, level, who, numbers, mine, sim)
                except Exception as error:
                    lab.all_alive()
                    worker.hang_up()
                    for name in mine:
                        if name not in noted:
                            note(name, level=level, result="FAILED", why=f"{who}: {error}"[:300])

    def serve(worker, level, who, numbers, mine, sim):
        if sim:
            giver, hostile = somebody(worker, level, numbers)
            for name in mine:
                if not giver:
                    note(name, level=level, result="an enemy gives it" if hostile else "nobody is near", kind=tasks[name][0])
                    continue
                try:
                    worker.open(giver, level)
                except (RuntimeError, WaitTimeout):  # they have walked away or fallen
                    giver, hostile = somebody(worker, level, numbers)
                    require(giver, "nobody of them is left")
                    worker.open(giver, level)
                lab.lua(f"db.storage[{giver}].dyn_quest_rand = '{name}'", level)
                try:
                    offer(worker, level, giver, [name], True)
                except (RuntimeError, WaitTimeout) as problem:  # the next task may find somebody better
                    lab.all_alive()
                    if name not in noted:
                        note(name, level=level, result="FAILED", why=str(problem)[:300], kind=tasks[name][0])
        else:
            worker.visit(level, *spots[level, numbers])
            enemy = (f"(function() local one = level.object_by_id({numbers}) return one and IsStalker(one) and "
                     f"one:relation(db.actor) == game_object.enemy end)()")
            try:
                wait_for(lambda: worker.client.lua(f"level.object_by_id({numbers}) ~= nil") == "true", f"{who} to appear", 30, 0.5)
            except WaitTimeout as late:
                raise WaitTimeout(f"{late}: {worker.sight(numbers, level)}") from None
            if worker.client.lua(enemy) == "true":
                for name in mine:
                    note(name, level=level, result="an enemy gives it", kind=tasks[name][0])
                return
            worker.open(numbers, level)
            offer(worker, level, numbers, mine, False)
        worker.hang_up()

    def somebody(worker, level, numbers):
        """Of this faction, near a player, and no enemy. -> who, and whether there were enemies"""
        hostile = False
        for number in numbers[::max(1, len(numbers) // 8)]:
            place = lab.lua(f"(function() local p = alife():object({number}) p = p and p.position "
                            f"return p and p.x .. ' ' .. p.y .. ' ' .. p.z or '' end)()", level if worker.level() == level else CORDON).split()
            if not place:
                continue
            worker.visit(level, *place)
            seen = f"(function() local one = level.object_by_id({number}) return one and one:alive() and one:relation(db.actor) or 'none' end)()"
            try:
                relation = wait_for(lambda: (r := worker.client.lua(seen)) != "none" and r, "somebody", 8, 0.5)
            except WaitTimeout:
                continue
            if relation != worker.client.lua("game_object.enemy"):
                return number, hostile
            hostile = True
        return None, hostile

    def offer(worker, level, giver, mine, sim):
        left = set(mine)
        while left:
            now = [one for one in worker.offers(giver) if one in left]
            for name in now:
                left.discard(name)
                worker.attempt(giver, name, tasks[name][0], sim, level)
                worker.open(giver, level)
            if not now:
                break
        for name in left:
            note(name, level=level, result="not offered", kind=tasks[name][0], why=worker.within(WHY.format(name), level))

    places, spots = {}, {}
    for line in lab.lua(GIVERS).split(";"):
        _, number, _, x, y, z, _ = line.split("|")
        places[int(number)] = x, y, z

    def guarded(*who):
        try:
            run(*who)
        except Exception as error:
            broken.append(error)
            traceback.print_exc()

    threads = [threading.Thread(target=guarded, args=who) for who in zip((lab.first,) if squad else (lab.first, lab.second), factions)]
    for one in threads:
        one.start()
    for one in threads:
        one.join()
    print(f"{time.monotonic() - began:.0f} s", flush=True)
    require(not broken, f"the sweep broke: {broken}")

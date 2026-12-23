"""Walks a story with a full client: real roads between maps, real talk windows.

What a player would choose in a dialog is given by the script, so this shows that the
steps follow each other across maps, and not that every phrase is offered.
"""
import time

from travel.common import WaitTimeout, require, wait_for
from travel.host import publish

# level x y z of a person or a smart, as the process of this map knows it
PLACE = """(function()
    local one = get_story_se_object('{0}') or SIMBOARD.smarts_by_names['{0}']
    if not one then return 'none' end
    local level_id, p = game_graph():vertex(one.m_game_vertex_id):level_id(), one.position
    return alife():level_name(level_id) .. ' ' .. p.x .. ' ' .. p.y .. ' ' .. p.z
end)()"""
# Somebody with this name, or who leads the squad that has it
PERSON = """(function()
    local squad = get_story_squad('{0}')
    return get_story_object('{0}') or squad and level.object_by_id(squad:commander_id())
end)()"""
ITEM = """(function()
    for i = 1, 65534 do
        local one = alife():object(i)
        if one and one:section_name() == '{0}' and one.parent_id == 65535 then
            return one.position.x .. ' ' .. one.position.y .. ' ' .. one.position.z
        end
    end
    return 'none'
end)()"""
PRESS = """(function()
    for _, st in pairs(db.storage) do
        if st.object and st.object.name and st.object:name() == '{0}' then
            st.object:use(db.actor)
            return true
        end
    end
    return false
end)()"""
JOURNAL = """(function()
    local all = {}
    for id, task in pairs(task_manager.get_task_manager().task_info) do
        local target = task.current_target and alife_object(task.current_target)
        all[#all + 1] = id .. ' stage ' .. tostring(task.stage) .. ' -> ' .. (target and target:name() .. ' on ' ..
            alife():level_name(game_graph():vertex(target.m_game_vertex_id):level_id()) or 'no target')
    end
    return table.concat(all, ';')
end)()"""
# Everybody of a squad that a task created, as if somebody had beaten them. -> how many it had
FELL = """(function()
    local squad, all = get_story_squad('{0}'), {{}}
    if not squad then return 0 end
    for one in squad:squad_members() do all[#all + 1] = one.id end
    for _, id in ipairs(all) do
        local one = level.object_by_id(id)
        if one and one:alive() then one:kill(one) end
    end
    return #all
end)()"""
# To the free place around a person that is nearest to an arm's length.
STEP_UP = """do
    local to, best, least = vector():set({0}, {1}, {2})
    for vertex in pairs(level.get_nearby_vertices(to, 3)) do
        local place = level.vertex_position(vertex)
        local miss = math.abs(place:distance_to(to) - 1.5)
        if not least or miss < least then best, least = place, miss end
    end
    db.actor:set_actor_position(best or to)
end"""
NEAR = """(function()
    local found
    level.iterate_nearest(db.actor:position(), 8, function(one)
        if one:section() == '{0}' and ({1}) then found = one end
    end)
    if found then {2} end
    return found ~= nil
end)()"""
SHIELD = """do
    if not rawget(_G, 's3_shield') then
        -- The engine asks this first. The callbacks behind it take health themselves.
        local ask = _G.CActor__BeforeHitCallback
        _G.CActor__BeforeHitCallback = function(...)
            if s3_shield ~= 'on' then return ask(...) end
            local blow = select(2, ...)  -- a field of the map strikes in the player's own name
            if blow.type == hit.telepatic and blow.draftsman and blow.draftsman:id() == AC_ID then
                rawset(_G, 's3_psy_blows', (rawget(_G, 's3_psy_blows') or 0) + 1)
            end
            return false
        end
        RegisterScriptCallback('actor_on_update', function()  -- anomalies, radiation and controllers around
            if s3_shield ~= 'on' then return end
            db.actor.health, db.actor.radiation = 1, -1
            arszi_psy.set_psy_health(1)
        end)
    end
    rawset(_G, 's3_shield', '{0}')
end"""


def protect(client, on=True):
    """Nothing hurts this player, here and from the first moment on every next map: there somebody
    may shoot before a script can come. Who is down can neither answer a script nor travel on."""
    each_map = client.lab.root / client.role / "appdata/s3-each-map.lua"
    if on:
        publish(each_map, SHIELD.format("on").encode())
    else:
        each_map.unlink(missing_ok=True)
    client.lua(SHIELD.format("on" if on else "off"))


def press(client, name):
    """A switch near this player."""
    wait_for(lambda: client.lua(PRESS.format(name)) == "true", f"the switch {name} to appear", 20)


class Walk:
    def __init__(self, lab, client):
        self.lab, self.client = lab, client
        protect(client)  # the road is what a walk is about, and not the fights on it

    def level(self):
        return self.client.do("observe")["map"]

    def server(self, code, *values):
        return self.lab.lua(code.format(*values), self.level())

    def move(self, x, y, z):
        self.client.lua(f"db.actor:set_actor_position(vector():set({x}, {y}, {z}))")

    def visit(self, level, x, y, z):
        if level == self.level():
            self.move(x, y, z)
        else:
            began = time.monotonic()
            self.client.send("guide", level, x, y, z)
            require(self.client.result()["map"] == level, "wrong map")
            print(f"{level} in {time.monotonic() - began:.0f} s", flush=True)

    def go(self, name):
        """To a person or a place, on whatever map that is."""
        place = self.server(PLACE, name).split()
        require(len(place) == 4, f"nobody knows {name}")
        self.visit(*place)

    def enter(self, zone):
        """Into a zone of this map."""
        self.client.lua(f"db.actor:set_actor_position(db.zone_by_name['{zone}']:position())")

    def talk(self, name, infos=(), actions=()):
        """Opens the talk window with this person and does what the chosen phrases do. A client's
        task reaches the server only while that window is open. An action may name s3_partner."""
        wait_for(lambda: self.server(PERSON + " ~= nil", name) == "true", f"{name} to appear", 30)
        x, y, z, section = self.server("(function() local one = " + PERSON + " local p = one:position() "
                                       "return p.x .. ' ' .. p.y .. ' ' .. p.z .. ' ' .. one:section() end)()", name).split()
        self.client.lua(STEP_UP.format(x, y, z))
        ask = NEAR.format(section, "one:alive()", "rawset(_G, 's3_partner', found) db.actor:run_talk_dialog(found, false)")
        wait_for(lambda: self.client.lua(ask) == "true", f"the client to see {name}", 20)
        for _ in range(5):  # the server refuses until it knows that this player stands here now
            try:
                wait_for(lambda: self.client.lua("db.actor:is_talking()") == "true", "the talk window", 4)
                break
            except WaitTimeout:
                self.client.lua(ask)
        require(self.client.lua("db.actor:is_talking()") == "true", f"{name} does not talk")
        for info in infos:
            self.client.lua(f"db.actor:give_info_portion('{info}')")
        for action in actions:
            self.client.lua(action)
        time.sleep(1)
        self.client.lua("db.actor:stop_talk()")

    def pick_up(self, section):
        """An item of the world, by hand."""
        place = self.server(ITEM, section).split()
        require(len(place) == 3, f"no {section} on this map")
        self.move(*place)
        take = NEAR.format(section, "true", "db.actor:transfer_item(found, db.actor)")
        wait_for(lambda: self.client.lua(take) == "true", f"{section} to lie there", 20)
        self.has(section)

    def beat(self, squad):
        """Whoever a task wants dead. The fight itself is not what a walk is about."""
        self.go(squad)
        wait_for(lambda: int(self.server(FELL, squad)) == 0, f"the end of {squad}", 60)

    def give(self, section):
        """What some other step would have given."""
        self.client.lua(f"alife_create_item('{section}', db.actor)")
        self.has(section)

    def has(self, section):
        wait_for(lambda: self.client.lua(f"db.actor:object('{section}') ~= nil") == "true", section, 20)

    def journal(self):
        return self.client.lua(JOURNAL).split(";")

    def task(self, name, target=""):
        """Waits for this task, leading to this target."""
        def found():
            return next((one for one in self.journal() if one.startswith(name + " ") and target in one), None)
        try:
            print(wait_for(found, f"{name} {target}", 30), flush=True)
        except WaitTimeout as late:
            raise WaitTimeout(f"{late}; the journal is {self.journal()}") from None

-- QA client that carries out the driver's commands, one at a time. The scenario
-- itself lives in run_travel.py. Files in the sync directory:
--   ROLE-N.cmd  command N, written by the driver
--   ROLE-N.out  its result as key=value lines, ending in "end="
-- Number 0 is the first arrival in a world. A crossing is answered by the Lua
-- state of the world in which the character ends up.
local function arg(name)
    return assert(command_line():match("%-" .. name .. "%s+(%S+)"), "missing -" .. name)
end
local role, run = arg("xrr_role"), arg("s3_run")
local prefix = arg("s3_sync") .. "\\" .. role
local SOUVENIR = "medkit_army"
local key = "s3_travel_identity"
local marker = run .. ":" .. role

local function write(path, value)
    local file = assert(io.open(path, "w"))
    assert(file:write(value))
    assert(file:close())
end

local function read(path)
    local file = io.open(path, "r")
    if not file then return nil end
    local value = file:read("*l")
    file:close()
    return value
end

local function answer(number, result)
    local lines = {}
    for name, value in pairs(result) do lines[#lines + 1] = name .. "=" .. tostring(value) end
    lines[#lines + 1] = "end="
    write(prefix .. "-" .. number .. ".out", table.concat(lines, "\n") .. "\n")
end

-- Dedicated hosts have no xrr_test runner to release the peer gate.
local function release()
    if not XrrNet():IsConnected() or XrrNet():JoinSettling() then return end
    UnregisterScriptCallback("actor_on_update", release)
    XrrPlayers():SetPeerVar("xrr_t_go", "1|1")
end
if level.present() and level.name() ~= "fake_start" then
    RegisterScriptCallback("actor_on_update", release)
    -- Keep random NPC fire out of the health comparison. Never reset HP on join.
    RegisterScriptCallback("actor_on_before_hit", function(hit)
        if hit then hit.power = 0 end
    end)
end

local function live(t)
    if not XrrNet():IsConnected() or not XrrPeering or not db.actor:alive() or XrrPlayers():IsLocalWounded() then
        t.fail("expected a live peer")
    end
end

local function partners()
    local p, names = XrrPlayers(), {}
    for i = 1, p:GetPeerCount() do
        local id = p:GetPeerLocalIdAt(i)
        local obj = id > 0 and level.object_by_id(id)
        if p:IsPeerHostAt(i) then
            names[#names + 1] = "host"
        elseif obj and obj:alive() and p:IsPlayerDummy(id) then
            names[#names + 1] = p:GetPeerNicknameAt(i)
        else
            names[#names + 1] = "loading"
        end
    end
    table.sort(names)
    return table.concat(names, ",")
end

-- Tables made by the engine only reach the main Lua thread, never a test's coroutine.
local function mark_texts(t)
    return t.main(function()
        local texts = {}
        for _, mark in ipairs(map_marks.list()) do texts[#texts + 1] = mark.text end
        table.sort(texts)
        return table.concat(texts, ",")
    end)
end

-- What the player is shown about others: map spots, party panel, marks.
local function shown(t)
    local p, spots = XrrPlayers(), {}
    for i = 1, p:GetPeerCount() do
        local id = p:GetPeerLocalIdAt(i)
        if id > 0 and level.map_has_object_spot(id, "xrr_player_location") ~= 0 then
            spots[#spots + 1] = p:GetPeerNicknameAt(i)
        end
    end
    table.sort(spots)
    return table.concat(spots, ","), xrr_peer_hud.XrrPlayers():GetPeerCount(), mark_texts(t)
end

-- Two real deliveries on Cordon, by the name the driver uses.
local QUESTS = {
    trader = { id = "esc_m_trader_task_3", giver = "m_trader" },
    fanat = { id = "esc_2_12_stalker_fanat_task_2", giver = "esc_2_12_stalker_fanat" },
}

local PART = "prt_i_capacitors"  -- what they ask for. No starting kit has one.

local function journal()
    local list, tasks = {}, task_manager.get_task_manager().task_info
    for name, quest in pairs(QUESTS) do
        if tasks[quest.id] and db.actor:get_task(quest.id, true) then
            list[#list + 1] = name .. ":" .. tostring(tasks[quest.id].stage)
        end
    end
    table.sort(list)
    return table.concat(list, ",")
end

-- Of the only other player.
local function on_map(method)
    local p = XrrPlayers()
    for i = 1, p:GetPeerCount() do
        if not p:IsPeerHostAt(i) then return XrrSquad()[method](XrrSquad(), p:GetPeerNetidAt(i)) end
    end
    return false
end

local commands = {}

-- Everything that has to survive a crossing, as the client sees it.
function commands.observe(t)
    live(t)
    local actor = db.actor
    local gun = actor:item_in_slot(2)
    local items = {}
    actor:iterate_inventory(function(_, item) items[#items + 1] = item:section() end, actor)
    table.sort(items)
    local pos, zone = actor:position(), ""
    for name in pairs(s3_routes.exits()) do
        local exit = s3_routes.zone(name)
        if exit and exit:inside(pos) then zone = name end
    end
    local armed = gun and gun:section() == "wpn_pm"
    local result = {
        marker = XrrPlayers():GetPeerVar(key) == marker, map = level.name(), partners = partners(),
        x = pos.x, y = pos.y, z = pos.z, exit = zone, cash = actor:money(), hp = actor.health,
        items = table.concat(items, ","), wear = armed and gun:condition() or 0,
        rounds = armed and gun:get_ammo_in_magazine() or 0,
    }
    result.mates = modxml_s3_squad.names() or "unknown"
    result.spots, result.panel, result.marks = shown(t)
    result.quests, result.parts = journal(), 0
    for _, section in ipairs(items) do
        if section == PART then result.parts = result.parts + 1 end
    end
    result.ping, result.target = on_map("ShowsPing"), on_map("ShowsTarget")
    t.log(string.format("S3_QUEST quests=%s parts=%d ping=%s target=%s", result.quests, result.parts,
          tostring(result.ping), tostring(result.target)))
    t.log(string.format("S3_SQUAD mates=%s spots=%s panel=%d marks=%s", result.mates, result.spots, result.panel,
          result.marks))
    t.log(string.format("S3_TRAVEL map=%s pos=%.1f,%.1f,%.1f partners=%s cash=%d hp=%.5f items=%d pm=%s ammo=%s",
          result.map, pos.x, pos.y, pos.z, result.partners, result.cash, result.hp, #items,
          tostring(result.wear), tostring(result.rounds)))
    return result
end

function commands.seed(t, cash, wear, hp)
    local actor, peers = db.actor, XrrPlayers()
    if peers:GetPeerVar(key) ~= "" then t.fail("expected a fresh character") end
    peers:SetPeerVar(key, marker)
    t.main(function()
        actor:give_money(tonumber(cash))
        if not actor:object("wpn_pm") then alife_create_item("wpn_pm", actor) end
    end)
    t.wait_until(function() return actor:object("wpn_pm") end, 20, "issued PM")
    t.main(function()
        local gun, old = actor:object("wpn_pm"), actor:item_in_slot(2)
        if not old or old:id() ~= gun:id() then
            if old then actor:move_to_ruck(old) end
            actor:move_to_slot(gun, 2)
        end
        gun:set_condition(tonumber(wear))
        gun:set_ammo_elapsed(5)
        actor:set_health_ex(tonumber(hp))
    end)
    t.wait(4)
    return commands.observe(t)
end

-- Change the inventory. The item passes through this world as an ordinary
-- ground object. The rounds leave through the fire action.
function commands.play(t)
    local actor = db.actor
    if actor:object(SOUVENIR) then t.fail("souvenir already in the inventory") end
    t.main(function() alife_create_item(SOUVENIR, actor) end)
    t.wait_until(function() return actor:object(SOUVENIR) end, 20, "souvenir")
    t.wait(1)
    local id = actor:object(SOUVENIR):id()
    t.main(function() actor:drop_item(level.object_by_id(id)) end)
    t.wait_until(function()
        local item = level.object_by_id(id)
        return item and not item:parent() and not actor:object(SOUVENIR)
    end, 20, "souvenir on the ground")
    t.wait(2)
    t.main(function() actor:take_item(level.object_by_id(id)) end)
    t.wait_until(function() return actor:object(SOUVENIR) end, 20, "souvenir picked up")
    t.log("S3_TRAVEL picked up " .. SOUVENIR)

    local gun, fire = actor:item_in_slot(2), bind_to_dik(key_bindings.kWPN_FIRE)
    local pressed = false
    t.defer(function() if pressed then level.release_action(fire) end end)
    t.main(function() actor:activate_slot(2) end)
    t.wait_until(function()
        local active = actor:active_item()
        return active and active:id() == gun:id()
    end, 20, "drawn PM")
    t.wait(2)
    local before, limit = gun:get_ammo_in_magazine(), time_global() + 20000
    while gun:get_ammo_in_magazine() > before - 2 and time_global() < limit do
        actor:set_actor_direction(0, -1.2)  -- into the sky
        pressed = true
        level.press_action(fire)
        t.wait(0.12)
        level.release_action(fire)
        pressed = false
        t.wait(0.5)
    end
    local spent = before - gun:get_ammo_in_magazine()
    t.log("S3_TRAVEL rounds_spent=" .. spent)
    if spent < 1 then t.fail("no round left the magazine") end
    t.main(function() actor:activate_slot(0) end)
    t.wait(3)
    return commands.observe(t)
end

function commands.roam(t)
    local actor = db.actor
    local start = vector():set(actor:position())
    t.main(function()
        for v in pairs(level.get_nearby_vertices(start, 8)) do
            local p = level.vertex_position(v)
            if t.flat_distance(start, p) > 2 and math.abs(p.y - start.y) < 3 then
                actor:set_actor_position(p)
                return
            end
        end
        error("no walkable point nearby")
    end)
    t.wait(2)
    if t.flat_distance(start, actor:position()) < 1 then t.fail("the player did not move") end
    live(t)
    return commands.observe(t)
end

-- Type it into the chat, as a player does.
function commands.squad(t, ...)
    local line = "/squad " .. table.concat({ ... }, " ")
    t.main(function()
        local box = xrr_chat.get_box()
        box:Open()
        box.input:SetText(line)
        box:Send()
        assert(not box:IsShown(), "chat stayed open")
    end)
    t.wait(1)
    return commands.observe(t)
end

function commands.mark(t, text)
    t.main(function() map_marks.add(level.name(), db.actor:position(), 0, text, map_marks.palette()[1]) end)
    t.wait(1)
    return commands.observe(t)
end

local function giver(t, quest)
    local found
    t.wait_until(function()
        for id = 1, 65534 do
            local obj = level.object_by_id(id)
            if obj and obj:section() == quest.giver and obj:alive() then
                found = obj
                return true
            end
        end
    end, 30, quest.giver)
    return found
end

-- As the task board does, with a known item to deliver.
function commands.take(t, name)
    local quest = QUESTS[name]
    local npc = giver(t, quest)
    t.main(function()
        save_var(db.actor, quest.id .. "_fetch", PART)
        save_var(db.actor, quest.id .. "_fetch_count", 1)
        task_manager.get_task_manager():give_task(quest.id, npc:id())
    end)
    t.wait(1)
    return commands.observe(t)
end

-- What the giver's dialog runs.
function commands.hand_in(t, name)
    local npc = giver(t, QUESTS[name])
    t.main(function()
        assert(dialogs.actor_has_finished_ordered_task(npc, db.actor), "nothing to hand in")
        dialogs.npc_set_finished_task_complete(npc, db.actor)
    end)
    t.wait(1)
    return commands.observe(t)
end

function commands.part(t)
    t.main(function() alife_create_item(PART, db.actor) end)
    t.wait_until(function() return db.actor:object(PART) end, 20, "item to deliver")
    t.wait(1)
    return commands.observe(t)
end

-- With the ping key, at the ground ahead.
function commands.ping(t)
    t.main(function() exec_console_cmd("bind xrr_tag kNUMPAD9") end)
    db.actor:set_actor_direction(0, 0.9)
    t.wait(1)
    t.main(function()
        level.press_action(DIK_keys.DIK_NUMPAD9)
        level.release_action(DIK_keys.DIK_NUMPAD9)
    end)
    t.wait(1)
    return commands.observe(t)
end

-- Follow the only mark on the map.
function commands.follow(t)
    t.main(function() map_marks.select(assert(map_marks.list()[1], "no mark").id) end)
    t.wait(1)
    return commands.observe(t)
end

local function move(t, name, offline)
    return t.main(function()
        local zone, id = s3_routes.zone(name), s3_routes.zone_id(name)
        local se = not zone and offline and id and alife_object(id)
        if not (zone or se) then return false end
        local center = zone and zone:position() or se.position
        local best, distance
        for v in pairs(level.get_nearby_vertices(center, 20)) do
            local p = level.vertex_position(v)
            local d = p:distance_to_sqr(center)
            if (not distance or d < distance) and (not zone or zone:inside(p)) then
                best, distance = p, d
            end
        end
        if not best and zone and zone:inside(center) then best = center end
        if not best then return false end
        db.actor:set_actor_position(best)
        return true
    end)
end

local function reach_exit(t, destination)
    for name, target in pairs(s3_routes.exits()) do
        if target == destination then
            local zone = s3_routes.zone(name)
            if not zone and s3_routes.zone_id(name) and move(t, name, true) then
                -- Approach an offline restrictor via its A-Life position. Wait
                -- for normal streaming before choosing a point in its shape.
                local limit = time_global() + 8000
                repeat
                    t.wait(0.1)
                    zone = s3_routes.zone(name)
                until zone or time_global() >= limit
            end
            if zone and move(t, name, false) then
                t.wait(0.25)
                zone = s3_routes.zone(name)
                if zone and zone:inside(db.actor:position()) then return name end
            end
        end
    end
    t.fail("no reachable exit to " .. destination)
end

-- Ask away from any exit first. The server has to refuse that.
function commands.cross(t, destination)
    local travel = modxml_s3_travel
    if commands.observe(t).exit == "" then
        if not travel.request() then t.fail("could not request travel away from an exit") end
        t.wait_until(function() return travel.state() == "denied" end, 12, "server rejection outside exit")
        live(t)
        t.log("S3_TRAVEL outside denied")
    end
    local name = reach_exit(t, destination)
    t.log("S3_TRAVEL inside " .. name)
    t.wait(2.5)
    if travel.state() ~= "requested" and travel.state() ~= "approved" then
        t.main(function()
            local zone = s3_routes.zone(name)
            assert(zone and zone:inside(db.actor:position()), "moved outside the exit")
            local use = bind_to_dik(key_bindings.kUSE)
            level.press_action(use)
            level.release_action(use)
        end)
        t.log("S3_TRAVEL exit use")
    end
    t.wait_until(function() return travel.state() == "approved" end, 75, "server route approval")
    t.wait(1e6) -- The game module owns teardown, reconnect and the new VM.
end

local function probe(t)
    t.wait(4)
    local number = tonumber(read(prefix .. ".seq") or 0)
    answer(number, commands.observe(t))
    while true do
        number = number + 1
        local line
        t.wait_until(function()
            live(t)
            line = read(prefix .. "-" .. number .. ".cmd")
            return line
        end, 1200, "command " .. number)
        write(prefix .. ".seq", number)
        local words = {}
        for word in line:gmatch("%S+") do words[#words + 1] = word end
        if words[1] == "done" then
            answer(number, commands.observe(t))
            return
        end
        answer(number, assert(commands[words[1]], "unknown command")(t, unpack(words, 2)))
    end
end

return { peer = probe, timeout = 3000, join_timeout = 180 }

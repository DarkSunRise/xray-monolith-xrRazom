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

local function learned()
    local names = {}
    for name, entry in pairs(game_statistics.actor_achievements) do
        if entry.unlocked then names[#names + 1] = name end
    end
    for _, note in ipairs({ "encyclopedia__notes_letter_rf_tip_controller", "encyclopedia__notes_letter_rf_tip_burer",
                            "encyclopedia__notes_letter_letter_to_outside", "encyclopedia__notes_letter_mercenary" }) do
        if ui_pda_encyclopedia_tab.is_unlocked_note(note) then names[#names + 1] = note end
    end
    table.sort(names)
    return table.concat(names, "+")
end

-- Dedicated hosts have no xrr_test runner to release the peer gate.
local function release()
    if not XrrNet():IsConnected() or XrrNet():JoinSettling() then return end
    UnregisterScriptCallback("actor_on_update", release)
    XrrPlayers():SetPeerVar("xrr_t_go", "1|1")
end
if level.present() and level.name() ~= "fake_start" and not s3_qa.hooked then
    s3_qa.hooked = true  -- this file is read again for every command
    RegisterScriptCallback("actor_on_update", release)
    -- Counts what other players did.
    RegisterScriptCallback("actor_on_before_hit", function(hit)
        if hit and hit.draftsman and hit.draftsman:id() == db.actor:id() and hit.power > 0 then
            s3_qa.wounds = (s3_qa.wounds or 0) + 1
        end
    end)
    -- Keep random NPC fire out of the health comparison. Never reset HP on join.
    if not command_line():find("%-s3_fight") then
        RegisterScriptCallback("actor_on_before_hit", function(hit)
            if hit then hit.power = 0 end
        end)
    end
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
    -- Takes a package to another map. s3_test_host.script makes every ordinary stalker offer it.
    courier = { id = "simulation_task_48" },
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

-- Story progress of these tests, and marked stashes.
local STORY = { "story", "tale" }

local function known()
    local list = {}
    for _, name in ipairs(STORY) do
        if db.actor:has_info("s3_test_" .. name) then list[#list + 1] = name end
    end
    return table.concat(list, ",")
end

local function stashes()
    local count = 0
    for _, spot in pairs(level.map_get_all_object_spots()) do
        if spot.spot_type == "treasure" then count = count + 1 end
    end
    return count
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

-- Only on the crowd's fighter. Uses the same weapon and fire action as Combat.ps1.
function commands.fight(t, target)
    local file = assert(io.open(arg("s3_fight"), "r"))
    local source = file:read("*a")
    file:close()
    local combat = assert(loadstring(source, "@combat.lua"))("hybrid")
    if not target then
        combat.equip(t)
        return commands.observe(t)
    end
    local id = tonumber(target)
    t.wait_until(function() return level.object_by_id(id) ~= nil end, 12, "server bandit")
    local spent = combat.shoot(t, id, assert(db.actor:active_item()))
    local seen = commands.observe(t)
    seen.spent = spent
    return seen
end

-- Everything that has to survive a crossing, as the client sees it.
function commands.observe(t, fallen_too)
    if not fallen_too then live(t) end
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
    result.known = learned()
    result.respect = t.main(function() return relation_registry.community_goodwill("dolg", db.actor:id()) end)
    result.manholes = txr_routes.is_route_discovered("agr", "agr_u")
    result.spots, result.panel, result.marks = shown(t)
    result.quests, result.parts, result.packages = journal(), 0, 0
    for _, section in ipairs(items) do
        if section == PART then result.parts = result.parts + 1 end
        if section:find("^quest_package_") then result.packages = result.packages + 1 end
    end
    result.wounds = s3_qa.wounds or 0
    result.infos, result.stashes = known(), t.main(stashes)
    result.ping, result.target = on_map("ShowsPing"), on_map("ShowsTarget")
    t.log(string.format("S3_QUEST quests=%s parts=%d ping=%s target=%s", result.quests, result.parts,
          tostring(result.ping), tostring(result.target)))
    t.log(string.format("S3_PROGRESS infos=%s stashes=%d", result.infos, result.stashes))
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
    t.wait_until(function()
        local gun = actor:item_in_slot(2)
        return gun and gun:section() == "wpn_pm" and gun:get_ammo_in_magazine() == 5 and
            math.abs(gun:condition() - tonumber(wear)) < 0.001
    end, 10, "starting pistol equipped")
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

function commands.learn(t, name)
    t.main(function() db.actor:give_info_portion("s3_test_" .. name) end)
    return commands.observe(t)
end

function commands.unlearn(t, name)
    t.main(function() db.actor:disable_info_portion("s3_test_" .. name) end)
    return commands.observe(t)
end

-- As a looted PDA does. A stash may turn out empty, then the next one is tried.
function commands.reveal(t)
    local before, tried = t.main(stashes), 0
    for id, content in pairs(treasure_manager.caches) do
        if content == false and alife_object(id) then
            tried = tried + 1
            t.main(function() XrrPda():SendPdaStashReveal(id, "s3 test") end)
            t.wait(1)
            if t.main(stashes) > before or tried == 10 then break end
        end
    end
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

-- From the first stalker around who offers it, as the talk window asks and accepts.
function commands.courier(t)
    local id, tried = QUESTS.courier.id, 0
    for npc_id = 1, 65534 do
        local npc = level.object_by_id(npc_id)
        if npc and npc:section():find("^sim_default_stalker") and npc:alive() then
            tried = tried + 1
            t.main(function() XrrAlife():SendQuestListRequest(npc_id) end)
            t.wait(1)
            for _, offered in ipairs(axr_task_manager.available_tasks[npc_id] or {}) do
                if offered == id then
                    t.main(function() task_manager.get_task_manager():give_task(id, npc_id) end)
                    t.wait(1)
                    return commands.observe(t)
                end
            end
        end
    end
    t.fail("no courier's task from " .. tried .. " stalkers")
end

-- As the PDA does.
function commands.cancel(t, name)
    t.main(function() task_manager.get_task_manager():set_task_cancelled(QUESTS[name].id) end)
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

-- Walks up to the giver and opens the talk window as the use key does.
function commands.talk(t, name)
    local npc = giver(t, QUESTS[name])
    t.main(function()
        local target, best, distance = npc:position()
        for v in pairs(level.get_nearby_vertices(target, 3)) do
            local p = level.vertex_position(v)
            local d = math.abs(p:distance_to(target) - 1.5)
            if not distance or d < distance then best, distance = p, d end
        end
        -- current() reloads this file for each command. The runner survives it.
        t.talk_home = t.talk_home or vector():set(db.actor:position())
        db.actor:set_actor_position(assert(best, "no place next to the giver"))
        local look = vector():set(target):sub(best)
        db.actor:set_actor_direction(-look:getH(), 0)
    end)
    t.wait(2)
    t.main(function() db.actor:run_talk_dialog(npc, false) end)
    t.wait_until(function() return db.actor:is_talking() end, 20, "talk window")
    t.wait(1)
    return commands.observe(t)
end

function commands.press(t, key)
    t.main(function()
        level.press_action(DIK_keys["DIK_" .. key])
        level.release_action(DIK_keys["DIK_" .. key])
    end)
    t.wait(1)
    return commands.observe(t)
end

function commands.hang_up(t)
    t.main(function()
        db.actor:stop_talk()
        if t.talk_home then db.actor:set_actor_position(t.talk_home) end
        t.talk_home = nil
    end)
    t.wait(1)
    return commands.observe(t)
end

function commands.shot(t, name)
    t.main(function() exec_console_cmd("screenshot " .. name) end)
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

local function reach_exit(t, destination, only)
    for name, target in pairs(s3_routes.exits()) do
        if target == destination and (not only or name == only) then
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

-- The server is about to stop without a word. The game goes back to the menu by
-- itself, where the QA runner connects again once the driver allows it.
function commands.outage(t)
    t.log("S3_TRAVEL waits for the outage")
    t.wait(1e6)
end

-- Through the menu's "quit to the main menu". Whoever comes back answers this command.
function commands.leave(t)
    t.main(function()
        XrrNet():EndSession()
        exec_console_cmd("disconnect")
    end)
    t.wait(1e6)
end

-- A bullet of this player reaches the only other one.
function commands.shoot(t)
    local p = XrrPlayers()
    t.main(function()
        for i = 1, p:GetPeerCount() do
            local target = not p:IsPeerHostAt(i) and level.object_by_id(p:GetPeerLocalIdAt(i))
            if target then
                local bullet = hit()
                bullet.draftsman, bullet.type, bullet.power, bullet.impulse = db.actor, hit.fire_wound, 0.3, 1
                bullet.direction = vector():set(0, 0, 1)
                bullet:bone("bip01_spine")
                target:hit(bullet)
                return
            end
        end
        error("nobody to shoot at")
    end)
    t.wait(2)
    return commands.observe(t)
end

-- Lua written by the driver, on the main thread. Its result is "value".
function commands.lua(t, path)
    local value = t.main(function() return s3_qa.run(path) end)
    local seen = commands.observe(t, true)
    seen.value = value
    return seen
end

-- Waits for the emission that this map runs.
function commands.emission(t)
    t.wait_until(function() return surge_manager.is_started() end, 240, "an emission")
    t.log("S3_TRAVEL emission at " .. level.get_time_hours() .. ":" .. level.get_time_minutes())
    return commands.observe(t)
end

function commands.calm(t)
    t.wait_until(function() return not surge_manager.is_started() end, 400, "the end of the emission")
    return commands.observe(t)
end

-- Away from any camp. The co-op may first leave the player wounded for a while.
function commands.die(t)
    local before = game_statistics.get_statistic_count("deaths")
    t.main(function() db.actor:kill(db.actor) end)
    t.wait(1)
    -- GAMMA protects whoever has just come back to life for 10 s, and drops this death
    local spared = t.main(function()
        return not XrrPlayers():IsLocalWounded() and db.actor.health > 0.9
            and game_statistics.get_statistic_count("deaths") == before
    end)
    if spared then
        t.wait(11)
        t.main(function() db.actor:kill(db.actor) end)
        t.wait(1)
    end
    t.wait_until(function()
        return not XrrPlayers():IsLocalWounded() and game_statistics.get_statistic_count("deaths") > before
    end, 240, "a return to life")
    t.wait(3)
    return commands.observe(t)
end

-- Where a guide of the game would bring the player. Ends like an exit.
function commands.guide(t, destination, x, y, z, retry)
    local function ask()
        local graph, vertex = game_graph(), 0
        while alife():level_name(graph:vertex(vertex):level_id()) ~= destination do vertex = vertex + 1 end
        -- Only skip the guide's fade on the hidden QA client. The normal
        -- ChangeLevel request, server decision and reconnect are still required.
        local animate = not command_line():find("%-s3_headless") or command_line():find("%-s3_stock_loading") ~= nil
        ChangeLevel(vector():set(tonumber(x), tonumber(y), tonumber(z)), 1, vertex, vector():set(0, 0, 0), animate)
    end
    t.main(ask)
    if retry == "crowd" then
        -- A native exit can race the guide. Wait for the map's decision,
        -- then respect its 2 s cooldown after a refusal.
        local state = modxml_s3_travel.state
        for attempt = 1, 3 do
            t.wait_until(function() return state() == "approved" or state() == "denied" end, 35, "guide decision")
            if state() == "approved" then break end
            t.wait(2.2)
            if state() == "approved" then break end
            assert(attempt < 3, "guide refused three times")
            t.log("S3_TRAVEL retry guide after denied exit")
            t.main(ask)
            -- ChangeLevel can take several seconds to send the request.
            t.wait_until(function() return state() ~= "denied" end, 12, "guide retry")
        end
    end
    t.wait(1e6)
end

-- An achievement, a note of the PDA and the respect of Duty.
function commands.earn(t, achievement, note)
    t.main(function()
        game_achievements[achievement .. "_rewards"]()
        ui_pda_encyclopedia_tab.unlock_note(note)
        relation_registry.change_community_goodwill("dolg", db.actor:id(), 50)
    end)
    t.wait(3)
    return commands.observe(t)
end

-- What a guide does for money.
function commands.road(t, from, to)
    t.main(function() txr_routes.open_route(from, to) end)
    t.wait(2)
    return commands.observe(t)
end

-- An underground has only the native transitions of the engine. Step into one.
function commands.step(t, x, y, z)
    t.main(function() db.actor:set_actor_position(vector():set(tonumber(x), tonumber(y), tonumber(z))) end)
    t.wait_until(function() return modxml_s3_travel.state() ~= "idle" end, 30, "the native transition to ask the server")
    t.log("S3_TRAVEL native " .. modxml_s3_travel.state())
    t.wait(1e6)
end

-- The exit is real, but the world has no such map.
function commands.closed(t, destination)
    local name = reach_exit(t, destination)
    local denied = false
    t.wait_until(function()
        local state = modxml_s3_travel.state()
        denied = denied or state == "denied"
        if not denied and state ~= "requested" then modxml_s3_travel.request() end
        return denied
    end, 30, "refusal at a closed exit")
    t.wait(1)
    t.log("S3_TRAVEL closed " .. name)
    return commands.observe(t)
end

-- Ask away from any exit first. The server has to refuse that.
function commands.cross(t, destination, only)
    local travel = modxml_s3_travel
    if commands.observe(t).exit == "" then
        if not travel.request() then t.fail("could not request travel away from an exit") end
        t.wait_until(function() return travel.state() == "denied" end, 12, "server rejection outside exit")
        live(t)
        t.log("S3_TRAVEL outside denied")
    end
    local name = reach_exit(t, destination, only)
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

-- The commands as they are in this file now, so that a driver can change them while the game runs.
local function current()
    local file = assert(io.open(arg("xrr_test"):gsub('"', ""), "r"))
    local text = file:read("*a")
    file:close()
    return assert(loadstring(text, "@travel.lua"))().commands
end

local function carry_out(t, words)
    local ok, result = pcall(function()
        return assert(current()[words[1]], "unknown command")(t, unpack(words, 2))
    end)
    if ok then return result end
    return { error = type(result) == "table" and "failed, see FAIL in the client's log" or tostring(result):gsub("[\r\n]+", " ") }
end

local function probe(t)
    local patience = tonumber(command_line():match("%-s3_idle%s+(%d+)")) or 1200
    local number = tonumber(read(prefix .. ".seq") or 0)
    -- release() already waits for bulk spawn and the equipment restore. A
    -- returning player must also have the original identity and a squad snapshot.
    local squad = command_line():find("%-s3_ingame")
    t.wait_until(function()
        return db.actor and XrrNet():IsConnected() and not XrrNet():JoinSettling() and
            (number == 0 or XrrPlayers():GetPeerVar(key) == marker) and (not squad or modxml_s3_squad.names() ~= nil)
    end, 20, "character and squad restored")
    answer(number, commands.observe(t))
    while true do
        number = number + 1
        local line
        t.wait_until(function()
            -- Who lies wounded or dead comes back to life by the rules of the game.
            if not XrrNet():IsConnected() or not XrrPeering then t.fail("expected a connected peer") end
            line = read(prefix .. "-" .. number .. ".cmd")
            return line
        end, patience, "command " .. number)
        write(prefix .. ".seq", number)
        local words = {}
        for word in line:gmatch("%S+") do words[#words + 1] = word end
        if words[1] == "done" then
            answer(number, commands.observe(t))
            return
        end
        answer(number, carry_out(t, words))
    end
end

return { peer = probe, commands = commands, timeout = 1e6, join_timeout = 180 }

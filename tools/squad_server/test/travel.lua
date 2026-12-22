-- QA-only client probe for a cold connection or the in-game exit.
-- The sync directory holds observations and barriers, never character input.
local function arg(name)
    return assert(command_line():match("%-" .. name .. "%s+(%S+)"), "missing -" .. name)
end
local role, phase, run = arg("xrr_role"), arg("s3_phase"), arg("s3_run")
local traveller = role == "peer1"
local ingame = (" " .. command_line() .. " "):find("%s%-s3_ingame%s")
assert(traveller or role == "peer2")
assert(run:match("^[%w_%-]+$"))
local sync = arg("s3_sync") .. "\\"
-- What each phase follows, and where it happens.
local PHASES = {
    seed    = { map = "l01_escape" },
    arrival = { map = "l02_garbage", after = "seed" },
    rejoin  = { map = "l02_garbage", after = "arrival" },
    back    = { map = "l01_escape", after = "arrival" },
}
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

-- Each world starts a fresh VM even when the process and command line survive.
if ingame and traveller and phase == "seed" and level.present() then
    if level.name() == PHASES.arrival.map then
        phase = "arrival"
    elseif level.name() == PHASES.back.map and read(sync .. "arrival-peer1.snapshot") then
        phase = "back"
    end
end
assert(PHASES[phase] and (traveller or phase == "seed"))
local map, prefix = PHASES[phase].map, sync .. phase .. "-" .. role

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
    if not XrrNet():IsConnected() or not XrrPeering or level.name() ~= map or
       not db.actor:alive() or XrrPlayers():IsLocalWounded() then
        t.fail("expected a live peer on " .. map)
    end
end

local function partner()
    local p = XrrPlayers()
    if p:GetPeerCount() ~= 1 or p:IsPeerHostAt(1) then return false end
    local id = p:GetPeerLocalIdAt(1)
    local obj = id > 0 and level.object_by_id(id)
    return obj and obj:alive() and p:IsPlayerDummy(id) and
           p:GetPeerNicknameAt(1):lower() == (traveller and "squadqa2" or "squadqa1")
end

local function seed(t)
    local actor, peers = db.actor, XrrPlayers()
    if peers:GetPeerVar(key) ~= "" then t.fail("expected a fresh character") end
    peers:SetPeerVar(key, marker)
    t.main(function()
        actor:give_money(traveller and 1301 or 2702)
        if not actor:object("wpn_pm") then alife_create_item("wpn_pm", actor) end
    end)
    t.wait_until(function() return actor:object("wpn_pm") end, 20, "issued PM")
    t.main(function()
        local gun, old = actor:object("wpn_pm"), actor:item_in_slot(2)
        if not old or old:id() ~= gun:id() then
            if old then actor:move_to_ruck(old) end
            actor:move_to_slot(gun, 2)
        end
        gun:set_condition(traveller and 0.91 or 0.85)  -- GAMMA repairs below 83% on pickup
        gun:set_ammo_elapsed(5)
    end)
    t.wait_until(partner, 360, "live partner on Cordon")
    if traveller then t.main(function() actor:set_health_ex(0.78) end) end
    t.wait(4)
    if not partner() then t.fail("partner vanished before travel") end
    t.log("S3_TRAVEL roster=2 host_avatar=0")
end

-- Everything that has to survive a crossing, as the client sees it.
local function observe(t)
    live(t)
    local actor = db.actor
    if XrrPlayers():GetPeerVar(key) ~= marker then t.fail("wrong character marker") end
    local gun = actor:item_in_slot(2)
    if not gun or gun:section() ~= "wpn_pm" then t.fail("PM missing from slot 2") end
    local items = {}
    actor:iterate_inventory(function(_, item) items[#items + 1] = item:section() end, actor)
    table.sort(items)
    local rounds = gun:get_ammo_in_magazine()
    t.log(string.format("S3_TRAVEL phase=%s map=%s cash=%d hp=%.5f items=%d pm=%.3f slot=2 ammo=%d",
          phase, map, actor:money(), actor.health, #items, gun:condition(), rounds))
    return { hp = actor.health, wear = gun:condition(),
             state = table.concat({ marker, actor:money(), rounds, table.concat(items, ",") }, "|") }
end

local function expect_same(t, was, now, moment)
    if was.state ~= now.state then t.fail("money, rounds or inventory changed " .. moment) end
    if math.abs(was.wear - now.wear) > 0.002 then t.fail("PM wear changed " .. moment) end
    if traveller and math.abs(was.hp - now.hp) > 0.02 then t.fail("health changed " .. moment) end
end

local function save_snapshot(seen)
    write(prefix .. ".snapshot", seen.hp .. "|" .. seen.wear .. "|" .. seen.state)
end

local function load_snapshot(name)
    local hp, wear, state = (read(sync .. name .. "-peer1.snapshot") or ""):match("^([%d%.]+)|([%d%.]+)|(.+)$")
    return { hp = tonumber(hp), wear = tonumber(wear), state = state }
end

-- Change the inventory on the second map. The item passes through that world
-- as an ordinary ground object. The rounds leave through the fire action.
local function play_on_garbage(t)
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
end

local function stay(t)
    t.wait_until(function()
        live(t)
        return XrrPlayers():GetPeerCount() == 0
    end, 360, "traveller to leave Cordon")
    local actor = db.actor
    local start = vector():set(actor:position())
    t.main(function()
        for i = 0, 7 do
            local angle = i * math.pi / 4
            local dir = vector():set(math.cos(angle), 0, math.sin(angle))
            local v = level.vertex_in_direction(actor:level_vertex_id(), dir, 4)
            if v and v >= 0 and v < 4294967295 and t.flat_distance(start, level.vertex_position(v)) > 2 then
                actor:set_actor_position(level.vertex_position(v))
                return
            end
        end
        error("no reachable Cordon node")
    end)
    t.wait(2)
    live(t)
    local moved = t.flat_distance(start, actor:position())
    if moved < 1 or XrrPlayers():GetPeerCount() ~= 0 then t.fail("Cordon movement failed") end
    t.log(string.format("S3_TRAVEL alone map=%s moved=%.2f", level.name(), moved))
    write(prefix .. ".alone", run)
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

local function cross(t, destination)
    local travel = modxml_s3_travel
    if not travel.request() then t.fail("could not request travel away from an exit") end
    t.wait_until(function() return travel.state() == "denied" end, 12, "server rejection outside exit")
    live(t)
    t.log("S3_TRAVEL outside denied")
    local name = reach_exit(t, destination)
    t.log("S3_TRAVEL inside " .. name)
    t.wait(1.5)
    if travel.state() == "denied" then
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

local function released()
    return read(prefix .. ".go") == run
end

local function probe(t)
    t.wait(4)
    live(t)
    local after = PHASES[phase].after
    if phase == "seed" then seed(t) end
    if phase == "back" then t.wait_until(partner, 60, "partner who stayed on Cordon") end
    if after == "seed" or phase == "rejoin" then
        if XrrPlayers():GetPeerCount() ~= 0 then t.fail("unexpected player on Garbage") end
    end
    local initial = observe(t)
    if after then expect_same(t, load_snapshot(after), initial, "between " .. after .. " and " .. phase) end
    if ingame and phase == "arrival" then
        play_on_garbage(t)
        initial = observe(t)
    end
    if traveller then save_snapshot(initial) end
    write(prefix .. ".ready", run)
    if not traveller then
        stay(t)
        if ingame then
            t.wait_until(function() live(t); return partner() end, 900, "traveller back on Cordon")
            write(prefix .. ".reunited", run)
        end
    end
    local start = time_global()
    t.wait_until(function()
        live(t)
        if not traveller and not ingame and XrrPlayers():GetPeerCount() ~= 0 then
            t.fail("unexpected return to Cordon")
        end
        return released()
    end, 1200, "external release " .. phase .. " " .. role)
    expect_same(t, initial, observe(t), "during hold")
    t.log("S3_TRAVEL PASS run=" .. run .. " phase=" .. phase .. " held_ms=" .. (time_global() - start))
    if ingame and traveller and phase ~= "back" then
        cross(t, phase == "seed" and PHASES.arrival.map or PHASES.back.map)
    end
end

return { peer = probe, timeout = 2100, join_timeout = 180 }

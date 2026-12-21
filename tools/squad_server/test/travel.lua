-- QA-only client probe for a cold connection or the in-game exit.
-- The sync directory holds observations and barriers, never character input.
local function arg(name)
    return assert(command_line():match("%-" .. name .. "%s+(%S+)"), "missing -" .. name)
end
local role, phase, run = arg("xrr_role"), arg("s3_phase"), arg("s3_run")
local traveller = role == "peer1"
local ingame = (" " .. command_line() .. " "):find("%s%-s3_ingame%s")
-- Each world starts a fresh VM even when the process and command line survive.
if ingame and traveller and phase == "seed" and level.present() and level.name() == "l02_garbage" then
    phase = "arrival"
end
assert(traveller or role == "peer2")
assert(phase == "seed" or (traveller and (phase == "arrival" or phase == "rejoin")))
assert(run:match("^[%w_%-]+$"))
local prefix = arg("s3_sync") .. "\\" .. phase .. "-" .. role
local snapshot = arg("s3_sync") .. "\\seed-peer1.snapshot"
local map = phase == "seed" and "l01_escape" or "l02_garbage"
local marker = run .. ":" .. role
local key = "s3_travel_identity"
local wear = traveller and 91 or 85  -- GAMMA repairs weapons below 83% on pickup.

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
        gun:set_condition(wear / 100)
        gun:set_ammo_elapsed(5)
    end)
    t.wait_until(partner, 360, "live partner on Cordon")
    if traveller then t.main(function() actor:set_health_ex(0.78) end) end
    t.wait(4)
    if not partner() then t.fail("partner vanished before travel") end
    t.log("S3_TRAVEL roster=2 host_avatar=0")
end

local function inspect(t, initial)
    live(t)
    local actor, peers = db.actor, XrrPlayers()
    if peers:GetPeerVar(key) ~= marker then t.fail("wrong character marker") end
    local gun = actor:item_in_slot(2)
    if not gun or gun:section() ~= "wpn_pm" then t.fail("PM missing from slot 2") end
    local items = {}
    actor:iterate_inventory(function(_, item)
        items[#items + 1] = item:section()
    end, actor)
    table.sort(items)
    local hp = actor.health
    t.log(string.format("S3_TRAVEL phase=%s map=%s cash=%d hp=%.5f items=%d pm=%.3f slot=2 ammo=%d",
          phase, map, actor:money(), hp, #items, gun:condition(), gun:get_ammo_in_magazine()))
    if math.abs(gun:condition() - wear/100) > 0.001 or gun:get_ammo_in_magazine() ~= 5 then
        t.fail("wrong PM wear or magazine")
    end
    local state = table.concat({marker, actor:money(), table.concat(items, ",")}, "|")
    if initial and initial ~= state then t.fail("money or inventory changed during hold") end
    if not traveller then return state end
    if phase == "seed" then
        if math.abs(hp - 0.78) > 0.02 then t.fail("seed health drift") end
        if not initial then write(snapshot, tostring(hp) .. "|" .. state) end
    else
        if peers:GetPeerCount() ~= 0 then t.fail("unexpected player on Garbage") end
        local before, expected = (read(snapshot) or ""):match("^([%d%.]+)|(.+)$")
        if expected ~= state then t.fail("money or inventory changed") end
        if math.abs(hp - tonumber(before)) > 0.02 then t.fail("health changed") end
    end
    return state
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

local function lookup(name)
    local id = get_story_object_id(name)
    return (db.zone_by_name and db.zone_by_name[name]) or (id and level.object_by_id(id)), id
end

local function move(t, name, offline)
    return t.main(function()
        local zone, id = lookup(name)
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

local function reach_exit(t)
    for i = 1, 2 do
        local name = "esc_space_restrictor_to_garbage_" .. i
        local zone, id = lookup(name)
        if not zone and id and move(t, name, true) then
            -- Approach an offline restrictor via its A-Life position. Wait
            -- for normal streaming before choosing a point in its shape.
            local limit = time_global() + 8000
            repeat
                t.wait(0.1)
                zone = lookup(name)
            until zone or time_global() >= limit
        end
        if zone and move(t, name, false) then
            t.wait(0.25)
            zone = lookup(name)
            if zone and zone:inside(db.actor:position()) then return name end
        end
    end
    t.fail("no reachable Cordon to Garbage restrictor")
end

local function cross(t)
    local travel = modxml_s3_travel
    if not travel.request() then t.fail("could not request travel from the village") end
    t.wait_until(function() return travel.state() == "denied" end, 12, "server rejection outside exit")
    live(t)
    t.log("S3_TRAVEL outside denied")
    local name = reach_exit(t)
    t.log("S3_TRAVEL inside " .. name)
    t.wait(1.5)
    if travel.state() == "denied" then
        t.main(function()
            local zone = lookup(name)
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
    live(t)
    if phase == "seed" then seed(t) end
    local initial = inspect(t)
    write(prefix .. ".ready", run)
    if not traveller then stay(t) end
    local start = time_global()
    t.wait_until(function()
        live(t)
        if not traveller and XrrPlayers():GetPeerCount() ~= 0 then t.fail("unexpected return to Cordon") end
        return read(prefix .. ".go") == run
    end, 1200, "external release " .. phase .. " " .. role)
    inspect(t, initial)
    t.log("S3_TRAVEL PASS run=" .. run .. " phase=" .. phase .. " held_ms=" .. (time_global() - start))
    if ingame and traveller and phase == "seed" then cross(t) end
end

return { peer = probe, timeout = 2100, join_timeout = 180 }

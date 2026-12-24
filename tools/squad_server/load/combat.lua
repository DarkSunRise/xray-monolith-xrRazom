-- Peer half of Combat.ps1. The QA fixture gives the player a loaded rifle
-- and places the two combatants. All shots go through the bound fire action.
local function arg(key)
    return command_line():match("%-" .. key .. "%s+(%S+)")
end
local hybrid = ... == "hybrid"
local run, others = arg("s3_combat"), tonumber(arg("s3_others"))
if not hybrid then assert(#run == 16 and run:match("^[a-f0-9]+$") and others >= 0 and others <= 99) end
local dual, role = arg("s3_dual") == "1", arg("xrr_role")
if dual then assert(others > 0 and (role == "peer1" or role == "peer2"), "invalid dual roster") end
local suffix = dual and "-" .. role or ""

-- A dedicated server has no host-side xrr_test runner to open the peer gate.
local function release()
    if not XrrNet():IsConnected() or XrrNet():JoinSettling() then return end
    UnregisterScriptCallback("actor_on_update", release)
    XrrPlayers():SetPeerVar("xrr_t_go", "1|1")
end
if not hybrid and level.present() and level.name() ~= "fake_start" then
    RegisterScriptCallback("actor_on_update", release)
end

local function ready()
    local players, seen = XrrPlayers(), {}
    if players:GetPeerCount() ~= others then return false end
    for i = 1, others do
        local id = players:GetPeerLocalIdAt(i)
        local obj = id > 0 and level.object_by_id(id)
        if not obj or not obj:alive() or not players:IsPlayerDummy(id) or players:IsPeerHostAt(i) or seen[id] then
            return false
        end
        seen[id] = true
    end
    return true
end

local function result(t)
    if not XrrNet():IsConnected() or not db.actor:alive() or XrrPlayers():IsLocalWounded() then
        t.fail("player disconnected, killed or wounded")
    end
    if hybrid then return end
    local val = XrrPlayers():GetPeerVar("s3c_result"):match("^" .. run .. ":(.*)$") or ""
    if val == "fail" then t.fail("dedicated server rejected encounter, see s3-combat-" .. run .. suffix .. ".log") end
    return val
end

local function equip(t)
    local a, name = db.actor, "wpn_ak74"
    t.main(function()
        if not a:object(name) then alife_create_item(name, a) end
    end)
    t.wait_until(function() return a:object(name) end, 15, "QA rifle")
    local gun = a:object(name)
    local id = gun:id()
    t.main(function()
        local slot = (ini_sys:r_float_ex(name, "slot") or 2) + 1
        local old = a:item_in_slot(slot)
        if old and old:id() ~= id then a:move_to_ruck(old) end
        gun:set_condition(1)
        gun:set_ammo_elapsed(30)
        if not old or old:id() ~= id then a:move_to_slot(gun, slot) end
        a:activate_slot(slot)
    end)
    t.wait_until(function()
        local active = a:active_item()
        return active and active:id() == id and active:get_ammo_in_magazine() > 0
    end, 15, "drawn, loaded AK74")
    t.wait(2)
    t.log("rifle id=" .. id .. " ammo=" .. gun:get_ammo_in_magazine())
    return gun
end

local function shoot(t, target, gun)
    local fire = bind_to_dik(key_bindings.kWPN_FIRE)
    local pressed = false
    t.defer(function() if pressed then level.release_action(fire) end end)
    local before = gun:get_ammo_in_magazine()
    local until_ms, next_press, attempts = time_global() + 20000, 0, 0
    while time_global() < until_ms do
        result(t)
        local npc = level.object_by_id(target)
        if not npc or not npc:alive() or gun:get_ammo_in_magazine() == 0 then break end
        local pos = npc:bone_position("bip01_head")
        local dir = vector():sub(pos, device().cam_pos)
        -- CCameraFirstEye uses getXYZi, both angles oppose Fvector's HP.
        db.actor:set_actor_direction(-dir:getH(), -dir:getP())
        t.wait(0.04)
        local obj = level.get_target_obj()
        if obj and obj:id() == target and obj:alive() and time_global() >= next_press then
            attempts = attempts + 1
            pressed = true
            level.press_action(fire)
            t.wait(0.12)
            level.release_action(fire)
            pressed = false
            next_press = time_global() + 120
        end
    end
    local spent = before - gun:get_ammo_in_magazine()
    t.log("target=" .. target .. " fire_actions=" .. attempts .. " rounds_spent=" .. spent)
    if attempts == 0 or spent < 1 then t.fail("no actual round fired at the bandit") end
    return spent
end

if hybrid then return { equip = equip, shoot = shoot } end

local function take(t, target)
    local item, section
    t.wait_until(function()
        local id, name = result(t):match("^loot:(%d+):(.+)$")
        item, section = tonumber(id), name
        local npc = level.object_by_id(target)
        local obj = item and level.object_by_id(item)
        local parent = obj and obj:parent()
        return npc and not npc:alive() and parent and parent:id() == target and obj:section() == section
    end, 15, "same corpse and loot ID on both sides")
    t.log("corpse=" .. target .. " item=" .. item .. " section=" .. section)
    t.main(function()
        local body = level.object_by_id(target)
        local dir = vector():sub(db.actor:position(), body:position())
        dir.y = 0
        if dir:magnitude() < 0.1 then dir = vector():set(1, 0, 0) end
        local v = level.vertex_in_direction(body:level_vertex_id(), dir:normalize(), 1)
        assert(v and v >= 0 and v < 4294967295, "invalid loot node")
        db.actor:set_actor_position(level.vertex_position(v))
    end)
    t.wait(0.6)
    t.main(function()
        local body, obj = level.object_by_id(target), level.object_by_id(item)
        assert(body and not body:alive() and db.actor:position():distance_to(body:position()) < 2.5, "corpse out of reach")
        assert(obj and obj:parent() and obj:parent():id() == target, "drop no longer on corpse")
        db.actor:take_item(obj)
    end)
    local function held()
        local obj = level.object_by_id(item)
        return obj and obj:section() == section and obj:parent() and obj:parent():id() == db.actor:id()
    end
    t.wait_until(held, 12, "corpse item in player inventory")
    XrrPlayers():SetPeerVar("s3c_taken", run .. ":" .. item)
    t.wait_until(function() return result(t) == "ok:" .. item end, 10, "host ownership confirmation")
    t.wait(1)
    if not held() or not ready() then t.fail("lost loot or roster before confirmation") end
    if dual then
        XrrPlayers():SetPeerVar("s3c_done", run)
        t.wait_until(function()
            result(t)
            if not held() then t.fail("lost item while waiting for other player") end
            return XrrPlayers():GetPeerVar("s3c_release") == run
        end, 65, "both players and server to confirm loot")
    end
    t.log("S3_COMBAT PASS run=" .. run .. " others=" .. others .. " item=" .. item .. " section=" .. section)
end

local function field_node(origin)
    if not dual then return level.vertex_id(vector():set(origin.x + 110, origin.y, origin.z + 19)) end
    -- Search close to each split group, leaving room for the line-of-sight move.
    local goal = role == "peer1" and vector():set(-134, -30, -312) or vector():set(14, 16, 617)
    for radius = 0, 6, 2 do
        for i = 0, (radius == 0 and 0 or 7) do
            local angle = math.pi * i / 4
            local v = level.vertex_id(vector():set(goal.x + radius*math.cos(angle), goal.y,
                                                   goal.z + radius*math.sin(angle)))
            if v and v >= 0 and v < 4294967295 and level.vertex_position(v):distance_to(goal) < 8 then
                return v
            end
        end
    end
end

local function probe(t)
    t.wait(3)
    if level.name() ~= "l01_escape" or not XrrNet():IsConnected() then t.fail("expected Cordon session") end
    local available, god = pcall(function() return get_console():get_bool("g_god") end)
    if available and god then t.cmd("g_god off") end
    local gun = equip(t)
    t.log("S3_COMBAT ready run=" .. run)
    t.wait_until(ready, 240, "all expected load peers")
    t.wait(3)
    if not ready() then t.fail("unstable roster") end
    local origin = vector():set(db.actor:position())
    t.main(function()
        local v = field_node(origin)
        assert(v and v >= 0 and v < 4294967295, "missing field node")
        db.actor:set_actor_position(level.vertex_position(v))
    end)
    t.wait(2)
    local pos = db.actor:position()
    t.log(string.format("field x=%.1f y=%.1f z=%.1f others=%d", pos.x, pos.y, pos.z, others))
    if not ready() or t.flat_distance(origin, pos) < 95 then t.fail("lost roster or failed move") end
    XrrPlayers():SetPeerVar("s3c_field", run)
    local target
    t.wait_until(function()
        target = tonumber(result(t):match("^npc:(%d+)$"))
        local obj = target and level.object_by_id(target)
        return obj and obj:alive()
    end, dual and 60 or 20, "server bandit mirrored at real player")
    -- Place the QA player in front of the NPC on a reachable node. Leave
    -- faction relations, vision, memory and target selection to GAMMA.
    -- The host reports both actual sight and actual enemy selection. Keep the
    -- independent fire/loot test useful even if the bandit never detects us.
    local deadline, last_node = time_global() + 24000, nil
    while time_global() < deadline and XrrPlayers():GetPeerVar("s3c_alert") ~= run do
        result(t)
        local v = tonumber(XrrPlayers():GetPeerVar("s3c_lane"):match("^" .. run .. ":(%d+)$"))
        if v and v ~= last_node then
            last_node = v
            t.main(function()
                local pos = level.vertex_position(v)
                local npc = assert(level.object_by_id(target))
                local distance = pos:distance_to(npc:position())
                assert(distance > 1 and distance < 10, "unexpected sight node")
                db.actor:set_actor_position(pos)
            end)
        end
        t.wait(0.05)
    end
    t.log("NPC targeted before fire=" .. tostring(XrrPlayers():GetPeerVar("s3c_alert") == run))
    shoot(t, target, gun)
    take(t, target)
    t.main(function() db.actor:set_actor_position(origin) end)
    -- Stay connected during the measured interval, then leave after the bots.
    if others > 0 then
        t.wait_until(function()
            result(t)
            local p = XrrPlayers()
            if dual and role == "peer2" then
                return p:GetPeerCount() == 1 and p:GetPeerNicknameAt(1):lower() == "squadqa1"
            end
            return p:GetPeerCount() == 0
        end, 300, "load clients to leave")
    end
    t.wait(1)
end

return {peer=probe, timeout=650, join_timeout=150}

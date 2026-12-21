-- Client-only probe for an unattended host. Install the normal xrr_test runner
-- on both clients. Use a fresh -s3_run token per campaign and different client
-- profiles. Preserve their logs through a cold restart. Only the receiver-ready
-- barrier uses -s3_sync; the actual transfer goes through the game network.
local function arg(name)
    return command_line():match("%-" .. name .. "%s+(%S+)")
end
local role, phase, run = arg("xrr_role"), arg("s3_phase"), arg("s3_run")
local other, sync = arg("s3_other"), arg("s3_sync")
assert(role == "peer1" or role == "peer2", "expected -xrr_role peer1 or peer2")
assert(phase == "seed" or phase == "resume", "expected -s3_phase seed or resume")
assert(run and run:match("^[%w_]+$") and other and sync, "missing -s3_run, -s3_other or -s3_sync")

-- run_peer waits for a GO peer var from a matching host test. This server
-- has no runner. Release only this client's local gate once joining settles.
local function release_runner()
    if not XrrNet():IsConnected() or XrrNet():JoinSettling() then return end
    UnregisterScriptCallback("actor_on_update", release_runner)
    XrrPlayers():SetPeerVar("xrr_t_go", (arg("xrr_run") or "1") .. "|1")
end
if level.present() and level.name() ~= "fake_start" then
    RegisterScriptCallback("actor_on_update", release_runner)
end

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

local function partner()
    local p = XrrPlayers()
    for i = 1, p:GetPeerCount() do
        if not p:IsPeerHostAt(i) and p:GetPeerNicknameAt(i):lower() == other:lower() then
            local id = p:GetPeerLocalIdAt(i)
            local obj = id > 0 and level.object_by_id(id)
            local netid = p:GetPeerNetidAt(i)
            if obj and p:IsPlayerDummy(id) and obj:alive() and netid ~= "" and netid ~= "0" then
                return netid, id
            end
        end
    end
end

local function transfer(t, netid)
    local amount = 137
    local barrier = sync .. "\\s3-" .. run .. "-receiver.txt"
    local before = db.actor:money()
    local expected = before + amount
    if role == "peer2" then
        write(barrier, run)
    else
        t.wait_until(function() return read(barrier) == run end, 150, "receiver to be ready")
        local sent = XrrPlayers():SendMoneyTransfer(netid, amount)
        if sent ~= amount then t.fail("transfer refused: " .. tostring(sent)) end
        expected = before - amount
    end
    t.wait_until(function() return db.actor:money() == expected end, 90, "money relay")
    t.wait(3)
    t.log("S3_TRANSFER " .. before .. " -> " .. db.actor:money())
    if not t.check(db.actor:money() == expected, "money transferred exactly once") then
        t.fail("wrong post-transfer balance")
    end
end

local function probe(t)
    local function path(name) return getFS():update_path("$logs$", "s3-" .. name .. ".txt") end
    local marker = run .. ":" .. role
    local token = run .. " " .. phase
    local player = db.actor
    local peers = XrrPlayers()
    -- grok_gun_condition_fixed raises weapons below 83% on pickup/ruck.
    -- Use distinct values above that threshold so we test persistence.
    local wear = role == "peer1" and 91 or 85
    local key = "s3_cold_identity"
    t.wait(4)
    if not XrrIsConnected() or not XrrPeering or not player:alive() or level.name() ~= "l01_escape" then
        t.fail("expected live LAN client on Cordon")
    end
    if phase == "seed" then
        if peers:GetPeerVar(key) ~= "" then t.fail("expected fresh campaign") end
        peers:SetPeerVar(key, marker)
        t.main(function()
            player:give_money(role == "peer1" and 1301 or 2702)
            if not player:object("wpn_pm") then alife_create_item("wpn_pm", player) end
        end)
        t.wait_until(function() return player:object("wpn_pm") end, 20, "pistol granted")
        t.main(function() player:object("wpn_pm"):set_condition(wear / 100) end)
        t.log("S3_ISSUED pm=" .. player:object("wpn_pm"):id() .. " wear=" .. wear)
    end
    if not t.check(peers:GetPeerVar(key) == marker, "individual peer marker") then
        t.fail("wrong or missing player record")
    end
    t.wait_until(partner, 360, "live avatar of " .. other)
    if peers:GetPeerCount() ~= 1 or peers:IsPeerHostAt(1) then t.fail("unexpected server avatar") end
    t.log("S3_ROSTER other_players=1 host_avatar=0")
    local netid, id = partner()
    t.log("S3_SEES " .. other .. " level=" .. level.name() .. " avatar=" .. id .. " netid=" .. netid)
    if phase == "seed" then transfer(t, netid) end
    t.wait(5)
    local gun = player:object("wpn_pm")
    local actual = gun and math.floor(gun:condition() * 100 + 0.5) or -1
    if not t.check(actual == wear, "individual pistol condition", actual) then t.fail("pistol mismatch") end
    local state = table.concat({marker, level.name(), player:money(), actual}, "|")
    t.log("S3_STATE " .. state)
    if phase == "seed" then
        write(path("snapshot"), state)
    elseif not t.check(read(path("snapshot")) == state, "restored cash, level and pistol after restart") then
        t.fail("expected " .. tostring(read(path("snapshot"))))
    end
    if not partner() or not XrrIsConnected() then t.fail("missing other player before barrier") end
    if peers:GetPeerCount() ~= 1 or peers:IsPeerHostAt(1) then t.fail("server avatar appeared") end
    t.log("S3_READY " .. phase)
    write(path("ready"), token)
    t.wait_until(function() return read(path("release")) == token end, 240, "external release " .. token)
    if not XrrIsConnected() then t.fail("lost server before release") end
end

return { peer = probe, timeout = 960, join_timeout = 180 }

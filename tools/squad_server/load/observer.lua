-- A full GAMMA client. Produce a log with the current installation's
-- fingerprints and check the in-game roster independently of S3Load.
local function opt(key)
    return command_line():match("%-" .. key .. "%s+(%S+)")
end
local expected = assert(tonumber(opt("s3_others")))
local function release()
    if not XrrNet():IsConnected() or XrrNet():JoinSettling() then return end
    UnregisterScriptCallback("actor_on_update", release)
    XrrPlayers():SetPeerVar("xrr_t_go","1|1")
end
if level.present() and level.name() ~= "fake_start" then
    RegisterScriptCallback("actor_on_update", release)
end
local function live()
    local players, seen, n = XrrPlayers(), {}, 0
    for i=1,players:GetPeerCount() do
        local id = players:GetPeerLocalIdAt(i)
        local obj = id > 0 and level.object_by_id(id)
        if obj and obj:alive() and players:IsPlayerDummy(id) and not players:IsPeerHostAt(i)
            and not seen[id] then
            n = n + 1
            seen[id] = true
        end
    end
    return n
end
local function probe(t)
    t.wait(3)
    t.log("S3_OBSERVER ready")
    t.wait_until(function() return live() == expected end,180,"expected roster")
    for i=1,10 do
        t.wait(1)
        if not XrrNet():IsConnected() or not db.actor:alive() or live() ~= expected then
            t.fail("lost connection, player or avatar")
        end
        t.log("S3_OBSERVER others="..live().." level="..level.name())
    end
end
return {peer=probe, timeout=300, join_timeout=150}

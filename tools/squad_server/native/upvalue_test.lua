-- A variable that closures share is replaced through one of them while the collector works in small steps. Nothing
-- may be lost: the journals of the players do this with the variables of the game's scripts.
local groups, real, made = {}, {}, 0
for g = 1, 200 do
    local shared = {}
    groups[g] = { function() return shared end, function() return shared end, function() return shared end }
end
collectgarbage("stop")
for _ = 1, 3000 do
    for _ = 1, 20 do
        made = made + 1
        local g = math.random(#groups)
        real[g] = "t" .. made
        debug.setupvalue(groups[g][math.random(3)], 1, { tag = real[g] })
    end
    collectgarbage("step", 0)
    local junk = {}
    for i = 1, 50 do junk[i] = { tag = i } end
    for g, tag in pairs(real) do
        assert(rawget(groups[g][1](), "tag") == tag, "a table in use was freed")
    end
end
print(made .. " values replaced")

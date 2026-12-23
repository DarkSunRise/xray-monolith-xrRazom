-- Run with LuaJIT from the repository root. No game files are opened.
local source = assert(loadfile("tools/squad_server/core/modxml_squad_server.script"))
local function word(n)
    local function byte(i) return math.floor(n / 256^i) % 256 end
    return string.char(byte(0), byte(1), byte(2), byte(3))
end
local function header(version, count)
    return "XPRR" .. word(version) .. word(count)
end
local function run(roster, marker, fresh)
    local launched, events = false, {}
    local files = {["s3_world.xrr_peers"] = roster, ["s3-has-players.txt"] = marker}
    if not fresh then files["s3_world.scop"], files["s3_world.scoc"] = true, true end
    local game = {
        command_line = function() return "-s3_server " .. (fresh and "-s3_new" or "-s3_load s3_world") end,
        level = { present = function() return false end },
        getFS = function() return {update_path = function() return "" end} end,
        lfs = { attributes = function(path) return files[path] end },
        flush = function() end, log = function() end,
        ui_main_menu = { main_menu = {Update = function() end} },
        exec_console_cmd = function() launched = true end
    }
    game.io = { open = function(path, mode)
        if mode == "a" then
            assert(path == "s3-status.txt")
            return {write = function(_, line) events[#events+1] = line end, close = function() end}
        end
        assert(mode == "rb" and path == "s3_world.xrr_peers")
        if files[path] then
            return {read = function(_, n) return files[path]:sub(1,n) end, close = function() end}
        end
    end }
    setmetatable(game, {__index = _G})
    setfenv(source, game)()
    game.on_xml_read()
    game.ui_main_menu.main_menu.Update({})
    assert(#events == 1)
    assert((events[1]:match("^loading ") ~= nil) == launched)
    return launched
end

assert(run(nil, nil))
assert(not run(nil, true))
assert(run(header(12, 0), true))
assert(run(header(20, 256), true))
assert(not run(header(11, 0)))
assert(not run(header(21, 0)))
assert(not run(header(20, 257)))
assert(not run(header(20, 4294967295)))
assert(not run(header(20, 1):sub(1,11)))
assert(not run("ABCD" .. word(20) .. word(1)))
assert(not run(header(20, 256), true, true))
print("PASS dedicated roster header checks")

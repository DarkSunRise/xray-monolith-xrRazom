"""Whoever has asked at an exit is led to the other map even when they step aside while that map starts."""
CORDON = "l01_escape"
# Ways out of Cordon. One of these maps is asleep
NEAR = {"k00_marsh": ("esc", "mar"), "k01_darkscape": ("dsc", "esc"), "y04_pole": ("esc", "pol")}
# After the server has seen the player in the exit: a few metres away, over ground where one can walk
ASIDE = """do
    local asked, gone
    local function inside(at)
        for name in pairs(s3_routes.exits()) do
            if s3_routes.zone(name) and s3_routes.zone(name):inside(at) then return true end
        end
        return false
    end
    local function step()
        if gone or modxml_s3_travel.state() ~= 'requested' or not (asked or inside(db.actor:position())) then asked = nil return end
        asked = asked or time_global()
        if time_global() < asked + 2200 then return end
        gone = true
        local at, from = db.actor:position(), db.actor:level_vertex_id()
        local far, most = nil, 0
        for i = 0, 7 do
            local angle = i * math.pi / 4
            local node = level.vertex_in_direction(from, vector():set(math.cos(angle), 0, math.sin(angle)), 14)
            local place = level.vertex_position(node)
            if place:distance_to(at) > most then far, most = place, place:distance_to(at) end
        end
        db.actor:set_actor_position(far)
        log(string.format('[s3qa] stepped %.0f m aside, still in the exit: %s', most, tostring(inside(far))))
    end
    RegisterScriptCallback('actor_on_update', step)
end"""

lab.gather()
protect(first)
level = next((one for one in NEAR if not lab.server(one)), None)
require(level is not None, "every map around is awake")
first.do("road", *NEAR[level])
first.lua(ASIDE)
first.send("cross", level)
require(first.result()["map"] == level, "led to another map")
log = max((lab.root / "peer1/appdata/logs").glob("xray_*.log"), key=lambda one: one.stat().st_mtime).read_bytes()
after = log[log.rindex(b"[s3qa] stepped"):]
said = after.splitlines()[0].decode()
print(level, said, flush=True)
require(said.endswith("false"), "the player has never left the exit")
require(b"[s3travel] denied" not in after, "refused because of a step aside")
protect(first, False)
lab.gather()

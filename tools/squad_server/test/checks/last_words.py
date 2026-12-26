"""When a map ends, its actor goes first. An object that goes after it may still play a sound, and the map has to stand it."""
PLAY = """(function()
    local actor, tried = db.actor, 0
    local who
    for id, one in pairs(db.storage) do
        if id ~= AC_ID and one.object and IsStalker(one.object) and one.object:position():distance_to(actor:position()) > 5 then who = id end
    end
    if not who then return 'nobody' end
    for name, theme in pairs(sound_theme.theme) do
        if theme.class_id == 'object_sound' and tried < 20 then
            tried = tried + 1
            db.actor = nil
            local ok, why = pcall(xr_sound.set_sound_play, who, name)
            db.actor = actor
            if not ok then return why end
        end
    end
    return tried > 0 and 'ok' or 'no sounds'
end)()"""
lab.gather()
said = wait_for(lambda: (r := lab.lua(PLAY)) != "nobody" and r, "somebody on the map", 30)
require(said == "ok", said)
print("objects may speak after the actor has gone", flush=True)

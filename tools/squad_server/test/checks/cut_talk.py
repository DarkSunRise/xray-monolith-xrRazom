"""The map goes away while a player is in a talk. The link is lost by then, and nobody told the person that the talk was
over. They notice at their next update, and where the map went first, the game of the player ended with it."""
LOST = """(function()
    local lost = OnS3Lost
    rawset(_G, 'OnS3Lost', function(...)
        printf('the person still talks: %s', tostring(s3_partner:is_talking()))
        return lost(...)
    end)
    return s3_partner:is_talking()
end)()"""
log = log_for(lab.root / second.role / "appdata")
lab.gather()
lab.said(CORDON + " saved", len(lab.lines()))  # or the map forgets who has just come
Walk(lab, second).choose_phrase("esc_2_12_stalker_wolf")  # it stays open
require(second.lua(LOST) == "true", "nobody to talk to")
began = log.stat().st_size
for client in (first, second):
    client.send("outage")
lab.server(CORDON).kill()
require({client.result()["map"] for client in (first, second)} == {CORDON}, "not back after the crash of the map")
said = [line.rsplit(": ", 1)[1].strip() for line in log.read_bytes()[began:].decode("cp1251").splitlines() if "the person still talks: " in line]
require(said == ["false"], f"the person still talks when the link is lost: {said}")

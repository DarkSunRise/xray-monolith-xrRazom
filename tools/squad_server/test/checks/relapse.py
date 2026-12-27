"""Who heals while lying in a psy field gets up and falls again at once. That ends in a camp and not never."""
from walk import Walk, protect

DOWN = "XrrPlayers():IsLocalWounded()"
DEATHS = "tonumber(game_statistics.get_statistic_count('deaths'))"

lab.gather()
# A player lies wounded only where somebody is near enough to help.
Walk(lab, first).visit("l01_escape", -221.0, -19.9, -168.2)
Walk(lab, second).visit("l01_escape", -219.8, -19.9, -168.2)
protect(first, False)
deaths = int(first.lua(DEATHS))
first.lua("""do
    CreateTimeEvent("qa_relapse", "field", 0, function()
        arszi_psy.set_psy_health(math.min(arszi_psy.get_psy_health(), 0) - 0.01)
        return false
    end)
end""")
try:
    wait_for(lambda: first.lua(DOWN) == "true", "the player to fall", 15)
    time.sleep(3)
    require(int(first.lua(DEATHS)) == deaths, "the first fall already ends in a camp")
    first.lua("db.actor:set_health_ex(0.25)")
    wait_for(lambda: int(first.lua(DEATHS)) > deaths, "the second fall to end in a camp", 15)
finally:
    first.lua("RemoveTimeEvent('qa_relapse', 'field')")
    protect(first)
wait_for(lambda: first.lua(f"db.actor:alive() and not {DOWN} and db.actor.health > 0.9") == "true", "a return to life", 20)
print("fell twice and came back in a camp", flush=True)

"""News survives a crash of the map that has just told it, and still counts once."""
NOTE = "encyclopedia__notes_letter_mercenary"
NEWS = {"patriarch", NOTE}


def kept(words):
    """What still waits for somebody. The coordinator has the only session, so this looks past it."""
    return Database(lab.config["database"]).docker(
        "exec", "-u", "postgres", lab.config["database"], "psql", "-XqAt", "-U", "postgres",
        "-c", f"SELECT words FROM s3.news WHERE words LIKE '{words}';")


def standing(points):
    first.lua(f"relation_registry.change_community_goodwill('dolg', db.actor:id(), {points})")


def heard(value):
    return float(value) - respect == float(first.do("observe")["respect"])


def complete(known):
    return NEWS <= set(known.split("+"))


lab.gather(squad=True, second=GARBAGE)
since = len(lab.lines())
before = second.do("observe")
require(not learned(second) & NEWS, "needs new characters")
lab.said(GARBAGE + " saved", since)  # the next one is far enough away
respect = float(before["respect"]) - float(first.do("observe")["respect"])
first.do("earn", "patriarch", NOTE)
first.lua("txr_routes.open_route('mil', 'rad', true)")
standing(11)
second.until("told before the crash", known=complete, respect=heard)
require(kept("%patriarch") != "", "the map has saved already, so this proves nothing")
second.send("outage")
lab.server(GARBAGE).kill()
standing(13)  # and while the player is nowhere
require(second.result()["map"] == GARBAGE, "came back elsewhere")
second.until("told after the crash", known=complete, respect=heard)
require(knows_road(second, "mil", "rad"), "forgot the road")

wait_for(lambda: kept("%patriarch") == "", "news included in the checkpoint",
         lab.config["autosave_seconds"] + 10, 1)
seen = second.do("observe")
require(complete(seen["known"]) and heard(seen["respect"]), f"counted twice: {seen}")
require(kept("%patriarch") == "", "news that was heard and saved is still kept")

"""News survives a crash of the map that has just told it, and still counts once. Run after news.py."""


def kept(words):
    """What still waits for somebody. The coordinator has the only session, so this looks past it."""
    return Database(lab.config["database"]).docker(
        "exec", "-u", "postgres", lab.config["database"], "psql", "-XqAt", "-U", "postgres",
        "-c", f"SELECT words FROM s3.news WHERE words LIKE '{words}';")


def standing(points):
    first.lua(f"relation_registry.change_community_goodwill('dolg', db.actor:id(), {points})")
    return first.do("observe")["respect"]


first.do("earn", "infopreneur", NOTES[1])
first.lua("txr_routes.open_route('mil', 'rad', true)")
respect = standing(11)
known = first.do("observe")["known"]
second.until("told before the crash", known=known, respect=respect)
require(kept("%infopreneur") != "",
        "the map has saved already, so this proves nothing. Run it again with new characters")
second.send("outage")
lab.server(GARBAGE).kill()
respect = standing(13)  # and while the player is nowhere
back = second.result()
require(back["map"] == GARBAGE, f"came back to {back['map']}")
second.until("told after the crash", known=known, respect=respect)
require(second.lua("txr_routes.is_route_discovered('mil', 'rad')") == "true", "forgot the road")

time.sleep(lab.config["autosave_seconds"] + 10)
seen = second.do("observe")
require((seen["known"], seen["respect"]) == (known, respect), f"counted twice: {seen}")
require(kept("goodwill dolg%") == "", "news that was heard and saved is still kept")

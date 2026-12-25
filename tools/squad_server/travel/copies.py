"""Dungeons that each squad has for itself, "private" in world.json.

Whoever goes down gets a copy of the map as it was made: with its people, its loot and its shut
doors. The squad comes along, and everybody who has been there can return and finds it as they have
left it. A day later the next visit makes a new one.

A copy runs only while somebody is in it, on one of a few ports. Its folder is small, because it
shares the installation of the map, and goes when the copy is old and empty.
"""
from .common import require

HOURS, AT_ONCE = 24, 4
IDLE_SECONDS = 120  # nobody else can come by, but somebody whose game has crashed is back soon
GRACE_HOURS = 1     # an old copy stays that long for whoever has died there and left things behind
SEEN_SECONDS = 60


class Settings:
    def __init__(self, config):
        given = config.get("private", {})
        require(isinstance(given, dict) and given.keys() <= {"maps", "hours", "at_once"}, "private in world.json is wrong")
        levels = [one["level"] for one in config["maps"]]
        self.levels, self.hours, at_once = given.get("maps", []), given.get("hours", HOURS), given.get("at_once", AT_ONCE)
        require(set(self.levels) <= set(levels[1:]), "private maps have to be in maps, and not the first one")
        require(type(self.hours) in (int, float) and self.hours > 0 and type(at_once) is int and at_once > 0,
                "invalid numbers of private maps")
        first = config["port"] + len(levels)  # after the maps for everybody
        self.ports = range(first, first + at_once)


def template(level):
    """The copy that nobody enters. All others begin as its first save."""
    return level + "_new"

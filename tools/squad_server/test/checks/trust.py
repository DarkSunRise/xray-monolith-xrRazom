"""The server refuses what no full client would send, lives through broken messages, and has refused
nothing in the checks before this one."""
from struct import pack

LOG = lab.root / "maps/l01_escape/appdata/logs"
NAN, NOBODY = float("nan"), 0xFFFF
WHO = "(function() for i = 1, XrrPlayers():GetPeerCount() do if XrrPlayers():GetPeerNicknameAt(i) == '{}' then return {} end end end)()"


def refusals():
    lab.lua("get_console():execute('flush')")
    return [line.split("refused ", 1)[1] for log in LOG.glob("xray_*.log")
            for line in log.read_text("cp1251", "replace").splitlines() if "[s3server] refused" in line]


def text(words):
    return pack("<H", len(words)) + words.encode()


def hit(target, power=100.0, kind=6):
    return pack("<QHf3fHBfHfB", me, target, power, 1.0, 0.0, 0.0, NOBODY, kind, 1.0, NOBODY, 0.0, 0) + b"\0"


def place(section, spot):
    return text(section) + pack("<3fIH", *spot, level_vertex, game_vertex)


def send(kind, payload):
    first.lua(f"get_console():execute('s3_test_send {kind} {payload.hex()}')")


def refused(kind, payload, why):
    before = len(refusals())

    def answered():  # again and again, for of two positions in one tick the server only looks at the newest
        send(kind, payload)
        time.sleep(0.2)
        return any(why in line for line in refusals()[before:])
    wait_for(answered, f"{kind} to be refused: {why}", 20)


def lying(section):
    return int(lab.lua(f"(function() local n = 0 for i = 1, 65534 do local one = alife():object(i) "
                       f"if one and one:section_name() == '{section}' then n = n + 1 end end return n end)()"))


lab.gather()
require(not refusals(), f"honest players were refused: {refusals()}")
me = int(lab.lua(WHO.format(first.nickname, "XrrPlayers():GetPeerNetidAt(i)")))
mate = int(lab.lua(WHO.format(second.nickname, "XrrPlayers():GetPeerLocalIdAt(i)")))
level_vertex, game_vertex = (int(first.lua(f"db.actor:{one}_vertex_id()")) for one in ("level", "game"))
spot = [float(first.lua(f"db.actor:position().{axis}")) for axis in "xyz"]
trader = int(lab.lua("get_story_object_id('esc_m_trader')"))
health = f"level.object_by_id({mate}).health"
before = float(lab.lua(health))

# The other player, past the rules of who may hurt whom
refused("PEER_NPC_HIT", hit(mate), "the target is a player")
refused("PEER_DESTROYABLE_HIT", hit(mate)[:-1], "the target is a player")
refused("PEER_NPC_KILLED", pack("<QH", me, mate), "the victim is a player")
refused("ITEM_INTENT", pack("<BBIH", 5, 1, mate, 0), "the bag of a player")
refused("ITEM_INTENT", pack("<BI", 9, mate), "the bag of a player")
gun = int(second.lua("db.actor:item_in_slot(2):id()"))
refused("DESPAWN_REQUEST", pack("<H", gun) + text("wpn_pm"), "the item of a player")
require(lab.lua(f"level.object_by_id({gun}):parent():id()") == str(mate), "the pistol has left its owner")
require(float(lab.lua(health)) >= before - 0.01, "the other player was hurt")

# People of the story, by way of the lamps and barrels
refused("PEER_DESTROYABLE_HIT", hit(trader)[:-1], "the target is alive")

# Things out of nothing
for section in ("no_such_section", "bloodsucker_strong", "stalker"):
    refused("PEER_STASH_DEPLOY", place(section, spot) + text("") + text("treasure") + text(""), "not to be placed")
    refused("PEER_STASH_DEPLOY", place(section, spot) + text("") + text("__no_spot") + text(""), "not to be placed")
refused("PEER_MINE_PLANT", text("no_such_section") + pack("<BB3fIH", 0, 5, *spot, level_vertex, game_vertex), "not an item")
refused("PLAYER_GRENADE_THROW", pack("<QI", me, 0) + text("wpn_pm") + pack("<6f", *spot, 0, 1, 0), "nothing to throw")
refused("WORLD_USE_INTENT", text("hf:place") + pack("<IB", 0, 1) +
        text("|".join(map(str, ("bloodsucker_strong", *spot, 0, 0, 0, level_vertex, game_vertex)))), "not to be placed")

refused("ITEM_INTENT", pack("<BIH", 0, 60000, 60000) + text("no_such_section") + bytes(24), "not an item")

# Numbers that are not, places that are not
refused("PLAYER_STATE", pack("<QHH3fH", me, 0, 1, NAN, 0, 0, 0), "not a number")
refused("PEER_NPC_HIT", hit(trader, NAN), "not a number")
refused("PEER_NPC_HIT", hit(trader, kind=200), "no such kind of hit")
refused("PEER_STASH_DEPLOY", text("inv_backpack") + pack("<3fIH", *spot, level_vertex, 0xFFFE) + text("") +
        text("treasure") + text(""), "no such place")

# A table in a table in a table, and one with a key that no table takes
send("MUTANT_LOOT", pack("<BHB", 2, NOBODY, 0) + (b"\4\1\0\3" + text("a")) * 150 + b"\1\1")
send("MUTANT_LOOT", pack("<BHB", 2, NOBODY, 0) + b"\4\1\0\2" + pack("<d", NAN) + b"\1\1")

# And what an honest player does still works
bags = lying("inv_backpack")
send("PEER_STASH_DEPLOY", place("inv_backpack", spot) + text("qa") + text("treasure") + text(""))
wait_for(lambda: lying("inv_backpack") == bags + 1, "the honest bag to lie there", 20)
lab.gather()

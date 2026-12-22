"""A squadmate on another map hears what the squad has learned, once."""
NEWS = {"well_dressed", "encyclopedia__notes_letter_letter_to_outside"}
lab.gather(squad=True)
second.send("cross", GARBAGE)
before = second.result()
require(before["map"] == GARBAGE and not learned(second) & NEWS and not knows_road(second, "jup", "zat"),
        "needs new characters")
respect = float(before["respect"]) - float(first.do("observe")["respect"])

first.do("earn", "well_dressed", "encyclopedia__notes_letter_letter_to_outside")
first.lua("txr_routes.open_route('jup', 'zat', true)")


def heard(value):
    return float(value) - respect == float(first.do("observe")["respect"])


second.until("told on another map", known=lambda known: NEWS <= set(known.split("+")), respect=heard)
require(knows_road(second, "jup", "zat"), "did not hear of a road")
first.lua("relation_registry.change_community_goodwill('dolg', db.actor:id(), 7)")
second.until("told again", respect=heard)
time.sleep(12)
require(heard(second.do("observe")["respect"]), "counted twice")

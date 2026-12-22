"""What a player learns goes to the squad and to nobody else."""
NOTE = "encyclopedia__notes_letter_rf_tip_"
lab.gather()
require(not learned(first) & {"geologist", "infopreneur"}, "needs new characters")
before = second.do("observe")
first.do("earn", "geologist", NOTE + "controller")
require({"geologist", NOTE + "controller"} <= learned(first), "earned nothing")
seen = second.do("observe")
require((seen["known"], seen["respect"]) == (before["known"], before["respect"]), f"a stranger got {seen}")

lab.gather(squad=True)
first.do("earn", "infopreneur", NOTE + "burer")
first.do("road", "bar", "trc")
seen = second.do("observe")
require(learned(second) - set(before["known"].split("+")) == {"infopreneur", NOTE + "burer"} and
        float(seen["respect"]) == float(before["respect"]) + 50, f"the squad got {seen}")
require(knows_road(second, "bar", "trc"), "the squad did not hear of a road")

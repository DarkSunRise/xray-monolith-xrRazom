"""What a player learns goes to the squad and to nobody else. Needs new characters."""
first.meet(PARTNER)
second.meet(TRAVELLER)
stranger = second.do("observe")
first.do("earn", "geologist", NOTES[0])
seen = second.do("observe")
require(seen["known"] == stranger["known"] == "" and seen["respect"] == stranger["respect"], f"a stranger got {seen}")
first.do("squad", "invite", PARTNER)
second.do("squad", "join")
first.until("in a squad", mates=PARTNER)
first.do("earn", "infopreneur", NOTES[1])
seen = second.do("observe")
require(seen["known"] == "+".join((NOTES[1], "infopreneur")) and float(seen["respect"]) == float(stranger["respect"]) + 50,
        f"the squad got {seen}")

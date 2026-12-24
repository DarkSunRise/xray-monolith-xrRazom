"""Players can hurt each other only where the owner allows it, and never their own squad."""
def hurt():
    before = second.do("observe")["wounds"]
    first.do("shoot")
    return second.do("observe")["wounds"] - before


def allow(state):
    lab.lua(f"get_console():execute('xrr_friendly_fire {state}')")


lab.gather()
lab.warm("l03_agroprom", "underground")
try:
    allow("off")
    require(hurt() == 0, "hurt in a peaceful world")
    allow("on")
    require(hurt() == 1, "nobody can be hurt")
    lab.gather(squad=True)
    require(hurt() == 0, "hurt by a squadmate")
finally:
    allow("off")

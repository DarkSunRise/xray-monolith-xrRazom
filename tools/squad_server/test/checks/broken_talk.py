"""A talk that takes a thing and breaks off before it notes that gives it back."""
THING, FACT = "contact_lost_pda", "stalker_rogue_mortal_sin_contact_lost"
TAKE = "xr_effects.lttz_ms_take_contact_lost_pda(db.actor, nil)"
lab.gather()
walk = Walk(lab, first)
first.lua(f"db.actor:disable_info_portion('{FACT}')")  # from the last time in this world
for fact in (False, True):
    walk.give(THING)
    first.lua(TAKE)
    if fact:
        first.lua(f"db.actor:give_info_portion('{FACT}')")
    wait_for(lambda: first.lua(f"db.actor:object('{THING}') == nil") == "true", "the thing to be taken", 10)
    if fact:
        time.sleep(10)
        require(first.lua(f"db.actor:object('{THING}') == nil") == "true", "given back after a talk that was complete")
    else:
        walk.has(THING, 20)
        first.lua(f"alife_release(db.actor:object('{THING}'))")
        wait_for(lambda: first.lua(f"db.actor:object('{THING}') == nil") == "true", "the thing to go", 10)
protect(first, False)

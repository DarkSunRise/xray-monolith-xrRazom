"""Two strangers press the same switches of the story, those of the Brain Scorcher and of X16. What a
switch does is the step of whoever pressed it, and the other can still press it. The countdown in the
bunker of the Scorcher runs for each until they have switched it off.

Needs new characters."""
# On the floor below each switch.
BUNKER, SCORCHER = ("l10u_bunker", -2.5, -34.2, 21.6), "bun_primary_switcher_0000"
X16 = "l08u_brainlab", -53.3, -4.0, -8.1
SWITCHES = ("lab_primary_switcher_0000", "lab_primary_switcher_0001", "lab_primary_switcher_0002")
MAIN = "lab_primary_switcher_0003"
PLACES = {SWITCHES[1]: (-47.1, 3.4, -3.9), SWITCHES[2]: (-52.3, -4.0, -18.6), MAIN: (-45.1, 19.2, 3.4)}


def knows(client, info):
    return client.lua(f"db.actor:has_info('{info}')") == "true"


def countdown(client):
    """What the player's screen shows, in ms."""
    text = client.lua("tostring(modxml_s3_zones.countdown())")
    return None if text == "nil" else float(text)


def both_to(place):
    for client in (first, second):
        client.send("guide", *place)
    for client in (first, second):
        require(client.result()["map"] == place[0], "wrong map")


def first_alone(name, info):
    press(first, name)
    wait_for(lambda: knows(first, info), info, 20)
    time.sleep(2)
    require(not knows(second, info), f"{name} did it for a stranger too")


def carried(client):
    return len(client.do("observe")["items"].split(","))


lab.gather()
for client in (first, second):
    Walk(lab, client).give("good_psy_helmet")  # whoever enters the depth of X16 without it dies at once
had = [carried(client) for client in (first, second)]
lab.warm(X16[0])
both_to(BUNKER)
for client in (first, second):
    client.lua("db.actor:set_actor_position(db.zone_by_name['x10_timer_restrictor']:position())")
    wait_for(lambda: countdown(client), "the countdown on the screen", 15)
began = countdown(second)
for client in (first, second):
    client.lua("db.actor:set_actor_position(vector():set(%s, %s, %s))" % BUNKER[1:])
first_alone(SCORCHER, "bar_deactivate_radar_done")
wait_for(lambda: countdown(first) is None, "the end of the first player's countdown", 10)
time.sleep(1)
require(began - 60000 < (countdown(second) or 0) < began - 2000, f"from {began} the other's came to {countdown(second)}")
press(second, SCORCHER)
wait_for(lambda: knows(second, "bar_deactivate_radar_done"), "the second player's turn", 20)
print("Each has switched the Brain Scorcher off", flush=True)

both_to(X16)
lab.warm("l10_radar", "story_mode")
first_alone(SWITCHES[0], "yan_labx16_switcher_1_off")
zombie = "get_story_object_id('labx16_zombie_9') ~= nil"
wait_for(lambda: lab.lua(zombie, X16[0]) == "true", "who comes at the first switch", 20)
for name, number in zip(SWITCHES[1:], (2, 3)):
    first.lua("db.actor:set_actor_position(vector():set(%s, %s, %s))" % PLACES[name])
    first_alone(name, f"yan_labx16_switcher_{number}_off")
for client in (first, second):
    client.lua("db.actor:set_actor_position(vector():set(%s, %s, %s))" % PLACES[MAIN])
press(second, MAIN)  # not before the other three
first_alone(MAIN, "yan_labx16_switcher_primary_off")
print("The machine of X16 is off for the one who has done it", flush=True)
require([carried(client) for client in (first, second)] == had, "somebody has died and left a backpack behind")
lab.gather()
for client in (first, second):  # as new characters again
    for info in ("bar_deactivate_radar_done", "yan_labx16_switcher_primary_off"):
        client.lua(f"db.actor:disable_info_portion('{info}')")
    client.lua("alife_release(db.actor:object('good_psy_helmet'))")
    protect(client, False)

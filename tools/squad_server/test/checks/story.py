"""A step of a story that the squad has done, or is done with, counts for a squadmate on another map."""
def tell(client, info, known):
    client.lua(f"db.actor:{'give' if known else 'disable'}_info_portion('{info}')")


def knows(client, info):
    return client.lua(f"db.actor:has_info('{info}')") == "true"


began = time.time()
done, over = f"s3_test_done_{int(began)}", f"s3_test_over_{int(began)}"  # new ones in every run
for client in (first, second):
    protect(client)  # dogs come into the village
lab.gather(squad=True)
tell(first, over, True)
wait_for(lambda: knows(second, over), "the squad to know on one map", 20)
second.send("cross", GARBAGE)
require(second.result()["map"] == GARBAGE, "wrong map")
require(knows(second, over), "forgotten on the way")
tell(first, done, True)
tell(first, over, False)
wait_for(lambda: knows(second, done) and not knows(second, over), "the news on another map", 60)
require(lab.lua(f"db.actor:has_info('{done}')", GARBAGE) == "true", "the map itself does not know")
lab.gather(squad=True)
require(knows(second, done) and not knows(second, over), "Cordon remembers something else")
for client in (first, second):
    protect(client, False)

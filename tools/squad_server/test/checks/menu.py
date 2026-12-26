"""A player leaves the world for the main menu in the middle of a talk, stays there, and comes back by its button."""
app = lab.root / "peer2/appdata"


def in_menu(code):
    answer = app / "s3-menu-answer.txt"
    answer.unlink(missing_ok=True)
    publish(app / "s3-menu.lua", code.encode())
    wait_for(answer.exists, "the main menu to answer", 60)
    time.sleep(0.2)
    verdict, _, value = answer.read_text("cp1251").strip().partition(" ")
    require(verdict == "ok", value)
    return value


lab.gather()
Walk(lab, second).choose_phrase("esc_2_12_stalker_wolf")  # it stays open
before = second.do("observe")
second.send("leave")
require(in_menu("level.present()") == "false", "still in the world")
time.sleep(5)
require(in_menu("XrrNet():IsConnected() or XrrNet():IsConnecting()") == "false", "went back without being asked")
first.until("alone", partners="")
in_menu("modxml_s3_qa_menu.buttons.btn_multiplayer()")
after = second.result()
require(after["map"] == before["map"] and distance(after, (before["x"], before["y"], before["z"])) < 5, "somewhere else")
same_character(before, after)
first.meet(PARTNER)

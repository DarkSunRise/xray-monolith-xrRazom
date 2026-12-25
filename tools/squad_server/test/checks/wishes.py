"""The wishes at the Wish Granter that count on a save. The Zone disappears: the player comes to the menu, and back
to the same character. Immortality asks first, and leads to the grave on another map. Makes Monolith like the
second player."""
SARCOPHAGUS, HOME = "l12u_sarcofag", "k00_marsh"
GRANTER = """(function()
    for _, st in pairs(db.storage) do
        if st.ini and st.ini:section_exist('ph_idle') and st.ini:line_exist('ph_idle', 'on_use') and
           st.ini:r_string('ph_idle', 'on_use'):find('make_a_wish') then {0} end
    end
    return 'none'
end)()"""
AT = GRANTER.format("local at = st.object:position() return at.x .. ' ' .. at.y .. ' ' .. at.z")
# The windows that open next.
WATCH = """do if not rawget(_G, 's3_windows') then
    rawset(_G, 's3_windows', {})
    for _, name in ipairs({ 'multi_choice', 'msg_box_ui' }) do
        local open = ui_dyn_msg_box[name]
        ui_dyn_msg_box[name] = function(...) s3_windows[name] = open(...) return s3_windows[name] end
    end
end end"""
COMMUNITY = "db.actor:character_community()"
LIKED = """relation_registry.community_goodwill('monolith', db.actor:id()) > 0 and
           relation_registry.community_goodwill('zombied', db.actor:id()) > 0"""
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


def shown(name, window=""):
    return second.lua(f"s3_windows.{name} ~= nil and s3_windows.{name}{window}:IsShown()") == "true"


def wish(number):
    """As with the use key and a double click. What it does begins a second later."""
    second.lua(WATCH)
    second.lua("s3_windows.multi_choice, s3_windows.msg_box_ui = nil, nil")
    require(second.lua(GRANTER.format("st.object:use(db.actor) return 'used'")) == "used", "no Wish Granter")
    wait_for(lambda: shown("multi_choice"), "the wishes", 10)
    second.lua(f"""CreateTimeEvent('s3_test', 'wish', 1, function()
        s3_windows.multi_choice.list_box:SetSelectedIndex({number - 1})
        s3_windows.multi_choice:OnListItemDbClicked()
        return true
    end)""")


protect(second)
lab.gather()
second.send("guide", SARCOPHAGUS, 26.07, 54.05, -30.64)
require(second.result()["map"] == SARCOPHAGUS, "wrong map")
at = lab.lua(AT, SARCOPHAGUS).split()
require(len(at) == 3, "no Wish Granter on the server")
Walk(lab, second).move(*at)
before = second.do("observe")

wish(1)
second.send("outage")
require(in_menu("level.present()") == "false", "still in the world")
require(in_menu("xrr_menu.INSTANCE.xrr_msg_box:IsShown()") == "true", "no word about the wish")
print("the Zone has disappeared", flush=True)
time.sleep(5)
require(in_menu("XrrNet():IsConnected() or XrrNet():IsConnecting()") == "false", "went back without being asked")
in_menu("modxml_s3_qa_menu.buttons.btn_multiplayer()")
after = second.result()
require(after["map"] == SARCOPHAGUS and distance(after, (before["x"], before["y"], before["z"])) < 5, "somewhere else")
same_character(before, after)
print("and it is back", flush=True)

side = second.lua(COMMUNITY)
wish(5)
wait_for(lambda: shown("msg_box_ui", ".message_box"), "the question", 20)
second.lua("s3_windows.msg_box_ui:OnMsgCancel()")
time.sleep(5)
require(second.do("observe")["map"] == SARCOPHAGUS and second.lua(LIKED) == "false", "granted after a No")
print("no means no", flush=True)

wish(5)
wait_for(lambda: shown("msg_box_ui", ".message_box"), "the question", 20)
second.lua("CreateTimeEvent('s3_test', 'yes', 1, function() s3_windows.msg_box_ui:OnMsgOk() return true end)")
time.sleep(1)
second.send("outage")
after = second.result()
require(after["map"] == HOME, "woke up on " + after["map"])
require(second.lua(COMMUNITY) == side, "another faction")
wait_for(lambda: second.lua(LIKED) == "true", "the friendship of zombies and Monolith", 20)
require(first.lua(LIKED) == "false", "a stranger is liked too")
print("woke up in the grave, a friend of Monolith", flush=True)
second.send("guide", CORDON, -221.0, -19.9, -168.2)
require(second.result()["map"] == CORDON, "wrong map")
protect(second, False)

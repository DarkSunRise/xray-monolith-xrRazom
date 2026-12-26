"""Stories that GAMMA leads for the server's own actor go on for each player: Hidden Threat for a soldier,
the count of the DRX line, and the stories of a new faction for whoever has changed sides. Changes the second player's faction."""
from stash import identity

FOR = "s3_player_host.within('{0}', function() {1} end)"
lab.gather()
me, other = identity(lab, TRAVELLER), identity(lab, PARTNER)
require(lab.lua("has_alife_info('hidden_threat_disabled')") == "false", "Hidden Threat is off for the world")

lab.lua(FOR.format(me, "save_var(db.actor, 'drx_sl_current_task_number', 7)"))
lab.lua(FOR.format(other, "save_var(db.actor, 'drx_sl_current_task_number', 3)"))
READ = FOR.format("{0}", "return load_var(db.actor, 'drx_sl_current_task_number', 1)")
require([lab.lua(READ.format(who)) for who in (me, other)] == ["7", "3"], "one count of tasks for everybody")
total = int(lab.lua(FOR.format(me, "return load_var(db.actor, 'drx_sl_total_task_number', 1)")))
require(8 <= total <= 12, f"{total} tasks to the end")
print("everybody counts their own tasks", flush=True)

# What the line remembers about the people of this map stays with the squad here. In the character's record each
# of them took one of its places for good, until it had none left for hired people, factions and roads.
for number in range(150):
    lab.lua(FOR.format(me, f"save_var(db.actor, 'drx_sl_task_giver_{number}', 1) save_var(db.actor, 'drx_sl_npc_stored_task_{number}', 'qa')"))
KEPT = "return load_var(db.actor, 'drx_sl_task_giver_149', 0) .. ' ' .. load_var(db.actor, 'drx_sl_npc_stored_task_149', 'none')"
require([lab.lua(FOR.format(who, KEPT)) for who in (me, other)] == ["1 qa", "0 none"], "the offers are not the squad's own")
require(lab.lua(f"XrrPlayers():GetPeerVarOf('{TRAVELLER}', 's3_drx_sl_task_giver_149')") == "", "a giver is in the record")
require(lab.lua(f"XrrPlayers():SetPeerVarOf('{TRAVELLER}', 's3_qa_room', '1')") == "true", "the record is full")
lab.lua(f"XrrPlayers():SetPeerVarOf('{TRAVELLER}', 's3_qa_room', '')")
OFFERS = '''(function() local n = 0 for name in pairs(db.storage[AC_ID].pstor_ctime) do
    if name:find('^drx_sl_npc_stored_task_time_99') then n = n + 1 end end return n end)()'''
lab.lua(FOR.format(me, '''local now, old = game.get_game_time(), game.CTime()
    old:setHMSms(0, 0, 0, 0) old:set(2000, 1, 1, 0, 0, 0, 0)
    save_ctime(db.actor, 'drx_sl_npc_stored_task_time_991', old)
    save_ctime(db.actor, 'drx_sl_npc_stored_task_time_992', now)'''))
require(lab.lua(FOR.format(me, "return " + OFFERS)) == "1", "an old offer stays for ever")
for number in range(150):
    lab.lua(FOR.format(me, f"save_var(db.actor, 'drx_sl_task_giver_{number}', 0) save_var(db.actor, 'drx_sl_npc_stored_task_{number}', nil)"))
LEFT = '''(function() local n = 0 for name in pairs(db.storage[AC_ID].pstor) do
    if name:find('^drx_sl_.+_%d+$') then n = n + 1 end end return n end)()'''
print("the people of a map stay out of the record,", lab.lua(FOR.format(me, "return " + LEFT)), "remembered", flush=True)

START = "drx_sl_start_game_{0}"
own = lab.lua("axr_task_manager.drx_sl_main_honcho_table.army")
time.sleep(6)  # the server has seen what they are now
lab.lua(f"XrrAlife():SendFactionSetTo('{other}', 'army')")
wait_for(lambda: second.lua(f"db.actor:has_info('{START.format(own)}')") == "true", "work of the new faction", 30)
require(second.lua("db.actor:has_info('drx_sl_start_game_esc_m_trader')") == "false", "still work of the old one")
require(first.lua("db.actor:has_info('drx_sl_start_game_esc_m_trader')") == "true", "a stranger has changed sides")
print("the stories follow the faction", flush=True)

require(second.lua("db.actor:has_info('hidden_threat_start')") == "false", "Hidden Threat for a recruit")
second.lua("db.actor:set_character_rank(3000)")
wait_for(lambda: second.lua("db.actor:has_info('hidden_threat_start')") == "true", "Hidden Threat for a soldier", 40)
require(first.lua("db.actor:has_info('hidden_threat_start')") == "false", "Hidden Threat for a loner")
print("Hidden Threat begins", flush=True)

# Its pauses are for whoever waits, and a save keeps them.
second.lua("db.actor:give_info_portion('hidden_threat_task_3_complete')")
wait_for(lambda: second.lua("db.actor:has_info('hidden_threat_task_4_msg')") == "true", "the next step of the story", 90)
require(first.lua("db.actor:has_info('hidden_threat_task_4_msg')") == "false", "the next step for a stranger")

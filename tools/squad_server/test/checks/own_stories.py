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

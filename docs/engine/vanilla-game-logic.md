# Vanilla game logic

Game-rule behaviour to know before you touch story state, factions or travel, in vanilla Anomaly and
in xrRazom: how info portions carry story mode and how xrRazom replicates the actor's, how a condlist
is parsed and whose actor a task condlist sees, where every
encyclopedia unlock passes, how faction relations and goodwill are computed and where vanilla corrupts
them, what a level transition does before the level loads, and how big the levels are. Each fact names
the file and function it describes, so you can re-check it against the tree. **Vanilla** marks engine
or base-script behaviour; **xrRazom** marks what this repo adds.

[lua-script-env.md](lua-script-env.md) covers the script layer these rules run in;
[actor-and-avatar.md](actor-and-avatar.md) covers why the peer avatar has no info portions of its own;
[networking.md](networking.md) covers how messages reach each machine. Where files live:
- A bare engine file is in `src/xrGame/`. `character_info.cpp` is in `src/xrServerEntities/`.
- `net/` and `sync/` are under `src/xrGame/xrRazom/`.
- `xrRazom/gamedata/scripts/` is xrRazom's Lua. Repo-root `gamedata/scripts/` is the engine's companion
  Lua (`_g_patches.script`). Any other bare `*.script` is vanilla (base archive).
- A bare `*.ltx` is a base config: `game_relations.ltx` is `configs/creatures/game_relations.ltx`,
  `game_maps_single.ltx` is `configs/game_maps_single.ltx`. To read them, unpack the base
  `db\configs\*.db0` archives with the install's `tools\converter.exe` ([CONTRIBUTING.md, Scripts and configs](../../CONTRIBUTING.md#scripts-and-configs)).

## Contents

- [Info portions](#info-portions) — story mode as an info portion, the two-way replication of the
  actor's info portions, the ones that never replicate, the condlist back door.
- [Condlists](#condlists) — the grammar as compiled, `~N` chances, typed params, the actor a task
  condlist gets.
- [The encyclopedia](#the-encyclopedia) — the one function pair every unlock passes through.
- [Relations and goodwill](#relations-and-goodwill) — the attitude formula and thresholds,
  `ForceSetGoodwill`, the random side effects of a goodwill reward, limits and sympathy, the
  `reset_all_relations` bug.
- [Level transitions and time](#level-transitions-and-time) — the travel dialog, `ChangeLevel`, time
  events, the input lock, the time factor.
- [Level sizes](#level-sizes) — the two data sources and why they disagree.
- [New-game modes](#new-game-modes) — what the `Is*Mode()` predicates read, and when their readers
  decide.

## New-game modes

**Vanilla: each `Is*Mode()` predicate reads a config key ahead of m_data.** `IsCampfireMode`,
`IsSurvivalMode`, `IsAgonyMode`, `IsAzazelMode`, `IsWarfare` and `IsTimerMode` (`_g.script`) return
`axr_main.config [character_creation] new_game_*` `== true`, or else the matching
`alife_storage_manager.get_state().enable_*_mode`. `IsHardcoreMode` reads `get_state().ironman.uuid`;
`IsStoryMode` reads the `story_mode_disabled` info portion.

**The faction screen writes the keys; `ui_mm_faction_select.on_game_load` moves them into m_data.** On
confirm the screen writes every `new_game_*` key. At the first load, `on_game_load` copies each set
key into `get_state()` and clears it (`USE_MARSHAL` only). A `w_value` with no value writes an empty
string, which `r_value(..., 1)` does not read as `true`.

**Several readers decide once, at `on_game_load`.** `gamemode_timer` and `gamemode_azazel` register or
skip their callbacks there. `pda_actor`, `pda_flagger`, `pda_smart_terrain_warfare` and
`warfare_faction_control` register their warfare map-spot menus as file locals only in a warfare game.
`pda` starts its spot scan only outside one. Later readers check per call: the campfire and agony save
gates (`on_before_save_input`), `warfare.actor_on_update`, `heli_combat`, `faction_expansions`.

**xrRazom: a peer gets the host's modes before its `on_game_load`.** `WORLD_CREATE` carries them, and
`xrr_apply_world_create` writes them into m_data at the world step (`sync/xrr_world_modes.cpp`); see
[session_lifecycle.md](../guides/session_lifecycle.md). On a peer, `xrr_patch_warfare.script` drops the
four warfare menus at the first update: they drive the host's warfare sim, which a peer does not run.

## Info portions

**Vanilla: story mode is an info portion.** `IsStoryMode()` (`_g.script`) is true in either case:
- the `axr_main` config has `new_game_story_mode` set;
- the actor does not have `story_mode_disabled`.

A non-story new game gives `story_mode_disabled` during faction setup (`ui_mm_faction_select.script`).
Many story checks read that info portion directly (`dialogs.script`, `game_achievements.script`).
`dynamic_news_manager.script` fires the DRX "meet the leader" news (`GossipTaskDRX()`) once, when the
actor lacks `drx_sl_start_news` and `IsStoryMode()` is true.

**xrRazom: the actor's info portions replicate both ways.** Every machine's actor sends its own gives
and disables, and every other machine applies them. It is not host-authoritative. The path:
1. `CInventoryOwner::TransferInfo` (`inventory_owner_info.cpp`) calls `xrr_on_info_changed` only when
   the state really changed. For a `CActor` owner that calls `xrr_on_actor_info_portion` on a give and
   `xrr_on_actor_info_portion_disabled` on a disable. An NPC's change goes to `xrr_on_npc_info_portion`
   instead.
2. `send_info_portion` / `send_info_portion_disabled` (`net/xrr_rpc_join.cpp`) send one name through
   `xrr_send_any`. A peer sends to the host; the host sends to every peer but the originator.
3. The receiver applies it with `db.actor:give_info_portion` or `disable_info_portion`
   (`handle_info_portion_payload`).
4. The host then re-sends it to every peer except the one it came from.

An `InfoPortionApplyScope` is open while a remote name is applied. Inside it the engine hook from
step 1 sends nothing, so an applied name never echoes back.

**Known gap †:** `alife():give_info` / `disable_info` (`alife_simulator_script.cpp`) edit the registry directly
and reach neither `TransferInfo` nor a peer. `AlifeRemoveInfo` also erases the match and every info after it
(`erase(find_if(…), end())`). `xr_logic.pick_section_from_condlist` calls both for actor id 0 while `db.actor` is
nil; whether a real condlist runs then is not checked.

`JOIN_INFO_PORTIONS` carries both the join bulk and single gives; `INFO_PORTION_DISABLE` carries
disables. Every give or disable this machine originates is logged as `[xrRazom] InfoP send +name` (or
`-name`), rate-limited per name, and only while peers are connected (`xrr_infoportion_diag_event`).
A name that flips four times in five seconds logs `INFO-PORTION OSCILLATION`.

The consequence: a give on a peer is a give on the host. A peer's own story setup therefore lands on
the host's actor and in the host's next save. When you ask "how did the host get info X", the peer is
a live source, not only the join bulk. The comment above `disable_all_start_game_gates` in
`xrr_patch_quest_drx.script` describes one such case: a DRX `drx_sl_start_game_<honcho>` gate set
while a peer talks stays set on the host.

**xrRazom: a peer gets `story_mode_disabled` only from the host.** The peer never writes
`new_game_faction`, so it never runs vanilla's faction setup (`xrr_net_client.script`). If the peer
loses it anyway:
1. On the peer, `IsStoryMode()` returns true and `dynamic_news_manager` fires the DRX news.
2. The peer sends the disable.
3. The host's actor loses `story_mode_disabled` too.

**xrRazom: some info portions never leave their machine.** `xrr::infofilter::is_local`
(`net/xrr_info_filter.cpp`) is the one policy point. It rejects:
- every name with the `ui_` prefix, which vanilla reserves for transient window state;
- the names in `kLocalInfoPortions`: window flags without the prefix, sleep state, latches each actor
  re-derives from its own position, one-shot per-machine latches;
- names a mod adds with `XrrPda():BlockInfoPortion(name)` (`block()`), kept for the life of the process.

Both the join bulk (`sync/xrr_join_sync.cpp`) and the live sends ask it. It runs only on the sending
side; both ends run the same build, so a blocked name is blocked at every origin.

**xrRazom: fix a peer's condlist latch per section, not by switching the sync off.** The sync is how
world state a peer reaches gets to the host, so it must stay on. It also has a cost. A peer still runs
some world logic, physics-object sections for example. A latch that logic gives the peer's actor
reaches the host, and host restrictors that are not peer-aware react to it. Only `actor_in_zone` and
`actor_inside_zone` are wrapped to count the whole party (`patch_actor_in_zone_team` in
`xrr_patch_common.script`). Pick the remedy by what gates the host's effect:
- The effect is host-only and gated on the player being near: the peer forwards the action (for
  example `QUEST_ACCEPT`).
- The effect is gated on an info portion the host re-derives itself: suppress the sync of that one
  section's latch. The wrapped `xr_effects.create_squad` raises
  `_G.xrr_suppress_condlist_info_sync` on a peer (`xrr_patch_quest_story_effects.script`), and
  `send_info_portion` reads it before a peer sends.

## Condlists

**Vanilla: a condlist's clauses are typed when it is compiled.** `xr_logic.extract_conditions` types the
five clause prefixes `+`, `-`, `=`, `!` and `~` as 1–5. It converts each function parameter with
`tonumber(p) or p`, so a numeric parameter reaches the condition function as a number, not a string.

**Vanilla: `~N` passes N % of the time.** `xr_logic.pick_section_from_condlist` fails the clause when
`N < math.random(100)`, so `~30` is a 30 % chance.

**Vanilla: task condlists get the actor on both arguments.** `task_objects.script` and
`task_manager.script` evaluate every task condlist (`on_init`, `on_complete`, `on_fail`, `on_cancel`,
`on_reversed`, the status and reward condlists) with `(db.actor, db.actor)`. On a host that is the host's actor, whichever player acted.
How a condlist treats an avatar passed as the actor is in
[actor-and-avatar.md](actor-and-avatar.md#meet-talk-and-conditions).

## The encyclopedia

**Vanilla: every unlock passes through `unlock_note` / `unlock_article`.** Both live in
`ui_pda_encyclopedia_tab.script`. Each returns true only for a new unlock and is a no-op for one already
unlocked. The unlocked and locked tables are module locals, so nothing else can set them.

Consumers do not call these functions directly. They raise `actor_on_interaction` with type `"notes"`
(`item_recipe.script`, `dialogs_mlr.script`, `xr_effects.unlock_note_*`). The tab's own listeners
(`detect_intereaction`, item take, dialog leave, anomaly feel) route every trigger through
`create_interaction`, which calls `unlock_note` or `unlock_article`. The only other writers are
`unlock_all_notes` / `unlock_all_articles` and `load_state`, which restores the tables from the save.

**xrRazom: hook the funnel, not each consumer.** `xrr_patch_encyclopedia.script` wraps both
functions. It decides whether an unlock happened with `is_unlocked_note` / `is_unlocked_article`,
not with the wrapped function's return. A mod wrapper further out (Voiced Actor Refined) can throw
after the vanilla unlock has landed, which loses the return value.

**Vanilla: a `"notes"` interaction unlocks only what `[encyclopedia_interactivity__notes]` maps.**
A recipe book with no row unlocks nothing, and the funnel never sees it; GAMMA's
`workshop_autoinject.script` falls back to its own `known_recipe` table for such books.
`unlock_note` does not require the note to be registered in a category. xrRazom maps Powered Exos'
books to unregistered notes, and `xrr_collect_encyclopedia` walks the interactivity rows too
([powered_exos.md](../gamma/mods/powered_exos.md)).

## Relations and goodwill

### How attitude is computed

**Vanilla: attitude is a sum of five terms.** `game_relations.ltx` documents the formula; the engine
computes it in `RELATION_REGISTRY::GetAttitude` (`relation_registry_inline.h`):
- personal goodwill — this character toward that one;
- community goodwill — this character's faction toward that character;
- community to community — the faction matrix, `[communities_relations]`;
- reputation goodwill — `[reputation_relations]`;
- rank goodwill — `[rank_relations]`.

**Vanilla: thresholds turn attitude into a relation.** `RELATION_REGISTRY::GetRelationType` compares
against `attitude_neutal_threshold` (−999) and `attitude_friend_threshold` (999):
- below −999 is enemy;
- −999 up to 998 is neutral;
- 999 and above is friend.

`GetRelationBetween` takes both directions and returns the worse one.

**Vanilla: `ForceSetGoodwill` stores an offset, not the value.** `RELATION_REGISTRY::ForceSetGoodwill`
(`relation_registry.cpp`) wants the total to equal the target. It writes
`target − community goodwill − community to community` into the personal term. The stored value is
therefore right only for the faction terms it was computed against. A squad's `relationship` reaches it
for offline members: `sim_squad_scripted:set_squad_relation` calls `force_set_goodwill(goodwill, 0)`
toward the actor for them, and `game_relations.set_npcs_relation` for online ones.

**Vanilla: the faction matrix changes at run time.** Lua writes it through
`game_relations.set_factions_community_num`: dynamic faction relations (`game_relations.script`),
Warfare (`warfare.script`) and `arszi_psy.script`. So the live matrix is not the ltx defaults.

### Goodwill rewards

**Vanilla: a goodwill reward moves two more factions at random.**
`xr_effects.inc_faction_goodwill_to_actor` first changes the named faction by the delta. When the
delta is positive it then does two more things:
1. It picks a random enemy of that faction (`game_relations.get_random_enemy_faction`). If the actor's
   goodwill with it is above 0, it lowers it by a random 50–80 % of the delta.
2. It picks a random non-enemy faction (`get_random_natural_faction`). If the actor's goodwill with it
   is above 0, it raises it by the rest of the delta.

Quest and dialog goodwill rewards all reach this function. A sync that recomputes `faction:delta`
from the effect's arguments misses both side changes. Replaying the call on another machine cannot
reproduce them either, because they are random. Measure the actor's goodwill before and after instead.
`dec_faction_goodwill_to_actor` has no side effects.

**Vanilla: goodwill limits and dead fields.**
- Faction goodwill toward the actor is clamped to `community_goodwill_limits`, −3000..3000
  (`game_relations.ltx`, read in `relation_registry.cpp`). Negative values are legal.
- An NPC's sympathy defaults to its faction's `[communities_sympathy]` row
  (`CCharacterInfo`, `character_info.cpp`), and every row is 0.0. A squad description can override it:
  `sim_squad_scripted:set_squad_sympathy` (on creation and load) sets its `sympathy` on each member,
  directly when online and through `db.goodwill.sympathy`, applied at the member's `xr_motivator` net
  spawn, when offline. Several base squads set `sympathy = 1` (Marsh base, Jupiter Yanov leaders, a
  Zaton squad). The engine's attack and kill cascade scales its faction-goodwill change by sympathy
  (`relation_registry_actions.cpp`), so it changes faction goodwill only for those NPCs. Personal
  goodwill always changes.

### The `reset_all_relations` bug

**Vanilla: `game_relations.reset_all_relations()` corrupts the faction matrix.** It reads each row of
`[communities_relations]` and indexes the columns in `factions_table_all` order (`game_relations.script`).
The ltx columns follow the `communities` list instead, which has a different order and 32 entries
(it adds `army_npc` and `greh_npc`); `factions_table_all` has 30. A comment above the table says the
orders must match; they do not. Each value lands on the wrong faction pair: stalker toward
`actor_stalker`, for example, gets the `isg` column's −2000 instead of 0.

The C++ table is correct. `CIni_Table::table()` (`ini_table_loader.h`) maps each row by its name with
`IdToIndex` and reads the columns by position, which matches because the ltx columns follow the
`communities` list. The table loads lazily: `table()` reads the config only when its table pointer is
null.

**Vanilla: a new game hides the bug; a direct level load shows it.**
1. `game_relations.on_game_load` calls `reset_all_relations()` while the save state has no
   `new_game_relations`, then sets it.
2. In a new game that happens on the `fake_start` level, so the corruption is written there.
3. Loading the real level runs `CLevel::Load_GameSpecific_Before` (`Level_load.cpp`), which calls
   `CHARACTER_COMMUNITY::Reset()`. That nulls the table, and the next read reloads it correctly.

A direct load of a real level has only one level load, so the corrupted matrix stays.

**xrRazom: the peer never runs it.** A peer's join is a direct level load. `xrr_patch_client.apply()`
replaces `reset_all_relations` with a no-op on the peer. The host owns the matrix and sends it
(`COMMUNITY_RELATIONS`: a full snapshot or one delta); see also
[lua-script-env.md](lua-script-env.md#vanilla-script-state-traps).

## Level transitions and time

**Vanilla: the travel dialog runs the transition's script work three seconds early.**
`ui_sr_teleport.msg_box_ui:OnMsgOk` does three things when the player confirms:
1. starts the `sleep_fade.ppe` effector (id 1313);
2. sends `on_before_level_changing`;
3. starts the `delay_travel` time event, which 3 s later moves the actor to the section's drop point
   (`set_actor_position`).

The dialog itself never changes the level. At a map edge the drop point lies inside an engine level
changer, and `CLevelChanger::feel_touch_new` (`level_changer.cpp`) changes the level when the actor
arrives. In vanilla the changer accepts any alive `CActor` (`CLevelChanger::feel_touch_contact`). Here it
accepts only `g_actor`, because an avatar of another player is an actor too, and their own client asks. `game_sv_Single::change_level` never checks who sent `M_CHANGE_LEVEL` †. The
trigger in front of the dialog is not a changer: an `sr_teleport` restrictor whose `on_actor_inside`
tests `db.actor` only. Map-edge transitions and same-level teleports use the same dialog. Only map-edge sections are
listed in `txr_routes.routes`, so that table tells them apart.

**Vanilla: `ChangeLevel` fades only when asked.** `_G.ChangeLevel(pos, lvid, gvid, angle, anim)`
(`_g.script`) hides the HUD and stops any conversation. With `anim` set it then does what the dialog
does: `on_before_level_changing`, the 1313 fade and a 3 s `delay_travel`. Without `anim` it calls
`change_level_now`, which sends the change-level packet at once.

**xrRazom: three places announce a transition.** Each sends `TRANSITION_PENDING` so the other
players can fade in time:
- `ui_sr_teleport.msg_box_ui.OnMsgOk`, wrapped in `xrr_patch_common.script`, sends it at the confirm
  click, for map-edge sections only.
- `_G.ChangeLevel`, wrapped in the same file, sends it unless `_G.XrrSuppressTransitionNotice` marks a
  host-directed reload. On a peer that has not finished loading in, it does nothing at all.
- The host engine sends it at the level change itself when no earlier notice went out
  (`net/xrr_net_level_change.cpp`). That is the case for a level changer reached without a dialog, and
  it is too late for the others to fade before the load, which is why the dialog announces early.

**Vanilla: time events run on real time and are not saved.** `CreateTimeEvent`
(`_g_patches.script`) stamps `time_global()`, so it counts real milliseconds, not game time. Its queue is
a module local that no save writes, so a pending event does not survive a save and load.
[lua-script-env.md](lua-script-env.md) covers its other rules.

**Vanilla: a bare input lock lifts at the next level load; a timed one is saved.**
- `level.disable_input()` alone is undone by `actor_binder:net_spawn` (`bind_stalker.script`), which
  calls `level.enable_input()` when `disable_input_time` is unset.
- `set_inactivate_input_time(delta)` (`_g.script`) sets `disable_input_time`. `actor_binder:update`
  lifts the lock once that much game time has passed, and `actor_binder:save` writes the field, so a
  timed lock survives a save.

**Vanilla: only emissions change the time factor from script.** In base scripts only
`surge_manager.script` and `psi_storm_manager.script` call `level.set_time_factor`: they set a storm
value while the storm runs and restore the normal one afterwards.

## Level sizes

**Vanilla: map rectangles do not measure play area.** Two sources give a size, and they disagree:
- `global_rect = x0,y0,x1,y1` per level in `game_maps_single.ltx` places the level on the global map.
  By rectangle the largest are `k00_marsh` (330 × 330), then `k01_darkscape` and
  `k02_trucks_cemetery` (319 × 321), then `l01_escape` (206 × 412). The Call of Pripyat levels are
  drawn shrunk to fit: `zaton` and `jupiter` are 182 × 182, `pripyat` 209 × 209. Underground and lab
  levels have a 0–2 unit rectangle.
- The level archives `db\levels\level_<name>.db0` in an install measure asset density, not area. The
  largest are `pripyat`, `jupiter` and `zaton`.

So the Great Swamp is largest on the world map, and the open Call of Pripyat levels lead by asset
volume. True geometry bounds need a level's `level.ai` or geometry unpacked with the install's
`tools\converter.exe`.

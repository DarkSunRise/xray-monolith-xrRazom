# xrRazom 1.6

**Everyone in a co-op session must update to this version.**

**Before the first launch:** install the latest x64 Visual C++ Redistributable (the game will not start with an older one), then delete the shader cache once in the Anomaly launcher. Windows 10 version 1903 or later is required.

**Updating from 1.4 or older:** also delete `tasks_pump_station_defense.script`, `tasks_stash.script` and `xrr_patch_quest_spawns.script` from `gamedata\scripts` - in the game folder on a direct install, or inside your xrRazom Co-op mod folder on MO2. Left behind, they replace the game's quest scripts with outdated ones.

**If you use grass or shader mods:** the engine now draws grass in a new way, and shader mods have to support it. The vanilla shaders do; older grass shaders crash the game. On GAMMA, update GAMMA first and leave `Grass fix for GAMMA` ticked in the xrRazom installer. If a later GAMMA update makes the game crash while loading, reinstall xrRazom with it unticked.

## Voice chat
You can now talk to each other in the game. Voices come from where the player stands, get quieter with distance and are muffled by walls. A player who is too far away or behind walls comes over the radio instead, with a radio's hiss and clicks. The talk key is unbound by default: set it in Settings -> Control -> Keybinds, under xrRazom Co-op.
- Hold the key to talk, or switch Voice mode to Open microphone, where the same key mutes and unmutes you.
- Use headphones with an open microphone, or the others may hear an echo of themselves.
- Your own options are in Settings -> xrRazom Co-op -> Sound: microphone, volumes, noise suppression, and a Test microphone button that lets you hear yourself as the others do.
- The radio crackles and cuts out in radiation and near electric anomalies, and for everyone during an emission or psi storm.
- The host sets the voice range (30 m by default) in Settings -> xrRazom Co-op -> Session rules, and can switch off the radio or its interference there.
- Downed players can still talk; dead ones cannot.
- The party panel and nameplates show who is talking, and a talking player's mouth moves.
- `/mute <name>` in chat silences a player for you only, and `/unmute <name>` undoes it.

## Gesture wheel
Hold the gesture key and click one of ten gestures by Leer: dance, wave, agree, no, backflip, good job, clap, facepalm, sit or fright. The others see it, and you see yourself in third person while it plays. The key is unbound by default: set it in Settings -> Control -> Keybinds, under xrRazom Co-op.
- Moving or pressing almost any other key ends the gesture.
- The wheel works only in a co-op session, and not while you are downed, rescuing someone, in a car, on a ladder or in a conversation.

## Mods now working
- GAMMA Overhaul for Attachable Tacticoolness (BETA 1). Flashlights and bipods do not show on other players' guns yet.

## Mod fixes
- **Project INVERNO (FabioConte)** - clients get the host's temperature, snow and season settings, and keep their frostbite after a rejoin.
- **Hideout Furniture (Aoldri)** - placed lamps no longer go dark or lose their fuel for a client who joins.
- **Wearable Devices** - Promin shows map marks again, other players' arrows on it turn the way they face, and a client keeps an installed bracer patch after a host reload.
- **Oleh's Extended MovementSFX** - other players' footsteps, jumps and exo servos are heard with the mod's current sounds, instead of being silent on many surfaces.
- **Useful Idiots (bellyillish)** - a companion going out of range and back can no longer cause the busy hands error on a client.
- **Weapon Parts Overhaul (arti)** - when two players swap the same part on a weapon in a stash or body, the second player's part is no longer lost.
- **Weapon mods that change or reorder a gun's scopes** - the weapon no longer shows a different scope on another player's machine.
- **GAMMA** - armor parts, tools, PDAs and artefacts on fresh bodies show their real condition to clients instead of sometimes 100%.
- **GAMMA weapons** - with the bundled animation pack, other players and NPCs hold the ACE 52, an AK5C variant, the Saiga-12, the Vepr, and many AEK, AK, Beretta and XM4 variants properly.
- **Companion Player Rescue and similar add-ons** - when the host runs one, an NPC can now revive a downed player, host or client.

## GAMMA 0.9.5.1
Fixes for mods that GAMMA 0.9.5.1 added or changed.
- **G.A.M.M.A. AI Rework** - mounted guns target clients again.
- **New Safe Zones (Tweaki_Breeki)** - clients again see the safe zone icons on the map during emissions and psi storms.
- **Jack Harris's Anti Lag** - auto-stacking no longer gives a client extra uses from items in a stash, body or trader.
- **Oleh's Tasks Crash Fixes** - measurement tasks no longer spawn mutants when a client reaches the spot, as the mod intends.
- **Blobs Zaton SIN Defence** - any player can start and hold the defence, not just the host.

## Joining and saves
- **New:** You can join a friend without going back to the main menu: use Connect to Session in the ESC menu, or Join Game in the Steam friends list. If the join fails, you stay in your game. Once the host accepts, your unsaved progress is lost and anyone in your own session is disconnected.
- **New:** The host autosaves a few seconds after a new character joins, so loading that autosave or any later save no longer makes that player pick a faction again. It saves even where campfire saving would refuse.
- A new client character keeps all its starting ammo, instead of one box of each type after the first level change.
- A client who connects just as the host loads a save or changes level now joins the new world, not the old one. If the host's load is very long, the connection can still time out.
- The first client no longer has to wait for the host to close the ESC menu or unpause.
- When a client asks to save, campfire and similar save rules look at where the client stands, not the host.
- A client now gets a message when a save or load is refused because another client is still loading, or someone saved or loaded a moment ago.
- What a client does in the last moment before the host loads a save, such as moving an item or taking a task, no longer spills into the loaded game.
- When a client's level change is refused because another player is still loading, everyone else's screen no longer stays dark with controls locked for up to 15 seconds.
- Return to Main Menu on the busy hands error window now ends the co-op session properly, for the host and for clients.
- A save the host makes from the ESC menu during a session gets a proper picture.
- A client no longer misses the host's chat, pings and gear changes made while they were loading.
- Stale anomaly data in a save no longer gives the host busy hands each time they enter that level.

## Shared world
- Objects, NPC squads and items that couldn't load in right away on a client's machine no longer go missing for the rest of the session.
- An anomaly no longer sometimes goes missing for a client who has just loaded into a level.
- Mod items placed in fixed positions, and attached gear on NPCs, look right for a client who joins later.
- Moving artefacts and mounted guns no longer jump back on a bad connection.
- With three or more players, an artefact one client reveals now shows for the other clients too.
- With three or more players, clients should see each other move a little more accurately.

## Items, money and rewards
- **New:** "Send to" asks how many items to hand over from a stack, best condition first, and the other player sees what they got and how many.
- Dropping an item on a client no longer leaves behind a phantom copy on the ground that nobody else can see.
- An item a client drops is thrown forward on the other players' screens, as in single player, instead of appearing under the client's feet.
- An item a client puts in a stash or sells is no longer lost if the stash or buyer disappears at that moment; it comes back.
- Loaded launcher grenades and remaining uses stay right on a client's machine, even when they changed while the item was far away from that client.
- Quest rewards, achievements and money sent to a client who is loading arrive once they are in.
- A client losing connection right after sending money is much less likely to leave both players with it.

## NPCs, monsters and combat
- On a client's screen, NPCs turn their body and head the way they do for the host, instead of snapping to their target.
- Clients no longer miss an NPC's reload on a bad connection.
- NPCs should less often slide around in a sitting pose on a client's screen after getting up.
- Clients see short monster moves, such as jumps and quick turns, that used to be skipped.
- A helicopter's crash and explosion play in the right order on a client's screen.
- Burers, chimeras and bloodsuckers judge whether a client is looking at them by that client's own view.
- A hostile NPC in a fight now also deals with a client who blocks its path, not only the host.
- A friend aiming, or switching to their grenade launcher, no longer affects your own scope and view.
- The debug menu and mod scripts on a client can no longer kill the host's NPCs; use them on the host.

## Quests, map and companions
- A stash a client learns about from a PDA message can be a rare one again, and everyone gets the news.
- A task that ends while a client is loading no longer stays in their PDA.
- A stash mark removed while a client is loading no longer stays on their map.
- NPC role icons (such as traders, mechanics and guides) no longer go missing from a client's map after the host loads a save.
- A companion dismissed while out of a client's range no longer counts as a companion there.

## Downed players
- Mods' own wheels, hotkeys and menus no longer get around the lock while you are downed. Moving, torch, night vision, chat, voice and pings still work.
- Going down now closes most open mod windows too, not just the inventory and PDA.

## Interface
- **New:** Player names and pings near your crosshair move up and fade while you aim. Set how faint they get with ADS marker opacity in Settings -> xrRazom Co-op -> Player.
- **New:** Player names can fade out with distance (Nameplate fade distance, off by default).
- Chat settings moved to the new Sound page.
- The disguise meter no longer jumps back on a bad connection.
- The boxes for connecting by IP and sending money are ready to type in at once, and Esc closes them.

## Hosting
- Everyone must now run exactly the same build of xrRazom: the host refuses any other, such as a test build of the same version.
- A client whose connection falls too far behind is disconnected with a message, instead of quietly going out of sync.
- The host now blocks spoofed game actions pretending to come from another player.
- The host's crash autosave keeps working after a client leaves.

## Fixes that also apply in single player
- Typing in chat or any other text box no longer triggers key binds or opens the console, and a space no longer presses OK.
- An underbarrel grenade is no longer lost when the weapon has been far away, and keeps its type after a load.
- A weapon from a mod that has several scopes to choose from keeps the right one after it has been far away.
- A knife no longer resets your view when anyone draws or holsters it.

## Engine updates from Modded Exes
Includes engine updates from Anomaly Modded Exes up to its 2026.12.21 release, among them:
- Support for Screen Space Shaders 24. On DX11 with MSAA off it can also use DLSS (NVIDIA RTX) or FSR upscaling, off by default.
- The game now runs only on the faster cores of some processors: the P-cores on Intel models that also have E-cores, and the cores with the extra cache on AMD X3D models where only some have it. Start it with `-no_cpu_affinity` to turn that off.
- Fewer stutters when aiming through 3D scopes and when NPCs appear, and faster startup and loading.
- Fewer stutters with script-heavy mods such as Interaction Dot Marks on GAMMA.
- NPCs see through movable objects less. Human NPCs who lose sight of you go by your last known position instead of your real one.
- Phantoms can be killed while they are still appearing.
- Items lying on the ground no longer end up under it after a load or when you come back to them.
- Artefact and outfit effects, and how fast the ground gets wet in rain, no longer depend on your frame rate.
- A shotgun loaded with mixed shells keeps them after a load.
- Optional: cancelling a shotgun reload with the fire key first finishes the current shell and plays the closing animation (console command `g_shotgun_finish_shell_on_cancel`, off by default).
- Artefacts no longer keep floating after they leave a gravitational anomaly.
- Silencer upgrades keep their proper sounds.
- Warfare NPCs can take the Xenotech and Olivar jobs.
- Sounds no longer go missing if you alt-tab while the game is loading.
- No more doubled rain and lightning on DX11.
- With HDR10, save pictures and screenshots look right, and text and device screens follow the UI brightness.
- Optional grass shadows from lights other than the sun (console command `r2_lights_details`, off by default).
- 21:9 screen layouts load properly in windowed mode.
- The inventory list no longer jumps while you disassemble items.
- Under-the-hood support for mods that add custom weapon attachments. Nothing changes without such a mod.

## Crashes fixed
- Crash when going prone with Prone Fix (Dorns) and the bundled animation pack.
- Crash on a client's machine when the host changed level while the client was still at "Press any key".
- Crash on a client's machine with Jack Harris's Anti Lag, when the host ended the session after the client had left through the busy hands error window.
- Rare crash when dragging some bodies by the head (also in single player).
- Modded Exes fixes for some crashes during level changes, with escort tasks, and from anomalies while loading.
- Modded Exes fix for a rare out-of-memory crash on Outskirts.

## Credits
- Leer - for the gestures and the gesture wheel.
- MeeMaster - for joining from inside a game and the Interaction Dot Marks hitch fix.
- ArhangelRnD - for letting add-ons revive downed players.
- Hippobot - for the grass shaders from Atmospherics that the GAMMA grass fix uses.

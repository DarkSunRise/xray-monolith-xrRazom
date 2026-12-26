# Server architecture

What each layer owns, how two independent squads fit in, and how to take upstream changes without losing ours.

## Layers

The scripts of the server are three layers, a folder each. A lower one never names a script of a higher one, and [lua_check.py](lua_check.py) refuses it.

| Folder | What is in it | Changes for another game |
|---|---|---|
| [core](core/) | Login, squads, travel, news, for whom the server works | Nothing |
| [anomaly](anomaly/) | What any game on Anomaly needs: journals, tasks that travel, the clock, people, companions, roads, population | Nothing. A game leaves out what it has no use for |
| [games/NAME](games/) | One game: what of `anomaly` it starts and in which order, and its own rules | All of it |

`"game"` in `world.json` names the game, GAMMA when it says nothing. A game is a folder with these files:

| File | What it is |
|---|---|
| `s3_game.script` | The one name the core knows. Also on the clients |
| `*_host.script`, other `*.script` | Go to the servers only, and to servers and clients |
| `configs/` | Laid over the configs of the servers |
| `setup.py` | Optional. `setup(game, server, repo)` prepares files of the installation that a script cannot |

The core and the engine ask `s3_game` for: `routes()`, the exits of a map; `start(options)` while the scripts load; `ready()` once the map has loaded and nobody is in; `poll(now)`; `command(line)`, true for a line of the coordinator that was about this game; `arrive(player, nick)` and `depart(player, nick)` with a character; `before_squads()`, which returns what to do after squads have changed. [GAMMA's](games/gamma/s3_game.script) is the example. `lua_check.py` refuses a game without one of them.

A module that has to hear of something in a lower layer registers itself there: `s3_news_host.hear` takes the news of roads, achievements and articles, `s3_news_host.on_errand` the errands for a map.

### Engine

| Part | Owns | Knows nothing about |
|---|---|---|
| [Engine server module](../../src/xrGame/xrRazom/server/) | Admission, travel gates, pose relay, idle, arrival points | SQL, other maps, exits in GAMMA |
| [Trust](../../src/xrGame/xrRazom/server/xrr_server_trust.cpp) | Which messages of a client the server drops because no full client would send them | What an allowed message does |
| [Frame loop](../../src/xrEngine/xrr_server_frame.cpp) | Ticks without rendering, pacing, counters | Players |
| [Progress](../../src/xrGame/xrRazom/server/xrr_squad_progress.cpp) | Who knows which info portion and which stash spot | What an info portion means |

### Core

| Part | Owns | Knows nothing about |
|---|---|---|
| [World controller](core/modxml_squad_server.script) | Boot, save, idle and stop of one map | Travel rules |
| [Travel, host half](core/s3_travel_host.script) and [client half](core/modxml_s3_travel.script) | One player's request at an exit and the reconnect | Databases, the other players |
| [Player scope](core/s3_player_host.script) | For whom the server works right now, and which player is nearest to a place | What the work is |
| Squads, [host half](core/s3_squad_host.script), [client half](core/modxml_s3_squad.script) and [engine filter](../../src/xrGame/xrRazom/server/xrr_squads.cpp) | Invitations between two players of a map, and who is shown to whom | Databases, other maps |
| [Squad news](core/s3_news_host.script) | That members on other maps, or offline, hear of a road, an achievement, an article and a new standing with a faction, once each | How each of them is earned |

### Anomaly

| Part | Owns | Knows nothing about |
|---|---|---|
| Journals, [scripts](anomaly/s3_journal_host.script) and [engine half](../../src/xrGame/xrRazom/server/xrr_squad_journal.cpp) | A journal per squad, put in place as the player scope changes | How a task is generated or checked |
| [Items](anomaly/s3_items_host.script) | What the server's own actor was given, and whose it is | Tasks |
| [The world's own life](anomaly/s3_world_host.script) | That spawns, corpses, loot and emissions look at the players, not at the server's own actor, and that a camp is there for whoever arrives in it | Squads, tasks |
| [People who live](anomaly/s3_people_host.script) | Who cannot be killed, because the stories and the work of everybody need them | Whose story it is |
| [What can be found](anomaly/s3_loot_host.script) | That a thing taken from the map comes back on that map, whose share of a stash is whose, and when it is over | What an NPC carries, and the steps of quests |
| Quests, [host half](anomaly/s3_quest_host.script) and [client half](anomaly/modxml_s3_quest.script) | News to the players about their tasks | Everything else |
| [Start of a character](anomaly/s3_start_host.script) | In which camp of the faction a new character appears, and what the story tells that faction at its start | How the story goes on |
| [Roads](anomaly/s3_roads.script) | Which roads a character knows, in a variable of its profile. A new one reaches the squad | Exits, other maps |
| [Unlocks](anomaly/s3_unlocks_host.script) | Which achievements and PDA articles a character has, in its profile. A new one reaches the squad | What an achievement gives |
| [Travelling tasks](anomaly/s3_task_travel_host.script) | Which tasks mean the same on every map, and that they go there with their player | Stages, rewards |
| [Errands](anomaly/s3_errand_host.script) | That a squad or an item of a task appears on the map of its place, once | Why it is needed |
| [Story squads](anomaly/s3_story_squads_host.script) | Whose story a created squad is part of, and who gets its death as a step | Where and when a squad is created |
| [Companions of a story](anomaly/s3_companions_host.script) | Who has called whom, and who is on the way | Whom a player has hired |
| [People who speak first](anomaly/s3_talk_host.script) | Which player they talk to | When they want to, which is their logic |
| [Hired companions](anomaly/s3_hired_host.script) | Whose each of them is, and who is on the way | How they fight and walk, which is GAMMA |
| Zones of a story, [host half](anomaly/s3_zones_host.script) and [client half](anomaly/modxml_s3_zones.script) | How far each squad is in every zone that moves a story on | Lights and particles of zones |
| Returns, [host half](anomaly/s3_return_host.script) and [client half](anomaly/modxml_s3_online.script) | Whoever has fallen out of the map, is stuck, or has come back from death into a hostile camp | How a player dies |
| [Papers of the laboratories](anomaly/s3_papers_host.script) | That each squad finds its own copy of what the map holds once | Who wants them |
| [Routes](anomaly/s3_routes.script) | Exits of the current map, read from `txr_routes` | Everything else |

### GAMMA

| Part | Owns | Knows nothing about |
|---|---|---|
| [Local work](games/gamma/s3_tasks_host.script) | That a map only offers tasks within itself, and no bounty without a victim | How a task picks its target |
| [Rules of the world](games/gamma/s3_rules_mcm.script) | What the owner has chosen in `world.json`, what each player has chosen in the menu, and which of them counts | What a rule changes |
| [Wounds and armour](games/gamma/s3_care.script), only in a client | That medicine mends limbs for good, and mechanics mend armour | Who has chosen it |
| [Placed tasks](games/gamma/s3_placed_tasks_host.script) | Which tasks of GAMMA wait for the player at a fixed place | How a task travels |

| [Stories that scripts lead](games/gamma/s3_stories_host.script) | That Hidden Threat, Clear Sky and the DRX line go on for each squad, and follow a player into another faction | The steps of these stories |
| The arena, [host half](games/gamma/s3_arena_host.script) and [client half](games/gamma/s3_arena.script) | Whose fight it is, and that a lost one can be fought again | What a fight consists of |
| [Bags of the dead](games/gamma/s3_bags_host.script) | Whose the bag is that a dead player leaves, and when it is gone | What goes into it |
| [Things of a story](games/gamma/s3_story_things.script), only in a client | That a talk which breaks off gives back what it took, and that such things stay with a dead player | What the talk is about |

### Raid into Darkness

A shelter and maps that a squad visits for half an hour. It has no story and no roads, so of the Anomaly layer it leaves out roads, unlocks, zones, errands, companions and story squads.

| Part | Owns | Knows nothing about |
|---|---|---|
| [Sortie](games/raid/s3_sortie_host.script) | Where a squad comes out, how much time it has left, and that a map is inhabited anew when it starts | Tasks |
| [Tasks of the notebook](games/raid/s3_raid_tasks_host.script) | Offers and standing of each player, how a taken task travels, who is paid | How a task prepares its place, which is the mod |
| [Client half](games/raid/s3_raid.script) | Shows the time, the offers and the marks, hands over the pay | How any of them came about |
| [Setup](games/raid/setup.py) | What the installation needs before our engine runs it | Everything else |

**A sortie.** The first of a squad who leaves draws a landing far from those that other squads used in the last half hour. Whoever follows within five minutes comes out next to them. The seconds that are left lie in the record of every member, so they survive a restart of the map, and a newcomer to the squad goes on with its clock. At zero the client does what the mod does. A map is everybody's: it fills up while somebody is there, never near a player.

**A task.** The client only asks for it. The taken one lives in the squad's journal, like GAMMA's, and the map it leads to prepares it on arrival. If its owner goes home or dies while a mate is still out, the mate goes on with it. It fails with the death of the last one. The pay waits until the whole squad that is at home has loaded, and reaches those elsewhere as news.

### Coordinator

| Part | Owns | Knows nothing about |
|---|---|---|
| [Host channel](travel/host.py) | Commands and events of one server process | What they mean together |
| [Coordinator](travel/coordinator.py) | Which character may enter which map, and when. Passes squad changes to every map | Record format, SQL |
| [Roster](travel/roster.py) | The v20 record format | Processes |
| [Store](travel/store.py), [schema](travel/schema.sql) and its [migrations](travel/migrations) | One owner per character, slots, decisions, squad membership, waiting news | Files, processes |
| [Online world](travel/online.py) | Which maps run, login, reconciliation, autosave and backups | The rules of one crossing |
| [Map retention](travel/capacity.py) | How long to keep an empty map, free memory observations and eviction order | Whether a map is safe to stop |
| [Map process](travel/mapserver.py) | Start, stop, checkpoint and restore of one map | Players |
| [Processes](travel/processes.py) | Everything that Windows and Linux do differently: start, find and end a process, its CPU and memory, free memory | Maps |
| [World clock](travel/worldclock.py) | One time, one next emission and psi storm for all maps | Everything else |

The split between a map process, the coordinator and the store is sound: adding a map means attaching another `Host`. The tests replace either side with a fake. [ONLINE.md](ONLINE.md) describes the lasting world built from these parts.

**Account.** A player is a LAN ID together with a secret key that only their client has. The store keeps a hash of the key. The travel lab has no keys: a LAN ID and a nickname stand in for the account there.

### Dungeons of a squad

A laboratory that others have just cleared is no fun, so the undergrounds named under [`private`](ONLINE.md) belong to whoever goes down. [copies.py](travel/copies.py) holds the settings, [online.py](travel/online.py) the rules.

**A copy is a map.** It has a process, a port, a save and a place in the database of its own, under a name such as `l04u_labx18_7`. So saves, crashes, moves and logins work as everywhere else. The scripts know nothing of it: inside, the map has its usual name. All copies share the installation of their map and add a folder of about 2 MB, `maps/LEVEL/copies/NAME`. Settings of the game lie in the installation, so a copy does not save them.

**Which one.** The first answer counts:

1. The copy where a squadmate is right now
2. The copy where this squad has been
3. The copy where this player has been, alone or with others
4. A new one, from the save that the map had before anybody played it. The coordinator makes this save ahead, once for each level

So the one who goes first decides for the squad. Whoever has never been there goes first to a new copy, and the others follow. Whoever wants friends to help in their own copy goes first themselves.

**How long.** After `hours` a copy is not offered any more, and the next visit makes a new one. It does not end while somebody plays there or has left less than an hour ago, so whoever dies in it can still fetch their things. An empty copy leaves the memory after two minutes. Once a minute the coordinator removes the old ones, with their saves, unless some character has logged out in one. That copy waits for its player.

**A change of the squad** moves nobody. Whoever leaves the squad inside stays where they are, and may return as long as the copy lasts. Whoever joins from outside is let in.

**Tasks.** What a task wants in a dungeon is kept for its player in `s3.copy_wish`, and becomes an errand of every copy that this player or a squadmate enters. When the player's squad has picked the thing up, the wish is over. The same goes for what the dungeon itself puts there for a task, such as the papers of X16: whoever leaves without them finds them again in the next copy.

A dungeon that becomes private in an old world keeps its shared map for whoever is still inside. Everybody else gets a copy.

### Empty maps and QA preloading

The entry map, occupied maps, arrivals, outstanding logins and both ends of a move are protected by `World._unused`. The next empty map to expire makes room first. Memory pressure is sampled every five seconds on Windows. The coordinator waits for a retiring process to finish and samples again before retiring another. Existing worlds without the two new settings keep the previous fixed timeout and no memory threshold.

Only a loopback world whose database name ends in `-qa` reads `sync/warm.txt`. A hint names one configured map and has a unique ID. The next test can overwrite it. Normal demand takes priority, and a hint never grants admission, moves characters or bypasses the map count limit. The crash and cold-start checks keep their on-demand starts.

### Loading maps

The [loading policy](../../src/xrGame/xrRazom/server/xrr_loading.h) leaves the console memory report available on demand. Online games skip its automatic startup and menu scans. Servers and headless QA clients skip optional resource prefetch and rendering. The complete precache countdown still runs. Frame 5 fires `game_loaded`. The last `End` finishes the countdown. The simulation keeps its normal tick scheduler. Visible clients keep their graphics settings.

### Running a map without a GPU

The [startup policy](../../src/xrGame/xrRazom/server/xrr_headless.h) selects the backend from the process flags in WinMain, before reserving LuaJIT address space or initializing the desktop. The DX11 executable dispatches `-s3_server` and `-s3_headless` to [NullRenderer](../../src/xrGame/xrRazom/server/xrr_null_renderer.h). It supplies logical dimensions and keeps the model registry. No graphics device, window, presentation surface, hardware input or GPU upload is required. The normal renderer stays in the same binary for players and for [paired comparison runs](HEADLESS.md). The [linker settings](../../src/xrEngine/xrr_server.props) load optional graphics, input and social libraries on first use in the release DX11 builds.

[Level loading](../../src/xrEngine/IGame_Level.cpp) still calls `Render->level_Load`. It loads lights used by AI. [Game objects](../../src/xrEngine/xr_object.cpp) still call `Render->model_Create`. The CPU needs the model hierarchy, animations, transformed bone locations, triangle indices and skin weights for physics, line of sight and hit queries. The environment and [UI](../../src/xrGame/xrRazom/server/xrr_null_ui.h) use empty draw interfaces. Dialogs, font metrics, atlas rectangles, inventory and scripted menus continue to work. A test with a drawing client still needs a complete installation.

The [sound backend](../../src/xrGame/xrRazom/server/xrr_sound_events.h) has a clock and no playback targets. Game emitters advance through their simulated states. Their source metadata, timing, level occlusion and NPC hearing events stay active. No output device, sample mixer, voice capture or local voice playback starts. Server voice forwarding stays in the network layer. A hearing marker from the NPC memory callback is required in each measured silent process. It proves event delivery, without measuring reaction accuracy for every sound or NPC.

The [collision vertex format](../../src/xrGame/xrRazom/server/xrr_hit_mesh.h) stores the original positions, bone IDs and weights. The CPU still builds the per-bone face lists and uses the existing intersection code. The render-only thread pool for four-weight skinning stays off. Game and particle workers keep the simulation running.

The [LuaJIT allocator](../../src/3rd%20party/luajit-2/src/xr_alloc.c) reserves the full low address range at startup. Under NullRenderer it commits and decommits only the runs that the Lua allocator takes or returns. [Readers and directory lists](../../src/xrGame/xrRazom/server/xrr_script_files.h) opened by Lua also have a Lua owner when a mod skips its explicit close. A reader lent to a script by the engine keeps its original owner. The [heap hook](../../src/xrGame/xrRazom/server/xrr_heap.h) asks Windows to release idle pages once a replacement level has reused existing blocks. It leaves the working set policy alone.

Point lights keep their gameplay state without allocating six shadow views. The runtime keeps compiled particle actions and frees the properties used by the editor. Particle import and export need a drawing client. On teardown, particle groups hand any children whose deletion callback was cancelled to the existing deferred model queue. Once the initial spawn is complete the [network packet pool](../../src/xrGame/xrRazom/server/xrr_spawn_packets.h) keeps 32 released packets for reuse. Packets still in the queue remain available for processing.

[Effect definitions](../../src/xrGame/xrRazom/server/xrr_particle_files.h) and [global sound metadata](../../src/xrGame/xrRazom/server/xrr_delayed_sounds.h) load on first use. Level-specific sounds retain eager loading. The [gameplay XML reader](../../src/xrGame/xrRazom/server/xrr_xml_includes.h) reuses already expanded includes within the current document. It discards the data before DXML callbacks run. [Comparison switches and byte checks](HEADLESS.md) cover these paths.

### Online checkpoints

Online maps check for coordinator commands every 50 ms during normal ticks. Routine maintenance, news and game callbacks stay on a 250 ms interval. A save is acknowledged only after the required files have changed and the player roster passes validation. A consecutive save waits for the file clock to move past any matching whole-second timestamp. The guards after a join or departure still apply.

For `s3_world` the map captures GAMMA's `.scoc`, the A-Life stream and the player roster in one simulation tick. Only [compression of the finished stream](../../src/xrGame/xrRazom/server/xrr_checkpoint.h) runs on a worker. The frame pump publishes `.scop` and calls the usual post-save hook on the game thread. The next save or teardown drains any outstanding job. Pending confirmation runs on each tick, and [the coordinator](travel/mapserver.py) still promotes only a confirmed set of files. Online maps skip save thumbnails and the co-op autosave after a new character joins. Recovery uses only the coordinator's checkpoint.

During the object pass, the [wrappers](../../src/xrGame/xrRazom/server/xrr_checkpoint_dispatch.h) check the current luabind method for `can_save` and `STATE_Write` on every call. Native defaults run directly. Overrides still go through Lua. No entity bytes are reused between saves. The [GAMMA adapter](games/gamma/s3_game.script) shares up to 8192 split option paths between two save handlers. Each handler reads the current values on every save.

### Loading scripts

[The loader](../../src/xrGame/xrRazom/server/xrr_lua_source.h) reuses the unlocalizer's compiled expressions. Online clients also keep up to 24 MiB of source and LuaJIT bytecode per loading thread. Only buffers of at least 1 KiB with a file name are eligible. A hit requires identical bytes after namespace insertion and mod rewrites. Every VM loads a new function and runs it. A mismatch or failed load falls back to compilation. No bytecode is stored on disk or shared with other processes. Servers keep no chunk cache.

## The server's own actor

The engine and GAMMA cannot run without an actor. A-Life starts with it, and scripts keep the world's state in `db.actor`. So it stays, as an object that owns that state and plays no part in the game: no body, no hits, unseen by NPCs, not in any list of players, unable to change the level.

Code that asks where "the actor" is has to ask for the players instead. In C++ use `xrr_nearest_actor_distance` or `xrr_nearest_peer_dist_sq`, in Lua `XrrPlayers():NearestPlayerDistSqr`. A script that needs a whole player runs inside `XrrPlayerIdentityCall`. Our own scripts have one place for this, [s3_player_host](core/s3_player_host.script): `within(player, fn)` works for a player and brings the journal of their squad, `near(position, fn)` makes `db.actor` the nearest player for the length of a call. Do not swap `db.actor` anywhere else.

The server uses the same [simulation backend](#running-a-map-without-a-gpu) as a full headless QA client. It keeps skeletons for hits and NPC motion.

### Shortcuts

Places where the server does not do what the game means, and what would replace each. Add a line with every new one, and remove it with the shortcut.

| Shortcut | What it costs | The proper way |
|---|---|---|
| Hidden QA guides skip the scripted fade | A test journey omits the visual delay before the request. The game still sends the request and waits for permission. | Measure the visible experience on a graphical client |
| The hybrid crowd uses four full games and synthetic movement for the rest | Only four exercise actual game logic. The test supplies equipment, a quest item and the encounter. | Run more full clients on separate machines and compare to real sessions |
| The server keeps an actor of its own | Every script that asks for "the actor" gets it unless somebody redirects that script | GAMMA's scripts would have to name a player. Around 4,600 lines use `db.actor`, so redirect them where it matters |
| [The world's own life](anomaly/s3_world_host.script) puts the nearest player into `db.actor`, or their rank on the server's actor, for the length of a call | Breaks silently when GAMMA renames these functions | Conditions that take the player as an argument |
| `grok_dynamic_despawner` is off | A crowded place keeps all of its NPCs | A limit that counts from every player |
| Limbs heal for good, and mechanics mend armour. GAMMA wants a second medicine, and repair kits | Medicine and kits are worth less. The owner of the world can turn it off, and so can a player | None, it is a choice of the owner |
| A thing taken from the map comes back after 30 to 60 minutes, 150 m or more from every player. GAMMA puts it on another map at once | The numbers are a guess. After a restart the time counts anew | Numbers from a game with people |
| A stash opens for everybody 48 hours after somebody has learned of it | The owner may come too late | Fine for a world that goes on. The owner of the world sets the hours |
| A stash that nobody has opened is gone after 7 days, unless a task needs it. GAMMA keeps it for ever | Whoever has been away for a week finds nothing | Fine as it is: the boxes of a map are few, and each would be taken some day |
| Coordinates always lead to a stash on the map where they were found | GAMMA also takes the maps around | Marks and contents that another map keeps |
| The goodwill of the server's actor is the sum of what all players earned | Radio packages of the factions come as if for one very popular player, and anybody may find them | Packages by the goodwill of each player |
| Traders stock by the goodwill of the server's actor | The same goods for everybody | Stock by the player who trades |
| Tasks that choose a target choose it on their own map. Deliveries, stashes and hunts on other maps are not offered | Fewer tasks | Tasks whose target the other map chooses |
| A squad that code of a story creates, and not the description of a task, is found only on its own map when the story removes it | It may stay on another map after its story | The errand host keeps where each named squad was put |
| A story squad that no task created, such as enemies in a laboratory, belongs to the world | Its death counts for everybody. Those whose death would fail a task cannot die | Ownership for each player who talks to them |
| People whom a story needs cannot die, also where GAMMA lets them: by an enemy player, or while they are escorted | A leader of a hostile camp takes any number of bullets, and an escort cannot fail by a death | A copy for each squad that comes back, as created squads have |
| A client does not remember a switch it has pressed. Whoever comes back to the map sees it on again | It can be pressed again, and nothing happens: the server knows that the squad has done it | The state of its switches for a player who joins |
| A code lock and the door behind it are the world's | Once somebody has opened it, it is open for everybody | Fine for a door |
| Companions of a story travel without their health and things | They come as new | The whole creature in the record, as with characters |
| A deadline of a story task (`set_impending_doom_timer`) stays on the client and never reaches the server | Six timed tasks of the Living Legend and Mortal Sin cannot be failed by waiting | A deadline that only counts while somebody of the squad plays. The clock of the world goes on at night, and a day of it is four hours |
| Any player may take things from the companion of another, as in the co-op | A stranger can rob them | The name of the player who takes, in the question that the engine asks |
| The wish for riches gives 500,000 roubles, once for a character | GAMMA creates one of every section with a price, more than 550, and crashes at `mp_medkit_old`, which has no `box_size` | Fine: the economy of a world would not bear the things. The sum is `RICHES` in `s3_wishes.script` |
| Immortality makes no zombie of the player: `gameplay_disguise` of GAMMA knows no such faction and refuses | The player wakes up in the grave and is liked by zombies and Monolith, that is all | Fine, a zombie for ever would be worse |
| The Bar has one arena | Other squads wait until a fight is over, up to 90 seconds after a victory | Fine for one place |
| Two squads in two scenes with a camera on one map at the same moment | The game keeps one scene in mind, so the first may wait for ever | The scene in the callback |
| A zone that is also a light, a particle or a cutscene belongs to the world, about 20 of those that move progress | The first squad uses it up for everybody | A state of these schemes for each squad |
| What the story tells each faction at its start is copied from `on_game_load` of `ui_mm_faction_select.script`, where it is local | A faction that GAMMA adds or changes there has to be copied again | The same lists where other scripts can read them |
| What the world itself asks of the story, such as how many mutants a smart terrain gets once the Brain Scorcher is off, is true as soon as one player known on that map has done it, or began as Monolith, Sin or a zombie | The south changes for everybody after the first of them | A choice: the world as its most advanced player left it, or as most of them did |
| Only the client checks that the road through an exit is known, and it writes the list itself | A changed client can use every exit of its map | The server carries out the sale of a road, then checks it at the exit |
| Raid: 8 of its kinds of tasks are offered. Escorts, evacuations, scans, mines, laboratories and deliveries into a stash are not | Fewer tasks | Each kind as its own step in the tasks module |
| Raid: the great surge at the end of a sortie exists only for the players whose time is up | Nobody else on the map takes cover from it | Fine for a shared map |
| Raid: the events of a map that the notebook shows are not those of the map's own process | The notebook promises other events than there are | The home map asks the others, or draws for them |
| Raid: a landing is not cleared of who stands there | Rarely, a squad comes out next to enemies | Choose among landings with nobody near |
| Raid: a task with a deadline runs by the world's clock | It also runs while nobody of the squad plays | A deadline that counts only while they do |
| Raid: a client can write the variables of its own character, offers and standing included | A changed client can write itself a good task | Variables that only the server may write |
| An anomaly that throws a player hours ahead only stuns them | The clock stays where it was | None: the clock belongs to everybody |
| Someone who has joined another squad after a visit can clear a second copy of a dungeon with them on the same day | More loot than one visit a day | Count visits for each player, and not for the copy |
| What a private dungeon has made for a task before the thing was picked up is made again in the next copy, whether or not the task is still open | A useless paper on the floor | Ask the journal of the player |
| An underground or the generators may draw the next emission only an hour after it was due | None known | A schedule drawn by the coordinator |
| Windows simulation and graphical clients share one executable. The [Linux target](native/README.md) implements only stage 6 | The Windows build still requires the DX11 SDK. Linux keeps CPU model data, weather and HUD parameters, sound events and gameplay callbacks. It lacks GPU rendering, voice capture and Steam matchmaking | Test model, lighting, sound and UI changes against the graphical Windows client. Check gameplay parity before wider use |
| The optional compact installation filters files by their role | A mod update can put new gameplay metadata in a skipped visual archive | Test it on a fresh QA copy. Retain the donor and a full installation for drawing clients and renderer comparisons |
| The optional packed donor serves media through X-Ray’s VFS | It adds a separate copy on disk. A mod opening those files through the OS can miss them | Use the loose donor for those mods. Rebuild a fresh snapshot after updating mods |
| The optional [CPU-only archive records](HEADLESS.md#dropping-drawing-and-playback-data-from-private-archives) use existing model and sound paths | External readers expecting the original vertex or Ogg format cannot consume these records. A second pass can remove graphical data from 47 stock archives in the tested setup | Keep the original media for comparisons and mods that read bytes directly. Use a new world directory and matching executable for this format |
| The [Linux travel test](HEADLESS.md#native-linux-game) launches the game directly with a temporary PostgreSQL database | Both the native ELF test and Wine reference bypass the Windows production map supervisor. A bind mount and tmpfs have different memory and I/O costs | Validate persistent disks, crash recovery and process supervision separately before deploying |
| Linux QA uses the standalone GNS direct-IP backend. The optional Windows peer connects over a loopback UDP bridge through Docker exec | Each side stays on its own loopback. The bridge adds latency, handles one client and uses fresh ports per process | Keep this an interoperability check. Test production routing and load separately |
| The Linux simulation uses Clang extensions, a case-insensitive include overlay and selected desktop API shims | Existing Windows names, mod paths and persisted LuaJIT bytecode require compatibility. Some optional UI and renderer commands are unavailable | Keep the save fixture and real map checks. Audit scripts before changing mod sets or the Lua version |
| Particle source actions are discarded after compilation in NullRenderer | Editor import and export need complete definitions and first-use parsing can expose mod errors late | Use a full graphical build for editing. Keep child lifetime and collision tests when changing the particle library |
| Particle definitions and global sound parameters wait for first use | A malformed file can surface later in a session. A burst of new effects can cause file reads during play | Compare `-s3_eager_particles` and `-s3_eager_sounds` on a QA map. Keep gameplay callbacks, hearing and timing checks |
| NullRenderer creates the legacy patch, download, connection and error dialogs on first use | Mods that change the XML of those dialogs will see their callback later | Compare with `-s3_eager_dialogs` and check disconnects and menu travel after changing UI mods |
| [Indexed bone tracks](HEADLESS.md#skeletal-animation-tracks) use mapped external OMF files in NullRenderer | A new pose can incur a page fault. Files remain mapped until their last motion library is released | Keep game data immutable while running. Compare `-s3_eager_motions` and run `--verify-motions` after changing animation formats |
| The [file reader](HEADLESS.md#mapped-file-handles) closes its own read-only handles as soon as the single view is ready | The reader can no longer map another region from those handles | Keep `UnmapViewOfFile` in the reader destructor. Shared archive handles and writable files retain their original ownership |
| [Level unload](HEADLESS.md#unused-models-between-maps) releases idle model bases and unreferenced shared blocks in stage 6 | Revisiting a map can load the same models again. A new consumer of shared data must retain its reference | Compare `--keep-models` and `--keep-shared` on both repeated trips and a full world tour. Run the concurrent shared block test after changing reference counting |
| [Pruning stock files](HEADLESS.md#pruning-overridden-files) relies on the tested VFS mount order | Removing a mod from that private donor also removes access to the stock data it replaced | Rebuild from a complete installation for each mod change. The optional pass validates the mount table and mod CRCs |
| [Progressive meshes](HEADLESS.md#progressive-skeleton-meshes) use only the highest-detail window for bone queries | A future collision routine choosing a coarser mesh would need those indices | Keep full archives. Run `--verify-lods` and compare `--full-lods` when changing picking or bone enumeration |
| The [static level builder](HEADLESS.md#static-collision-tree) writes OPCODE's final tree directly in stage 6 | Its partition and layout must match OPCODE after future changes | Compare all nodes with `--all-maps --verify-cform`. Use `--stock-cform` for the original builder |
| Simulation commits pages in the low Lua pool as it grows | A later allocation can fail under heavy memory pressure. Reserved address space and resident pages have different costs | Maintain memory headroom. Compare with `-s3_eager_lua_pool` and test both modes with [the allocator check](HEADLESS.md#luajit-reservation) |
| Returning free Windows heap pages after a transfer depends on OS support | A failed request leaves free pages available for reuse. Profiling a large heap can itself delay a load | Use `-s3_keep_heap` for comparison. Reserve `-s3_heap_profile` for diagnostics |
| Two GAMMA save handlers share read-only path components | Future changes to `smr_config` or `dph_mcm_save_storage` could mutate a shared table | Check again after mod updates or disable with `-s3_stock_mcm` |
| The checkpoint fast path recognises luabind's native dispatcher | Its selection rules could change with luabind | Compare object bytes after binding changes or disable with `-s3_stock_objects` |

## Two independent squads

**On different maps** this works today. Each map is its own process with its own A-Life. A crossing names one route, so a squad leaving Cordon does not wait for a squad on Garbage. Saves freeze only the map that writes them.

**A squad that travels together** is several players granted at the same time. Everybody asks at the exit separately. Those who left for the same map move in one `Crossing`. The coordinator waits up to three seconds for squadmates who are still packing, then moves the rest and brings the latecomers in the next one. Strangers do not wait for each other. A full destination returns only the players who did not fit.

**On the same map** two squads share A-Life, enemies and loot. That is the point of a common world. They also share things they should not, because the engine has one host:

| Shared now | Should be |
|---|---|
| What the world itself tells, such as the death of a quest NPC, and tasks that it gives | Fine. World facts are the same for everybody. |
| What is left in a stash after its owner has taken something out of it | Fine for a common world. Until then it is [theirs](#whose-things-are-in-a-stash) |
| Chat | A squad channel besides the common one |
| Party-wide level change of ordinary co-op | Already replaced by individual travel under `-s3_ingame`. A map refuses to change its level from the moment it is open (`xrr_keep_level`) |
| Time and surges | One world clock that every map of an online world follows. In the travel lab they are still separate. |
| Traders and stashes, separate on each map | Fine as it is. Each map is one process and one owner. |

### How a squad works

A player types `/squad invite NAME` in chat, the other one answers `/squad join`. `/squad` lists the members, `/squad leave` leaves. Up to five players, one squad each, and a squad of one is dissolved.

1. The client sends the request. The server takes the sender's identity from the connection and checks the invitation.
2. The map reports the agreed change to the coordinator, which writes it to `s3.squad_member`.
3. The coordinator sends the full membership to every running map, and to each map that starts later. Every map tells its own players who their squadmates are.

Membership survives a crossing, a disconnect and a map restart. It names accounts, not characters in a world, so members can be on different maps or offline. The coordinator still moves individuals. A squad is a reason to wait for each other, never a unit of ownership, so one disconnected member cannot hold the others.

| Filtered by squad | Where |
|---|---|
| Map marks, including editing and removal | Server. Strangers never receive them. |
| Pings and the followed target | Server |
| Name above the head, position on the map, party panel | Client. The server has to send the pose of everybody nearby, so this is presentation, not protection. |

Marks stay on the map where they were placed, also while their author is elsewhere. They belong to the author, so they leave the squad together. Without `-s3_ingame` nothing is filtered and ordinary co-op behaves as upstream has it.

### Whose task it is

GAMMA's scripts and the engine know one journal, that of the host actor. The server keeps a journal for every squad, one for every player without a squad, and one for the world. Only one of them is in place at a time. While a script accepts, checks or completes a task, or a message of a player is handled, the journal of that player's squad is in place and the engine knows whose turn it is. This *scope* bounds everything the script does. So two squads can do the same task at the same time, each at its own stage.

| Bounded by the scope | Where |
|---|---|
| Tasks, their stages, timeouts, variables, and the script state of the task modules | Server. A joining player only gets the journal of their squad. |
| Items that count for a turn-in, and that it takes | Server |
| Money, items and reputation of the reward, and news | Server |
| Info portions that a task or dialog gives, and the conditions that ask for them | Server |
| Stash spots that a PDA or a task reveals | Server |

A task belongs to the player who took it. When that player leaves the squad, the task goes along. The others can take it anew: they lose the notes that GAMMA itself takes back when the task fails, for with them the giver would not offer it. When two journals become one, a task that both have stays once, at the further stage. When the player goes to another map, a task that means the same there goes along, and the squad keeps the others.

**Progress** belongs to each player, and a squad knows what any of its members knows. It is learned by all members who are in the squad at that time, so it stays with everybody after they part. It travels to the next map with the character. What no player's action caused is known to everybody.

**The server's own actor** is nobody's character, yet scripts put things into its inventory. What a script creates for the player goes to that player. Copies of rewards that the squad already gets are released, and so is the starting kit. Items on their way to a turn-in may stay for three seconds. Nothing in that inventory can satisfy a delivery later.

Journals and progress are saved with the world.

### Whose things are in a stash

A box holds a share for each squad that has learned of it. [s3_loot_host](anomaly/s3_loot_host.script) decides, and the engine asks it before anybody takes a thing out of a box or changes it there. "Checked" is what `loot`, `share`, `leftover` and `parting` do on two full clients. The rest follows from the code.

| Who and what | What happens | Checked |
|---|---|---|
| Two squads, one box | Each finds its own share and keeps the mark until then | Yes |
| Both have the box open at the same time | What the first one has only looked at goes back and waits. Nobody can take the things of the other one, even if the window shows them | Yes |
| Somebody looks and takes nothing | It stays theirs | Yes |
| Somebody takes a part and leaves the rest | The rest is for everybody, as in the game. The thing of a task still waits for its squad | Yes |
| A squadmate opens the box, or brings the thing of a task | It counts for the whole squad. The giver takes the thing from whoever has it | Yes |
| Somebody joins a squad that knows a stash | They see the mark and may open it, until they leave | Yes |
| A squad parts, with a stash that both have known | Both still know it. Who comes first takes it, and the mark goes for both | Yes |
| A squad parts, with a stash for a task | It stays with whoever has taken the task. The others lose the mark and the task | Yes |
| The others want the task too | The giver offers it again, with a stash of its own | Yes, the offer itself by its condition |
| Whoever has taken the task leaves, and somebody else has its thing | The thing stays with whoever carries it. They have to hand it over, or the task has to be cancelled and taken again | No |
| Two with the same task become a squad | One task is left, the one that has got further. Both shares are for the squad, so one thing is left over | Yes |
| After `stash_hours` | Whoever finds the box gets the old share too, without the thing of a task | Yes |
| After `stash_days` | The share and its mark are gone. A share for a task stays, but the box takes other stashes again, so that a player who never returns does not block it | Yes |
| The task is cancelled or done, and the stash was never opened | It is a common stash from then on, with its hours and days | No |
| The player is on another map or offline | The share and the task wait on their map | No |

### News for members who are not here

A road, an achievement, an article, a step of a story and standing with a faction belong to the squad. Members on the same map get them at once. For the others the map writes a line, the coordinator stores it in `s3.news` and passes it to every running map. The map where the member plays keeps it. A map also asks for the waiting news of everybody who arrives. The number of the last news that a character has heard lies in its own record and is saved together with what the news brought. The row is deleted when that record reaches the database. So a crash of a map or of the coordinator neither loses news that was stored nor counts it twice. What a map tells in the second when the database is lost is gone. Stash marks belong to their map.

### A task that leads to another map

It goes there with the player who took it, in the character's record, and leaves the journal of the old map in the same moment. So it is in one place at a time and pays once. The squad on the new map gets it, the squad on the old map loses it until the player is back. This works for tasks whose stages only ask for progress and items, and whose places and giver have a name. Tasks that one of GAMMA's modules runs with somebody of this map stay where they are.

Some modules only wait for the player at a fixed place, and at the end for the walk back to the giver: a body to search, cars to blow up, a fight at the flea market. `PLACED` in the module lists them. Such a task leaves while its module has noted nothing, or when only the giver is left, so no number of a person or a thing has to mean the same on two maps. In between it stays where the fight is. The body and the cars appear on the map where they belong when the player comes. Until then the mark points at a camp of that map. That matters: the bodies that GAMMA announces on Garbage lie on the Meadow.

Story tasks whose steps are code go as well, when that code asks for nothing else: `STORY` in the module lists them.

What a task creates belongs to the place. When it puts a squad, an item or a body on another map, or clears a camp there, the map sends an *errand* the same way as news. It waits in `s3.errand`, also until that map runs. The number of the last errand lies in the save of the map that did it, so it is done once. The errand names its player.

### Squads of a story

GAMMA has one player, so there is one guide and one boss, and a death is a fact for everybody. On the server a squad that a task creates belongs to that player.

- Its death is a step for its owners and their squads, whoever killed it and wherever they are. Strangers who did it get nothing of the story.
- Two squads on the same step share a squad that has a name. Both get its death, and it leaves when the last of them is done. Enemies without a name come for each squad.
- If its death fails a task, [nothing can kill it](#people-who-live).
- What its people do by themselves follows the journals of its owners. Strelok leaves his roof once one of them has spoken to him, and that mark goes to them.
- A name is not in the world only once. One story wants Strelok in his hideout while another wants him on a roof, so both may be here. Whoever asks for the name gets the one of the player that the server works for.
- Some start a talk by themselves, as Sabaoth does. The game opens the window for its actor, and here such a person would talk to nobody for ever and be busy for everybody. The nearest player of that story gets the window.
- Some phrases end the talk and then give a task or money, as Stitch does. A client's work reaches the server only while it talks, so there the talk ends when its phrase is done.

### People who live

In GAMMA whoever loses the wrong person loads a save. Nobody can do that here, and the person is everybody's. So [their module](anomaly/s3_people_host.script) keeps alive every named person who gives work, whom GAMMA itself keeps alive, or whose death only fails a task. It reads this from GAMMA's own files and has no list of names.

- GAMMA writes "invulnerable until the player is an enemy" for most of them. On the server some player always is, so the rule is read as if nobody was.
- A rule that asks for progress, such as the fight that a player chooses with Strelok, is the story's own word and stays.
- A death that completes a task is allowed, as Eidolon's is. Bounties only pick people without a name.

GAMMA also lets no squad appear within a short distance of the player, so that nobody pops up in view. In its own world everybody near is already there when the map has loaded. A player of the server comes into a world that runs, and whoever was offline next to them would stay away until they left. So for 15 seconds after somebody arrives, people around them may appear. Monsters may not.

### Where a player would load a save

GAMMA lets a story break, because its player has a save from before. Here nobody has one, and the world has gone on for the others. These are the places where that mattered, and what happens instead.

| What went wrong | What happens now | Checked |
|---|---|---|
| Falling out of the map, a closed room, a camp of enemies after death | The server leads the player to a friendly camp without danger. `/unstuck` in the chat does the same for whoever stands still for 20 seconds, every 10 minutes | Yes |
| Papers of a laboratory are there once, and a stranger has taken them | A copy lies there for each squad | One of the 9 places |
| A story task put its thing on the ground, and a stranger took it, or both copies | Another one lies there for whoever has the task, up to 5 times | Yes |
| A camera flies over a place, and the story goes on when it has landed. The server never moved its camera, so it never landed | The server moves the effects of its own actor's camera like a game does, so the flight ends. Only those in the scene are taken along | In the arena and in the prison of Hidden Threat |
| A death that the logic of a person notes for the story was noted by every client that saw it | The server notes it, for whose story it is | In the arena |
| The arena: a lost fight could not be fought again, and the second player found it used up | One squad fights at a time, the next one begins with its first fight. A loser gets their things back and may try again | Yes |
| A task handed in at the moment when its goal moved came back into the journal, already paid and never to end | The server sends nothing about a task whose end is decided | Yes, the moment is forced |
| A cancelled task kept its notes, and its giver never offered it again | The notes go with the task | Yes |
| A talk that broke off after a thing was handed over, before the story noted it | The thing or the money comes back | Yes, with one of 13 talks |
| Hidden Threat was switched off for the world by the server's own actor, and by each client for a character without a faction yet | It begins for each soldier by their own rank, and waits for each on its own | The first steps |
| The DRX line counted the tasks of all players together, and Clear Sky took each step once | They belong to the character and the squad | The counter only |
| A player who changed sides got no story of the new one | The new faction offers its first work | Yes |
| The bag of a dead player was open to everybody and stayed for ever | It is theirs and their squad's for `stash_hours`, and gone after `stash_days` | Yes |
| A thing of the story was in that bag | It stays with its owner | No |
| "I want the Zone to disappear!" ends GAMMA with an error on purpose | The Zone disappears for the player: a word in the main menu, and the character waits for the next login | Yes |
| Immortality leads into a grave on another map without a question | It asks first | Yes |
| Somebody has made a wish, and the Wish Granter was silent for everybody | It is silent only for whoever has wished | Yes |
| A zone calls an ambush for each squad, as in all laboratories. The second squad doubled it, and a patrol with more than seven ended the map | Those of the ambush that still live are not called again. The fallen come anew for the next squad | In the Sarcophagus |
| A squad that finds nowhere to go sleeps until the next load, and with it the person whom a task wants dead. Up to 8 of 500 squads of a map slept after some minutes | It looks for a place again after a minute | Yes, the sleep is forced |
| A save that a map cannot load any more | The third start in a row takes the world of a day ago, with the newest characters | In a unit test |

A player who hits somebody of a friendly camp by accident is their enemy on that map. The next map, or a new visit after a restart, knows nothing of it.

### Companions of a story

Some people of a story go along with the player: Rogue to Pripyat, Strelok and Stitch to the power plant. In GAMMA they change the map with their player. Here [their module](anomaly/s3_companions_host.script) takes such a squad out of the old map and lets it appear next to the player on the new one. On the way it lies in the character's record. They follow whoever has called them. When somebody else's story needs the same person, one stays behind for them.

### Hired companions

Whom a player has hired goes along as a description in the character's record: name, looks, rank, health, things with their wear and upgrades, and until when they are paid. [Their module](anomaly/s3_hired_host.script) takes them out of the old map after the player has left it, and the new map makes the same person again next to the player, two steps away: in the same point the two throw each other into the air, on Radar back into the exit. Whoever was told to wait stays.

The co-op has one company for all players. In a world of strangers each has their own. The server carries out an order only for the player whom that companion follows, or for a mate who names one. It tells every client who belongs to its player (`s3_party`), and the client counts only those against the limit of the game.

### Zones of a story

A zone of GAMMA goes through its sections once: somebody enters, a voice speaks, the next task begins, and it is used up. On the server every squad goes through it on its own. The place of each player is saved with the map. Info portions, tasks and sounds go to that squad. What the zone puts into the world, such as an ambush, comes once for each squad.

A switch that a player presses, such as the one of the Brain Scorcher or the four of X16, is the same thing. The co-op presses it for the whole world: the server and every client on the map would each take the step. Here the press reaches the presser's squad alone, runs on the server for that squad, and the switch stays on for everybody else.

A zone that only looks at one player, such as the field of the Brain Scorcher, runs in each client by itself. The client half starts it anew on every arrival, because the state that comes with the map is that of whoever was first.

A countdown on the screen, such as the one in the bunker under the Radar, belongs to one squad as well. It stands still while nobody of them is on the map. The server counts and tells that squad's players every second, the client half draws it.

Zones that are also a light, a particle or a cutscene do not work this way. They are in the table of shortcuts.

A task may point at somebody who exists only in another map's process. Then the mark stands at the place where a task creates them.

### Trust

A client simulates its own player, as in the co-op: walking, aiming, damage taken, the contents of the backpack. Moving all of that to the server would mean another game. So there are three kinds of cheating, and three answers.

1. **What no full client sends.** The server drops it and writes `[s3server] refused` into its log. This costs an honest player nothing, however bad the connection. Everything is in one function, `judge`, called once ahead of all handlers.
   - A hit or a kill of another player as if they were an NPC, past PvP and squads. A hit "on a barrel" that lands on somebody alive.
   - Taking from the bag of a living player, removing their things, freeing an NPC that talks to somebody else.
   - A thing with a name that the game does not have or that cannot lie in a bag. Something placed that no item of the game turns into, such as a mutant. A throw of what cannot be thrown. The first of these used to end the server.
   - Numbers that are not numbers, places that are not on the map, and tables nested without end.
2. **What an honest player could send on a bad day.** A hit from very far or a very strong one, a kill without a hit, a jump, a reach through a wall, too many shots, more money than one has, a task that nobody offered, a task reported as done. Here a limit has to be generous, and the first step is to count and log, not to refuse. None of it is done.
3. **What only the client knows.** Damage it ignored, recoil, aim, seeing through walls, endless ammunition. The server cannot tell. Against this there are known players, the owner and a ban.

The check `trust` forges messages of the first kind. Being the last in its world, it also asks that no honest player was refused in the checks before it.

### When a map stops

A server without a window has nobody to press OK, so a fatal error ends the process at once. The new process loads the last save, gets a new boot number and takes over the characters of the old one in SQL. The higher epoch rejects whatever the old process may still write. Characters on the way stay with their ticket. Players return through the menu.

## Taking upstream changes

Upstream changes the networking files almost daily. The rules below keep the overlap small.

1. New C++ goes into `xrRazom/server/`. Upstream files get a call from [xrr_server_hooks.h](../../src/xrGame/xrRazom/server/xrr_server_hooks.h), not a body. Sources are listed in our own `.props` files, imported by one line in each project.
2. A fix that helps ordinary co-op belongs upstream as a pull request. Once merged there, it stops being our difference.
3. Merge upstream into the branch. Do not rebase a published branch. Small, frequent merges are cheaper than one large one.
4. Rehearse first. `python tools/squad_server/upstream.py` fetches the branch and merges in memory. It lists conflicts, files changed on both sides, lost hooks or project imports, and changes to the protocol or save version.
5. Run `git config rerere.enabled true` once in this clone, so a conflict resolved once is resolved the same way next time.
6. After the merge: build, `Harness.ps1 -Mode Check`, all of `test/checks.py`, then one `run_online.py`. A changed `XRR_PEERS_VERSION` also needs a new parser in `roster.py` before any character travels. The parser rejects versions that it does not know.

Remaining edits inside upstream files are mostly guards in `xrr_peer_db`, `xrr_world_rows`, `xrr_possession` and `xrr_id_space`. They change upstream's own logic at that spot, so moving them out would only hide the dependency. The ID limits and validated roster loading are the best candidates for upstream pull requests.

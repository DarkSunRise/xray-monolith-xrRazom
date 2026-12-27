# An online world

A lasting Zone for 30 to 60 players. Every map is a process of its own that starts when somebody needs it. One coordinator owns the characters, in PostgreSQL. Players log in to the first map with an ordinary client, and from there the server leads them to wherever their character is.

This is a prototype. Read [Limits](#limits) before inviting strangers.

## Run it

The owner needs Windows with a logged-in session, or [Linux](#on-linux). On Windows that is Docker Desktop with the local image `postgres:17-alpine`, Python 3.12+, an installed Squad3 MT and [our build](README.md). By default a map process runs without a window or graphics device. A map with one QA player on Cordon used about 1.14 GiB of private commit and 1.22 GiB of resident memory on Windows. Leave room for larger maps, joining players, the coordinator, PostgreSQL and the OS. See [measurements and limitations](HEADLESS.md#windows-measurements).

```powershell
# From the repository. The world has to be on the disk of the donor game, in a path without spaces.
python -B tools\squad_server\provision.py E:\Squad3\Game E:\world --role online
# Once, as administrator, before the first start.
.\tools\squad_server\Firewall.ps1 -World E:\world
python -B tools\squad_server\online.py run E:\world
```

The first start creates the initial checkpoints one map at a time. Players can enter as soon as the first map opens. The [Windows measurements](HEADLESS.md#windows-measurements) start maps **from existing checkpoints** with a warm OS file cache. They exclude creating the world.

| Command | What it does |
|---|---|
| `online.py run ROOT` | Runs until Ctrl+C or `stop`. Repeating it after a crash of the coordinator continues with the maps that still run. |
| `online.py status ROOT` | Players and state of every map |
| `online.py emission ROOT` | The next emission begins in a minute, on all maps |
| `online.py say ROOT "Text"` | A message to every player, up to 200 characters |
| `online.py stop ROOT` | Saves everything, then stops all maps. With `--minutes 5` the players are warned first. |
| `online.py restart ROOT` | The same, and the world continues at once. The players come back by themselves. |
| `provision.py ... --role online` | Repeat it for a new build while the world is stopped. Characters and worlds stay. |

`ROOT\world.json` holds the settings.

| Setting | Meaning |
|---|---|
| `port` | UDP port of the first map. Every other map takes the next one, in the order of the list, and then come the ports of `private`. Forward the whole range on the router: 33 maps and four copies are 28780 to 28816. |
| `players` | Slots of each map |
| `pvp` | Whether players can hurt each other. Squadmates never do. Takes effect with the next `provision.py`. |
| `rules` | How the game treats its players, [below](#rules) |
| `restart_at` | When the world restarts every day, in the owner's local time. Players are warned 5 minutes ahead. It gives every map a fresh start, so leave it on. |
| `maps` | The first one is where everybody logs in, and it always runs. A map that is not in the list has its exits closed. Add new ones at the end, because the order gives the ports. |
| `private` | Dungeons that every squad has for itself, [see how](ARCHITECTURE.md#dungeons-of-a-squad). `maps` names them, `hours` is the age after which the next visit makes a new copy, 24 if left out. `at_once` is how many copies may run together, 4 if left out. Another squad then waits at the entrance until one is empty. Each running copy takes about 1 GiB and one of the `at_once` ports after those of the maps. Without this setting everybody shares every map. |
| `maps_at_once` | How many may run together, copies included. An empty map makes room for a needed one. |
| `idle_seconds` | Empty map timeout in seconds. A value inside a map entry overrides the world policy for that map. |
| `adaptive_idle` | New template enables it. A first visit keeps a surface map warm for 240 s and an underground for 75 s. Each return before shutdown adds one period, up to four periods or the world timeout. |
| `reserve_mib` | Below this amount of available RAM (on Linux also of what a limit leaves to the service), retire one unused map at a time through the ordinary save path. New template sets 3072. Zero disables this. |
| `autosave_seconds` | What a crash of a map can cost its players |
| `open_router` | `true`: the world asks the router of a home by UPnP to open its ports, tells the address for friends in its log, and closes them when it stops. They are open for an hour at a time, so a crash does not leave them open. Without an answer the world runs all the same and says why. |
| `database_socket` | A folder with the socket of a PostgreSQL that somebody else runs, as in [the package for a home server](#a-linux-computer-at-home). Without it the world starts its own container. |

### A Linux computer at home

For a spare computer or laptop that shall be the server. It needs an x86-64 CPU with AVX, Docker, 30 GB of disk and 8 GiB of memory, better 16. On Windows, after `lab.py build` and `lab.py install`:

```powershell
python -B tools\squad_server\ship.py E:\pack
```

`squad3-server.tar` has the engine, the scripts and the packed game files, about 9 GiB. Copy it over and there:

```sh
tar -xf squad3-server.tar && cd squad3
./squad3.sh start
```

[squad3.sh](home/squad3.sh) prepares the maps and runs the world after every start of the computer too. `status`, `log`, `say`, `stop` and `update` are its other commands. How many maps may run together it takes from the memory. The world and its PostgreSQL are two containers. The one that players talk to has no administrator, no access to Docker and no folder but its own.

For a new version send `ship.py E:\pack --update`, about 100 MB, and run `./squad3.sh update squad3-update.tar`. Characters and maps stay. It brings the build and the settings and scripts of the mods.

A laptop must not sleep with its lid closed: `HandleLidSwitch=ignore` and `HandleLidSwitchExternalPower=ignore` in `/etc/systemd/logind.conf`, then restart it. Use a cable rather than Wi-Fi, and give it a fixed address in the router.

### On Linux

The same commands, settings and database. It needs an x86-64 CPU with AVX, Python 3.12+, Docker with the image `postgres:17-alpine`, and the libraries `libvorbisfile3 libprotobuf32t64 libssl3t64` (names of Ubuntu 24.04). [Build the engine](native/README.md), or let `lab.py build` do it, and put the result into `build/native-linux/portable` next to the checkout.

A map on Linux never draws, so its files come from a [packed simulation donor](HEADLESS.md#compact-installations), 9 GiB for all 33 maps together. The donor and the world have to be on one disk.

```sh
python3 -B tools/squad_server/provision.py /srv/squad3/donor /srv/squad3/world --role online --headless-only
python3 -B tools/squad_server/online.py run /srv/squad3/world
```

[squad3-online.service](squad3-online.service) runs it as a service. Open the UDP ports of the maps in the firewall of the server and of its provider. When a map crashes, its stack is kept in `appdata/logs-old` of that map next to the log. `addr2line -Cfe s3_sim OFFSET` gives the lines.

The whole of `checks.py` also runs on Linux, in a container on a Windows computer:

```powershell
python -B tools\squad_server\test\linux\lab.py build
python -B tools\squad_server\test\linux\lab.py install E:\path\to\packed-donor
python -B tools\squad_server\test\linux\lab.py checks
python -B tools\squad_server\test\linux\lab.py crowd --players 60 --walk
```

### Rules

`"rules"` in `world.json`, for GAMMA. What is left out stays as it is here. A map reads them when it starts, so restart the world after a change. A wrong name or value stops the world from starting and is named.

| Rule | Unless you say otherwise | Meaning |
|---|---|---|
| `healing` | `"player"` | Bandages, medkits and stimulants mend limbs for good. In GAMMA they only lend health, and a second medicine has to follow. Painkillers still lend it |
| `armour_repair` | `"player"` | Mechanics mend suits and helmets with all their parts, for the price that GAMMA has for it. In GAMMA only repair kits do |
| `loot_back_minutes` | `[30, 60]` | How long until something else lies on the map instead of a thing that was taken. `false`: nothing comes back |
| `stash_hours` | `48` | How long a stash waits for the squad that has learned of it. `0`: everybody may open it at once |
| `stash_days` | `7` | When a stash that nobody has opened is gone with its mark, and the box is free for another. `false`: never |

What a task has put into a stash waits for its squad as long as the squad has the task.

`true` and `false` in the first two are for everybody. With `"player"` each player chooses in the menu of mod settings, under Squad3 Online. It is on until the player turns it off, and works at once. If the server has decided, the page of that rule shows the value and is locked.

### Players

```powershell
python -B tools\squad_server\provision.py E:\Squad3\Game E:\pack\Squad3-Online --role player --address zone.example.org
```

This makes `Squad3-Online.zip`, about 14 MB: our EXE, scripts and an installer. The installer asks for a name in the Zone, because the server knows a character by it and refuses the default `Player`. It makes a separate copy of the player's own Squad3 with hard links, in half a minute, and does not change the original. It gives the chat the Enter key when neither has another use, because the co-op leaves the chat without one and squads are made there. `Play.cmd` connects to the address in `server.txt`. The game keeps trying for some minutes while the world is starting, and after a crash it returns by itself.

Without `--address` the same package goes into `Squad3.exe`, the [launcher](https://github.com/DarkSunRise/gamma-squad3/blob/main/mt/README.md#player-launcher). It installs GAMMA, this package and later versions of both, and asks for the address once. Client and server come from one build, so a new client means a new world and a new launcher. The package has the folder of this checkout blanked out of the EXE. An interrupted first copy starts over at the next run.

A character belongs to the pair of `xrrazom_lan_id.bin` and `s3_account.key` in the player's `appdata`. The server stores a hash of the key. Steam is not involved: the online mode uses the standalone transport on both sides, whether Steam runs or not. The two transports cannot connect to each other.

## How it plays

- A new character chooses a faction and begins in a camp of it. The server prefers a camp on the first map, then the list of GAMMA in its order. If that camp is on another map, the player is led there.
- Exits and guides lead to other maps. If the other map has to start first, the player waits at the exit for up to three minutes.
- [Undergrounds and laboratories](ARCHITECTURE.md#dungeons-of-a-squad) belong to the squad that goes down, or to the player alone, and are new after a day. The surface is for everybody.
- Roads to other maps are learnt as in GAMMA: a faction knows some from the start, guides sell others and tasks show them. They belong to the character on every map. The squad learns them together, also from other maps.
- Death returns the player to a camp without the backpack, as in the co-op. The bag is for the player and their squad for `stash_hours`, then for everybody, and is gone after `stash_days`. Things of a story stay with the player. If enemies hold the camp, the player is led to another one.
- Whoever is hit to death with another player within 100 m lies wounded first and can be helped, for two minutes at most. Alone they die at once.
- `/unstuck` in the chat leads a player to a friendly camp. It takes 20 seconds without a step or a wound and works once in 10 minutes. Whoever falls out of the map is led back at once.
- The fights in the arena of the Bar are for one squad at a time. A lost one can be asked for again.
- Everybody sleeps, waits and travels alone. The clock goes on for all maps together, and so do emissions and psi storms.
- Squads, tasks, story and marks work as in [the architecture](ARCHITECTURE.md#two-independent-squads). Voice and chat reach players on the same map.

## How it recovers

| What fails | What happens |
|---|---|
| A map | It starts again from its last confirmed save. Its players come back by themselves. They lose what they did since that save. |
| The coordinator | Maps go on. Moving between maps and logins wait until it is back. |
| The database | The coordinator waits for it, then settles each character's owner again |
| A move that stops halfway | The character stays with whoever the database names |
| A save that was interrupted | Never loaded. The one before is used. |
| A world that crashes its map while loading | After two failed starts in a row the third takes the world from about a day ago, with the characters as they are now |
| A map that starts slowly, or not at first | The player waits at the door for three minutes, then the client tries again by itself, up to 30 times. After three failures in ten minutes the coordinator tries only once a minute. |

`ROOT\backups` receives a dump of the characters every day and keeps 14. The maps' own saves are in `maps\LEVEL\appdata\checkpoint`, and one of about a day ago next to it in `checkpoint-old`. A backup of the whole world is a copy of `ROOT` without `gamedata`, made while it is stopped.

## Limits

- **A client is trusted** with its inventory, health and hits, as in the co-op. The server refuses [what no full client would send](ARCHITECTURE.md#trust), such as a mutant out of the backpack or a hit past the rules of PvP. It does not notice a player who takes no damage or has endless money. Play with people you know.
- A player on the same map as many others receives 20 to 80 KiB per second. Sixty in one village need about 40 Mbit/s of upload from the server, spread over maps about 12.
- **Generated tasks stay on the map where they were taken.** Every map simulates a Zone of its own, so the server picks targets on the same map and does not offer deliveries to other maps. [Story tasks go with their player](ARCHITECTURE.md#a-task-that-leads-to-another-map).
- **Undergrounds and laboratories are open but hardly tried.** Two clients went down to the Agroprom underground and up again. Nobody has played through a laboratory.
- **NPCs of the northern factions** disappear from the south, as in GAMMA, also when a player belongs to such a faction. The stock of traders does not depend on who buys.
- A map knows at most 256 characters, including those that are offline there.
- Synthetic players send poses, shots and marks. They can follow a route but do not run the game. The hybrid test adds four full clients. Sixty full clients have yet to be tried. The internet was only simulated with 80 ms of ping, 1% loss and reordering.

## Checks

```powershell
python -B tools\squad_server\test\run_online.py ROOT              # two full clients, everything above
python -B tools\squad_server\test\run_online.py ROOT --camps      # factions, guides
python -B tools\squad_server\test\run_online.py ROOT --emission
python -B tools\squad_server\test\run_online.py ROOT --net 40,1,1  # the same over a delayed and lossy network
python -B tools\squad_server\test\run_crowd.py ROOT --players 60 --walk  # squads run around the maps
python -B tools\squad_server\test\run_crowd.py ROOT --players 60  # synthetic players and one full client
```

For the hybrid test, stop the other QA worlds first. Use a separate loopback crowd world with a database ending in `-qa`. These tests erase its characters and saves. Provision four clients from the game installation and build the network driver for the first map.

```powershell
python -B tools\squad_server\provision.py BASE ROOT --role online --clients 4
.\tools\squad_server\load\Build.ps1 -Game ROOT\maps\l01_escape
python -B -u tools\squad_server\test\run_crowd.py ROOT --hybrid --players 60 --maps 4 --seconds 120
```

With `--hybrid`, the total includes four full clients. The other 56 walk on four maps. The buyer trades with Sidorovich, the courier completes Fanatic's fetch task, the shooter fires at a bandit and the traveller goes to the Bar and back. The test supplies equipment, the requested part and a target. The map must confirm damage and the kill. The buyer and traveller repeat their actions while time permits. The four clients need Cordon and the Bar.

Read `ROOT\sync\result.json` after a pass. `players` counts network clients, `full_clients` counts games and `total` combines them. The per-map counts exclude games, since one travels. `activities` lists durations of completed actions in seconds and the number of rounds fired. Tick interval and work percentiles are in milliseconds. Use the same maps, duration and network settings for comparisons.

Short checks, all of them or by name. The command opens the worlds with the current scripts and builds and with new characters, runs two at the same time and closes them.

```powershell
python -B -u tools\squad_server\test\checks.py                 # all
python -B -u tools\squad_server\test\checks.py zones story     # only these
python -B -u tools\squad_server\test\checks.py --cold           # no QA preloads
python -B -u tools\squad_server\test\checks.py --labs ..\build\cpu-qa  # separate provisioned lab pair
python -B tools\squad_server\test\load_profile.py ..\build\lab-online ..\build\lab-full
python -B tools\squad_server\lua_check.py                      # a second: syntax and unknown names in our Lua
```

The directory passed to `--labs` must contain the selected `lab-online` and `lab-full` QA worlds. The driver validates loopback flags and separate `-qa` databases before resetting their characters. Provision a [new pair of labs](HEADLESS.md#compact-installations) to compare compact assets. Use distinct database names and ports even when switching between pairs. Close both worlds before starting the crowd test or single-map benchmarks.

The [load report](test/load_profile.py) reads the last logs. It counts each client's journey separately, including simultaneous ones. `approved_to_live` includes leaving the previous map, waiting for the host to start the new session (`connect_to_boot`), loading the level up to `ClientReady` (`boot_to_spawn`) and synchronizing the world (`spawn_to_live`). `live_to_answer` measures the test driver's wait after the game is live.

`process_to_running` uses the coordinator's whole-second timestamps. Engine logs can have fewer samples after crashes. `prefetch` measures the optional resource pass up to `Prefetched Data`. The 60-frame render warmup (`precache_wall`) overlaps world synchronization and can finish after the map opens. Do not add these phases together.

The lab passes `-s3_profile` to report elapsed time (`_wall`), process CPU time across threads (`_cpu`), unlocalizer time and statistics for Lua states replaced during the run. Pass `-s3_stock_loading` to the map and client processes for a comparison with the previous loading, command polling and QA guide behaviour. The Lua bytecode cache and speculative starts have separate controls, `-s3_no_lua_cache` on the online client and `checks.py --cold`.

The [four full runs](load/results/transitions.json) cover the original build (`before`), the first performance pass (`first_pass`), the loading fixes (`after`) and the save and headless changes (`checkpoints`). Each includes simultaneous clients and two QA worlds. The [Cordon controls](load/results/cordon.json) use the same binary throughout. Each QA world restored its own pristine checkpoint before every trial. Both worlds started together for each concurrent trial, with the old and new modes trading places. Single starts used just one world. The driver timed the interval between observing `starting` and `running` with a monotonic clock and 100 ms polling. Compare paired runs for small differences.

The crowd reports [before](load/results/hybrid-loading.json) and [after](load/results/hybrid-save.json) the checkpoint changes count tick intervals of at least 100 ms per map. `slow_intervals_overlapping_saves` counts how many overlap the time between a save request and its confirmation. `save_peak_interval_ms` takes the longest tick interval per confirmed save wholly inside the sampled window, then reports its distribution per map and across all maps. A save may span several ticks while compression runs in the background. These are estimates from batched tick timings and millisecond log timestamps. Other work can run during that interval.

For comparisons, pass `-s3_sync_save` to compress on the map thread, `-s3_stock_objects` to use the original Lua dispatch, or `-s3_stock_mcm` to split option paths every time. The drawing comparison `-s3_render_precache` selects the original graphics backend and requires a complete installation. For a byte comparison on a disposable QA map only, combine `-s3_bench -s3_verify_checkpoint` with the default object path. This writes the object section twice in memory and asserts byte equality. It also calls mod serializers twice, so keep it out of performance runs and live worlds.

While developing, keep a world open with two clients in it and send it short checks. Restart nothing by hand.

```powershell
python -B tools\squad_server\test\live.py start ROOT      # stays in this window until "stop"
python -B tools\squad_server\test\live.py run ROOT tools\squad_server\test\checks\magazine.py   # seconds
python -B tools\squad_server\test\live.py run ROOT -c "print(first.lua('db.actor:money()'), lab.lua('XrrPlayers():GetPeerCount()'))"
python -B tools\squad_server\test\live.py reload ROOT     # changed scripts, Python and server build, about 36 s
python -B tools\squad_server\test\live.py reload ROOT --new       # and new characters
python -B tools\squad_server\test\live.py reload ROOT --clients   # and the current build for the clients
python -B tools\squad_server\test\live.py stop ROOT
```

`first.lua` and `lab.lua` run Lua in a client and in the process of a map. These clients are full GAMMA games running `-s3_headless`. They share the server's NullRenderer and sound event backend. `--gpu` starts clients that draw and needs a complete installation. See [Headless map servers and full QA clients](HEADLESS.md) for compact provisioning, memory and load measurements, comparison switches and a Docker smoke test.

| Check | What it asks |
|---|---|
| `daily` | Trade, looting, food, a stash of one's own, a repaired gun, a mate who lifts the wounded, and an end for whoever is not lifted. All through the windows of the game |
| `loot` | A stash opens for whoever has learned of it, from a PDA or a body, and for everybody when it is old. The box is used again. What was taken from the map comes back away from the players |
| `care` | A bandage, a medkit and a stimulant mend a leg for good, a painkiller does not. A mechanic mends a suit and a helmet with their parts, for money. One player turns both off, and then the server decides for everybody |
| `bag` | The bag of a dead player opens for them and their squad, is for everybody when it is old, and goes away. A restarted map does not count bodies that it no longer has |
| `unstuck` | Whoever falls out of the map or asks for help comes to a camp, and that camp has no enemies |
| `put_down` | Whoever has just been put somewhere by the game is not hurt by the way they land |
| `cancel` | A cancelled task takes its notes along, for its owner only |
| `papers` | Two strangers find the same papers of a laboratory, each their own, and no third copy |
| `arena` | A lost fight in the arena, the same one again, and the first fight of the next squad. Nobody else is taken along or wins with them |
| `ambush` | The ambush of the Sarcophagus for a second squad while the first one still lives. Needs new characters |
| `wishes` | The wishes at the Wish Granter: riches are money, the Zone disappears and is back at the next login, immortality asks before it leads away. A wish of one player leaves the others theirs. Needs new characters |
| `copies` | Two strangers have a laboratory each, also after a crash and a walk outside. A squad has one. A day later it is new, and the old one is gone from memory and disk |
| `broken_talk` | What a talk has taken comes back when it breaks off |
| `own_stories` | Hidden Threat, the count of the DRX line and the stories of a new faction are each player's own |
| `share` | Two strangers have the same task with one box. Each finds only their own, and keeps the mark until then. An old share is for everybody, a new one next to it is not. After its days a stash is gone, and what a task needs is not |
| `leftover` | Two strangers look into one box at the same time, and nobody takes what belongs to the other one. A forgotten thing of a task waits. A mate brings it for the squad. When they part, the task stays with whoever has taken it, and the other one takes it anew |
| `parting` | Whoever joins may use a stash that the squad knew before, only until they part. What both have learned is for whoever comes first. Of two same tasks one is left, with the stashes of both |
| `hired` | A hired companion goes along to the next map with the same things and contract, and does not listen to strangers |
| `menu` | A player leaves to the main menu in the middle of a talk, stays there, and comes back with the multiplayer button |
| `cut_talk` | The map ends in the middle of a talk. The person is told that it is over, and the player comes back |
| `boxes` | The game puts boxes of ammunition that are not full together, when several are taken at once and when a player comes in, and no round is lost by it |
| `relapse` | Who heals while lying in a psy field gets up and falls again at once, and that ends in a camp and not never |
| `calls` | Scripts take calls out of the engine's queue while it runs: their own, earlier and later ones, 300 rounds |
| `scopes`, `magazine` | For whom a script of the server works. Rounds that a script moves, an unloaded gun, and two guns of a kind on the road |
| `unlocks`, `news`, `news_crash`, `story` | What the squad learns together, across maps, and across a crash |
| `switches` | Two strangers press the switches of the Brain Scorcher and of X16, each for their own story. The countdown in the bunker is each player's own too |
| `story_mode` | The Living Legend is offered, the installations run, the north is closed, and what a faction knows from the start is its own |
| `story_task`, `errand` | A story task that leads to another map, and what a task creates there |
| `far_task` | Ordinary tasks with a fixed place on another map go there, do not fail away from their giver, and are handed in at home. Reputation that GAMMA returns with a cancelled task reaches the player |
| `same_step` | Two who have come to one step apart become a squad: one does it, both have the step and the pay, also after they part |
| `people` | Whoever gives work is there when a player arrives next to them, and nothing can kill them, also not the shot of a player whom they hate |
| `story_squads` | Whose step a killed squad is, and that nobody can kill the one whom two stories need |
| `companions` | Somebody of a story follows the player who called them to the next map, and stays for a stranger on the same step |
| `zones` | Two strangers get the next task from the same zone of the story, each their own. If the first takes the papers of both, another copy lies there for the second |
| `scene` | A scene of Hidden Threat goes on when its camera has landed, for the prisoner alone |
| `pvp`, `owner` | Who can hurt whom. Announcements and an announced restart |
| `actions` | A map stands it when scripted actions of people end while another thread looks at them |
| `restock` | A map stands it when a trader falls asleep between the order of new goods and their arrival, and one who is there gets them |
| `no_free_box` | A stash waits for somebody in every box of the map, and the next task still finds a place for its own |
| `outlived` | A map that fell asleep in the middle of an emission wakes with the clock of the world, and nobody dies from the jump |
| `old_numbers` | The game wants somebody away who has gone already. The next one with that number, such as a thing that a player brings along, stays |
| `last_words` | A map stands it when an object plays a sound after the map's own actor has gone |
| `close_up` | The camera of a player who walks into a stalker, another player or a mutant does not jump |
| `underground` | A learnt road, a door down and one up. Whoever stays below is not led out after the other player |
| `doorstep` | Whoever has asked at an exit may step aside while the other map starts |
| `trust` | Forged messages are refused, broken ones do no harm, and no honest player was refused in the checks before |

[stories](test/stories) are longer: Living Legend, Mortal Sin and Operation Afterglow for a loner, walked from map to map with [walk.py](test/walk.py), 10 to 12 minutes each and in this order. The walker says what the phrases say and goes where the tasks point. It does not fight: whoever a task wants dead falls by itself. They need the world of all 33 maps.

[dungeons.py](test/stories/dungeons.py) opens every private dungeon for two strangers: a copy for each, 16 places all over the level, the papers, out by the real exit and in again by the real entrance. About three minutes for each of the nine. It moves the players from place to place and nobody fights. It needs the world of all maps with the whole `private` list of [world.json](travel/world.json). Some checks above want most of these dungeons shared, so give the world its short list back afterwards.

[thrown.py](test/stories/thrown.py) takes a hired companion to Radar and back six times, where the player once flew into the air and out of the map again. [upright.py](test/stories/upright.py) puts a person on each upright node of the second map of the power plant, where the map once crashed. Five minutes and one. Both need the world of all maps.

[every_task.py](test/every_task.py) walks the ordinary tasks: two clients on different maps ask everybody for work, take each task, bring or kill what it wants, hand it in and look at the pay. `factions=` does it for the people who are enemies of a loner, and `squad=True` once more with one player who takes a task and a mate who does it. Things and deaths come from the script, so this tests tasks and not fights. A result is a line of `tasks.jsonl` in the world's folder, and a second run goes on where the first one ended. A loner takes about 25 minutes, all factions an hour, and the squad half an hour more.

[evening.py](test/evening.py) is a long evening of two friends on a world that nobody puts in order: hours of roads, camps, fights, deaths with a way back for the bag, work, trade, lost connections, laboratories, crashes of a map and restarts of the world, in a random order. Here the players shoot and die by the rules. After every step they have what they had, and the client, the server and the database agree about it. What goes wrong is written down with the ends of the logs, and the evening goes on. Start the world with `--fight`, and with `--net 40,1,1` for a bad network. The same `seed` gives the same dice, but not the same evening, because the world goes its own way.

[home.sh](test/home.sh) plays such an evening on the package for a home server. The world is unpacked, started and stopped by its own `squad3.sh`, in the containers and with the database that an owner gets, and the two full clients come from a third container. Not for a world where people play: it puts test clients and test scripts into it.

```sh
bash ds/tools/squad_server/test/home.sh ~/squad3 6 1
```

[every_road.py](test/every_road.py) walks through every exit of every map of the surface.

A check brings both players back to Cordon by itself, so the order does not matter. The ones about learning work once per character, then need `reload ROOT --new`.

They all need a world whose database name ends in `-qa`, prepared with `--clients 2` and `"server_flags": ["-s3_loopback"]`. They erase its characters. `copies` also needs `"private": {"maps": ["l04u_labx18"]}` in the world of all maps, and `"idle_seconds": 15` in the entry of that map. The other undergrounds stay shared there, because some checks want strangers to meet in them.

# Squad3 unattended LAN world

This experiment runs one Windows host process with no human at its controls. Friends use matching clients and can disconnect independently. The server owns the campaign slot, simulates the current map and keeps xrRazom's player database. It pauses the simulation when empty and wakes on a player connection or a local control request.

## Scope

- A logged-in Windows session with DX11 is still required. The server hides its window from startup, disables input capture, selects the null OpenAL backend and sets listener gain to zero. The operator console stays visible. Loading, the menu and GPU precache still initialize and render. After loading, simulation ticks bypass Begin, seqRender, End and the detail/occlusion task. Save thumbnails are skipped.
- There is no host body, host avatar in the client registry or host entry in the shared roster. A-Life and GAMMA still require object zero and its Lua binder. The server strips its physics character, visibility, hit processing and AI visibility. Scripts may still read its location or treat it as the protagonist. This remains a single-map prototype.
- This uses xrRazom's existing client trust model and single active map. Independent map travel, quest ownership, combat AI, prolonged play, Internet connectivity and recovery after a crash need separate testing. Use a private LAN or trusted VPN.
- The test and production folders are separate. Never run this branch against a live campaign. The public Squad3 beta launcher does not install this fork. Keep the executable, controller and PDA patch at the same revision on every PC.

## Build and provision

The starting point is [develop-mt 626d741](https://github.com/Riabkov/xray-monolith-xrRazom/commit/626d741b8158306c595da129830ec9a41f2f2cfa). Optick is pinned by the submodule. Use [Squad3 MT beta 2](https://github.com/DarkSunRise/gamma-squad3/tree/004b8d7df53b2f370c4534bfb86a6df4bafa66aa/mt) for the installed GAMMA Game directory, Casual Coop Zone and runtime DLLs. Use an unmodified donor on the same NTFS volume. The provisioning tool links large media and database files to the donor. Never edit those files in place or run an updater over the linked folders.

Developers need Git, Visual Studio 2026 with C++ x64 v145, Windows SDK 10.0.26100.0, Steamworks SDK 1.64 from Valve and Python 3.10+. Build once and use the exact same executable and scripts for everyone. Run these PowerShell commands from the fork root using short ASCII paths without spaces. Substitute your own paths.

```powershell
.\tools\squad_server\Build.ps1 -Sdk D:\sdk\steamworks_sdk_164.zip
$game='D:\Squad3\build\mt\Game'
python tools/squad_server/provision.py $game D:\World\server --role server
python tools/squad_server/provision.py $game D:\World\client --role client --nick MyName
```

Generate each client separately with a unique nickname and an empty destination. Provisioning only needs the built EXE under `_build/_game/bin_dbg`, the tool tree and the installed donor. Each client generates its own `appdata/xrrazom_lan_id.bin`. Keep that file for reconnects. Never clone a launched player's profile to another player.

## Experimental capacity

The default is four remote players. Pass `--max-players 32` when provisioning the server to opt into the test ceiling. Existing servers read `xrr_max_players` from their own user.ltx. Standard player-hosted games keep the four-peer limit. The [headless load lab](load/README.md) exercises 8, 16 and 32 local connections. The [first series](load/RESULTS.md) reached 32 live avatars and recorded reliable send failures during logout. Keep the 32-player setting experimental.

* The AI broadcast code uses two 32-bit masks, one bit per peer. The server enforces this hard ceiling. The skeleton and actor target scans cover 32 peers. The party HUD still presents four slots, and inventory transfer menus have eight slots.
* Characters share a 16-bit object ID pool with world entities. Each joining peer needs an initial lease of 512 IDs. The server excludes 1,024 IDs for world spawns and checks for outstanding leases and one spare grant per player at HELLO. Later inventory growth and refills can still exhaust IDs. Monitor the admission log, short grants and dry pools.
* Before increasing capacity, measure join time, frame time, memory, RPC queues, disconnect/reconnect, save and restart at 4, 8, 16, 24 and 32 clients on multiple machines. For 100+ players, partition replication by player proximity, replace fixed masks and lease budgets, address persistent identity and split the simulation across maps. The current peer database relies on nicknames. Do not expose it to strangers.

## Play

1. Run `server\Start.cmd` and leave the console running. The first boot creates a world at Rookie Village. Further starts load `s3_world`. Wait for `ready` and `connected 0`.
2. Run `client\Play.cmd`. In Multiplayer choose direct IP and enter `127.0.0.1:28751` on the same PC or the host's LAN/VPN IP and port on another PC. The server uses LAN transport and disables peer save/load. Keep mod checks enabled.
3. Use `Status.cmd`, `Save.cmd` or `Stop.cmd` in the server folder. Requests are asynchronous. Check for `saved s3_world` and, on shutdown, `stopping` in the server console. Closing that console is unsafe. The server also saves after the last player leaves. A failed save keeps the process alive. Check `appdata/logs/xray*.log` before retrying.
4. Back up the entire stopped server profile. The save set under `appdata/savedgames` includes `.scop`, `.scoc` and, once players exist, `.xrr_peers`. Restore all files from the same checkpoint. The single rolling slot has no crash-safe transaction.

For automation use `World.ps1 -Root D:\World\server -Action start` in one PowerShell and `-Action status`, `save` or `stop` in another. The wrapper starts the same engine under the name Squad3Server.exe with `-s3_server`. The two bootstrap options are `-s3_new` and `-s3_load s3_world`. The Lua controller is inert on clients.

## Reproduce the two-player test

Use a fresh destination and stop other hosts on this port. QA instances include the upstream test runner. The ordinary client and server omit it.

```powershell
python tools/squad_server/provision.py $game D:\DSQA --role test --max-players 32
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action start
```

After the host reports ready and the game log records `idle paused=1`, run in a second terminal.

```powershell
.\tools\squad_server\test\Run.ps1 -Root D:\DSQA -Phase seed
.\tools\squad_server\test\Check.ps1 -Root D:\DSQA -MaxPlayers 32
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action stop
```

Wait for the first process to exit. Repeat the start command, wait for idle and run the following in the second terminal.

```powershell
.\tools\squad_server\test\Run.ps1 -Root D:\DSQA -Phase resume
.\tools\squad_server\test\Check.ps1 -Root D:\DSQA -MaxPlayers 32
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action stop
```

The clients use files to coordinate timing and compare pre/post snapshots. Each checks for the other player's live avatar. Money moves through the game network. Only the seed phase grants test money and pistols. Both condition values exceed the 83% minimum applied by GAMMA on pickup and transfer to the rucksack. QA clients use -s3_hidden and render normally into a hidden window. Normal clients play with their usual graphics and sound. Check `peer*/appdata/logs/s3-ds01-*.txt`, the host status history and the game logs. If a probe aborts, inspect the logs and close remaining QA clients before starting a fresh campaign.

## Observed local run

One Windows PC ran three independent processes on loopback with build tag `v1.5-s3ds.2`. Both peers saw each other on `l01_escape` before and after a complete process restart. The server recorded two peer records, paused after the last exit and woke for shutdown. All four client runs ended with `DONE ok failures=0`.

| Client | Before transfer | After transfer | After restart | PM condition after restart |
| --- | ---: | ---: | ---: | ---: |
| SquadQA1 | 6301 | 6164 | 6164 | 91% |
| SquadQA2 | 7702 | 7839 | 7839 | 85% |

The seed run logged 2,115 simulation-only ticks through the first post-disconnect pause and the restart logged another 2,012. Both counters reported zero completed frame submissions in that path. At initialization Windows reported a hidden, non-foreground window and the server audio listener reported zero gain. The game log still includes existing missing-script messages for a_faction_prices, mags_patches and zz_ui_inventory_better_stats_bars, also seen before these changes.

For scale context, the first HELLO in the new world reported 36,818 available IDs after the engine reserve. A simultaneous initial lease and one extra grant per player consume 32,768 at 32 players. The initial leases alone would take 51,200 at 100 and 102,400 at 200. Actual usage varies by campaign. This calculation measures ID demand only.

The two identities retained distinct player markers. The local object IDs changed as expected across loads. No session data or proprietary SDK binaries are included.

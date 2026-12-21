# Squad3 unattended LAN world

This experiment runs one Windows host process with no human at its controls. Friends use matching clients and can disconnect independently. The server owns the campaign slot, simulates the current map and keeps xrRazom's player database. It pauses the simulation when empty and wakes on a player connection or a local control request.

## Scope

- The host runs DX11 in a logged-in Windows desktop session. It still needs a graphics device, game data, RAM and the local actor required by GAMMA and A-Life. The window can appear while X-Ray initializes. There is no Linux, service or renderless build.
- The engine suppresses ordinary hits and condition updates for the technical actor and excludes it from selected AI and distance calculations. It can still appear in the roster or world, affect scripts and anchor simulation. Other mods may write actor state directly.
- This uses xrRazom's existing client trust model and single active map. Independent map travel, quest ownership, combat AI, prolonged play, Internet connectivity and recovery after a crash need separate testing. Use a private LAN or trusted VPN.
- The test and production folders are separate. Never run this branch against a live campaign. The public Squad3 beta launcher does not install this fork.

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

## Play

1. Run `server\Start.cmd` and leave the console running. The first boot creates a world at Rookie Village. Further starts load `s3_world`. Wait for `ready` and `connected 0`.
2. Run `client\Play.cmd`. In Multiplayer choose direct IP and enter `127.0.0.1:28751` on the same PC or the host's LAN/VPN IP and port on another PC. The server uses LAN transport and disables peer save/load. Keep mod checks enabled.
3. Use `Status.cmd`, `Save.cmd` or `Stop.cmd` in the server folder. Requests are asynchronous. Check for `saved s3_world` and, on shutdown, `stopping` in the server console. Closing that console is unsafe. The server also saves after the last player leaves. A failed save keeps the process alive. Check `appdata/logs/xray*.log` before retrying.
4. Back up the entire stopped server profile. The save set under `appdata/savedgames` includes `.scop`, `.scoc` and, once players exist, `.xrr_peers`. Restore all files from the same checkpoint. The single rolling slot has no crash-safe transaction.

For automation use `World.ps1 -Root D:\World\server -Action start` in one PowerShell and `-Action status`, `save` or `stop` in another. The wrapper starts the same engine under the name Squad3Server.exe with `-s3_server`. The two bootstrap options are `-s3_new` and `-s3_load s3_world`. The Lua controller is inert on clients.

## Reproduce the two-player test

Use a fresh destination and stop other hosts on this port. QA instances include the upstream test runner. The ordinary client and server omit it.

```powershell
python tools/squad_server/provision.py $game D:\DSQA --role test
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action start
```

After the host reports ready and the game log records `idle paused=1`, run in a second terminal.

```powershell
.\tools\squad_server\test\Run.ps1 -Root D:\DSQA -Phase seed
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action stop
```

Wait for the first process to exit. Repeat the start command, wait for idle and run the following in the second terminal.

```powershell
.\tools\squad_server\test\Run.ps1 -Root D:\DSQA -Phase resume
.\tools\squad_server\World.ps1 -Root D:\DSQA\server -Action stop
```

The clients use files to coordinate timing and compare pre/post snapshots. Each checks for the other player's live avatar. Money moves through the game network. Only the seed phase grants test money and pistols. Check `peer*/appdata/logs/s3-ds01-*.txt`, the host status history and the game logs. If a probe aborts, inspect the logs and close remaining QA clients before starting a fresh campaign.

## Observed local run

One Windows PC ran three independent processes on loopback with build tag `v1.5-s3ds.1`. Both peers saw each other on `l01_escape` before and after a complete process restart. The server recorded two peer records, paused after the last exit and woke for shutdown. All four client runs ended with `DONE ok failures=0`.

| Client | Before transfer | After transfer | After restart | PM condition after restart |
| --- | ---: | ---: | ---: | ---: |
| SquadQA1 | 6301 | 6164 | 6164 | 73% |
| SquadQA2 | 7702 | 7839 | 7839 | 85% |

The two identities retained distinct player markers. The local object IDs changed as expected across loads. No session data or proprietary SDK binaries are included.

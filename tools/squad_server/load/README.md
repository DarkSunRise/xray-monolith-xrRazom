# Squad3 load lab

[Results for 64 and 100 peers](SCALE.md) cover a crowd, four groups and two distant A-Life populations. [Earlier results for 8, 16 and 32 players](RESULTS.md) document the previous build.

This lab runs a real GAMMA host with a local-only LAN socket and synthetic peers. The client driver uses GameNetworkingSockets and the message table from this checkout. Only a QA-profile installation accepts the scripts. Keep the port and profile separate from play. Existing QA characters survive each step, so use a new folder to reproduce the first series.

[Two simultaneous levels](LOCATIONS.md) documents the separate Cordon and Bar hosts and the disposable PostgreSQL transfer test. [Checkpoint recovery](PERSISTENCE.md) covers the native file reader and SQLite export.

**Close Steam before this lab.** Without the online mode the engine uses the Steam transport whenever Steam runs, and the generator cannot connect to that one.

[The online world](../ONLINE.md#checks) has a crowd test of its own, `test/run_crowd.py`. There the same synthetic peers log in with account keys and follow the server to the map of their character. It does not depend on Steam.

[One-character travel](TRAVEL.md) connects two full clients and two hosts to the transfer experiment. It runs without a load generator.

## Run on Windows

Follow [the server build instructions](../README.md) to compile the instrumented EXE in this checkout and prepare the matching Squad3 MT donor. Use a short path without spaces on the same NTFS volume. PowerShell, Python 3.10+ and the engine build tools are sufficient. In the first terminal, from the repository root, run

```powershell
$qa='D:\DSLoad'
python tools/squad_server/provision.py D:\Squad3\build\mt\Game $qa --role load --max-players 100 --port 28762
.\tools\squad_server\load\Build.ps1 -Game "$qa\server"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action start -Benchmark
```

Wait for `ready` and `connected 0`. The QA process binds to 127.0.0.1. In a second terminal run

```powershell
$qa='D:\DSLoad'
.\tools\squad_server\load\Observe.ps1 -Root $qa
# Let the server report saved s3_world and clear its last disconnect.
foreach ($layout in 'idle','spread','split') {
    .\tools\squad_server\load\Run.ps1 -Root $qa -Players 64,100 -Scenario $layout -Stagger 300 -Drain 150 -Seconds 60 -Tags -Shots -Label $layout
    python -B tools/squad_server/load/analyze.py "$qa\results\$layout-64" "$qa\results\$layout-100" --json "$qa\results\$layout.json"
    if ($LASTEXITCODE) {throw "Check $layout results"}
}
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action stop
```

The first command launches one hidden full client and saves a matching profile log on success. A load-only stage requires every bot to join, a server count matching the target and a save after the last disconnect. The analyzer additionally checks the full roster and the server's live actors. Use a new label on a repeat run. The server stops only on the explicit stop command.

Both Run.ps1 and Mixed.ps1 treat even one reliable server send failure during logout as a failed test. Run.ps1 stops at the first failing stage. Use the analyzer on the completed directories, including failed stages with a complete hold and checkpoint. It writes JSON before returning a nonzero exit code for reliable send failures. Check `ms_since_result` for their approximate timing relative to the end of the hold. A positive offset is after measurement. Other validation errors can prevent JSON export.

For an independent check, restart the same world with the original start command, wait for readiness, then run `.\tools\squad_server\load\Mixed.ps1 -Root $qa -Players 100 -Scenario spread -Stagger 300 -Drain 150`. A full client joins first and waits for 99 living proxies in its game registry. Once all are present it samples the roster ten times before leaving. The remaining 99 peers finish their run and disconnect. Mixed.ps1 records observer.txt separately. Only pure load runs go through analyze.py.

## What each scenario tests

| Scenario | Layout on the Cordon | What to check |
|---|---|---|
| `idle` | One crowd looking around near the spawn | Every other peer is near |
| `loose` | Same spawn, one-metre spacing on a grid | Same near fan-out with less crowding |
| `move` | Concentric rings moving at 1.5 m/s in alternating directions | Cost of moving avatars in a crowd |
| `spread` | Four corners of a 140 m square | Fewer pose sends beyond 80 m, overlapping A-Life |
| `cross` | One in eight members of each group moves to the opposite side over 30 s | Groups merge and separate, 16 movers at 100 players |
| `split` | Two pads about 1.07 km apart on the same level | Both groups must have exclusive living NPCs and online A-Life objects |
| `patrol` | Same distant pads moving back and forth in opposite directions | The server must measure at least 2.5 m of diameter variation over the hold |

These are synthetic pose streams. The server independently measures live game objects, 80 m connected components, actual A-Life radii and NPC coverage. A chain of nearby players can join two groups, so inspect the diameter as well. Counts can overlap unless marked exclusive. An NPC within range does not by itself prove it targeted a player.

```powershell
# On an already running idle QA server, with profile.log captured
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 100 -Scenario move -Seconds 60 -Stagger 300 -Drain 150 -Tags -Shots -Label moving
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 100 -Scenario cross -Seconds 60 -Stagger 200 -Drain 100 -Tags -Shots -Refill -Label crossing
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 100 -Scenario spread -Seconds 30 -Stagger 100 -Drain 100 -RefillBurst -Label rush
python -B tools/squad_server/load/analyze.py "$qa\results\moving-100" "$qa\results\crossing-100" "$qa\results\rush-100"
```

`-Tags` and `-Shots` validate tag placement, removal and shot-event delivery to other bots. Synthetic shots do not run ballistics. `-Refill` spreads one additional ID request per bot across the middle half of the hold. `-RefillBurst` schedules every request on the same driver tick. The driver checks unique IDs across all bots and flags short or duplicate grants. `-Abrupt` is a negative test that skips normal logout.

The default cohort reuses one set of names for idle/move and another for spread/cross/split. One full observer plus both 100-player sets leaves **201 saved characters**. `-Cohort 1` through `-Cohort 9` allocate separate identities to test the cumulative limit on a throwaway copy. Returning users keep their current profiles. Read [persistence and SQLite checks](PERSISTENCE.md) before crossing 256.

For comparison, start the stopped QA host with `-Benchmark -AllPoses` to send every pose. Use `-Benchmark -ShortPrediction` on a separate run to cap the server's interpolation forecast at three steps. Leave other settings identical and use copies of one checkpoint. Both flags require a local benchmark host. The scripts record the launch options with the process ID and start time.

## Full clients in combat

Use a fresh disposable world for each encounter. The script refuses normal server profiles and existing campaigns. Provision with `--role test --combat-qa` for two full clients. Use `--role load --combat-qa` and omit `-Split` to run one full client instead. Start the server in its own terminal. Do not start Observe.ps1 in this world.

```powershell
$qa='D:\DSFight'
python tools/squad_server/provision.py D:\Squad3\build\mt\Game $qa --role test --combat-qa --max-players 100 --port 28766
.\tools\squad_server\load\Build.ps1 -Game "$qa\server"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action start -Benchmark
```

After `ready` and `connected 0`, run in a second terminal

```powershell
$qa='D:\DSFight'
.\tools\squad_server\load\Combat.ps1 -Root $qa -Split -Others 99 -RequireTarget
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action stop
# After the first terminal confirms the shutdown, check the saved loot.
$app="$qa\server\appdata"
$logs=Get-ChildItem "$app\s3-combat-*.log" | Sort-Object Name
python -B tools/squad_server/load/check_profiles.py "$app\savedgames\s3_world.xrr_peers" --grid 98 --combat-log $logs[0].FullName $logs[1].FullName
```

`-Others` counts everyone except the first full client. With `-Split -Others 99` the driver launches 98 lightweight clients in two groups. Each group has one nearby full client. With `-Split` alone there are two full clients and no background load. Without `-Split`, `-Others 99` adds 99 lightweight clients near the spawn. Use `--bots 99 --combat-log $logs[0].FullName` instead of the two-log arguments for that case. No extra bot argument is needed for an encounter without background load.

The test equips a rifle, places the player on the Cordon AI graph, spawns one hostile NPC per client and can move a player in front of that NPC using its view direction. It operates the fire control and checks ammunition. The server verifies which avatar fired, scored a positive hit, killed the NPC and acquired the same item from the corpse. The client takes the item with `take_item` at close range. No inventory UI is driven. The independent Python check verifies the saved item ID, section and owner, and rejects duplicate item IDs. Check again after a reload if the world may have reassigned IDs.

`-RequireTarget` also requires the server to see both visual recognition and enemy selection before the first shot and the client to receive that signal. A failed test can mean the NPC was looking elsewhere, the player was wounded or the available time elapsed. Inspect the two logs before retrying. To sample the engine's object lighting on the CPU, add `-Lighting` to the benchmark host start command. This opt-in test leaves the draw loop off. Run both sides from the same commit.

## Rapid joins and disconnect diagnosis

To reproduce the rapid-join test, wait for the mixed run's final checkpoint and run

```powershell
.\tools\squad_server\load\Run.ps1 -Root $qa -Label burst -Players 32 -Stagger 100 -Seconds 30
python tools/squad_server/load/analyze.py "$qa\results\burst-32" --json "$qa\results\burst.json"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action stop
```

For the disconnect trace, start the same world again, wait for readiness and repeat with `-Label trace -Players 32 -Stagger 650 -Seconds 30`. Analyze the trace-32 directory. When the connection handle on a failed send matches a ClosedByPeer callback, `ms_since_same_peer_close` reports the offset from that callback. Negative values mean the send failed before the callback was logged. Unmatched errors remain in the report. Stop the world when finished.

## Reading the results

- The generator sends each avatar's pose at 60 ms intervals. It validates snapshot structure, sizes and packed CRC. It uses the full QA client's fingerprints and omits the per-file diagnostics. It does not instantiate the world, run client Lua, fight or manage inventories. See [transport details](TRANSPORT.md).
- Each result folder holds the server log segment, client counters, process measurements every half second and status transitions. Keep raw logs private. They contain machine paths and player identifiers. The analyzer exports aggregate numbers only.
- Timing uses real monotonic tick intervals. Work measures the part from the start of the frame through simulation before the frame limiter sleeps. Complete server batches inside HOLD+2s to RESULT−1s are used for frame metrics. CPU reports process CPU seconds per second, in logical CPU equivalents. Private memory is committed process memory. Working set varies with Windows paging.
- Network throughput counts aggregate application bytes at the load clients over the entire hold period in decimal Mbit/s. Packet overhead, the join snapshot and disconnects are excluded. Sequence gaps can result from server coalescing. A gap does not demonstrate network loss. Deferred-frame counts cover the captured RPC reports, including joining and leaving.
- This test uses one computer and one map. Profiling, A-Life activity and roster persistence affect the results. No latency or loss is injected. Real play requires separate tests for combat, travel, item creation, slow links and long sessions.

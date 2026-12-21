# Squad3 load lab

[Results for 8, 16 and 32 players](RESULTS.md) include a full-client roster check and a rapid-join test.

This lab runs a real GAMMA host with a local-only LAN socket and synthetic peers. The client driver uses GameNetworkingSockets and the message table from this checkout. Only a QA-profile installation accepts the scripts. Keep the port and profile separate from play. Existing QA characters survive each step, so use a new folder to reproduce the first series.

## Run on Windows

Follow [the server build instructions](../README.md) to compile the instrumented EXE in this checkout and prepare the matching Squad3 MT donor. Use a short path without spaces on the same NTFS volume. PowerShell, Python 3.10+ and the engine build tools are sufficient. In the first terminal, from the repository root, run

```powershell
$qa='D:\DSLoad'
python tools/squad_server/provision.py D:\Squad3\build\mt\Game $qa --role load --max-players 32 --port 28762
.\tools\squad_server\load\Build.ps1 -Game "$qa\server"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action start -Benchmark
```

Wait for `ready` and `connected 0`. The QA process binds to 127.0.0.1. In a second terminal run

```powershell
$qa='D:\DSLoad'
.\tools\squad_server\load\Observe.ps1 -Root $qa
# Let the server report saved s3_world and clear its last disconnect.
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 8,16,32 -Seconds 60 -Label series
python tools/squad_server/load/analyze.py "$qa\results\series-8" "$qa\results\series-16" "$qa\results\series-32" --json "$qa\results\series.json"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action stop
```

The first command launches one hidden full client and saves a matching profile log on success. A load-only stage requires every bot to join, a server count matching the target and a save after the last disconnect. The analyzer additionally checks the full roster and the server's live actors. Use a new label on a repeat run. The server stops only on the explicit stop command.

Both Run.ps1 and Mixed.ps1 treat even one reliable server send failure during logout as a failed test. Run.ps1 stops at the first failing stage. Use the analyzer on the completed directories, including failed stages with a complete hold and checkpoint. It writes JSON before returning a nonzero exit code for reliable send failures. Check `ms_since_result` for their approximate timing relative to the end of the hold. A positive offset is after measurement. Other validation errors can prevent JSON export.

For an independent check, restart the same world with the original start command, wait for readiness, then run `.\tools\squad_server\load\Mixed.ps1 -Root $qa -Players 32`. A full client joins first and waits for 31 living proxies in its game registry. Once all are present it samples the roster ten times before leaving. The remaining 31 peers finish their run and disconnect. Mixed.ps1 records observer.txt separately. Only pure load runs go through analyze.py.

To reproduce the rapid-join test, wait for the mixed run's final checkpoint and run

```powershell
.\tools\squad_server\load\Run.ps1 -Root $qa -Label burst -Players 32 -Stagger 100 -Seconds 30
python tools/squad_server/load/analyze.py "$qa\results\burst-32" --json "$qa\results\burst.json"
.\tools\squad_server\World.ps1 -Root "$qa\server" -Action stop
```

For the disconnect trace, start the same world again, wait for readiness and repeat with `-Label trace -Players 32 -Stagger 650 -Seconds 30`. Analyze the trace-32 directory. When the connection handle on a failed send matches a ClosedByPeer callback, `ms_since_same_peer_close` reports the offset from that callback. Negative values mean the send failed before the callback was logged. Unmatched errors remain in the report. Stop the world when finished.

## Reading the results

- The generator keeps each avatar near spawn with a changing view direction at 60 ms intervals. It validates snapshot structure, sizes and packed CRC. All content checks stay enabled. It uses the full QA client's fingerprints and omits the per-file diagnostics. It does not instantiate the world, run client Lua, fight or manage inventories. See [transport details](TRANSPORT.md).
- Each result folder holds the server log segment, client counters, process measurements every half second and status transitions. Keep raw logs private. They contain machine paths and player identifiers. The analyzer exports aggregate numbers only.
- Timing uses real monotonic tick intervals. Work measures the part from the start of the frame through simulation before the frame limiter sleeps. Complete server batches inside HOLD+2s to RESULT−1s are used for frame metrics. CPU reports process CPU seconds per second, in logical CPU equivalents. Private memory is committed process memory. Working set varies with Windows paging.
- Network throughput counts aggregate application bytes at the load clients over the entire hold period in decimal Mbit/s. Packet overhead, the join snapshot and disconnects are excluded. Sequence gaps can result from server coalescing. A gap does not demonstrate network loss. Deferred-frame counts cover the captured RPC reports, including joining and leaving.
- This test uses one computer and one map. Profiling, A-Life activity and roster persistence affect the results. No latency or loss is injected. Real play requires separate tests for combat, travel, item creation, slow links and long sessions.

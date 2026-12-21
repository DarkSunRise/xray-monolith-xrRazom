# S3Load transport

S3Load starts up to 100 independent GameNetworkingSockets connections from one Windows process. Each uses a stable LAN ID and nickname, requests a character, checks the compressed level snapshot and initial ID lease, and enters the host's live simulation. After the reliable initial pose it sends approximately 16.7 poses per second. The host still runs GAMMA, A-Life and NPC replication.

The host and driver use the same [capacity constants](../../../src/xrGame/xrRazom/core/xrr_capacity.h). Set the desired capacity in the host profile before starting. The lease is determined by the configured capacity throughout the session, even during a smaller test. At a 100-slot setting a 64-player run receives 128 IDs per bot. A host configured with 64 slots would grant 192.

Use a disposable `server,qa` installation with a matching full-client profile log. The executable only connects to 127.0.0.1 and checks the port against the server's own user.ltx. The QA world and player records persist across runs. Keep the benchmark separate from normal players.

The driver validates Cordon for all scenarios and also accepts Bar for stationary idle runs. A distinct cohort keeps the two populations separate. See [the two-world experiment](LOCATIONS.md).

## Manual invocation

With the test host already running and `profile.log` captured by a matching full QA client, run these commands from the fork root. Build requires the same compiler, SDK and GNS headers as the engine.

```powershell
$qa = 'D:\DSLoad'
.\tools\squad_server\load\Build.ps1 -Game "$qa\server"
Push-Location "$qa\server\bin"
try {
    .\S3Load.exe --profile "$qa\profile.log" --port 28762 --players 8 --seconds 60 --stagger 500 --drain 250
    if ($LASTEXITCODE) {throw "Load test failed ($LASTEXITCODE)"}
} finally {
    Pop-Location
}
```

By default the full observation interval lasts 60 seconds. Clients start every 500 ms, join timeout is 90 seconds per client, and clients close in reverse order every 250 ms. Use `--timeout` in seconds and `--stagger` and `--drain` in milliseconds to change those delays. Use `--players 31 --observers 1` for 31 lightweight clients plus one separately started full observer. Confirm the full client's in-game roster using Observe.ps1. The lightweight clients cannot prove the observer has finished loading. The split combat test uses `--players 98 --observers 2` and checks both additional clients through Combat.ps1.

Choose `--scenario idle|loose|move|spread|cross|split|patrol` as described in the [lab guide](README.md). `--tags 1`, `--shots 1`, `--refill 1`, `--refill-burst 1` and `--abrupt 1` enable optional checks. Use `--cohort N` only with a disposable copy when testing accumulation of extra characters. Zero is the default.

Normal LAN clients on this dedicated server send a reliable `PEER_GOODBYE` after their final reports. The host validates the connection, removes the peer from replication, and closes with `s3_goodbye`. A full client waits up to one second for confirmation, the driver up to three. Abrupt termination skips this handshake. Reliable events in flight during a network failure can still be lost.

## Read the output

* `PEER` records a single connection, snapshot, ready state or failure. `SAMPLE` reports cumulative figures roughly once per second. `ms` is time since S3Load started.
* `HOLD` begins after each attempted connection is either ready or failed. Check `ready`, `worlds` and `failures` before using any rates. `RESULT` is the final sample before intentional disconnects. `DRAIN` records shutdown. Exit 0 requires all load clients to have joined, no failures or failed sends, and the expected minimum number of live remote players at the end. Exit 1 indicates an unsuccessful run. Exit 2 indicates setup or runtime error.
* `RATES` subtracts HOLD totals from RESULT totals and divides by measured seconds. All byte counts and message rates use the **load clients'** perspective. For example, `rx_bytes_sec` measures server application payload delivered to lightweight clients. It excludes disconnects, protocol overhead and the separate full observer's traffic. GNS packet-rate estimates (`gns_rx_pps`, `gns_tx_pps`) are periodically refreshed snapshots. They may initially read zero.
* `min_seen` is the minimum over load clients of distinct other player IDs seen. `min_live` counts those active within the last two seconds. The full observer joins and exits independently. `gaps` counts skipped player sequence numbers and includes server coalescing. `skips` counts local 60 ms pose deadlines missed by the generator. `ai_updates` sums NPC entries received across clients, including multiple deliveries of one NPC's state.

* `near_rx_sec` and `far_rx_sec` count pose samples received within and beyond 80 m. The receiver tracks sender sequence numbers. Filtering distant poses and coalescing both produce intentional gaps. `near_hz` and `far_hz` divide the measured rates by ordered sender/recipient pairs for stable groups. They are undefined for a class with no such pairs or a changing layout.
* `ai_min` and `ai_max` count advertised AI entries per connection during the hold. `peers_with_ai` detects a mask that stops reaching clients above slot 32. The driver does not apply the updates to live NPCs. Server population probes independently inspect live entities.
* `lease_unique` covers the driver's grants, including any refill. Full client leases are outside the driver's view. `acked` counts host-confirmed departures. The analyzer cross-checks these against server-side disconnects and the checkpoint.

These clients do not decompress and instantiate the world, execute client Lua, render, fight, loot or travel. Inspect the host's frame times, alive avatar count, ID budget and save status alongside the transport metrics. A passing run measures a local network and replication workload. It does not establish a safe production population.

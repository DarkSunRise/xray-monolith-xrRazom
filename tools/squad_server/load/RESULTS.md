# Squad3 load test on Cordon

**32 concurrent avatars reached. The strict 32-player test failed during logout.** At full population the host kept 38.64 ticks/s against a 40 Hz limit. All 32 clients stayed connected for the entire measured minute. Keep the 32-player limit experimental.

[Reproduce the tests](README.md) · [Baseline data](results/series.json) · [Rapid joins](results/burst.json) · [Disconnect trace](results/trace.json)

## Baseline

One Windows machine, Ryzen 9 7900X, 24 logical CPUs. One GAMMA server with Casual Coop Zone and one S3Load process on loopback. The server ran a single world on l01_escape. The test requested one new connection every 650 ms, held the full population for 60 s, then closed one client every 250 ms. Each row represents one run.

| Measure | 8 players | 16 players | 32 players |
|---|---:|---:|---:|
| Minimum other live players per client | 7 | 15 | 31 |
| Unexpected disconnects | 0 | 0 | 0 |
| Server ticks/s | 38.77 | 38.72 | 38.64 |
| Tick interval p99, ms | 26.22 | 26.50 | 26.50 |
| Slowest measured tick, ms | 102.83 | 120.05 | 111.58 |
| Mean work before limiter, ms | 4.66 | 6.85 | 11.42 |
| Work p99, ms | 9.47 | 13.52 | 18.47 |
| Server CPU, logical CPU equivalents | 1.30 | 1.41 | 1.63 |
| Peak server private memory, GiB | 12.63 | 12.63 | 12.72 |
| Server application payload out, Mbit/s | 0.822 | 2.926 | 11.370 |
| Player poses received by server per second | 133 | 267 | 533 |
| Player poses delivered to clients per second | 933 | 3,996 | 16,518 |
| Lowest available ID count | 32,392 | 28,071 | 19,417 |
| Time to full population, s | 5.54 | 10.77 | 21.15 |
| Slowest individual join, s | 1.114 | 1.110 | 1.124 |
| Reliable send failures during logout | 0 | 0 | 2 |
| Strict result including logout | PASS | PASS | FAIL |

Timing includes only complete batches inside the stable measurement window. The host independently verified the ready count and live game objects in 55, 56 and 56 batches respectively. Each baseline had one tick over 50 ms close to a save. On the 32-player run the 837 gaps in player sequence numbers match 27 coalesced updates times 31 recipients. Sequence gaps alone cannot establish packet loss.

## What limits the server

1. **Replication grows close to quadratically in one crowd.** A pose goes to the other players about every 60 ms. Doubling from 16 to 32 drove pose deliveries up 4.13 times and application traffic up 3.89 times. Traffic excludes snapshots and transport overhead. Measure proximity filtering and lower update rates for distant actors before raising the cap.
2. **Joining stalls the simulation.** The 32-player baseline serialized the world 32 times, averaging 57.47 ms to serialize and 8 ms to compress per client. Total snapshot traffic was 39.79 MB. The largest tick during this ramp was 127.18 ms. With returning players starting 100 ms apart, 32 joined in 5.17 s, the slowest client took 2.791 s, the longest tick was 349.97 ms and the RPC log recorded 29 deferred frames. The subsequent 30-second hold ran at 38.70 ticks/s. Test a bounded join queue and snapshot reuse with a consistent world revision.
3. **Logout overlaps reliable sends.** The baseline host logged SOUND and NPC_EDGE_B failures about 2.8 and 5.3 s after measurement. The mixed test logged four failures during departures and the rapid-join run logged six. All three original logs lack connection handles on errors. A separate trace build added the handle to the diagnostic without changing delivery logic.
4. **There are fixed limits.** AI relevance uses 32-bit peer masks. The 16-bit object ID pool is shared with the world and each initial lease costs 512 IDs. With 32 players the pool still had room in this workload. Inventory churn, combat and long sessions remain untested. See the [capacity notes](../README.md#experimental-capacity).

## Checking the disconnect signal

With the persisted world reloaded, 32 returning players joined 650 ms apart and stayed for 30 s at full population. All four refused sends occurred during the subsequent drain. Each matched the **same connection** as a normal ClosedByPeer callback with session_end. Negative times precede the callback log.

| RPC | GNS result | Offset from callback |
|---|---|---:|
| ZONE_STATE | 8 InvalidParam | +16 ms |
| AI_ANIM | 3 NoConnection | −1 ms |
| SQUAD_REG | 3 NoConnection | −14 ms |
| SQUAD_REG | 3 NoConnection | −23 ms |

The [poll-thread callback](../../../src/xrGame/xrRazom/net/xrr_link.cpp) queues the disconnect and closes the handle. The [game thread](../../../src/xrGame/xrRazom/net/xrr_net_manager.cpp) processes the departure later. This timing is consistent with messages in flight during shutdown. The trace showed no buffer-full result. The strict check still flags these failures. A follow-up should distinguish a confirmed departure from a failed send to an active player and check continuity on a client that stays connected.

## Independent game check and scope

After a restart the host loaded 33 saved player records, including the QA observer. The maximum simultaneous population was 32. A full hidden GAMMA client joined with 31 lightweight clients. Its Lua probe found 31 distinct living remote actors in ten consecutive samples one second apart. The server also counted 32 ready, living actors. The full client's test ended with zero failures. Each run ended with zero peers and a confirmed world checkpoint.

The lightweight clients used independent GameNetworkingSockets connections, received and checked the packed world, joined as players and changed their view near spawn. They did not load the full simulation, render or fight. The measurements cover one computer, short sessions and one map. Internet latency, navigation, combat AI, item transfers, travel and recovery from a crash require separate tests.

The baseline, mixed and rapid-join tests used the engine at `c53313c` with the [load driver](TRANSPORT.md) in `fcfe2e6`. The follow-up used `368bbad` with connection logging. The mixed runner was adjusted after the test to retain the observer log on strict failures. This report uses aggregate measurements only.

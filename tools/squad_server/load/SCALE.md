# 64 and 100 peers on the Cordon

The dedicated engine and load driver at local commit `bdda42e896ce6f3ba4b67e071060455690393695` support up to 100 connections for these experiments. The default remains four. Use the [lab instructions](README.md) with a 100-slot host and matching `1.5-s3ds.3` clients. The [previous series](RESULTS.md) describes 8, 16 and 32 sessions on the older protocol.

## What ran

One Windows PC with a Ryzen 9 7900X ran a GAMMA host and a separate driver process. The host simulated `l01_escape` without submitting world renders. The driver opened one real loopback GameNetworkingSockets session per player. Each lightweight peer used its own identity, entered the world, sent poses, tracked other players and checked AI delivery. Rendering, Lua, player input, ballistics and inventory processing require a full client. Only the separately labelled gameplay checks use one.

The host was configured for 100 slots even in the smaller runs. Each peer therefore started with 128 object IDs. This world had already accumulated 201 saved characters across two bot populations and a real QA observer. The main six runs used 300 ms join spacing, 60 s together, then 150 ms between departures. They enabled player tags and synthetic shot messages. All clients observed every other bot during the stable measurement interval. Every connection received AI updates. Each departure was acknowledged and the final world checkpoint completed.

## The same server with different layouts

| Players | Layout | Ticks/s | Work, ms | p99 interval, ms | Peak interval, ms | Payload, Mbit/s |
|---:|---|---:|---:|---:|---:|---:|
| 64 | One tight crowd | 38.52 | 18.73 | 30.57 | 50.49 | 43.47 |
| 64 | Four groups of 16 | 38.52 | 16.83 | 28.45 | 52.77 | 20.87 |
| 64 | Two distant groups of 32 | 38.30 | 14.04 | 44.58 | 60.87 | 28.15 |
| 100 | One tight crowd | 30.53 | 32.62 | 57.02 | 66.47 | 104.00 |
| 100 | Four groups of 25 | 38.02 | 22.79 | 49.93 | 58.90 | 49.38 |
| 100 | Two distant groups of 50 | 37.27 | 20.24 | 55.45 | 80.16 | 68.38 |

The server was capped at 40 frames/s. Tick intervals include the limiter. Work is the mean before the limiter sleeps. The p99 is the interval below which 99% of measured ticks fell. Payload is the sum of game bytes received by all bots, excluding framing, transport overhead, join snapshots and graceful disconnects. See [measurements](results/scale.json) for counts, sampling windows, join times and CPU phases. Each row is a single run in an evolving simulation. The results are sensitive to scheduling, NPC activity and background work.

**The four groups still shared A-Life.** Their centres formed a square with 140 m sides. At 100 players the 75 distant recipients per sender averaged 4.17 pose updates per second each. The 24 nearby recipients averaged 16.66. Some changes still go to everyone. At the observed 405 m A-Life radius these four groups had overlapping NPC populations. Distance filtering applies to outgoing pose traffic after local processing.

**The two distant groups occupied different simulation areas.** The server measured up to 1,077 m between avatars. It sampled live level objects independently of client reports. Both areas had online A-Life objects and living NPCs outside the other area's radius on every stable sample. The test did not change maps. Each player had more nearby recipients here than in the four-group case, so the two groups used more bandwidth.

The host used 1.85 to 2.58 logical CPU cores on average across these six runs. Its working set peaked at 2.69 GiB and private committed memory at 14.18 GiB. Those are different Windows counters. The driver separately used 0.13 to 0.30 cores on average. These figures do not predict how much memory a full client needs.

## Movement and limits

* With the two distant groups moving, 64 clients reached 34.59 ticks/s and 100 reached 29.34. At 100 the server observed its own diameter change from 1,072.8 to 1,076.7 m. The 45 s hold delivered 74.51 Mbit/s. The p99 interval reached 84.20 ms. During the measured time 47 of 1,190 intervals exceeded 50 ms. Average scheduler time rose from 9.09 to 12.77 ms compared with the stationary split. Timers overlap across threads.
* In the crossing run 16 of 100 clients switched groups. The server measured four, then two, then four connected components. The bots completed 100 additional ID requests and checked all 19,300 IDs for conflicts. All 191,070 expected shot-event deliveries were counted. These messages exercise replication without simulating gunfire.
* At one new connection every 100 ms, 100 clients entered in 16.68 s. The slowest took 6.72 s. The longest interval during ramp-up was 269.52 ms. Building the per-join world snapshot averaged 77 ms. The host spaces snapshot construction across frames. At the midpoint all 100 bots requested another 65 IDs on one driver tick. All replies arrived in full with no duplicate ID across the bots.

## Comparing server options

The build at local commit `e2d5828fbad5b521626333182f51cfcaf181aeda` skips the invisible simulation actor when listing other players' gear. The control, full-rate and short-prediction hosts each restarted from byte-identical copies of the same 201-character checkpoint. They used 100 peers, 250 ms join spacing, 45 seconds together and 125 ms between departures. Each series ran the layouts in the order shown below. The full-rate series ran only the first layout.

With all poses enabled the four-group case received 104.565 Mbit/s. Distance filtering reduced that to 49.346 Mbit/s, a 52.8% reduction. The distant pose rate fell from 16.67 Hz to 4.17 Hz. The host averaged 37.18 ticks/s with full forwarding and 31.40 with filtering in this pair. Treat the traffic reduction as a bandwidth result. This comparison does not establish a CPU speedup.

The correction step normally makes a ten-step prediction. The experiment caps the forecast at three steps on a local benchmark host. The engine reported 11 versus 4 steps including the correction itself.

| Layout at 100 | Ticks/s, normal → short | Average correction, ms | p99 interval, ms |
|---|---:|---:|---:|
| Four groups | 31.40 → 38.22 | 8.12 → 2.59 | 60.29 → 44.61 |
| Tight crowd | 19.92 → 37.63 | 16.80 → 3.29 | 82.40 → 50.59 |
| Moving rings | 37.84 → 38.33 | 3.50 → 1.54 | 49.36 → 39.85 |
| Two distant patrols | 37.06 → 37.38 | 1.71 → 0.77 | 54.35 → 55.88 |
| Loose grid | 37.73 → 38.20 | 5.15 → 2.11 | 42.98 → 40.84 |

All eleven [comparison runs](results/comparison.json) passed the same checks for joins, live players, AI updates, event delivery, IDs, confirmed disconnects and saving. The tight crowd had the largest difference. The normal control also handled more actors per correction after its frame time rose. The two patrols had a slightly worse p99 with short prediction. A single pair per layout cannot separate the effects of timing, collision density and simulation state. The earlier tight crowd reached 30.53 ticks/s and the earlier two patrols reached 29.34, which illustrates the variation. Short prediction remains opt-in pending checks for motion quality and hit registration under actual Internet latency.

## Persistence and a real client

An earlier budget of 160 IDs per connection failed at player 97 after offline equipment accumulated. The host had 15,439 IDs available for a requirement of 15,680. Four connections were refused. The failure is preserved in [admission results](results/admission.json). On the same checkpoint the revised 128-ID budget admitted 100. The host reserves room for pending initial grants and one further grant per player. Continued item creation can still exhaust the shared 16-bit space.

In a separate mixed run one full GAMMA client observed 99 distinct living avatars ten times in its game registry. Its own lease ran low, requested 65 more IDs and finished with 193 granted and zero starved mints. The real client and all 99 lightweight peers left with acknowledgements. A single full client cannot establish performance on 100 PCs.

In a separate fight a full client joined 99 lightweight peers. The harness placed a bandit near the client and moved the player into its field of view. The server confirmed sight and target selection 11.397 seconds after spawning the NPC, before the first shot. The client spent five AK-74 rounds. The server recorded five shots, three positive hits and one kill credited to that player. Both processes agreed on the same drop from the corpse. The stopped checkpoint held exactly one copy on the correct character among 2,902 unique inventory IDs. The first join no longer advertised nine items owned by the absent host avatar.

Earlier attempts included one in which the NPC first selected the player **after** a shot. The strict check requires both sight and selection before firing. The successful test used the server's view direction to place the player, so the delay is encounter time, not pure visual reaction latency.

Across multiple sessions the file format allows 256 characters, including those offline. In a separate negative test a copy with 201 profiles admitted 55 fresh characters and rejected the next one despite empty network slots. The driver reports this run as a failure by design. Its expectation was all 56. The saved world had 256 profiles and 7,424 distinct inventory IDs. See [the read-only checker and temporary SQLite tests](PERSISTENCE.md).

The host restarted with all 256 profiles. All 55 new characters rejoined successfully. A further 100 returning players in two distant groups rejoined and received a simultaneous refill. The minimum reported free ID count was 10,054 during the steady interval. The host retained all 256 characters and 7,424 inventory entries after the last disconnect and shutdown.

To reproduce the limit test, stop the QA host after the two default 100-player populations and the observer have saved. Verify 201 characters with the checker, duplicate the complete stopped instance in isolation, then start the test copy on loopback. Run the first command separately because it is expected to throw.

```powershell
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 56 -Cohort 1 -Stagger 150 -Drain 120 -Seconds 15 -Label guard
# Require exactly one "all 256 character profiles saved or reserved" log and 55 acknowledgements.
# Stop, verify 256 characters, then restart the same test copy with -Benchmark.
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 55 -Cohort 1 -Stagger 180 -Drain 125 -Seconds 25 -Label return -Tags -Shots
.\tools\squad_server\load\Run.ps1 -Root $qa -Players 100 -Scenario split -Stagger 220 -Drain 125 -Seconds 40 -Label return -Tags -Shots -RefillBurst
```

## Two fights during the same run

With the optional CPU lighting probe enabled, two full GAMMA clients joined 98 load clients. Two groups of 50 had separate online NPC populations. The scripted encounters were 941.5 metres apart on Cordon. The host logged sight and enemy selection before fire at 1.980 s and 4.927 s. The players fired 11 and 4 rounds, respectively. Each registered three hits and one kill. They collected two distinct shotguns of the same type. The final checkpoint after shutdown contained 100 profiles, 2,904 distinct inventory IDs and the two items on the expected owners.

This fixture supplies equipment and positions an opponent close to each player. It checks sight, targeting, fire, ownership and persistence in both places. It cannot establish normal detection distance, balance or long-session stability. See [two independent maps](LOCATIONS.md) for the separate process test.

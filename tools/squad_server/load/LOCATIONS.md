# Population across locations

The [Cordon to Garbage prototype](TRAVEL.md) now connects the ownership experiment to real engine profiles. The earlier Cordon and Bar measurements below used disjoint populations.

Treat 100 as a possible **campaign population** and a worst-case load test. Level capacity is a separate design decision. The first playtest should try two to four squads of up to four people on a location. That gives 8–16 players with a full squad size, with a second trial up to 32 at a busy hub. These are playtest targets. They do not measure loot availability, encounters per hour or an engine ceiling.

A split of 100 into groups of 10 across ten levels has 900 directed pairs of players on the same level. A single level of 100 has 9,900. That is a count of potential local pose recipients, not a bandwidth estimate. Each additional process also brings an engine, scripts, physics, a world save and memory overhead. The test installation contains 33 level archives, including interiors. Keeping all 33 loaded at once is not a realistic starting assumption.

## Current behavior

* [The engine](../../../src/xrEngine/IGame_Level.cpp) publishes one active level. The [A-Life registry](../../../src/xrGame/alife_graph_registry.cpp) chooses the active level from its actor. A-Life keeps background state elsewhere on the game graph. The 80 m pose filter and the measured 405 m online radius are separate from level boundaries.
* [Host travel](../../../src/xrGame/xrRazom/net/xrr_net_level_change.cpp) sends the next destination to all characters and resets world state for the whole session. A peer reporting a different map at [CLIENT_READY](../../../src/xrGame/xrRazom/net/xrr_rpc_join.cpp) can be redirected to the host's map. Merely removing that message would leave the peer without a simulation on its destination.
* The [connection script](../../../xrRazom/gamedata/scripts/xrr_net_server.script) checks the current host's player records. A second process with its own save is a separate campaign. Giving both processes the same save path would let either overwrite the other. Giving both the same starting save would allow the two A-Life simulations to advance the same NPCs independently.

## Two processes on one PC

The engine and driver source for this experiment is recorded at `58642d0349923ebe092db5373990e38aa61ebf59`. Two independent 32-slot QA servers used Cordon (port 28768) and Bar (28769). Each had its own checkpoint and a separate player cohort. A full client verified the expected level ten times on each server and left before the measured runs. Two concurrent drivers then held their populations for about 60 seconds. [The numeric report](results/locations.json) contains aggregate measurements only.

| Stage | Players per host | Ticks/s | p99 tick (ms) | Outgoing payload (Mbit/s) |
| --- | ---: | ---: | ---: | ---: |
| Cordon alone | 32 | 36.73 | 37.63 | 11.083 |
| Cordon with Bar | 16 | 38.78 | 26.50 | 3.008 |
| Bar with Cordon | 16 | 38.64 | 26.87 | 3.243 |
| Cordon with Bar | 32 | 38.72 | 26.52 | 11.216 |
| Bar with Cordon | 32 | 38.64 | 26.52 | 11.102 |

The common intervals were 59.854 s at 16+16 and 59.862 s at 32+32. Both servers acknowledged every departure. Each final save contained 33 profiles including the observer and 957 unique item IDs. The two processes together used about 24.85 GiB of private committed memory at 32+32. These short sequential trials cannot establish that running two hosts improves performance.

To repeat, use the [load instructions](README.md) with two fresh `--role load` directories, separate ports and `--max-players 32`. Build a matching driver in each. Start both hosts with `-Benchmark -Lighting`, adding `-Bar` only to the fresh Bar instance. Run Observe once on each and wait for both empty saves. Launch Run on both in parallel for each population with `-Scenario idle -Tags -Shots -Seconds 60 -Stagger 300 -Drain 150`. Use `-Cohort 1` on Bar. Analyze each output and stop both hosts normally. Never point them at the same save directory.

## Disposable PostgreSQL handoff experiment

The isolated SQL test is recorded at `4f40eb4ac80ee2ee88d6c85ad53e643cedf7efaa`. Run `python -B tools/squad_server/load/probe_handoff.py --context desktop-linux` from the fork root with a local Docker context and the existing `postgres:17-alpine` image. The test starts its own isolated instance, uses an in-memory data directory, exposes no port and removes the container. Players do not need Docker.

The current rules live in [schema.sql](../travel/schema.sql). They identify a server by its boot ID. A transfer freezes the character, reserves a destination slot and keeps the original slot until accept or cancellation. A new epoch invalidates late saves. A revision guards repeated updates within one epoch. Money and inventory are one record, so they change owner together. The recorded experiment used an earlier schema with separate balances and items.

The test observed actual lock waits between independent SQL sessions in three races. Two destinations competed for one character, acceptance raced cancellation, and two characters competed for the last slot. Each race produced one winner. The test also checked a return trip, retry, stale save, rollback, unchanged inventory ownership and expected balances. PostgreSQL [row locks](https://www.postgresql.org/docs/current/explicit-locking.html) coordinate the competing writes.

This is a three-character model for a trusted coordinator. The game has no live database connection. Authentication, process recovery, orphaned reservations, party-wide transfers, local ID remapping and a shared A-Life simulation are open problems.

## Shared-world roadmap

Use two adjacent maps, for example Cordon and Garbage. One squad changes levels through a normal exit. Another keeps fighting on the original level. Keep base-only manual saving as a gameplay rule. A server checkpoint used for recovery should not become a player-controlled reload point.

1. Before leaving, reserve enough destination slots for the whole travelling squad. If the destination cannot load, leave the squad on the source map. Start a level when needed and retain it briefly during reconnects. Measure the cold start before choosing an unload delay.
2. Associate each character with a verified owner and a stable character ID. Use a shared PostgreSQL transaction to transfer write ownership. Keep SQLite as an offline checkpoint tool. Live movement and the server tick stay in memory.
3. Freeze changes on the source, persist the accepted state and a unique transfer number, then grant the destination the right to activate it exactly once. Reject stale or repeated admissions. Validate ownership on the server. The destination must allocate local object IDs and remap references. Runtime NPC and inventory IDs cannot be copied blindly.
4. Keep a single authority for the campaign clock, emissions, migratory NPCs, unique loot, shared stashes and quest state. Only one simulation may update any given object at a time. Two independent processes with matching player rows still fail this criterion.

Longer-term cases include disconnection before and after each step, a full destination, duplicate arrivals, restart of either process, return trips and a failed item transfer. Require no lost items, duplicate rewards or simultaneous active copies of one character. If one server fails the other squad must remain in play. The [SQLite test](PERSISTENCE.md) recreates the player file for one existing checkpoint.

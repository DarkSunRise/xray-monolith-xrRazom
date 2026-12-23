# Characters between active maps

This is a trusted loopback prototype. Both servers run GAMMA and independent A-Life worlds. A character leaves Cordon for Garbage, plays there and returns, any number of times, using its existing local identity. The in-game path keeps the client process alive through a menu and a world load. A second full client stays on Cordon throughout the automated scenario. Ordinary co-op keeps the party-wide LOAD_LEVEL transition.

## Boundaries for development

| Component | Responsibility |
|---|---|
| [Engine](../../../src/xrGame/xrRazom/server/) | Authorize HELLO before ensure changes the stored identity. Reject rename and replacement character creation. Read one offline v20 record and reserve real local IDs on the game thread. |
| [Server controller](../core/modxml_squad_server.script) | Boot, save, idle and stop. Hands travel lines to the module below and knows nothing else about travel. |
| [Host half](../core/s3_travel_host.script) | Validate each player's exit independently, answer the client and run the coordinator's local commands between simulation ticks. |
| [Client half](../core/modxml_s3_travel.script) | Intercept the native exits, ask the current server for a route and reconnect from the main menu. Works without the test runner. |
| [Routes](../anomaly/s3_routes.script) | Resolve the exits of the current level from GAMMA's own `txr_routes`. There is no second route table. |
| [Coordinator](../travel/coordinator.py) | Serve exits from any attached server. `Crossing` moves the frozen characters of one route and orders retirement and activation. No SQL in the frame loop. |
| [Host channel](../travel/host.py) | Publish one command at a time and wait for its own acknowledgement. |
| [Store](../travel/store.py) and [ownership rules](../travel/schema.sql) | Hold the write lease of each character, enforce one owner, reserve a slot and decide the result for a ticket. Each new server process has a distinct boot ID. |
| [Record format](../travel/roster.py) | Read v20 files, prepare a one-character file and compare inventories by item. Shared with the offline checkers. |
| [Driver](../test/run_travel.py), [client script](../test/travel.lua) and [disposable PostgreSQL](postgres_lab.py) | Test only. Create the named QA characters, control process lifetime, inject a destination failure and observe both games. |

The opt-in server flags are `-s3_server -s3_bench -s3_travel`. The coordinator starts both processes. Never start a travel save as an ordinary host. Admission on an ordinary host follows the original nickname policy.

## In-game route

Both servers add `-s3_ingame`. Neither knows the other. The coordinator supplies the destination port with each grant. The client runs with `-s3_ingame -s3_run <fresh hex>`. The manual client adds `-s3_source 28773`. No client reads the server's command directory or receives the profile file.

1. The client handles the local teleport callback for every level exit in `txr_routes`. The bound Use key also requests passage while inside. In this experiment hosts ignore the group fade and level requests. The existing SCRIPT_EVENT carries just a request number in `s3_exit`. The network layer supplies the sender.
2. The source pins the connection and waits 1.25 seconds for the avatar to catch up. [Allowed](../../../src/xrGame/xrRazom/server/xrr_travel_script.cpp) checks live identity, character state, vehicle and wound status, pose age (at most two seconds), and that the server avatar and last pose are both within the same server-side shape. Movement still uses client reports. This does not detect a forged movement history.
3. Only a valid request produces a private `s3-exit-<name>-<request>.txt` and a matching status event. The file names the destination level of that exit and the arrival point, taken from the nearest native level changer to that map. The coordinator asks the server of that level to `expect` this exact name and LAN ID for up to 120 seconds. If no server runs there or it refuses, the source denies the exit and the player stays. Otherwise the source checks the player and shape again on `grant`. It sends the destination port and its own port only to this connection. The client accepts a matching `s3_route` response from the host and limits the address to loopback.
4. The client records its launch token and both ports in its own appdata, ends the network session with GOODBYE and runs `disconnect`. The menu consumes the record, then connects to the destination. If refused, it tries the origin and the destination in turn, at most 12 times. Only the owner of the character opens its gate, so the client ends up in the right world. This bridges the Lua state reset. The original process, client directory and LAN identity survive. A different launch ignores the old record.
5. Only confirmed GOODBYE on the granted connection freezes the source profile. [The destination](../../../src/xrGame/xrRazom/net/xrr_net_handshake.cpp) can hold an early HELLO for that identity without allocating a player. The coordinator performs the transfer below. After `open`, the destination repeats normal admission. Timeout and cancellation leave the gate closed. Other connections continue through normal admission.

## Who can play

1. A boot starts with every gate closed, even on a world load. The coordinator seeds two allowed Cordon names for automation or one for manual play. First contact binds each exact name to the LAN ID. That ID is a trusted test identity. It provides no account authentication.
2. The travelling client completes reliable GOODBYE. The host unregisters its proxy, releases the lease and reserves offline gear. Only then can `freeze` succeed. The host saves while any other player remains connected. The coordinator validates the roster and checkpoints every character in it. The first checkpoint enrolls a character, later ones replace its record under the lease that the coordinator received with the last decision. A character that another world owns stops the transfer. The selected character travels. Moving the last player out writes an empty v20 roster on the source.
3. `prepare_move` reserves capacity and invalidates the old write epoch. The destination reads a single v20 record from a private file and acknowledges `stage` only after reserving its inventory. Neither server admits the traveller at this point. A full destination or explicit staging refusal lets the source reopen. A missing reply leaves access closed.
4. With crash injection, the driver terminates only its own destination process after staging. Once that process is dead it cancels the ticket, reloads the clean destination checkpoint, registers the new boot and retries with the same frozen profile and a new ticket.
5. The successful `finish_move` transaction transfers ownership. The destination takes a checkpoint, the source releases its remaining ID marks and drops and checkpoints the old record. Only then does the destination open its gate. Repeating the SQL decision does not reissue gear. No save files move between clients.

## What crosses

The v20 record carries money, HP, radiation, condition data, gear, ammo, upgrades, quick slots, faction, statistics and script values. The transfer replaces the old position and drops orientation, personal NPC relations, palette and last-seen timestamp. The coordinator writes the arrival point into the record. Without one the receiving map supplies its normal entry point. Members of a party step out side by side. The coordinator keeps the binary record order fixed for the duration of this crossing. The inventory has no table of its own. It is part of the record, so money and items always change owner together and the last save of the owning world is the only copy. The coordinator rewrites each engine ID as 65536 + record ordinal. The destination uses its own gear allocator for every item. The checker follows each resulting ID through the server log and the saved inventory.

The client checks its marker, money, sorted item sections, health within 0.02 and a worn pistol with five rounds in slot 2. Scripted incoming damage is suppressed during measurement. The server comparison checks individual item fields including stack size, wear, slots, upgrades and ammunition. It ignores the box count of items that are not ammo and treats an unstated launcher mode as off. Nothing in the engine reads the first, and the second leaves the restored weapon as it is. Opaque mod-owned SE bytes are counted separately when changed. They can contain local references and have no cross-world schema yet.

The first crossing exposed a difference before transfer. Lua set the PM to five rounds, but the original host record still held eight. The receiving game restored those eight. A script edit can skip both firing and reloading. The [final peer report](../../../src/xrGame/xrRazom/net/xrr_net_manager.cpp) now sends [magazine changes](../../../src/xrGame/xrRazom/net/xrr_item_intent_send.cpp) on orderly dedicated disconnect before GOODBYE. The existing item mutation path only updates the peer's recorded items. A lost connection can still miss that final message.

## Run

Build with [the server instructions](../README.md) first. Use an unused short ASCII path on the same NTFS volume as the donor. Use a local Docker Desktop context with the cached PostgreSQL 17 image. The temporary database has no network or disk volume. From the fork root run

```powershell
python -B tools/squad_server/provision.py $game E:\S3Travel --role travel --port 28773
python -B -u tools/squad_server/test/run_travel.py E:\S3Travel --port 28773 --ingame
# The next run: reset the same lab and put the current build into it. --squad is the short scenario.
python -B tools/squad_server/provision.py $game E:\S3Travel --role travel --port 28773 --refresh
python -B -u tools/squad_server/test/run_travel.py E:\S3Travel --port 28773 --squad
```

Choose one mode per fresh lab. Keep both loopback ports 28773 and 28774 free. The lab uses four isolated directories with shared read-only media. For manual play, pass `--play` to both commands to provision three directories and preserve normal display and audio settings on the client.

| Mode | Behaviour |
|---|---|
| `--ingame` | Two hidden DX11 clients, there and back. On each map ask away from the exit, verify refusal, reposition the traveller into an actual exit and wait for the in-game route. On Garbage the traveller drops and picks up an item and fires. The driver compares the record item by item after each acceptance and after the final shutdown. The original processes stay alive. |
| `--squad` | The short scenario. One map, two clients that form and leave a squad, with the same task, story and stashes as strangers and as a squad. |
| `--outage` | Cordon is killed after a save, with a squad on it that has a task, story and a stash. The clients go through the menu into the restarted map. The story also crosses to Garbage and back. |
| `--play` | One visible client. Choose a character and walk to an exit, in either direction and as often as you like. Use the displayed key if the normal transition does not fire. Exit the game to stop both worlds. No automated kit, movement or character checks. |
| No switch | Cold travel and an extra reconnect. Start a fresh client process for each connection using the same directory. |
| `--crash` | Cold travel with destination termination and retry before SQL acceptance. |

Automated runs produce `sync/result.json`. See each host's `appdata/s3-status.txt` for admissions and saves, and `sync` for private client observations. Never publish raw logs, profiles, or local identifiers.

## There and back on 22 December 2026

The DX11-AVX build and scripts of the commit that added this section. Two independent servers, two full hidden GAMMA clients and temporary PostgreSQL 17 on one PC. No load clients. The traveller left through `esc_space_restrictor_to_garbage_2` and returned through `gar_space_restrictor_to_escape_1`. Each server first refused a request away from its exits. The script repositioned the character into the zones. The normal trigger did the rest. Approval to READY took 19.3 s out and 18.4 s back, one measurement each.

| Traveller | Money | HP on client | Items | PM in slot 2 | Rounds |
|---|---:|---:|---:|---:|---:|
| Cordon, before leaving | 6,301 | 0.78025 | 30 | 91% | 5 |
| Garbage, on arrival | 6,301 | 0.78075 | 30 | 91% | 5 |
| Garbage, after playing | 6,301 | 0.78135 | 31 | 83% | 3 |
| Cordon, after returning | 6,301 | 0.78188 | 31 | 83% | 3 |

On Garbage the script created a medkit, dropped it, picked it up from the ground and fired two shots through the fire action. The frozen record that left Garbage differs from the one that arrived there by that medkit and by the PM's rounds and wear. The PM lost 8% on Garbage. That is more than two shots normally cost and was not investigated. Travel carried the value unchanged. After both hosts stopped, Cordon held 31 items that match the returned record, with one such medkit and three rounds, and Garbage held no characters. The other player kept their balance and 30 item IDs and saw the traveller return.

Repeating either acceptance changed nothing. A write by Garbage with its earlier lease was rejected. [Aggregate result](results/return.json).

The first attempt completed both crossings and stopped at the final comparison. The checker allowed the two unused fields described above only for the PM and the knife, and here they changed on the medkit and the PM. The rule now follows the meaning of the fields. The same build then passed the cold `--crash` scenario with all 30 items. The visible manual mode, the other exit from Garbage and more than one round trip in the game remain untested. Unit tests cover repeated trips with fake servers.

## Two squads on 22 December 2026

Two servers, two full hidden clients, temporary PostgreSQL 17, no load clients. Neither client process restarted. The build includes the extracted server module and the anchor fix below.

1. The first player left Cordon and the reservation was then refused (injected by the driver). Cordon reopened first. Garbage turned the client away and it returned to Cordon by itself, to the spot it had left. It did not leave again although it stood inside the exit.
2. Both left for Garbage and moved in one crossing. Both arrived at the exit and saw each other.
3. The first picked up a medkit, fired twice and went home. The second stayed and moved on Garbage alone.
4. They swapped maps at the same time, in opposite directions.

The final saves hold one character each, with 31 and 30 items. Every item was followed through all five moves. The medkit exists once and the spent rounds stayed spent. [Aggregate result](results/squads.json).

Earlier attempts found two defects. When every player was more than about 495 m from the invisible server actor, A-Life took it offline and the next GAMMA script failed on a missing `db.actor`. No earlier run had left the village empty with players still on the map. The actor is now excluded from offline switching. The second: a step aside at the map edge could leave the walkable area, and the arrival point was dropped. It now snaps to the nearest walkable vertex within 5 m.

The two players stand for two squads of one. This run predates squads in code. Squads of several full clients, and more than two maps, are covered only by unit tests with fake servers.

## One squad on 22 December 2026

The same route, on the build with [squads](../ARCHITECTURE.md#how-a-squad-works). Both clients started as strangers next to each other. Neither had a map position or a panel slot for the other, and a mark placed by the first never reached the second. `/squad join` without an invitation did nothing. After an invitation through the chat box both saw each other and the mark.

They stayed a squad through all five moves, while together and while on different maps. On Cordon the second still saw the mark of the first, who was on Garbage. Then the second left the squad from there, and both were strangers again. [Aggregate result](results/squad.json).

The first complete run moved the two in separate crossings. One had asked while the other was being granted, and that request was read only after the other had moved. The coordinator now reads all requests before it moves anybody.

The look of the messages on screen was not checked in the game. Squads of three to five exist only in tests of the coordinator and the database.

## Tasks, pings and targets on 22 December 2026

The short scenario, two full clients on Cordon, with real deliveries for Sidorovich and Fanatic. The item to deliver was set by the test. The client took the task as the task board does and handed it in with the function of the giver's dialog. This build still had one journal for the whole map. The next section replaces that.

- As strangers, one took a task. The other did not see it, could not take the same one, and an item in the other's pack did not count. Neither saw the other's ping or followed target.
- As a squad, the task, ping and target appeared. One had the item, the other handed it in, and both were paid.
- After leaving, the second task stayed with the player who took it. The former squadmate had the same item, kept it, and got no reward.

The full travel run repeated this across maps: a task taken on Cordon is not in the journal on Garbage, is there again for its owner after the return, and for a squadmate who arrives while the owner is away. Afterwards the saved Cordon was started again and read the owner back.

## A journal, story and stashes per squad on 22 December 2026

Two full clients on Cordon, the [short scenario](results/quests.json).

- As strangers, both had Sidorovich's task at the same time, each at its own stage. One knew a story fact and had a stash marked, the other neither.
- As a squad, the two tasks became one, and both knew the story and the stash. One had the item, the other handed it in, and both were paid.
- After leaving, each kept what they had learned in the squad and lost sight of the rest. Both then did Fanatic's task separately and each was paid once. One of them handed it in through the talk window, with real key presses.
- A courier's package went from the server to the player who took the task, and was taken back when it was cancelled. The server's own actor ended with nothing but its bolt.

In the [outage scenario](results/outage.json) one squad member carried the story to Garbage, learned more there and came back. The other one, who had stayed, was told at once. Then Cordon was killed after a save. The game itself took both clients back to the menu, and they joined the restarted map without a new process. The task, its stage, story, stash, mark, squad, money and items were all there. They handed the task in, and one left for Garbage again.

This run found that a restarted map could neither admit its characters nor hand them over: its gates were shut, and SQL still named the old process as the owner. The coordinator now does both. It also found that a crashed server waited behind an error window with its process alive, and that a returning player's story did not reach a squadmate.

Pictures of the client showed the talk window, the invitation and the messages about a shared task as readable text, in English only. A magazine that a script had filled was not known to the server when it was killed, see above, so the outage check leaves it out for one client.

What a task needs on another map still fails: the journal stays on the map where the task was taken.

## In-game crossing on 22 December 2026

The DX11-AVX build from `dc35694` used the route from `c4037ae` and the two-client scenario in `c4fa155`. Two independent servers, two full hidden GAMMA clients and temporary PostgreSQL 17 ran on one PC. The driver checked that both original process handles remained live after arrival. There were no load clients. The visible manual mode and the second exit were not exercised.

The source refused a request in the rookie village. The QA script repositioned the character into `esc_space_restrictor_to_garbage_1`, where the normal trigger sent the next request automatically. Cordon granted it and confirmed GOODBYE. The destination held HELLO for 5.434 seconds before rechecking admission after `open`. The client reported READY on Garbage 20.786 seconds after approval, including the menu and loading screen. These are timings from one run.

| Traveller | Money | HP on client | Items | PM in slot 2 | Rounds |
|---|---:|---:|---:|---:|---:|
| Before requesting the route | 6,301 | 0.78025 | 30 | 91% | 5 |
| Garbage arrival | 6,301 | 0.78073 | 30 | 91% | 5 |

The frozen server record and the staged record matched in HP (0.78049) and all 30 item payloads after ID remapping. The final save still matched every item by its mapped ID and gameplay fields. The PM's opaque SE bytes changed and the knife's unused launcher mode was normalized. The source retained only the second player's profile with the original 30 item IDs and 7,702 balance. That client moved 4.55 m by script and remained on Cordon for another 27.381 seconds. Replaying acceptance did not reissue items, and the previous owner could no longer update the balance.

The [aggregate result](results/ingame.json) uses `rejoined` for the extra reconnect on Garbage in the cold scenario. It is false here because the only new connection was the actual crossing. There was no fault injection in this run.

## Cold crossing and failure injection on 22 December 2026

Local build `3ae6f11`, PostgreSQL 17, two full hidden DX11 clients, two separate hosts and no load clients. The destination was forcibly stopped after its first successful stage and before SQL acceptance. Its new process loaded the empty checkpoint. The first ticket was cancelled and the next was accepted. A repeated acceptance returned `replay-accepted` and an old source cash write was rejected.

| Traveller | Money | HP on client | Items | PM in slot 2 | Rounds |
|---|---:|---:|---:|---:|---:|
| Cordon before exit | 6,301 | 0.78069 | 30 | 91% | 5 |
| Garbage arrival | 6,301 | 0.78093 | 30 | 91% | 5 |
| Garbage reconnect | 6,301 | 0.78117 | 30 | 91% | 5 |

Both destination snapshots matched all 30 item mappings and gameplay fields. The staged record before login matched HP exactly. Small HP changes continued as the game ran. The bolt and PM had changed SE bytes on arrival, only the bolt after reconnect. The PM and knife also had unused fields normalized as described above. No second traveller remained in the Cordon roster.

The other client stayed in the same live Cordon session, moved 4.47 m by scripted repositioning and waited 122.752 seconds after that movement. Its 30 inventory IDs, balance of 7,702 and 85% PM with five rounds remained intact. All four client sessions reported success and acknowledged departure. Both final hosts saved and stopped. [Aggregate result](results/travel.json).

## Limits

The lab runs two maps and two full clients. Several players can cross at once in any direction. Players who left the same map for the same destination move with one pair of saves. The crash scenarios cover the loss of a prepared destination and of a map with players on it, while the coordinator survives and no crossing is under way. Whatever happened after the last save of a lost map is gone. The database is discarded when the driver exits. The two world checkpoints and the SQL decision do not share a transaction. Coordinator failure, the loss of a source during a crossing, and a crash after acceptance need durable reconciliation before unattended use. Database ownership fences the coordinator's writes. The engine trusts local gate commands and still uses xrRazom's client reports. World time, NPCs, persistent loot, journals and the contents of stashes remain separate. Story progress travels with the character. An item is identified only within one record. Account verification is follow-up work.

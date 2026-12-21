# One character between active maps

This is a trusted loopback prototype. Both servers run GAMMA and independent A-Life worlds. One full client leaves Cordon and connects to Garbage using its existing local identity. The in-game path keeps the client process alive through a menu and a world load. A second full client stays on Cordon throughout the automated scenario. Ordinary co-op keeps the party-wide LOAD_LEVEL transition.

## Boundaries for development

| Component | Responsibility |
|---|---|
| [Engine](../../../src/xrGame/xrRazom/player/xrr_peer_db.cpp) | Authorize HELLO before ensure changes the stored identity. Reject rename and replacement character creation. Read one offline v20 record and reserve real local IDs on the game thread. |
| [Lua controller](../modxml_squad_server.script) | Run local commands between simulation ticks. The normal server ignores travel commands. A nonempty command file wakes an idle host. |
| [Client module](../modxml_s3_travel.script) | Intercept the two native exits, ask the source for a route and reconnect from the main menu. The module also works without the test runner. |
| [Host and Crossing](travel.py) | Publish one command at a time, wait for a fresh acknowledgement, transfer a frozen profile and coordinate retirement and activation. No SQL in the frame loop. |
| [PostgreSQL adapter](travel_db.py) and [ownership rules](handoff.sql) | Keep the snapshot, enforce one owner, reserve a slot and decide the result for a ticket. Each new server process has a distinct boot ID. |
| [Driver](../test/run_travel.py) and [client script](../test/travel.lua) | Create the named QA characters, control process lifetime, inject a destination failure and observe both games. Only the initial Cordon session grants test gear. |

The opt-in server flags are `-s3_server -s3_bench -s3_travel`. Only a new Garbage world gets `-s3_garbage` (train hangar). The coordinator starts both processes. Never start a travel save as an ordinary host. Admission on an ordinary host follows the original nickname policy.

## In-game route

Both servers add `-s3_ingame`. Only Cordon gets `-s3_destination 28774`. The client runs with `-s3_ingame -s3_run <fresh hex>`. The manual client adds `-s3_source 28773`. No client reads the server's command directory or receives the profile file.

1. The client handles the local teleport callback for `esc_space_restrictor_to_garbage_1` and `_2`. The bound Use key also requests passage while inside. In this experiment hosts ignore the group fade and level requests. The existing SCRIPT_EVENT carries just a request number in `s3_exit`. The network layer supplies the sender.
2. Cordon pins the connection and waits 1.25 seconds for the avatar to catch up. [TravelAllowed](../../../src/xrGame/xrRazom/net/xrr_net_script.cpp) checks live identity, character state, vehicle and wound status, pose age (at most two seconds), and that the server avatar and last pose are both within the same server-side shape. Movement still uses client reports. This does not detect a forged movement history.
3. Only a valid request produces a private `s3-exit.txt` and a matching status event. The coordinator asks Garbage to `expect` this exact name and LAN ID for up to 60 seconds. Cordon checks the player and shape again on `grant`. It sends the destination port only to this connection. The client accepts a matching `s3_route` response from the host and limits the address to loopback.
4. The client records its launch token and destination port in its own appdata, ends the network session with GOODBYE and runs `disconnect`. The menu consumes the record before calling Connect once. This bridges the Lua state reset. The original process, client directory and LAN identity survive. A different launch ignores the old record.
5. Only confirmed GOODBYE on the granted connection freezes the source profile. [The destination](../../../src/xrGame/xrRazom/net/xrr_net_handshake.cpp) can hold an early HELLO for that identity without allocating a player. The coordinator performs the transfer below. After `open`, the destination repeats normal admission. Timeout and cancellation leave the gate closed. Other connections continue through normal admission.

## Who can play

1. A boot starts with every gate closed, even on a world load. The coordinator seeds two allowed Cordon names for automation or one for manual play. First contact binds each exact name to the LAN ID. That ID is a trusted test identity. It provides no account authentication.
2. The travelling client completes reliable GOODBYE. The host unregisters its proxy, releases the lease and reserves offline gear. Only then can `freeze` succeed. The host saves while any other player remains connected. The coordinator validates the roster and imports it into temporary PostgreSQL. The selected character travels. Moving the last player out writes an empty v20 roster on the source.
3. `prepare_move` reserves capacity and invalidates the old write epoch. The destination reads a single v20 record from a private file and acknowledges `stage` only after reserving its inventory. Neither server admits the traveller at this point. A full destination or explicit staging refusal lets the source reopen. A missing reply leaves access closed.
4. With crash injection, the driver terminates only its own destination process after staging. Once that process is dead it cancels the ticket, reloads the clean destination checkpoint, registers the new boot and retries with the same frozen profile and a new ticket.
5. The successful `finish_move` transaction transfers ownership. The destination takes a checkpoint, the source releases its remaining ID marks and drops and checkpoints the old record. Only then does the destination open its gate. Repeating the SQL decision does not reissue gear. No save files move between clients.

## What crosses

The v20 record carries money, HP, radiation, condition data, gear, ammo, upgrades, quick slots, faction, statistics and script values. The transfer drops the old position, orientation, personal NPC relations, palette and last-seen timestamp. The receiving map supplies the spawn point. The coordinator keeps the binary record order fixed for the duration of this crossing. The item identity in the lab database lasts for this frozen snapshot and any retry. The coordinator rewrites each engine ID as 65536 + record ordinal. The destination uses its own gear allocator for every item. The checker follows each resulting ID through the server log and the saved inventory.

The client checks its marker, money, sorted item sections, health within 0.02 and a worn pistol with five rounds in slot 2. Scripted incoming damage is suppressed during measurement. The server comparison checks individual item fields including stack size, wear, slots, upgrades and ammunition. It accounts for the PM's unused box count and the knife's unused launcher mode. Opaque mod-owned SE bytes are counted separately when changed. They can contain local references and have no cross-world schema yet.

The first crossing exposed a difference before transfer. Lua set the PM to five rounds, but the original host record still held eight. The receiving game restored those eight. A script edit can skip both firing and reloading. The [final peer report](../../../src/xrGame/xrRazom/net/xrr_net_manager.cpp) now sends [magazine changes](../../../src/xrGame/xrRazom/net/xrr_item_intent_send.cpp) on orderly dedicated disconnect before GOODBYE. The existing item mutation path only updates the peer's recorded items. A lost connection can still miss that final message.

## Run

Build with [the server instructions](../README.md) first. Use an unused short ASCII path on the same NTFS volume as the donor. Use a local Docker Desktop context with the cached PostgreSQL 17 image. The temporary database has no network or disk volume. From the fork root run

```powershell
python -B tools/squad_server/provision.py $game E:\S3Travel --role travel --port 28773
python -B -u tools/squad_server/test/run_travel.py E:\S3Travel --port 28773 --ingame
```

Choose one mode per fresh lab. Keep both loopback ports 28773 and 28774 free. The lab uses four isolated directories with shared read-only media. For manual play, pass `--play` to both commands to provision just three directories and preserve normal display and audio settings on the client.

| Mode | Behaviour |
|---|---|
| `--ingame` | Two hidden DX11 clients. Ask from the village, verify refusal, reposition the traveller into an actual exit, then wait for the in-game route. Retain the original process handles and verify the character after admission. The test runner's original connection retries are disabled before departure. |
| `--play` | One visible client. Choose a character and walk to an exit towards Garbage. Use the displayed key if the normal transition does not fire. Exit the game to stop both worlds. No automated kit, movement or character checks. |
| No switch | Cold travel and an extra reconnect. Start a fresh client process for each connection using the same directory. |
| `--crash` | Cold travel with destination termination and retry before SQL acceptance. |

Automated runs produce `sync/result.json`. See each host's `appdata/s3-status.txt` for admissions and saves, and `sync` for private client observations. Never publish raw logs, profiles, or local identifiers.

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

Each lab supports a single trip to Garbage. The crash scenario covers the loss of a prepared destination while the coordinator survives. The database is discarded when the driver exits. The two world checkpoints and the SQL decision do not share a transaction. Coordinator failure, source failure, and a crash after acceptance need durable reconciliation before unattended use. Database ownership fences the coordinator's writes. The engine trusts local gate commands and still uses xrRazom's client reports. World time, NPCs, persistent loot, quests and stashes remain separate. Persistent item identity across later inventory changes and account verification are follow-up work.

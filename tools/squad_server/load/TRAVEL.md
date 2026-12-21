# One character between active maps

This is a trusted loopback prototype. Both servers run GAMMA and independent A-Life worlds. One full client leaves Cordon, connects to Garbage using its existing local identity, leaves again and reconnects. A second full client stays on Cordon throughout. The ordinary party-wide LOAD_LEVEL transition is unchanged.

## Boundaries for development

| Component | Responsibility |
|---|---|
| [Engine](../../../src/xrGame/xrRazom/player/xrr_peer_db.cpp) | Authorize HELLO before ensure changes the stored identity. Reject rename and replacement character creation. Read one offline v20 record and reserve real local IDs on the game thread. |
| [Lua controller](../modxml_squad_server.script) | Run local commands between simulation ticks. The normal server ignores travel commands. A nonempty command file wakes an idle host. |
| [Host and Crossing](travel.py) | Publish one command at a time, wait for a fresh acknowledgement, transfer a frozen profile and coordinate retirement and activation. No SQL in the frame loop. |
| [PostgreSQL adapter](travel_db.py) and [ownership rules](handoff.sql) | Keep the snapshot, enforce one owner, reserve a slot and decide the result for a ticket. Each new server process has a distinct boot ID. |
| [Driver](../test/run_travel.py) and [client script](../test/travel.lua) | Create the named QA characters, control process lifetime, inject a destination failure and observe both games. Only the initial Cordon session grants test gear. |

The opt-in server flags are `-s3_server -s3_bench -s3_travel`. Only a new Garbage world gets `-s3_garbage` (train hangar). The coordinator starts both processes. Never start a travel save as an ordinary host. Admission on an ordinary host follows the original nickname policy.

## Who can play

1. A boot starts with every gate closed, even on a world load. The local coordinator seeds two allowed Cordon names. First contact binds each exact name to the LAN ID. That ID is a trusted test identity. It provides no account authentication.
2. The travelling client completes reliable GOODBYE. The host unregisters its proxy, releases the lease and reserves offline gear. Only then can `freeze` succeed. The host saves while the second player remains connected. The coordinator validates the roster and imports the two QA records into temporary PostgreSQL. Only the first travels.
3. `prepare_move` reserves capacity and invalidates the old write epoch. The destination reads a single v20 record from a private file and acknowledges `stage` only after reserving its inventory. Neither server admits the traveller at this point. A full destination or explicit staging refusal lets the source reopen. A missing reply leaves access closed.
4. With crash injection, the driver terminates only its own destination process after staging. Once that process is dead it cancels the ticket, reloads the clean destination checkpoint, registers the new boot and retries with the same frozen profile and a new ticket.
5. The successful `finish_move` transaction transfers ownership. The destination takes a checkpoint, the source releases its remaining ID marks and drops and checkpoints the old record. Only then does the destination open its gate. Repeating the SQL decision does not reissue gear. The client starts a fresh game process for each connection, using the same client directory. No save files move between clients.

## What crosses

The v20 record carries money, HP, radiation, condition data, gear, ammo, upgrades, quick slots, faction, statistics and script values. The transfer drops the old position, orientation, personal NPC relations, palette and last-seen timestamp. The receiving map supplies the spawn point. The coordinator keeps the binary record order fixed for the duration of this crossing. The item identity in the lab database lasts for this frozen snapshot and any retry. The coordinator rewrites each engine ID as 65536 + record ordinal. The destination uses its own gear allocator for every item. The checker follows each resulting ID through the server log and the saved inventory.

The client checks its marker, money, sorted item sections, health within 0.02 and a worn pistol with five rounds in slot 2. Scripted incoming damage is suppressed during measurement. The server comparison checks individual item fields including stack size, wear, slots, upgrades and ammunition. It accounts for the PM's unused box count and the knife's unused launcher mode. Opaque mod-owned SE bytes are counted separately when changed. They can contain local references and have no cross-world schema yet.

The first crossing exposed a difference before transfer. Lua set the PM to five rounds, but the original host record still held eight. The receiving game restored those eight. A script edit can skip both firing and reloading. The [final peer report](../../../src/xrGame/xrRazom/net/xrr_net_manager.cpp) now sends [magazine changes](../../../src/xrGame/xrRazom/net/xrr_item_intent_send.cpp) on orderly dedicated disconnect before GOODBYE. The existing item mutation path only updates the peer's recorded items. A lost connection can still miss that final message.

## Run

Build with [the server instructions](../README.md) first. Use an unused short ASCII path on the same NTFS volume as the donor. Use a local Docker Desktop context with the cached PostgreSQL 17 image. The temporary database has no network or disk volume. From the fork root run

```powershell
python -B tools/squad_server/provision.py $game E:\S3Travel --role travel --port 28773
python -B -u tools/squad_server/test/run_travel.py E:\S3Travel --port 28773 --crash
```

Omit `--crash` for direct travel. Keep both loopback ports 28773 and 28774 free. The run uses four isolated directories with shared read-only media. See `sync/result.json` for the summary, each host's `appdata/s3-status.txt` for admissions and saves, and `sync` for private client observations. Never publish raw logs, profiles, or local identifiers.

## Observed on 22 December 2026

Local build `3ae6f11`, PostgreSQL 17, two full hidden DX11 clients, two separate hosts and no load clients. The destination was forcibly stopped after its first successful stage and before SQL acceptance. Its new process loaded the empty checkpoint. The first ticket was cancelled and the next was accepted. A repeated acceptance returned `replay-accepted` and an old source cash write was rejected.

| Traveller | Money | HP on client | Items | PM in slot 2 | Rounds |
|---|---:|---:|---:|---:|---:|
| Cordon before exit | 6,301 | 0.78069 | 30 | 91% | 5 |
| Garbage arrival | 6,301 | 0.78093 | 30 | 91% | 5 |
| Garbage reconnect | 6,301 | 0.78117 | 30 | 91% | 5 |

Both destination snapshots matched all 30 item mappings and gameplay fields. The staged record before login matched HP exactly. Small HP changes continued as the game ran. The bolt and PM had changed SE bytes on arrival, only the bolt after reconnect. The PM and knife also had unused fields normalized as described above. No second traveller remained in the Cordon roster.

The other client stayed in the same live Cordon session, moved 4.47 m by scripted repositioning and waited 122.752 seconds after that movement. Its 30 inventory IDs, balance of 7,702 and 85% PM with five rounds remained intact. All four client sessions reported success and acknowledged departure. Both final hosts saved and stopped. [Aggregate result](results/travel.json).

## Limits

This tests a single transfer and the loss of a prepared destination while the coordinator survives. The database is discarded when the driver exits. The two world checkpoints and the SQL decision do not share a transaction. Coordinator failure, source failure, and a crash after acceptance need durable reconciliation before unattended use. Database ownership fences the coordinator's writes. The engine trusts local gate commands and still uses xrRazom's client reports. World time, NPCs, persistent loot, quests and stashes remain separate. A real exit trigger, persistent item identity across later inventory changes and account verification are follow-up work.

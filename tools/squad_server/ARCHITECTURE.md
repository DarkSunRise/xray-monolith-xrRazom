# Server architecture

What each layer owns, how two independent squads fit in, and how to take upstream changes without losing ours.

## Layers

| Layer | Owns | Knows nothing about |
|---|---|---|
| [Engine server module](../../src/xrGame/xrRazom/server/) | Admission, travel gates, pose relay, idle, arrival points | SQL, other maps, exits in GAMMA |
| [Frame loop](../../src/xrEngine/xrr_server_frame.cpp) | Ticks without rendering, pacing, counters | Players |
| [World controller](modxml_squad_server.script) | Boot, save, idle and stop of one map | Travel rules |
| [Travel, host half](s3_travel_host.script) and [client half](modxml_s3_travel.script) | One player's request at an exit and the reconnect | Databases, the other players |
| Squads, [host half](s3_squad_host.script), [client half](modxml_s3_squad.script) and [engine filter](../../src/xrGame/xrRazom/server/xrr_squads.cpp) | Invitations between two players of a map, and who is shown to whom | Databases, other maps |
| [Routes](s3_routes.script) | Exits of the current map, read from GAMMA | Everything else |
| [Host channel](travel/host.py) | Commands and events of one server process | What they mean together |
| [Coordinator](travel/coordinator.py) | Which character may enter which map, and when. Passes squad changes to every map | Record format, SQL |
| [Roster](travel/roster.py) | The v20 record format | Processes |
| [Store](travel/store.py), [schema](travel/schema.sql) | One owner per character, slots, decisions, squad membership | Files, processes |

The split between a map process, the coordinator and the store is sound: adding a map means attaching another `Host`. The tests replace either side with a fake.

Two things have no abstraction yet:

- **World.** Time, surges, story progress and stashes belong to whichever process runs the map. Nothing says which of them the maps should share.
- **Account.** A LAN ID and a nickname stand in for it. That is identification, not authentication.

## Two independent squads

**On different maps** this works today. Each map is its own process with its own A-Life. A crossing names one route, so a squad leaving Cordon does not wait for a squad on Garbage. Saves freeze only the map that writes them.

**A squad that travels together** is several players granted at the same time. Everybody asks at the exit separately. Those who left for the same map move in one `Crossing`. The coordinator waits up to three seconds for squadmates who are still packing, then moves the rest and brings the latecomers in the next one. Strangers do not wait for each other. A full destination returns only the players who did not fit.

**On the same map** two squads share A-Life, enemies and loot. That is the point of a common world. They also share things they should not, because the engine has one host:

| Shared now | Should be |
|---|---|
| Story progress and active tasks of the host actor | Per squad. World facts, such as a dead quest NPC, stay per world. |
| Quest items. A turn-in collects them from everybody on the map | Per squad, together with tasks |
| Chat | A squad channel besides the common one |
| Party-wide level change of ordinary co-op | Already replaced by individual travel under `-s3_ingame` |
| Time and surges, separate on each map | One world clock that every map follows |
| Traders and stashes, separate on each map | Fine as it is. Each map is one process and one owner. |

### How a squad works

A player types `/squad invite NAME` in chat, the other one answers `/squad join`. `/squad` lists the members, `/squad leave` leaves. Up to five players, one squad each, and a squad of one is dissolved.

1. The client sends the request. The server takes the sender's identity from the connection and checks the invitation.
2. The map reports the agreed change to the coordinator, which writes it to `s3.squad_member`.
3. The coordinator sends the full membership to every running map, and to each map that starts later. Every map tells its own players who their squadmates are.

Membership survives a crossing, a disconnect and a map restart. It names accounts, not characters in a world, so members can be on different maps or offline. The coordinator still moves individuals. A squad is a reason to wait for each other, never a unit of ownership, so one disconnected member cannot hold the others.

| Filtered by squad | Where |
|---|---|
| Map marks, including editing and removal | Server. Strangers never receive them. |
| Pings and the followed target | Server |
| Name above the head, position on the map, party panel | Client. The server has to send the pose of everybody nearby, so this is presentation, not protection. |

Marks stay on the map where they were placed, also while their author is elsewhere. They belong to the author, so they leave the squad together. Without `-s3_ingame` nothing is filtered and ordinary co-op behaves as upstream has it.

Next: tasks. They belong to the host actor, and a turn-in does not say whose it is. Until that changes, two squads on one map share story progress and quest items.

## Taking upstream changes

Upstream changes the networking files almost daily. The rules below keep the overlap small.

1. New C++ goes into `xrRazom/server/`. Upstream files get a call from [xrr_server_hooks.h](../../src/xrGame/xrRazom/server/xrr_server_hooks.h), not a body. Sources are listed in our own `.props` files, imported by one line in each project.
2. A fix that helps ordinary co-op belongs upstream as a pull request. Once merged there, it stops being our difference.
3. Merge upstream into the branch. Do not rebase a published branch. Small, frequent merges are cheaper than one large one.
4. Rehearse first. `python tools/squad_server/upstream.py` fetches the branch and merges in memory. It lists conflicts, files changed on both sides, lost hooks or project imports, and changes to the protocol or save version.
5. Run `git config rerere.enabled true` once in this clone, so a conflict resolved once is resolved the same way next time.
6. After the merge: build, `Harness.ps1 -Mode Check`, then one `-Mode Travel -InGame` run. A changed `XRR_PEERS_VERSION` also needs a new parser in `roster.py` before any character travels. The parser rejects versions that it does not know.

Remaining edits inside upstream files are mostly guards in `xrr_peer_db`, `xrr_world_rows`, `xrr_possession` and `xrr_id_space`. They change upstream's own logic at that spot, so moving them out would only hide the dependency. The ID limits and validated roster loading are the best candidates for upstream pull requests.

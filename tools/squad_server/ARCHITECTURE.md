# Server architecture

What each layer owns, how two independent squads fit in, and how to take upstream changes without losing ours.

## Layers

| Layer | Owns | Knows nothing about |
|---|---|---|
| [Engine server module](../../src/xrGame/xrRazom/server/) | Admission, travel gates, pose relay, idle, arrival points | SQL, other maps, exits in GAMMA |
| [Frame loop](../../src/xrEngine/xrr_server_frame.cpp) | Ticks without rendering, pacing, counters | Players |
| [World controller](modxml_squad_server.script) | Boot, save, idle and stop of one map | Travel rules |
| [Travel, host half](s3_travel_host.script) and [client half](modxml_s3_travel.script) | One player's request at an exit and the reconnect | Databases, the other players |
| Quests, [host half](s3_quest_host.script), [client half](modxml_s3_quest.script) and the same engine filter | Whose task it is, and whom a script works for right now | How a task is generated or checked |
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
| Story progress, info portions and tasks that the world itself gives | Per squad. World facts, such as a dead quest NPC, stay per world. |
| One journal behind all squads. A task that one squad has is not offered to another until it is done and its timeout is over | A journal per squad |
| Stash spots that a task reveals | Per squad |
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

### Whose task it is

A task belongs to the player who took it, and that player's squad shares it, like a mark. When the player leaves the squad, the task goes along. When the player is on another map, the squad still has it.

The journal stays with the host actor, because GAMMA's scripts expect it there. We add one fact to it, the owner, saved with the world. While a script accepts, checks or completes a task, the engine knows whose task that is. This *scope* bounds everything the script does:

| Bounded by the scope | Where |
|---|---|
| Items that count for a turn-in, and that it takes | Server |
| Money, items and reputation of the reward, and news | Server |
| The journal entry, its marker and its end | Server. Joining players only get the tasks of their squad. |
| Completing or cancelling | Server. It ignores a request for the task of another squad. |

A task without an owner, such as one the story starts, is for everybody, as before. A follow-up that a task gives belongs to the same player.

The host actor's own pack still counts for every turn-in, as upstream has it. It collects the host's copy of each reward, so over time it can satisfy a delivery that nobody made.

Next: a journal per squad, so that two squads can do the same task at the same time.

## Taking upstream changes

Upstream changes the networking files almost daily. The rules below keep the overlap small.

1. New C++ goes into `xrRazom/server/`. Upstream files get a call from [xrr_server_hooks.h](../../src/xrGame/xrRazom/server/xrr_server_hooks.h), not a body. Sources are listed in our own `.props` files, imported by one line in each project.
2. A fix that helps ordinary co-op belongs upstream as a pull request. Once merged there, it stops being our difference.
3. Merge upstream into the branch. Do not rebase a published branch. Small, frequent merges are cheaper than one large one.
4. Rehearse first. `python tools/squad_server/upstream.py` fetches the branch and merges in memory. It lists conflicts, files changed on both sides, lost hooks or project imports, and changes to the protocol or save version.
5. Run `git config rerere.enabled true` once in this clone, so a conflict resolved once is resolved the same way next time.
6. After the merge: build, `Harness.ps1 -Mode Check`, then one `-Mode Travel -InGame` run. A changed `XRR_PEERS_VERSION` also needs a new parser in `roster.py` before any character travels. The parser rejects versions that it does not know.

Remaining edits inside upstream files are mostly guards in `xrr_peer_db`, `xrr_world_rows`, `xrr_possession` and `xrr_id_space`. They change upstream's own logic at that spot, so moving them out would only hide the dependency. The ID limits and validated roster loading are the best candidates for upstream pull requests.

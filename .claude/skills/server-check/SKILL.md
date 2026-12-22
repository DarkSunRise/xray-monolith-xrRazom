---
name: server-check
description: Check a change of the dedicated server (tools/squad_server, src/xrGame/xrRazom/server) in seconds or minutes instead of a full game run. Use after editing an s3_*.script, modxml_s3_*.script, the server's C++ or the coordinator, when a check fails, when writing a new check or walking a story line of GAMMA.
---

# server-check

Take the cheapest step that can show the mistake. Do not go to the next one before it passes.

| Changed | Command, from `ds` | Takes |
|---|---|---|
| Lua | `python -B tools/squad_server/lua_check.py` | 1 s |
| Python of the coordinator | `python -B -m unittest discover -s travel -t . -p "test_*.py"`, in `tools/squad_server` | seconds |
| C++ | `bash ../build/build.sh`, then the checks | 1–2 min |
| One mechanism | `python -B -u tools/squad_server/test/checks.py NAMES` | 1.5 min to open, then under 2 min each |
| Before a commit | the same without names | about 9 min, two worlds at once |

Run `checks.py` in the background and go on with something else. It opens the worlds with the current
scripts and builds and with new characters, and closes them. `--keep` leaves them open for `live.py`:
`run ROOT -c "print(lab.lua('...'))"` asks a map, `first.lua` a client.
Which check covers what: `tools/squad_server/ONLINE.md#checks`. When you add one, list it there and in
`WORLDS` of `checks.py`.

The worlds take about 12 GiB and 4 cores each. If the owner is playing something, ask first, or use one.

## What a check gets wrong

- **A map without players is paused** and does not answer `lab.lua`. Bring a player there first.
- **A client's `give_task` reaches the server only while a talk window is open.** Use `Walk.talk`
  (`test/walk.py`), and not the dialog's action alone.
- **`db.actor` on the server is the host's own actor.** A script of the server works for a player only
  inside `s3_player_host.within(player, ...)`. Info given outside of it belongs to the whole world.
- **GAMMA rewrites tasks and zones with DLTX.** Read the merged section in the running game, never the
  file. The engine drops spaces: `{+info} fail` becomes `{+info}fail`.
- **GAMMA protects story people from damage** by itself. That a shot did nothing does not show that our
  rule works: call the rule directly.
- **Players die** among mutants, anomalies and enemies, often before the first command on a new map
  is answered. Then `expected a live peer` ends the client, or its trip is denied. `protect(client)`
  works from the first moment on every map, and `Walk` turns it on. `protect(client, False)` ends it.
- `rawset(_G, ...)` as an expression returns all of `_G`. Wrap it in `do ... end`.
- Checks about learning work once per character. `checks.py` makes new ones, `live.py run` does not.

## When it fails

`build/<world>/checks.out` has the answers and the Python trace, `maps/<level>/appdata/logs` and
`peer1`, `peer2` have the games' logs. A client that "exited early" usually died or lost its map: its
last `S3_TRAVEL` line has the health and the place. Decide whether the check or the server is wrong
before changing either, and say which it was.

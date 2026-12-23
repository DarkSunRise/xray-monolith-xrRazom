# Checking saved characters

Stop the QA server after a confirmed checkpoint. Keep the matching `.scop`, `.scoc` and `.xrr_peers` files together in a private backup. A new world can omit the player file until the first character exists.

Run the read-only checker from the repository root with Python 3.10 or later. This example expects a campaign that has saved 32 spawn bots, 16 grid bots and the full observer across one or more sessions.

```powershell
python tools/squad_server/load/check_profiles.py .\backup\s3_world.xrr_peers --bots 32 --grid 16 --observer --unique-items
```

Each flag is optional. The checker requires every number from 01 through the requested count for each bot group. The observer is the `peer1` character from [provision.py](../provision.py). Other saved characters are allowed. Use `--unique-items` to detect the same numerical ID in multiple inventory entries. An offline character can still require ID reassignment when returning to a changed world. A successful check prints aggregate JSON. Errors return a nonzero exit code without printing player data.

The checker walks the v20 records through EOF, including the optional passenger seat trailer. It checks lengths, per-entry limits, character markers and duplicate names using ASCII case folding. It skips opaque Lua values. A valid file alone cannot prove that the matching world loads or that items, quests and money restore correctly. Restart a copy and verify those in game.

## What limits persistence today

[XrrPeerDb](../../../src/xrGame/xrRazom/player/xrr_peer_db.cpp) keeps characters in memory by lowercase nickname. Its **256-character limit** includes offline characters. The dedicated server reserves one slot per accepted player still choosing a character. Disconnecting before creation releases that slot. At capacity, new characters receive the existing session-full message. Returning characters can still join if the server has room for another connection and enough entity IDs.

The engine reads versions 12 through 20. A dedicated host rejects more than 256 saved characters. [World.ps1](../World.ps1) checks the header before startup and refuses an oversized roster or unsupported version. The [Lua controller](../core/modxml_squad_server.script) repeats these checks on load and before confirming a save. The dedicated writer checks the count before opening the player file. On a dedicated host the engine stages the records in memory before adopting the roster. A truncated record, invalid marker, duplicate character or incomplete trailer stops the process with a log message before it can save. The world files are written separately, so a failed checkpoint can still leave mismatched files. Preserve the whole set and restore a verified backup.

Run `luajit tools/squad_server/test/Roster.lua` from the repository root to exercise the controller against missing, oversized, truncated and version-mismatched headers without launching the game. Checking the header alone cannot validate a full file.

One 32-player QA campaign accumulated 33 saved profiles including the observer, with 957 inventory entries in 42,347 bytes. A [world snapshot](../../../src/xrGame/xrRazom/sync/xrr_world_rows.cpp) for a single join in that campaign serialized about 4.95 MB of live A-Life rows and Lua state before compression. Measure this work separately from loading the character file.

## SQLite feasibility test

The running server still uses its existing save files. From the repository root, run the following against two **private, stopped checkpoint copies**. Each directory must have one v20 player file and the matching world pair with the same basename. The probe also accepts a single copy and replays its data in a second transaction.

```powershell
python -B tools/squad_server/load/sqlite_probe.py .\checkpoints\older .\checkpoints\newer
python -B -m unittest discover -s tools/squad_server/load -p "test_*.py"
```

The probe uses Python's built-in SQLite with a temporary file. It stores the versioned header, optional trailer, one opaque record per character per generation and SHA-256 digests of the two external world files. The ordinal only preserves original record order. It has no meaning across checkpoints. The temporary database and journal are removed at the end. Treat temporary storage as private because the records contain player data.

| Archived checkpoint | Characters | Inventory records | Player file |
|---|---:|---:|---:|
| Before retrying admission | 197 | 5,713 | 239,417 bytes |
| After the two distant groups | 201 | 5,829 | 244,226 bytes |
| At the campaign limit | 256 | 7,424 | 310,391 bytes |

During the transition, a child writer exited after 100 of the 201 new rows. Another exited after staging every row and changing the active generation, just before commit. Both times reopening the database recovered only the original 197-character snapshot. A successful commit then preserved both generations byte for byte. The temporary database held 398 rows in 585,728 bytes. All four external file digests matched.

A second test imported 201 and then 256 characters. Interruptions after 128 records and after updating the active generation both rolled back to 201. After commit the database held 457 profile rows in 663,552 bytes. The engine admitted 100 returning players after a restart at the 256-character limit. These runs used the existing file format. See [the boundary and recovery results](results/admission.json).

To reconstruct the last active generation from the probe, pass an unused destination with an existing parent outside the input folders on the active checkpoint's volume.

```powershell
python -B tools/squad_server/load/sqlite_probe.py .\checkpoints\older .\checkpoints\newer --restore-copy .\recovered
python -B tools/squad_server/load/check_profiles.py .\recovered\s3_world.xrr_peers --unique-items
```

The optional export reads the header, ordered character payloads and trailer from SQLite. It copies the matching external world files and compares hashes. The 256-character export matched all three input files byte for byte. The temporary database still disappears at the end. Keep the recovered files private and test in a disposable server profile.

### Game restart after export

Two full GAMMA clients created separate characters in a fresh Cordon campaign with a 100-slot host. One transferred 137 rubles to the other. The balances changed from 6,301 and 7,702 to 6,164 and 7,839. Their pistols had different conditions of 91% and 85%. Both left normally. After stopping the server, the probe exported a fresh copy. All three SHA-256 digests matched. The test copied that triplet back into the isolated instance before the next start.

On rejoining, both characters recovered their individual identity markers, level, balances and pistol conditions. The second stopped checkpoint still contained two profiles and 60 distinct item IDs. Each join completed with a hidden, silent server and no host avatar. This was an offline round trip through the engine's save loader. The SQLite rows were never used as a live server database.

### Native rejection tests

A private server tried eight altered copies of the 256-character roster. The cases covered truncation between complete records, a duplicate name, the missing final byte, a truncated first record, an isolated header, trailing junk, a partial SEAT trailer and an unterminated field. All eight stopped before readiness. Each attempt left the hashes of all three input files unchanged. An intact control restored from SQLite reached readiness, shut down cleanly and preserved 256 profiles and 7,424 distinct inventory IDs.

### Limits

This simulates process interruption. Power loss, a crash while writing the external files and restoring a game directly from SQLite remain untested. File digests can detect a changed copy but cannot certify that the supplied input files belonged to the same in-game moment. The probe never writes to the original files.

## Optional single-host SQLite design

For coordinated ownership across several servers, see the [separate PostgreSQL test](LOCATIONS.md). SQLite here serves the offline checkpoint experiment.

1. Keep pose updates and active character state in RAM. Give each character a stable ID tied to a verified owner. Keep the display name editable.
2. Import copies of supported saves through the engine reader. Validate full records, counts and collisions before committing. Start with one versioned payload per character per checkpoint. Keep offline inventory available for gear ID reservations and quest checks.
3. Use a single writer. Finish and verify a new generation of both world files before committing its character rows and active generation pointer together. Keep the previous complete generation for recovery. Update the launcher and Lua checkpoint checks to use that same generation.
4. Test restart at 256 and 257 cumulative characters, rename, item transfer, reconnect and interrupted writes at each stage. Compare restored inventories, quest state and money before retiring the legacy reader.

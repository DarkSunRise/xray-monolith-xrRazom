# Headless map servers and full QA clients

A map uses `-s3_server`. A QA player uses `-s3_headless` and runs the same actor, Lua scripts, UI updates, inventory, network protocol and simulation as the game. A load generator with no game is counted separately. `-s3_hidden` alone controls window visibility and keeps the normal renderer. The player build without these flags still draws. The [window policy](../../src/xrEngine/HiddenWindow.h) checks complete command-line arguments and also suppresses the engine's fatal dialogs for unattended processes. A fatal error remains in the log and terminates the process.

The [startup policy](../../src/xrGame/xrRazom/server/xrr_headless.h) selects one cumulative stage in the DX11 executable. The default is 6. Use a single `-s3_stage_N` switch for a comparison in a complete installation. `-s3_stock_loading` and `-s3_render_precache` require the original renderer and take precedence over the stage. They also affect older loading optimizations.

| Stage | Work removed at this stage | What stays |
|---|---|---|
| 0 | Reference with a hidden window and D3D11 WARP | Earlier loading and checkpoint optimizations |
| 1 | Texture description tables | CPU model data |
| 2 | Scene rendering, render targets, shaders, postprocessing, level display geometry, occlusion mesh for drawing | AI lights, collision, models, particle definitions, all precache ticks and `game_loaded` |
| 3 | Render window, swap chain, Present, hardware input, Discord thread | Logical viewport, input bindings and an offscreen WARP device |
| 4 | OpenAL playback, mixer, voice playback and capture, sample cache | Source timing, emitters, source-to-NPC occlusion, hearing callbacks, voice relay |
| 5 | UI draw calls, video, loading artwork, font drawing buffers, UI shader cache | Atlas rectangles, text metrics, dialog and inventory logic |
| 6 | D3D device, context, WARP, GPU buffers, sky and weather renderer | CPU vertices, indices, bone faces, transforms, weather state and game loop |

Start with a **complete installation** and the default flags. That combination works for graphical players and for testing changes to mods. It already gives the headless processes the CPU-only path. [Compact installations](#compact-installations) are optional. They mainly help with disk space and I/O across a slow filesystem. Keep an unmodified donor. For comparison, see [all six switches on one build](#six-stages-on-one-executable), [memory on a 33-map trip](#measuring-model-retention), [gameplay checks](#full-game-regressions) and [Linux under Wine](#linux-smoke-test).

### Results at a glance

The [development runs](#development-runs) used the same route as the work progressed. On the full installation the server on Cordon went from 2,210 to 1,166 MiB of private commit. The client's private commit went from 2,162 to 1,056 MiB. Resident working sets went from 1,650 to 1,250 MiB and from 1,580 to 1,142 MiB respectively. First map start went from 14.20 to 10.07 s and first client answer from 14.79 to 10.28 s. The complete cold transfer to Bar went from 23.87 to 20.20 s. Wall times depend on the machine and other activity.

The [cost of reloading models](#how-much-do-model-reloads-cost) was clearest when the same client went back and forth between two open maps. Across 31 warm moves it averaged an additional 268 ms per move. The [full suite](#do-model-reloads-slow-down-the-suite) took 9m 24s with retention and 9m 32s with release in the median. On [33 distinct maps](#repeating-the-route-on-the-final-executable), releasing unused data saved a median of 224 MiB of client private memory in paired visits. The default keeps this saving.

## Windows measurements

Use a prepared loopback QA world with Cordon as entry, Bar as a cold destination and a full QA client. These commands start at the workspace root. Use Python 3.12 or newer for the provisioning and packing scripts, which check directory junctions. Close both other QA worlds and the crowd runner first. Each trial **erases the QA characters and restores pristine checkpoints**. Keep the output under `build`. Game logs contain private information.

```powershell
$tools = "ds/tools/squad_server"
$lab = "build/lab-crowd"
$series = "build/headless-lab/control"
python -B -u "$tools/test/headless_profile.py" $lab --series $series --repeats 3 --modules --capture-stderr
python -B "$tools/load/headless_results.py" $series stage0 stage1 stage2 stage3 stage4 stage5 stage6 --out "$series/numbers.json"
```

For one run use `--stage 6` in place of `--series`. Omit the mode to check the default. `--quick` ends on Cordon. `--laps 8` keeps one client for eight round trips and writes memory and timing for each visit to `sync/visits.json`. The next run clears `sync`.

* The driver observes the coordinator's `starting` and `running` lines using a monotonic clock and 100 ms polling. A cold destination means its process is stopped. The OS file cache stays warm.
* The first client interval includes launching the game and waiting for the first QA answer on Cordon. The Bar client interval starts when travel is approved and ends in `Live`. The separate request-to-answer interval includes waiting for the cold server, transfer and the QA reply. Returning to Cordon reuses its running process.
* Each player receives a pistol and a persistent marker. The driver checks the same inventory count, rounds, cash, condition and health on arrival, requires clean leaves and collects the engine log after exit.
* After five seconds on the map with the client active, take the median of five Windows process samples spaced 200 ms apart. `private_mib` measures private commit, `working_mib` resident working set including shared pages, and `peak_working_mib` the process high-water mark to date. The same client visits both maps, so its peak can include Cordon while on Bar.
* The summary checks the selected mode in the client and both server logs. `--modules` counts optional graphics, DirectInput, audio and service DLLs after the memory samples. It examines the processes started by the benchmark and only records counts. A zero count is an observation at sample time. The engine markers and counters cover the startup path and render work. Only the listed numeric fields enter the report. Runs alternate forward and reverse order within a series. Treat small time differences as noise.

With `--capture-stderr`, the test sends solver diagnostics from loopback map processes to the private coordinator output and collects the client's stderr separately. Each report counts `ODE Message 3: LCP internal error` occurrences. The switch leaves the normal server launch unchanged.

### Six stages on one executable

Use the [control series](load/results/headless.json) to compare the switches directly. These are medians from 21 fresh trips, three per mode, on the full installation in three sweeps (forward, reverse, forward). Each process column gives **private MiB / working set MiB / seconds**. The Cordon client time covers startup and first answer. The Bar client time covers approval to Live. The last columns measure the entire transfer in seconds. Some of the later optimizations only apply in NullRenderer, so the final step in this comparison includes them. See the [earlier measurements](load/results/headless-steps.json) to separate their contributions.

| Stage | Cordon server | Cordon client | Bar server | Bar client | To Bar, end to end | Back to Cordon, end to end |
|---|---:|---:|---:|---:|---:|---:|
| 0 · WARP reference | 2214 / 1653 / 15.62 | 2159 / 1565 / 15.55 | 2120 / 1555 / 15.23 | 2142 / 1536 / 9.41 | 25.55 | 9.58 |
| 1 · Texture descriptions | 2197 / 1637 / 14.92 | 2152 / 1555 / 15.30 | 2111 / 1548 / 15.02 | 2136 / 1531 / 9.28 | 25.14 | 9.75 |
| 2 · Scene and effects | 1861 / 1566 / 14.11 | 1793 / 1471 / 14.30 | 1783 / 1484 / 14.52 | 1797 / 1457 / 9.37 | 24.73 | 9.23 |
| 3 · Window and output | 1845 / 1544 / 14.01 | 1776 / 1455 / 14.29 | 1766 / 1462 / 14.42 | 1765 / 1428 / 9.73 | 25.09 | 8.40 |
| 4 · Mixer | 1815 / 1511 / 14.01 | 1744 / 1404 / 14.04 | 1734 / 1426 / 14.22 | 1746 / 1395 / 9.23 | 24.77 | 9.21 |
| 5 · UI drawing | 1815 / 1513 / 13.80 | 1743 / 1420 / 14.04 | 1734 / 1425 / 14.11 | 1738 / 1403 / 9.79 | 24.94 | 8.56 |
| 6 · NullRenderer | 1167 / 1252 / 11.59 | 1051 / 1137 / 12.04 | 1097 / 1168 / 12.30 | 1010 / 1087 / 9.31 | 22.40 | 8.15 |

On Cordon the default reduced private commit by 47.3% on the map and 51.3% on the client. Working sets fell by 24.3% and 27.3%. Elapsed time for startup and first answer fell by 25.8% and 22.6%. The end-to-end cold trip to Bar took 12.3% less time. There the approval-to-Live part alone changed by only 0.10 s. In all three default trials the sampled optional DLL counts were zero for all three processes. The working set and private commit are different measures. They overlap and cannot be added.

The [ODE counts](load/results/headless-ode.json) are per trial for the two map processes combined and the client. A warning does not invalidate a timing by itself. Each trial also checks both map logs and the player's log, inventory, confirmed leaves and the selected mode. A slower machine or more concurrent activity changes absolute times.

### Development runs

Each row gives the median of three fresh trips per build. A process column contains **private MiB / working set MiB / seconds**. The Cordon client time includes startup. The Bar client time covers approval to Live. The last two columns cover the whole trip in seconds. `Working set` includes shared pages. A process launched from the same binary may have a different resident memory total on another OS.

| Stage | Cordon server | Cordon client | Bar server | Bar client | To Bar, end to end | Back to Cordon, end to end |
|---|---:|---:|---:|---:|---:|---:|
| 0 · WARP reference | 2210 / 1650 / 14.20 | 2162 / 1580 / 14.79 | 2120 / 1557 / 14.00 | 2143 / 1552 / 9.03 | 23.87 | 9.04 |
| 1 · Texture descriptions | 2197 / 1637 / 13.90 | 2151 / 1553 / 14.04 | 2105 / 1543 / 13.60 | 2132 / 1527 / 8.82 | 23.09 | 9.15 |
| 2 · Scene and effects | 1857 / 1565 / 12.89 | 1797 / 1469 / 13.04 | 1780 / 1482 / 13.10 | 1789 / 1451 / 9.08 | 22.91 | 8.90 |
| 3 · Window and output | 1844 / 1544 / 12.79 | 1779 / 1449 / 13.44 | 1765 / 1463 / 13.50 | 1766 / 1424 / 8.94 | 22.99 | 8.83 |
| 4 · Mixer | 1820 / 1520 / 12.49 | 1749 / 1415 / 12.79 | 1738 / 1432 / 12.60 | 1751 / 1406 / 9.32 | 22.92 | 8.88 |
| 5 · UI drawing | 1816 / 1516 / 12.49 | 1745 / 1411 / 12.79 | 1735 / 1430 / 12.69 | 1740 / 1396 / 8.97 | 22.45 | 8.63 |
| 6 · NullRenderer | 1791 / 1491 / 12.49 | 1724 / 1390 / 12.54 | 1713 / 1408 / 12.49 | 1715 / 1371 / 9.37 | 22.90 | 8.31 |
| Deferred DLL imports | 1788 / 1483 / 12.29 | 1717 / 1395 / 13.04 | 1708 / 1402 / 12.70 | 1704 / 1371 / 9.20 | 22.79 | 8.87 |
| Skip unused Streamline preset | 1787 / 1481 / 12.19 | 1715 / 1393 / 12.79 | 1709 / 1401 / 12.39 | 1707 / 1375 / 8.88 | 22.44 | 7.87 |
| Skip presence updates | 1786 / 1480 / 12.19 | 1719 / 1389 / 12.79 | 1705 / 1397 / 12.49 | 1704 / 1367 / 9.44 | 22.73 | 7.94 |
| Compact installation | 1777 / 1474 / 12.19 | 1710 / 1372 / 12.54 | 1699 / 1390 / 12.19 | 1697 / 1358 / 9.35 | 22.33 | 7.93 |
| Particle files | 1762 / 1458 / 11.78 | 1684 / 1361 / 12.29 | 1672 / 1364 / 12.09 | 1672 / 1340 / 8.93 | 21.97 | 8.42 |
| Compact bone vertices | 1723 / 1418 / 11.48 | 1657 / 1336 / 12.03 | 1639 / 1332 / 11.69 | 1611 / 1279 / 8.91 | 21.39 | 7.82 |
| XML includes | 1728 / 1423 / 11.08 | 1654 / 1333 / 11.03 | 1634 / 1326 / 11.28 | 1613 / 1279 / 8.85 | 21.01 | 8.35 |
| Skinning workers | 1711 / 1405 / 10.88 | 1641 / 1318 / 11.05 | 1620 / 1314 / 11.28 | 1600 / 1268 / 9.16 | 21.30 | 8.46 |
| Deferred sound info | 1713 / 1409 / 10.27 | 1642 / 1321 / 10.53 | 1626 / 1317 / 10.58 | 1604 / 1271 / 9.13 | 20.60 | 7.87 |
| Compact, loose | 1701 / 1398 / 10.38 | 1634 / 1313 / 10.54 | 1614 / 1307 / 10.38 | 1592 / 1259 / 9.12 | 20.61 | 8.59 |
| Compact, packed | 1704 / 1399 / 10.07 | 1636 / 1314 / 10.28 | 1610 / 1302 / 10.17 | 1592 / 1261 / 9.11 | 20.08 | 8.33 |
| Windowless input and menu | 1711 / 1406 / 10.28 | 1638 / 1317 / 10.53 | 1618 / 1312 / 10.58 | 1596 / 1262 / 9.11 | 20.64 | 7.79 |
| LuaJIT pages on demand | 1368 / 1411 / 10.38 | 1247 / 1292 / 10.78 | 1285 / 1316 / 10.68 | 1211 / 1245 / 8.72 | 20.32 | 8.42 |
| Return empty heap pages after travel | 1366 / 1409 / 10.38 | 1247 / 1293 / 10.79 | 1281 / 1313 / 10.58 | 1207 / 1241 / 8.78 | 20.25 | 8.35 |
| Close Lua readers, file lists and HUD animators | 1366 / 1410 / 10.38 | 1255 / 1299 / 10.78 | 1278 / 1310 / 10.48 | 1208 / 1243 / 8.71 | 20.15 | 8.91 |
| Shadow views, editor data and spawn packets | 1324 / 1368 / 10.37 | 1208 / 1254 / 10.79 | 1246 / 1278 / 10.68 | 1178 / 1213 / 9.02 | 20.48 | 8.46 |
| Retire pending child effects | 1318 / 1361 / 10.37 | 1201 / 1247 / 10.55 | 1244 / 1276 / 10.68 | 1174 / 1209 / 8.76 | 20.41 | 8.43 |
| Support CPU archives, full installation | 1324 / 1367 / 10.38 | 1212 / 1259 / 10.78 | 1243 / 1275 / 10.58 | 1182 / 1217 / 9.12 | 20.86 | 8.25 |
| Defer menu error dialogs | 1318 / 1362 / 10.17 | 1208 / 1255 / 10.53 | 1249 / 1280 / 10.48 | 1178 / 1212 / 9.23 | 20.53 | 8.53 |
| OMF control, eager | 1325 / 1368 / 10.38 | 1213 / 1257 / 10.28 | 1245 / 1278 / 10.48 | 1178 / 1213 / 8.67 | 20.08 | 8.36 |
| OMF tracks on demand | 1169 / 1252 / 10.17 | 1056 / 1143 / 10.53 | 1098 / 1168 / 10.17 | 1024 / 1101 / 9.16 | 20.14 | 8.35 |
| Drawing detail levels in memory | 1172 / 1256 / 10.47 | 1057 / 1143 / 10.53 | 1095 / 1166 / 10.38 | 1021 / 1096 / 9.03 | 20.30 | 8.28 |
| Collision triangles only | 1168 / 1252 / 10.28 | 1054 / 1137 / 10.53 | 1095 / 1165 / 10.38 | 1026 / 1102 / 8.68 | 19.99 | 8.32 |
| Release mapped file handles | 1169 / 1254 / 10.28 | 1057 / 1143 / 10.53 | 1100 / 1171 / 10.48 | 1028 / 1103 / 9.16 | 20.40 | 7.83 |
| OPCODE control, original builder | 1169 / 1252 / 10.38 | 1056 / 1140 / 10.53 | 1098 / 1169 / 10.38 | 1023 / 1099 / 8.71 | 20.03 | 8.22 |
| Build level collision tree directly | 1165 / 1250 / 10.07 | 1053 / 1139 / 10.28 | 1094 / 1166 / 10.28 | 1025 / 1101 / 9.03 | 20.11 | 7.55 |
| Retain idle models and zero-reference blocks | 1167 / 1251 / 9.97 | 1050 / 1136 / 10.28 | 1100 / 1171 / 10.18 | 1021 / 1098 / 8.95 | 20.13 | 7.84 |
| Release idle model bases | 1169 / 1252 / 10.17 | 1060 / 1147 / 10.28 | 1097 / 1168 / 10.18 | 1028 / 1105 / 8.90 | 20.05 | 7.53 |
| Sweep zero-reference blocks on unload | 1166 / 1250 / 10.07 | 1056 / 1142 / 10.28 | 1090 / 1161 / 10.28 | 1006 / 1083 / 8.98 | 20.20 | 7.44 |

[Development samples](load/results/headless-steps.json) include all three observations per row. The additional rows follow `extra_1`, `extra_2` and so on in order. Compact rows are separate installations of the preceding full build. Further engine changes were measured on the full installation again. Every cold run starts a new server and one real client. The driver checks counts of items and rounds plus the marker, cash, wear and health, with damage disabled for the measured route.

At the first NullRenderer step, Cordon's server used 419 MiB less private memory and the client used 438 MiB less than the WARP reference. Most of the gain came from removing scene targets. The CPU and allocation changes through the child-effect fix brought those differences to 892 MiB and 961 MiB. The corresponding reductions in working set were 289 and 333 MiB. Client startup and returning to Cordon improved. Crossing to a cold Bar still took about nine seconds **after** admission. Most of that trip's improvement came from starting the destination sooner.

For every stage 6 process the log checker requires an active simulation, zero render submissions, a hidden or absent window, no WARP marker, no OpenAL enumeration, a hearing event and zero render resource counters including textures, targets, vertex and pixel shaders. The Windows process snapshots on the last route showed no main window handle and no D3D, DXGI, DirectInput, OpenAL, Streamline, Steam, Discord or ICU DLLs.

### Drawing client control

```powershell
python -B -u "$tools/test/headless_profile.py" $lab --gpu --modules --eager-dialogs --capture-stderr
```

One [separate run](load/results/headless-drawing.json) used a hidden graphical client and NullRenderer servers on the complete installation. The player loaded D3D11, DXGI and DirectInput. The check counted 15 graphics modules and 52 textures on the client. Neither map loaded the optional libraries, and both reported zero textures and render submissions. The full route completed, including the inventory checks. This covers the renderer startup and travel code. It does not evaluate image quality, sound from physical speakers or a human-operated visible window.

A [repeat with the collision and model unload changes](load/results/headless-drawing-final.json) confirmed the same graphics module and texture counts, both transfers, and zero graphics modules on the maps. The drawing client first answered in 26.10 s. It used 2,266 MiB of working set and reported 13,713 MiB of private commit. Private commit in a process with a GPU driver is neither a physical RAM measurement nor a VRAM measurement. These drawing results are separate from the headless series.

## Work after removing the device

* [Loose particle definitions](../../src/xrGame/xrRazom/server/xrr_particle_files.h) are indexed at startup and parsed on first use. Effects that play still process their actual actions, children, duration and collision callbacks. On the first three round trips Cordon opened a median of 77 files, Bar 60 and the client 86 out of 2,712 each. `--eager-particles` selects the original loading order.
* [CPU skin data](../../src/xrGame/xrRazom/server/xrr_hit_mesh.h) retain each position, bone ID and weight in OGF precision. Drop the normal, tangent, bitangent and UV fields used for drawing. Picking and IK still call the original game functions. `--verify-vertices` compared the reconstructed values against the source for 3,352,299 vertices in one Cordon → Bar → Cordon run. Input bytes across all three processes were 210,707,818 and the compact representation took 63,206,662. These are cumulative data processed, including models reloaded later in the trip. The Windows table measures actual process memory. `--full-vertices` keeps the old layout.
* [XML expansion](../../src/xrGame/xrRazom/server/xrr_xml_includes.h) reuses the expanded bytes of repeated gameplay includes within a document. It preserves order, wildcard enumeration, mod callbacks and the original XML reader. The temporary cache is gone before a callback runs. `--verify-xml` compared every expanded document with a second pass through the original include logic. Each of the two maps and the client verified 24 documents totalling 13,520,991 bytes, with 5,984 reused fragments. `--repeat-xml` disables reuse.
* The render-only thread pool for four-weight vertex skinning stays uninitialized. The synchronous CPU functions remain available. On a 24-logical-CPU machine a live Cordon stack sample went from 23 `ttapiThreadProc` workers to zero. The normal task scheduler handles physics and game updates. The frame still updates the camera and HUD transforms used by scripts, and calls the particle worker for active effects.
* [Sound metadata](../../src/xrGame/xrRazom/server/xrr_delayed_sounds.h) for global effects are resolved on the first request for duration, AI type or playback. Sources bound to a level, explicit prefetch and the normal renderer retain eager loading. `--check-sounds` checks the GAMMA lengths on both roles, attaches a tail and starts and stops an emitter. On Cordon both `--eager-sounds` and the default returned 1,187 ms and 756 ms for two sources, 1,943 ms combined and 988 ms for a third effect. By the end of the first precache, eager reads totalled 4,188 for the map and 1,426 for the client. The default read 39 and 31 respectively on the same build.
* The `-s3_profile` log reports cumulative microseconds in model and sound loads at each precache completion. Calls on different threads may overlap. The totals do not represent additional wall time. Use separate verification runs for the byte comparisons, which perform extra work.
* [Windowless frame pacing](../../src/xrEngine/xrr_server_frame.cpp) waits on the existing high-resolution timer during menu and transition frames. It avoids probing the monitor or spinning for a display refresh. Precache still runs uncapped. The physical mouse and cursor sprite are absent. Explicit UI cursor coordinates and scripted key actions remain available.
* The 18 main-menu error dialogs, including patch, download, connection and session errors, are prepared as a group when first needed by NullRenderer. Translations and key substitutions still run at menu initialization. The ordinary client keeps its usual dialogs. For a comparison, `--eager-dialogs` forces the original order in NullRenderer. The three full-installation runs before and after the change measured median main-menu initialization of 1.247 → 1.164 s on Cordon, 1.388 → 1.248 s at Bar and 1.372 → 1.255 s on the client.

In the three runs with indexed animations the [menu measurements](load/results/headless-menu.json) placed translation initialization at a median of 950 ms on Cordon, 1,003 ms at Bar and 1,036 ms on the client. The menu totals, including translations and icon metadata, were 1,164, 1,233 and 1,261 ms. [The XML callback](../../src/xrGame/ScriptXMLInit.cpp) lets the mods change the text. [The translation table](../../src/xrGame/string_table.cpp) also handles key bindings, language fallback and peer-localized notifications.

### Skeletal animation tracks

The first-person HUD loads large motion libraries even in a map process. The initial allocation sample attributed about 104 MiB on the server and 101 MiB on the client to loading the player's hand animations. Scripts and weapon logic still use bone transforms, durations and events. The [motion index](../../src/xrGame/xrRazom/server/xrr_motion_files.h) reads names, frame counts, marks and bone mappings immediately. It decodes the original keys for an entire clip on the first pose request. Concurrent requests share one immutable array. [Each skeleton](../../src/xrGame/xrRazom/server/xrr_motion_slot.h) maps its bone names to the file order.

This optimization applies to uncompressed, memory-mapped external OMF files of at least 64 KiB. Embedded tracks, compressed data, small files and other renderers use the original loader. The mapping remains alive with its motion library. The OS can share file-backed pages. They count toward the working set when resident. Keep the donor immutable while the game runs.

```powershell
python -B -u "$tools/test/headless_profile.py" $lab --modules --verify-motions --check-sounds --check-files
python -B -u "$tools/test/headless_profile.py" $lab --modules --eager-motions
python -B -u "$tools/test/headless_profile.py" $lab --modules
```

On the [verification route](load/results/headless-motions.json), both loaders agreed on 432,566 bone tracks on Cordon, 421,054 at Bar and 436,697 on the client. The check compares all flags, duration, rotation keys, translation keys, origin and scale. The three timed runs omit that extra work. At the end of precache Cordon had decoded 37–38 of 9,904 clips and Bar 41–43 of 9,630. The full client reported 112–123 out of 9,949 by the last precache. These counters accumulate across all libraries loaded in that process. Later activity can need more clips.

For a same-build control, on Cordon the default reduced median private commit by 156 MiB for the server and 157 MiB for the client compared with `--eager-motions`. The respective working sets decreased by 116 and 114 MiB. The server launched 0.21 s sooner and the first client answer came 0.25 s later. These small timing differences give no clear speed advantage.

### Mapped file handles

The [simulation reader](../../src/xrGame/xrRazom/server/xrr_mapped_readers.h) lets the system keep a successful read-only view alive until `UnmapViewOfFile` and closes the original file and mapping handles immediately. Writable files and archive mappings shared between readers keep their existing ownership. This mainly helps complete installations with many loose motion files.

A paused Cordon process in a full installation had 371 separate mapped OMF files. Before the change the Windows handle sample contained 454 files and 445 sections. In a separate check after the change the process had 82 files and 73 sections. Other handle types and the running state can vary. The [first visit in the full route](load/results/headless-worlds.json) had 1,141 total handles on Cordon and 1,121 on the client. The medians for three later trips were 391 and 387. Those numbers were sampled after joining. The private memory and load times were close to the previous measurements. The [data checks](load/results/headless-readers.json) matched 1,288,349 motion tracks and 357,591 collision triangles in a separate trip.

### Progressive skeleton meshes

The renderer normally chooses a slide window for the current distance. [Bone queries](../../src/Layers/xrRender/FSkinned.cpp) consistently select window zero, the most detailed one, when collecting faces, testing hits and enumerating bone vertices. [The simulation loader](../../src/xrGame/xrRazom/server/xrr_hit_faces.h) keeps only those triangles, in their original order. It reads the window's offset in **indices**, copies the range and sets its own offset to zero. Triangle IDs relative to that range remain valid. Static skeleton geometry keeps the entire index buffer.

Use the full installation for the comparison. The verification pass builds the original buffer as well and compares each triangle with its original bytes.

```powershell
python -B -u "$tools/test/headless_profile.py" $lab --modules --verify-lods --verify-vertices
python -B -u "$tools/test/headless_profile.py" $lab --modules --full-lods
python -B -u "$tools/test/headless_profile.py" $lab --modules
```

The CPU-media packer also removes the other windows from recognized progressive models. Use `--keep-lods` on **both** packing passes to reproduce the earlier archive sizes. A runtime switch cannot restore discarded bytes. The packaging tests cover nonzero offsets, nested files, unknown layouts, compressed entries, duplicates, malformed tables and second-pass stability. The original game files stay untouched.

The [triangle comparison](load/results/headless-faces.json) on the original installation checked 89,386 faces on Cordon, 101,595 at Bar and 152,730 on the client. The corresponding index buffers shrank by 2.56, 3.03 and 4.44 MiB of cumulative input respectively. These are bytes skipped during loading. Duplicate models can share their index buffer in memory.

An independent check compared both generations of the CPU-media archives. It walked every entry in order, compared all unchanged sections of each rewritten model and required the retained window to contain the original triangle bytes. In 880 mod models it checked 7,687,857 triangles, in 882 stock and nested models a further 4,436,022. The model payloads were smaller by 291,886,838 and 175,080,208 bytes. There were 25 remaining nonzero windows in the mod archives under parents with extra trailing data. Their ambiguous layout left those whole files on the fallback path.

The corresponding three-run medians for the shared blocks in the engine were 48.35 → 46.56 MiB on Cordon and 51.53 → 48.67 MiB at Bar. At each of the client's three precache completions they were 30.41 → 28.62, 48.51 → 45.38 and 68.09 → 62.80 MiB. The changes to process totals are small compared with the variation between runs.

### Static collision tree

The full map file supplies a table of vertices and triangles. The engine remaps the materials on the game thread. The standard OPCODE builder then copies all face indices, constructs a hierarchy with one leaf for each triangle and converts that hierarchy to the smaller tree used by ray, box and contact queries. It briefly holds both trees. This matters when several maps start at once and when a client enters a large outdoor area.

In stage 6 [the level builder](../../src/xrGame/xrRazom/server/xrr_level_tree.h) builds the final OPCODE layout in its background task. The node array doubles as a workspace for centroids and face IDs, with one extra slot. Each subtree of `k` triangles needs `k - 1` nodes. Assigning the output ranges up front makes it safe to finish the negative branch first, followed by the positive branch and then the parent. The stored order of the branches, the split rule, bounding boxes and triangle IDs stay the same. OPCODE still handles every query. A very deep tree falls back to the original builder. Other collision models and drawing clients keep the original builder.

Use `--stock-cform` for the intermediate tree. A separate `--verify-cform` run builds both trees and compares the bytes of every box, child offsets and encoded leaf IDs. This doubles the work and adds a copy of the input. Its process times and memory are excluded from the performance comparison. Recheck all maps after changing compiler floating-point settings or importing OPCODE updates.

```powershell
python -B -u "$tools/test/headless_profile.py" $lab --modules --stock-cform
python -B -u "$tools/test/headless_profile.py" $lab --modules --verify-cform
python -B -u "$tools/test/headless_profile.py" build/lab-full --all-maps --verify-cform --capture-stderr --archive build/headless-lab/trees33
```

These [paired measurements](load/results/headless-cform.json) are medians of three trips per setting on a full installation. The time column measures the worker building the tree. Peak memory is the process high-water mark by the time of the sample, including earlier levels in that client.

| Level | Builder | Nodes | Map build, s | Map peak MiB | Client build, s | Client peak MiB |
|---|---|---:|---:|---:|---:|---:|
| Cordon | Original | 2949352 | 1.220 | 1428 | 1.218 | 1430 |
| Cordon | Direct | 2949352 | 0.471 | 1251 | 0.472 | 1139 |
| Bar | Original | 1951949 | 0.813 | 1197 | 0.806 | 1430 |
| Bar | Direct | 1951949 | 0.314 | 1169 | 0.310 | 1160 |

The first Cordon server was ready in 10.07 s instead of 10.38 s. The first client answered in 10.28 s instead of 10.53 s. The worker runs concurrently with other startup tasks. The Bar request took 20.11 s instead of 20.03 s and the return to Cordon took 7.55 s instead of 8.22 s. These three samples show lower peaks and faster construction. They do not establish a speedup for every transfer.

The [full comparison](load/results/headless-trees.json) visited all 33 maps in one client. Each side checked 67,533,807 nodes over 67,533,840 triangles against a separately built reference, with no mismatch. The largest tree was `k02_trucks_cemetery` with 8,810,877 nodes.

### Unused models between maps

During a normal disconnect, the model pool discards idle instances but keeps base models ready for reuse. Every new location can add more bases. The standard full-clear setting frees a base when its last instance leaves. Its shared vertex and index data can remain in the engine's deduplication table with zero references because `Memory.mem_compact` only sweeps that table in debug memory builds.

[The stage 6 policy](../../src/xrGame/xrRazom/server/xrr_model_unload.h) waits for level unload to discard idle instances and bases together. It then frees shared blocks that have no references. The lookup and the first reference now occur under the same lock as the sweep. A loading thread can no longer get a shared pointer and lose it to the sweep before incrementing its counter. A retained instance keeps its data alive. The sweep leaves interned strings and indexed animation libraries alone. No settings are written to the player's profile.

Use `--keep-models` to restore the previous policy, or `--keep-shared` to release the bases and observe the unused blocks without freeing them. Both affect only the additional headless policy. A user who enabled the game's own unloading options still gets those options.

The [standalone test](test/shared_blocks.cpp) links the release `xrCore.lib` with small substitutes for unrelated application callbacks. It checks reassignment, a repeated lookup of the same block, distinct contents with identical CRC and size, and the final release. Four worker threads then create and compare 100,000 pairs while the main thread sweeps the same container. Five runs passed with 11,531 to 19,031 concurrent sweeps each. This is a stress test of the store, independent of the game journeys.

After building DX11-AVX, run in a Visual Studio x64 developer PowerShell at the workspace root.

```powershell
$root = (Get-Location).Path
$out = New-Item -ItemType Directory "$root/build/headless-lab/shared-check"
Push-Location $out
try {
    $core = "$root/ds/src/xrCore"
    $libs = "$root/ds/_build/_game/bin_dbg/x64/Release-AVX"
    & cl.exe /nologo /O2 /MD /std:c++17 /arch:AVX /Zc:__cplusplus /DPURE_ALLOC `
        /DWIN32 /DNDEBUG /D_WINDOWS /D_USRDLL /DXRCORE_EXPORTS /D_SECURE_SCL=0 /D_SILENCE_STDEXT_HASH_DEPRECATION_WARNINGS /D_MBCS `
        /I $core /I "$root/ds/src/3rd party" /I "$root/ds/src" `
        /I "$root/ds/src/3rd party/optick-git/src" /I "$root/ds/sdk/include" `
        "$root/ds/tools/squad_server/test/shared_blocks.cpp" "$libs/xrCore.lib" /Fe:shared.exe `
        /link /LTCG /OPT:REF /LIBPATH:"$libs" optick.lib `
        winmm.lib user32.lib advapi32.lib gdi32.lib ole32.lib comdlg32.lib
    if ($LASTEXITCODE) {throw "compile failed"}
    .\shared.exe
    if ($LASTEXITCODE) {throw "shared block check failed"}
} finally {
    Pop-Location
}
```

The [three short comparisons](load/results/headless-unload.json) used the same executable and full installation, with three trips per setting. The table counts the client's shared blocks on returning to Cordon. Model loads and loading time are cumulative across the trip. The isolated verification trip is included in the data separately.

| Unload policy | Shared blocks MiB | Of which unreferenced MiB | Model loads / seconds | Request to Bar, s | Return to Cordon, s |
|---|---:|---:|---:|---:|---:|
| Retain idle bases | 62.82 | 0.001 | 488 / 0.507 | 20.13 | 7.84 |
| Release idle bases only | 64.14 | 28.564 | 758 / 0.620 | 20.05 | 7.53 |
| Release bases and sweep the shared store | 35.52 | <0.001 | 758 / 0.613 | 20.20 | 7.44 |

The sweep took 1.30–3.96 ms in the six measured transitions. Releasing models increases the number of reloads. The small differences in complete trip times are within the variation of these runs. [The full-world measurements](#measuring-model-retention) cover a longer sequence of distinct levels. The QA driver checks for one sweep between each pair of loads, omitting the final quit. A separate run also checked 1,288,349 animation tracks, 451,775 progressive collision triangles and 12,751,954 static collision nodes across the two servers and the client.

### Remaining allocation costs

An allocation sample on Cordon still showed costs for the six extra views of every point-light shadow, particle editor descriptions, and packets that the network queue had already processed. The sample used a separate diagnostic build. Its memory and speed are excluded from the tables.

* The spatial database still gets each real light for AI. The shadow views and render-only light registry stay empty. The simulation also keeps the compiled particle stream. After compilation it releases the editor property maps. In the last three trials Cordon released a median of 13,206 action descriptions and the full client released 13,242. Import and export of particle files are disabled in NullRenderer so incomplete source data cannot be written back.
* The game returns stopped child effects to the deferred model queue even if the group disappears before their scheduled cleanup. In those trials that happened to 17–18 children on Cordon, 22–34 at Bar and 66–75 on the client per trip. The particle clock, child triggers and collision callbacks stay active.
* Once the initial spawn is processed, [the network queue](../../src/xrGame/xrRazom/server/xrr_spawn_packets.h) keeps 32 idle packets. It never removes unread packets. The three Cordon trials released 1,076 server packets (16.82 MiB) and 1,000 client packets (15.64 MiB) each. The Bar server released 852 (13.32 MiB). These are the sizes of buffers returned to the allocator. Windows may reuse or retain some of those pages.
* A transfer used to leave readers and directory listings opened by mods, and animators owned by HUD movement layers. [The file bindings](../../src/xrGame/xrRazom/server/xrr_script_files.h) give Lua ownership of readers it opens. Explicit close takes that ownership back before freeing the reader. Debugging file activity keeps the old explicit ownership. `--check-files` tests live references across garbage collection on the server and client, including repeated list cleanup. The animator now lives exactly as long as its movement or script layer.

### What maps have in common

**25 December 2026.** Every map is a process of its own, so the question was whether 33 of them could share memory. A page by page comparison of four running processes of one build (two maps, two clients, Windows) says that there is little to share as it is:

* Two different maps have 21 MiB of equal pages that are not empty, a map and a client on it about 100 MiB. Files and code are shared by the system already, 270 to 290 MiB of mapped archives and models per process count once.
* The rest is the same data at other addresses: configs, strings and Lua full of pointers. Sharing it needs one process that loads and copies itself (Windows has no such call) or a config storage without pointers, which every script and class would have to go through.
* The collision data of a level is 177 MiB on average and equal only for processes on the same map. A real server runs one per map and gains nothing.

A closer look at the private memory found waste instead, in every process of both systems. An opened config kept eight emptied tables ([X49](../../docs/engine/upstream-divergence.md)), and every string reference carried a second pointer (X50). Removing both changed no data. Private commit on Windows, the same world and moment, Cordon with two full clients:

| | Before, MiB | After, MiB |
|---|---:|---:|
| Map | 1180 | 998 |
| Client | 1065, 1068 | 908, 912 |

That is 182 MiB for every open map, about 6 GiB with all 33 of them, and 157 MiB for every headless client. The Linux processes hold about 890 to 900 MiB of private pages on the same map and about 710 MiB in a client that has just entered. What is left and can go later: the parsed character descriptions (59 MiB, read again only when a new kind of character appears) and the empty pages of Lua after the start (up to 66 MiB).

### LuaJIT reservation

The Windows allocator in [xr_alloc.c](../../src/3rd%20party/luajit-2/src/xr_alloc.c) needs an early contiguous range below the 2 GiB boundary. Keep all 512 MiB of **address space**. In stage 6 Windows commits only the runs that LuaJIT requests and decommits them when LuaJIT returns a range. A failed commit leaves the run unallocated. The same lock protects finding, committing and releasing runs. Full graphical clients and the reference stages retain their original eager commit. `--eager-lua-pool` is the comparison switch. In one Cordon sample the server had committed 164.88 MiB and the client 125.38 MiB in that reservation. This primarily reduces private commit. It does not imply a matching drop in physical RAM.

The [standalone C check](test/lua_pool.c) exercises both modes, reuses a hole between live neighbours, frees a merged range, exhausts the pool and releases a tail. From an x64 Visual Studio developer shell at the workspace root, use a fresh private build directory.

```powershell
$pool = (Resolve-Path "ds/src/3rd party/luajit-2/src").Path
$test = (Resolve-Path ds/tools/squad_server/test/lua_pool.c).Path
$out = New-Item -ItemType Directory build/headless-lab/pool-check
Push-Location $out
try {
    cl.exe /nologo /O2 /TC /I $pool $test "$pool/xr_alloc.c" /Fe:poolcheck.exe
    if ($LASTEXITCODE) {throw "compile failed"}
    .\poolcheck.exe demand
    if ($LASTEXITCODE) {throw "on-demand pool failed"}
    .\poolcheck.exe eager
    if ($LASTEXITCODE) {throw "eager pool failed"}
} finally {
    Pop-Location
}
```

### Repeated map changes

Keep the same game client and both map processes for this test. `--laps 8` visits Bar eight times and comes back to Cordon eight times. A new process and its first round trip can still be building caches. Compare the same map at the same lap, separating the first join. The [long runs](load/results/headless-endurance.json) include one trace per variant in the order below. They do not measure simultaneous users.

* The first client of the WARP run went from 2,164 MiB at first join to 2,502 MiB at its last return. The client after the windowless changes went from 1,644 to 1,945 MiB before the Lua pool change.
* The next three runs use the on-demand Lua pool and include `--heap-profile`. On the first and eighth return, private memory was 1,312 → 1,567 MiB with the heap untouched, 1,314 → 1,559 MiB after releasing empty pages at disconnect, and 1,302 → 1,377 MiB releasing them after the new level finished precaching. Only the third approach is enabled. In this last trial the final request freed 197 MiB of private commit in 11.4 ms. Most of the growth came from the heap retaining free pages between loads.
* [The heap hook](../../src/xrGame/xrRazom/server/xrr_heap.h) runs once per replacement. It leaves the working set policy alone. It never requests a trim on the first launch, during a save, or on every frame. Unsupported systems may ignore or reject the request. `--keep-heap` selects the control. `--heap-profile` takes additional samples of the process heap and private commit, including a heap walk. The current build also measures how many bytes Windows has committed within the reserved LuaJIT address range. Omit it for timing comparisons.
* After fixing the reader, list and animator lifetimes, the next eight-lap run measured 1,319 → 1,331 MiB on the same two returns. The earlier pair of 16-lap runs used the build with particle cleanup, shadow and packet changes and no extra heap instrumentation. Both kept one full client through 32 transitions. The figures below show private MiB at fixed points after arrival, not instantaneous process peaks.

| Client | First return to Cordon | Eighth | Sixteenth | Median Cordon | Median Bar | Median repeated trip |
|---|---:|---:|---:|---:|---:|---:|
| `--keep-heap` | 1,264 | 1,497 | 1,555 | 1,490 | 1,411 | 7.87 s |
| Default | 1,253 | 1,291 | 1,302 | 1,290 | 1,209 | 8.01 s |

The time column excludes the first cold start at Bar. This saves about 200 MiB at the median on both maps. The change costs some CPU and can make a transfer slightly slower. Private memory on Cordon still grew 50 MiB between the first and last returns. The two servers grew about 3 and 2 MiB over those visits. These are individual runs, not evidence that memory is bounded for a whole evening.

Use `--archive` to retain the private logs of one trial for later verification. The JSON file written by the summarizer only contains the allow-listed measurements.

```powershell
$experiments = "build/headless-lab/endurance"
python -B -u "$tools/test/headless_profile.py" $lab --laps 16 --archive "$experiments/default"
python -B -u "$tools/test/headless_profile.py" $lab --laps 8 --keep-heap --archive "$experiments/keep"
python -B "$tools/load/headless_results.py" $experiments --visits 6 keep --visits 6 default --out "$experiments/numbers.json"
```

#### How much do model reloads cost?

These two [16-lap runs](load/results/headless-heap.json) used the same executable and full installation. The first client kept model bases and the second used the default release policy. Both measured the heap. Each trip is timed from the logged request through the first answer. A five-second wait, an observation and a one-second sample for memory occur **after** the answer in this profiler. The ordinary gameplay suite does not use this sampling wait.

```powershell
python -B -u "$tools/test/headless_profile.py" $lab --laps 16 --heap-profile --capture-stderr --modules --keep-models --archive "$experiments/retain16"
python -B -u "$tools/test/headless_profile.py" $lab --laps 16 --heap-profile --capture-stderr --modules --archive "$experiments/release16"
```

The first trip, which started Bar, took 21.353 and 21.460 s respectively. The time columns below cover only the following 31 requests with both maps already running. Memory is the client's private commit on arrival at each destination. The first Cordon figure is the first **return**.

| Policy | First / last Cordon MiB | First / last Bar MiB | Model calls / seconds on 31 warm moves | Median / p95 request to answer, s | Median approval to Live, s | Total warm travel, s |
|---|---:|---:|---:|---:|---:|---:|
| Retain | 1119 / 1174 | 1021 / 1094 | 1046 / 0.26 | 8.008 / 8.921 | 7.252 | 251.29 |
| Release | 1080 / 1169 | 1006 / 1080 | 8466 / 7.70 | 8.385 / 8.938 | 7.536 | 259.59 |

* The second client took 8.306 s longer over those 31 transfers, or 268 ms per transfer on average (+3.3%). The median of differences paired by visit was +213 ms. Loader counters increased by 7.44 s in total. The collision workers took 12.682 and 12.696 s respectively. The counters may overlap other work. Each policy had one run, so small changes in the upper tail are inconclusive.
* The 32 sweeps freed 646 MiB in total, counting data that could be loaded again. The median time was 1.98 ms, with a maximum of 8.95 ms. The two-map median private savings were 20 MiB on Cordon and 18 MiB at Bar. The [route through 33 different maps](#repeating-the-route-on-the-final-executable) benefits more. Use `--keep-models` on the profiler to check workloads with frequent visits to the same maps.
* Private commit increased by 88 MiB between the first and last Cordon returns with the default policy. In the separate heap readings taken just after the trim, live allocations grew by 5.84 MiB, the gap between committed and allocated bytes grew by 88.24 MiB, LuaJIT commit grew by 0.50 MiB and the shared store by 2.42 MiB. These metrics overlap and the heap snapshot precedes the settled sample. The increase was mostly visible as committed heap space outside live allocations. The client and map handle counts at the two Cordon endpoints were unchanged. This test leaves longer-term memory growth open.
* ODE logged five and seven contact diagnostics respectively on the clients and none on the two servers. All 64 transfers passed the character and inventory checks.

## Compact installations

Provision a **new** online QA root on the same NTFS volume as the local installation. Use a private config with the `-s3_loopback` server flag, an unused port, a unique database ending in `-qa` and Cordon as the first map. In the commands below `build/headless-qa.json` and `build/headpack-qa.json` are your private QA world settings files. Keep Bar as the second map for the Windows benchmark. Use the existing [QA setup](ONLINE.md) to prepare pristine checkpoints. Never run these tests against the live world.

```powershell
$tools = "ds/tools/squad_server"
python -B "$tools/provision.py" GAMMA-MT/Game build/lab-headless --role online --clients 1 --headless-only --world build/headless-qa.json
python -B "$tools/load/headless_size.py" build/lab-crowd build/lab-headless --out build/headless-lab/storage.json
```

* The [file filter](headless_assets.py) leaves out texture and shader payloads, visual level meshes, video and optional libraries. The UI archive contains INI font metrics missing from loose data. Older mods can put game data in visual archives, so test each new set. Every directory stays private.
* A compact installation supports map servers and hidden full clients with NullRenderer. Keep complete installations for players, `--gpu`, a stock loader, a renderer comparison, or a full asset fallback. Provisioning refuses to switch an existing role between complete and compact assets. When updating a compact root, pass the same switch again. The coordinator and the online lab both check for incompatible launch flags in `world.json` before opening a map or resetting QA characters.
* The size tool measures `bin`, `db`, `gamedata`, the filesystem table and HRTF files of Cordon, Bar and one client. Profiles, saves, logs, the network-only load utility and a separate donor are excluded. `logical_bytes` counts every file name. `distinct_bytes` counts a shared file ID once across all three roles. `exclusive_allocated` counts only allocated data of files with all their hard links inside the measured set, excluding directory entries and filesystem metadata. Removing one role can free much less.

### Packing for a slow filesystem

```powershell
python -B -u "$tools/headless_pack.py" GAMMA-MT/Game build/headless-lab/packed-source
python -B "$tools/provision.py" build/headless-lab/packed-source build/lab-headpack --role online --clients 1 --headless-only --world build/headpack-qa.json
```

This optional, local-only tool creates a new compact donor. It uses standard uncompressed X-Ray archives with a byte-verified index and payload. The extra mount in `fsgame.ltx` loads them after the base archives and before the remaining loose overrides. Scripts and settings stay loose. Each instance links to the same packed files. It costs extra disk space while both donors exist. Rebuild into a fresh directory whenever the original mods change. Mods reading these files through direct OS calls instead of X-Ray's VFS can require the loose installation.

### Dropping drawing and playback data from private archives

The original archive format remains the default. The optional helper stores a CPU-only version of eligible loose models and sound sources. Build it from [headless_media.cpp](headless_media.cpp) and the static libraries of the DX11-AVX build in an x64 Visual Studio developer shell. Load **only a trusted local build**. Both the helper and the engine use [the same record layout](../../src/xrGame/xrRazom/server/xrr_stored_media.h).

```powershell
$libs = (Resolve-Path ds/_build/_game/bin_dbg/x64/Release-AVX).Path
$sdk = (Resolve-Path ds/sdk/include).Path
$src = (Resolve-Path "$tools/headless_media.cpp").Path
$index = (Resolve-Path "$tools/headless_index.cpp").Path
$lzo = (Resolve-Path ds/src/xrCore/rt_lzo1x_d2.cpp).Path
$out = New-Item -ItemType Directory build/headless-lab/helper
Push-Location $out
try {
    cl.exe /nologo /std:c++17 /O2 /EHsc /LD /MD /DstdafxH /I $sdk $src $index $lzo "$libs/libvorbisfile_static.lib" "$libs/libvorbis_static.lib" "$libs/libogg_static.lib" /Fe:headless_media.dll /link /LTCG
    if ($LASTEXITCODE) {throw "compile failed"}
} finally {
    Pop-Location
}
$env:S3_MEDIA_HELPER = "$out/headless_media.dll"
python -B -m unittest discover -s "$tools/load" -p test_headless_media.py
python -B -u "$tools/headless_pack.py" GAMMA-MT/Game build/headless-lab/source-stored --media-helper $env:S3_MEDIA_HELPER
```

* For a geometry-only comparison add `--keep-waves` and use another new directory. Pass the new donor to `provision.py` with `--headless-only`. Keep a separate lab for each format. The donor and every installation based on it carry `s3-media.txt`. Only NullRenderer in a compatible build can load them. Direct readers expecting the original file formats need the original donor.
* The [converter](headless_media.py) copies the VFS paths, original headers, skeletons, animation chunks, collision indices, physics data and every unrecognized subchunk. For eligible OGF 4 skeletal meshes, it copies the exact position, bone identifiers and weights for each vertex and checks them against the original byte offsets in `bone.h`. The engine rebuilds the bone list in the original order and uses its regular CPU picking and IK code. Keep the original media for `--full-vertices` and `--verify-vertices`.
* In place of an eligible loose Ogg payload, 44 bytes carry the sample count, channels and the leading bytes of the first comment used by the game. Only single-stream 44100 Hz mono and stereo files qualify. There is no decoding or playback. [The runtime reader](../../src/xrGame/xrRazom/server/xrr_wave_info.h) passes those inputs to the original duration, AI type, attenuation and volume code. Other sources still go through Vorbis. The helper uses temporary space for the converted files while writing and checking the archives. The staging files are removed before the packer exits.

The two diagnostics below write a checksum per loaded CPU mesh and per resolved sound to the private game logs. Use the original packed lab for `--verify-vertices`. For sounds the driver also asks for lengths in Lua and checks an attached tail. The comparison rejects differences in the channel count, size, game type or the checksum covering duration, volume and all three distances of a common source. Different trips through a live map can activate different NPCs and effects. The shape counts measure the intersection of exact geometry checksums and layout information. These checks complement the byte comparisons during packing. Keep these runs out of the time and memory series.

```powershell
$compare = "build/headless-lab/media-check"
python -B -u "$tools/test/headless_profile.py" build/lab-headpack --media-profile --eager-sounds --check-sounds --verify-vertices --archive "$compare/original"
python -B -u "$tools/test/headless_profile.py" build/lab-headstored --media-profile --eager-sounds --check-sounds --archive "$compare/stored"
python -B "$tools/load/headless_results.py" $compare --compare-media original stored --out "$compare/numbers.json"
```

The initial private media test kept all drawing detail levels and used 34,370 loose inputs. The original pack contained 23 archives (22.426 GiB), the geometry variant 12 (11.559 GiB) and the geometry plus sound variant 8 (7.781 GiB). The converter handled 10,024 of 10,106 models, reducing the OGF payload from 18,472,429,395 to 6,805,001,931 bytes. For sounds, 20,273 of 20,507 files were converted, reducing Ogg payloads from 4,197,186,886 to 140,557,835 bytes. Unhandled inputs are included in those totals. Creating an extra donor consumes disk while the original is still present.

On the [paired diagnostic route](load/results/headless-media.json) the original engine data verified 3,502,865 vertices against the packed CPU representation. The compact route read 2,233,286 vertices directly from the simulation archives. Other meshes still came from the stock game archives. Metadata matched for all 4,510 common sound names on Cordon, 4,035 at Bar and 5,687 on the client. The geometry checksum sets intersected on 408, 429 and 671 distinct shapes respectively. The archives do not replace the game logic or mod scripts.

### Reducing stock archives

```powershell
python -B -u "$tools/headless_base.py" build/headless-lab/source-stored build/headless-lab/source-base --media-helper $env:S3_MEDIA_HELPER
```

Run [the optional second pass](headless_base.py) only on the private CPU-media donor created above. Keep this output separate too. The target is a simulation-only installation. The standard renderer and other multiplayer modes that need `level.geom` require complete installations. The level version and admission checks in the game are unchanged.

The packer reuses the [engine's directory decoder](../../src/xrCore/LzHuf.cpp) and the bounded [LZO reader](../../src/xrCore/rt_lzo1x_d2.cpp). Only known `.db0` archives in the levels, textures, sounds, meshes and mods folders are selected. Archive headers and VFS entry order stay intact. The game still sees the collision mesh, navigation graph, game data, sound occlusion mesh, skeletal animations and font metrics. Display meshes, occlusion data used only by the renderer, wallmarks, details, movies and textures are omitted. Source CRCs are verified before converting eligible sounds and models. The writer compares every output payload, offset and index entry. It reuses unmodified archives, including the first pass's eight mod archives, through hard links. Rewritten stock archives need additional disk space while their source still exists.

Treat each new mod or base version as a new donor. The reduced data can be unsuitable for mods calling OS file APIs, inspecting graphics data or parsing raw Ogg or OGF bytes. No file from a donor or QA installation belongs in Git.

On the [stock-archive comparison](load/results/headless-base-media.json) the second pass rewrote 47 archives totalling 9,877,145,150 bytes into 3,197,611,060 bytes. Those are the selected archives alone. The result retained 26,698 directory entries and avoided 1,862 visual inputs. It converted a further 4,722 models and 15,445 sound sources. During the audit, 855,836 vertices on Cordon, 1,001,468 at Bar and 1,471,938 on the client came from the CPU records. Sound parameters agreed for the common 4,185, 4,057 and 5,666 names respectively. The geometry sets shared 407, 439 and 669 checksums. The test did not require identical activity on both live routes.

### Pruning overridden files

```powershell
python -B -u "$tools/headless_base.py" build/headless-lab/source-stored build/headless-lab/source-shadow --media-helper $env:S3_MEDIA_HELPER --prune
```

This alternative second pass starts from the same donor with CPU models and sound records. It first checks the order of the mounts in `fsgame.ltx` and reads all 34,370 mod entries to verify their sizes, offsets and CRCs. [LocatorAPI](../../src/xrCore/LocatorAPI.cpp) registers paths in lowercase and replaces an earlier record when the same path is mounted again. A stock entry is redundant here only with an automatic mount before its verified mod replacement. Aliases with different names remain valid. A different mount table, unknown mod header or damaged replacement stops packing. Use this option only with an unchanged, trusted local game installation.

* In this installation 4,615 stock entries are superseded. The packer also skips 19 authoring and display entries and 194 loose files totalling 32,382,804 bytes, including installer metadata, audio editing material and the drawing models for rain and lightning.
* Two more archives live under `gamedata/db`. Those mount **after** the packed mods. Their contents are never filtered by the override list. A 131-texture archive retained 37 directory markers and its header. A second archive retained the CPU models for mutants.
* Altogether the pass rewrote 49 archives from 10,152,950,306 to 1,547,349,453 bytes. A separate comparison read the 22,064 surviving stock entries against the unpruned CPU donor and compared their metadata and payloads byte for byte. It also checked that the eight mod archives still used the same files.

On the [pruned route](load/results/headless-pruned-media.json) all common sound parameters matched, for 4,511 names on Cordon, 4,039 at Bar and 5,662 on the client. The geometry comparisons shared 408, 429 and 668 checksums. The two live runs did not ask for exactly the same assets. On this route the [OMF verifier](load/results/headless-motions.json) also matched 1,288,349 bone tracks.

The [last pair](load/results/headless-final-media.json) used the same executable with original media and the reduced donor after stripping drawing detail levels. Sound checks agreed on 4,185, 4,039 and 5,660 common names respectively. The geometry sets shared 401, 422 and 663 checksums. By the sampled precache, the compact processes saw exactly as many progressive indices as they kept. The engine compared 94,452 triangles on Cordon, 100,809 at Bar and 162,292 on the client.

### A cold start on every map

```powershell
python -B -u "$tools/test/headless_profile.py" build/lab-full --all-maps --capture-stderr --archive build/headless-lab/all33stock
python -B -u "$tools/test/headless_profile.py" build/shadow-qa/lab-full --all-maps --capture-stderr --archive build/headless-lab/all33compact2
```

Both roots must already have the new build and matching pristine checkpoints. These commands start a fresh character and clear only the configured QA world. Run each command separately with the other worlds closed. The [33-map route](load/results/headless-worlds.json) follows the order of the [world template](travel/world.json). The driver reads each destination's merged start coordinates on the Cordon server. Only the server loads the extra start locations for maps where GAMMA offers no starting faction. The full client uses the QA guide and stays protected from damage. Its cash, item count, ammunition, condition and health are checked across each transfer. The route makes one visit per level. Each destination must be stopped before the request. The idle timeout is 36 seconds for the duration of this run to let the coordinator save and close empty maps. The driver restores the original settings on exit.

The CLI counts optional DLLs on every visit and verifies the NullRenderer counters in all logs. NPC hearing events are required for Cordon, Bar and the client. On other maps the driver records whether any event occurred, since a quiet location may have no listener during the visit. The client timing after Cordon is the median of 32 transfers, excluding initial startup. An individual location has one observation per installation. This covers loading and transfers on the current GAMMA data. It cannot cover every possible spawn or quest.

| Installation | Map private / resident MiB | Map start, s | Client private / resident MiB | Approval to Live, s | Request to answer, s | Map processes with hearing events |
|---|---:|---:|---:|---:|---:|---:|
| Full | 1069 / 1142 | 11.51 | 1280 / 1359 | 8.94 | 21.37 | 30 |
| Pruned, collision faces only | 1062 / 1138 | 9.88 | 1329 / 1408 | 8.78 | 19.62 | 30 |

This first comparison used the executable **before** the mapped handle and static tree changes. Both routes recorded 33 confirmed leaves and 32 transfers with no incomplete timings. The server logs for X18, X16 and X8 lacked a hearing callback during these short visits. On both installations `k02_trucks_cemetery` had the largest resident working set. On the full installation its server peaked at 2,507 MiB and settled at 1,603 MiB. The client peaked at 2,811 MiB and settled at 1,760 MiB. A client's high-water mark persists across levels.

The compact route emitted four ODE LCP diagnostics on the servers and 153 on the client. The full route emitted two and one respectively. Both used the same physics solver. The original stderr capture has no timestamps, so it cannot locate the burst on a particular map. Later runs record the cumulative counts at each visit. The map count includes other map processes that can still be closing.

### Measuring model retention

The [first paired run](load/results/headless-models.json) used the same pruned installation and executable as the first 33-map route above. The second run used a private copy of the QA settings. Reading `r__clear_models_on_unload` after moving showed that the profile could reset it. The comparison therefore set and read back the normal engine option just before **every** guide request. The additional console messages took place outside the measured requests. Two preliminary trials stopped when the driver checked the character marker too early or the option had already reset. Neither contributed times.

| Client model policy | Map MiB / seconds | Client median / last MiB | Last shared MiB / unused MiB | Cumulative model loads / seconds | Approval to Live, s | Request to answer, s |
|---|---:|---:|---:|---:|---:|---:|
| Cached model bases | 1062 / 9.88 | 1329 / 1404 | 228.1 / 1.6 | 2639 / 2.69 | 8.78 | 19.62 |
| Manual release during travel | 1060 / 9.88 | 1204 / 1230 | 228.0 / 177.0 | 7491 / 4.87 | 8.84 | 19.70 |

The first two memory columns report private commit in MiB. The shared block count is the size of the engine’s deduplication table with its payloads inside that process. The unused figure counts only payloads with zero references. Both are part of the process total. The cumulative model time sums measured loading calls. It can include overlapping work. The median of the 33 paired client differences was −63 MiB. The median of the 32 paired differences from approval to Live was +0.04 s. The separate medians in the table need not have the same difference. The second run ended with five ODE diagnostics on the maps and four on the client.

### Repeating the route on the final executable

For the [four subsequent tours](load/results/headless-models-final.json) we compared the binaries on the 33 servers and the test client on both installations byte for byte. The first three rows use the pruned archives with `--keep-models`, `--keep-shared` and the default settings respectively. The last row uses the full installation with the same defaults. Each tour reached all 33 maps. All 32 transfers per tour preserved the character checks. The module checks found no optional backends. Hearing events appeared on 30 map processes on the full installation.

| Client model policy | Map MiB / seconds | Client median / last MiB | Last shared MiB / unused MiB | Cumulative model loads / seconds | Approval to Live, s | Request to answer, s |
|---|---:|---:|---:|---:|---:|---:|
| Retain unused models | 1058 / 9.67 | 1321 / 1386 | 236.3 / 1.6 | 2650 / 2.72 | 8.67 | 19.30 |
| Release models only | 1057 / 9.50 | 1230 / 1273 | 234.7 / 178.4 | 7519 / 4.93 | 8.75 | 19.33 |
| Release models and unused shared blocks | 1059 / 11.31 | 1077 / 1058 | 52.3 / 0.0 | 7493 / 5.48 | 9.33 | 21.66 |
| Same release policy, full installation | 1068 / 15.07 | 1088 / 1052 | 50.9 / 0.0 | 7516 / 7.96 | 10.13 | 26.54 |

A comparison of paired visits on the pruned installation shows a median change of -224 MiB in client private memory between retaining and releasing unused data. On X16 the client went from 1315 to 1019 MiB. The trade-off is reloading discarded models. The default removed a cumulative 574 MiB of shared data over 32 transfers, taking 2.61 ms in the median and 9.66 ms at most per sweep. With full assets the corresponding numbers were 579 MiB, 2.68 ms and 11.07 ms.

The pruned sweep run also had slower starts of **fresh server processes**. Even before unloading anything, the median ratio of their static tree construction times to the same maps in the retention run was 1.19. The four tours were sequential. Fresh map processes took 9.67 s and 11.31 s respectively before the client arrived. These measurements do not isolate the effect of model lifetime on total travel time. Use the [repeated short trips](#repeated-map-changes) to check frequent returns.

With the complete installation, peak working sets on `k02_trucks_cemetery` went from 2,507 to 1,599 MiB for the map and from 2,811 to 1,643 MiB for the client compared with the earlier build above. This comparison includes the changes to file handles, static collision and model lifetime. It requires no archive conversion.

The four tours logged 3 / 3, 2 / 2, 3 / 1 and 6 / 1 ODE diagnostics on the servers and client respectively. The JSON file records the increments at each arrival. The final client peaked at 1,654 MiB during the whole trip. Across these runs this maximum can occur after Truck Cemetery.

## Full game regressions

The [series of game checks](load/results/headless-checks.json) runs the same 24 scripted scenarios in a five-map and a 33-map QA world concurrently. Each world has two separate full clients. Each run includes 49 client transfers, with new characters and fresh copies of the original map checkpoints. NPCs, host scheduling, preloading and the order in which the two worlds use the machine vary. These times differ from a single isolated map.

Use `python -B -u ds/tools/squad_server/test/checks.py` for the normal worlds. For a separate copy of the complete test suite use `python -B -u ds/tools/squad_server/test/checks.py --labs build/cpu-qa`. Provision `lab-online` and `lab-full` below that directory with the matching QA settings and two clients each. Use unique ports, distinct `-qa` databases and the loopback server flag. For the compact comparison use the same donor and media format for both worlds. Never reuse live saves. **Both worlds reset the QA characters**. Stop the crowd runner and other QA worlds first.

| Build | Checks | Total | Server starts | Median start | Median approval to Live | Median request to answer | p95 request to answer |
|---|---:|---:|---:|---:|---:|---:|---:|
| Windowless | 24 | 9m 53s | 18 | 15 s | 8.249 s | 9.511 s | 25.520 s |
| Sound and UI | 24 | 9m 39s | 18 | 14 s | 8.003 s | 9.115 s | 24.872 s |
| NullRenderer and delayed DLLs | 24 | 9m 43s | 18 | 14 s | 7.871 s | 9.321 s | 25.727 s |
| CPU model, XML and worker changes | 24 | 9m 22s | 19 | 12 s | 7.732 s | 9.179 s | 23.338 s |
| Memory and particle changes | 24 | 9m 27s | 18 | 13 s | 7.615 s | 9.140 s | 23.746 s |
| CPU media support and dialogs | 24 | 9m 23s | 18 | 11.5 s | 8.100 s | 9.335 s | 22.296 s |
| Mapped animations | 24 | 9m 10s | 19 | 11 s | 7.699 s | 9.145 s | 22.850 s |
| Collision faces, full installation | 24 | 9m 24s | 19 | 13 s | 7.817 s | 9.216 s | 24.165 s |
| Collision faces, CPU media | 24 | 9m 24s | 19 | 12 s | 7.747 s | 9.094 s | 24.093 s |
| Collision faces, reduced stock archives | 24 | 9m 21s | 19 | 12 s | 7.685 s | 9.272 s | 23.812 s |
| Collision faces, pruned | 24 | 9m 34s | 19 | 11 s | 7.829 s | 9.101 s | 22.019 s |
| Release mapped file handles | 24 | 9m 22s | 19 | 11 s | 7.874 s | 9.234 s | 23.269 s |
| Direct collision tree | 24 | 9m 08s | 19 | 11 s | 7.096 s | 8.754 s | 21.785 s |
| Model unload, pruned | 24 | 9m 13s | 19 | 11 s | 7.573 s | 8.715 s | 22.195 s |
| Model unload, full installation | 24 | 9m 11s | 19 | 11 s | 7.514 s | 8.649 s | 22.622 s |

Three timing issues in the test driver interrupted earlier attempts. The travel probe now samples only the last health value between a squad disappearing and the departure of the NPC. The story driver verifies the current NPC lock at the instant of choosing a phrase. In an early run of the pruned world the second recruit had walked 3.1 m away and the server refused a talk request. The [hiring check](test/checks/hired.py) now uses the same [approach and dialogue](test/walk.py) logic with a specific NPC ID. It can repeat an approach. It never repeats a phrase after executing it. Both leaders still have to match, the second companion has to stay behind and the traveller must retain identity, inventory, condition, contract and health. The host's interaction rules and distance checks are unchanged.

Each failed attempt was kept separately from the table. The focused checks and complete reruns are required to pass from fresh checkpoints. The first run with indexed motions also predates the last hiring fix.

### Do model reloads slow down the suite?

For the [paired comparison](load/results/headless-checks-models.json) we ran the same 24 checks in two worlds. We made a private copy of [the QA launcher](test/live.py) for each trial, setting its import path to the same test directory, and pointed the `start` call in [checks.py](test/checks.py) at that copy. For retention the single change to the launch arguments was to append `-s3_keep_models` to `lab.client_flags` in `start`. The sweep rows use the ordinary flags. The game binary, server flags and the checks were identical. The driver created fresh characters for each trial. The order was retain–release, release–retain and retain–release. The table covers successful trials only.

| Run | Model policy | 24 checks, s | Median request / p95, s | Median approval to Live, s | Model loads / seconds, busiest client | Shared MiB, last sample of that client |
|---|---|---:|---:|---:|---:|---:|
| 1 | Retain | 562 | 9.179 / 23.575 | 8.119 | 2194 / 2.11 | 162.5 |
| 2 | Release | 562 | 9.536 / 23.048 | 8.009 | 7901 / 6.62 | 52.9 |
| 3 | Release | 572 | 9.589 / 23.091 | 8.278 | 7855 / 6.62 | 53.6 |
| 4 | Retain | 564 | 9.347 / 23.037 | 7.962 | 2186 / 2.00 | 159.0 |
| 5 | Retain | 571 | 9.694 / 24.311 | 7.877 | 2189 / 2.04 | 160.1 |
| 6 | Release | 600 | 10.663 / 27.620 | 9.205 | 7949 / 7.81 | 53.3 |

Each successful run made 18 map starts and 49 transfers. Across the four clients the number of loaded levels, including the first joins and reconnects, was 9, 8, 26 and 15. For each client the aggregate face count in the collision worker also matched across all six runs. The last two columns concern the client with 26 loads. Its shared block store is part of private memory.

* With retention the median test duration was 564 s and with release it was 572 s (+1.4%). The three paired differences were 0, 8 and 29 s. In the slowest run the median start time for new servers jumped to 15 s, up from 12 to 13 s in the other five runs. This also affected the overall time. Six successes do not establish an exact causal penalty.
* The client with the most moves spent a median of 2.04 s loading models with retention and 6.62 s with release. Its last measured shared store dropped from 160.1 to 53.3 MiB. The two clients in this world ran concurrently with the two clients doing the five-map checks. In every trial the latter world finished last. In the JSON file `sum_rounded_check_seconds` sums per-check durations rounded to full seconds, including opening each world. The reported elapsed time uses the suite clock.
* For back-and-forth travel between the same two maps, see the [31 warm transfers](#how-much-do-model-reloads-cost). Keep the default release policy for the full suite and the [long route](#repeating-the-route-on-the-final-executable). Both benefit from retaining less data from previous maps.

#### Camera stability

One extra run with retention failed [close_up.py](test/checks/close_up.py) after all 49 transfers. The test moves the player next to six stalkers, another player and a dog. It counted 18 vertical changes greater than 5 cm in 2,720 nearby frames (8 beside stalkers, 9 beside the player and 1 beside the dog). The check requires more than 400 nearby frames and fewer than 10 jumps in total. This failed run took 545 s and stopped before the last check, so its elapsed time is excluded above.

The [camera counts](load/results/headless-camera.json) include this failure, all six complete suites and two focused runs of `hired close_up`. The rerun from fresh checkpoints with retention gave 7 jumps. The focused runs gave 4 / 2,376 frames with retention and 7 / 2,507 with release. The threshold and the test were unchanged. We could not reproduce this excursion on demand or determine its cause. Camera stability near other actors remains a risk.

## Sixty participants on four maps

```powershell
python -B -u ds/tools/squad_server/test/run_crowd.py build/lab-crowd --hybrid --players 60 --maps 4 --seconds 120
```

Use only the stopped, prepared loopback QA world. Close the other game tests first. The [hybrid driver](test/hybrid.py) runs four full headless players in the game and 56 walking network clients. The latter run no game simulation. Each row represents one two-minute measurement after the players joined. The full installation was used for the final run. Private memory is sampled at the end of the run. CPU measures process CPU seconds per second of elapsed time. The ranges cover the four separate map processes.

| Hybrid run | Private GiB per map | CPU per map, cores | Ticks/s | Intervals ≥ 100 ms / of which during saves | Save max interval median / p95, ms | Trades / round trips |
|---|---:|---:|---:|---:|---:|---:|
| [Before headless work, 2 min](load/results/hybrid-save.json) | 2.10–2.20 | 0.62–0.79 | 39.8–40.0 | 11 / 7 | 79.3 / 125.5 | 9 / 4 |
| [NullRenderer, 2 min](load/results/hybrid-headless.json) | 1.10–1.20 | 0.94–1.07 | 39.7–40.0 | 13 / 8 | 85.1 / 136.7 | 10 / 4 |
| [Skip sector lookup without a scene, 2 min](load/results/hybrid-sectors.json) | 1.10–1.20 | 0.62–0.81 | 39.7–40.0 | 11 / 6 | 87.6 / 147.6 | 9 / 4 |

The network clients in the first NullRenderer run joined in 55 s. The full players completed a fight, ten purchase and resale cycles, a delivery and four round trips between Cordon and Bar. All four map checks passed. This exercises the full game on four clients. It leaves sustained performance with 60 independent game clients and networking over the public internet untested.

The [checkpoint timing](ONLINE.md) is the longest interval between simulation ticks during each confirmed save. There were 32 saves in each run. The new build used less private memory. It also recorded higher CPU usage and longer tick intervals during saves in this comparison. Host activity, game state and the number of actions varied. These runs cannot establish the cause. The overlap count alone cannot show whether saving caused a particular pause.

### Sector lookup during simulation

The branch now skips both lookups only when `skip_scene()` is true. The same Windows executable ran on all four maps and all four full clients. The other 56 peers ran the CMake build of S3Load and joined in 51 seconds. Mean CPU across maps fell from 0.985 to 0.710 cores (28%). Tick rate and private commit held steady. Save p95 increased by 10.9 ms over the earlier NullRenderer run. The guard saves CPU between checkpoints and leaves serialization unchanged.

The stage 2 [level loader](../../src/Layers/xrRenderPC_R4/r4_loader.cpp) keeps the lights and skips the render sectors. Before the fix, both [skeleton scans](../../src/xrEngine/EngineThreading.cpp) called `spatial_updatesector()` before checking for kinematics. A missing sector makes [ISpatial](../../src/xrCDB/ISpatial.cpp) try again even when an object stays still. [Detection](../../src/Layers/xrRender/r__sector_detect.cpp) casts down and then up against the level. With an empty sector table the lookup always fails.

A temporary server build on the same hybrid workload alternated every 7.5 s between the original scans and skipping only those two calls when `skip_scene()` was true. All four full clients kept the standard game binary. Bone calculations, object selection and collision data stayed enabled. Complete windows inside the 120 s hold gave the following process CPU times in cores.

| Map | Original | Skip lookup | Calls in original windows | Sectors found |
|---|---:|---:|---:|---:|
| Cordon | 0.925 | 0.630 | 1,221,644 | 0 |
| Bar | 0.913 | 0.675 | 1,076,911 | 0 |
| Agroprom | 0.951 | 0.714 | 1,019,950 | 0 |
| Army Warehouses | 1.041 | 0.800 | 1,186,999 | 0 |

CPU was lower with the lookup disabled in all 55 adjacent comparisons within maps. Dividing total process CPU time by total elapsed map time gave 0.956 and 0.707 cores across 29 and 30 windows respectively. The skeleton task averaged 8.55 and 2.29 ms per tick in the interior profile samples. These timings overlap other work.

A second 120 s run kept the lookup disabled throughout. All four maps passed at 39.8–40.0 ticks/s, 0.64–0.81 cores and 1.1–1.2 GiB private per map. The four full clients completed a fight, ten trades, one delivery and four round trips. Both diagnostic runs used 56 additional network clients. The original executables were restored after the diagnostic.

| 32 confirmed saves per run | Peak tick median / p95, ms | Median object serialization, ms | Intervals ≥ 100 ms / during saves |
|---|---:|---:|---:|
| Before headless changes | 79.3 / 125.5 | 38 | 11 / 7 |
| NullRenderer | 85.1 / 136.7 | 42 | 13 / 8 |
| Diagnostic, lookup disabled throughout | 79.3 / 129.5 | 38.5 | 13 / 10 |

With 32 observations p95 selects the second longest interval. Both original p95 events were on Cordon. The time from save request through the PeerDb log rose from 111 to 123 ms. Within it the [object registry](../../src/xrGame/alife_object_registry.cpp) took 71 and 89 ms for 27,675 and 27,642 objects. The [compression worker](../../src/xrGame/xrRazom/server/xrr_checkpoint.h) receives the buffer after serialization. Across all four runs, including the alternating run, every peak tick ended before the checkpoint publication log. The longest NullRenderer interval in Bar began 38.8 ms before the request.

The median recovered in the continuous diagnostic. Its p95 came from Bar with 57 ms before saving spawns and 58 ms in object serialization. Individual phases vary and the count of intervals ≥ 100 ms stayed at 13. These samples establish a CPU cost for sector detection. They leave the source of the variation in object serialization open.

## Linux smoke test

This runs the Windows x64 game under Wine in an offline Linux container. There is no native Linux executable here. The basic case drives one real map server and one full scripted client over loopback. It uses the engine's travel commands directly, without a coordinator or a PostgreSQL connection. Use a stopped QA lab. Docker Desktop needs read access to the named QA files.

```powershell
$linux = "ds/tools/squad_server/test/linux"
Get-Content "$linux/Dockerfile" -Raw | docker build -t squad3-qa-wine:local -
$crt = "<path to the x64 Microsoft.VC143.CRT redistributable directory>"
python -B -u "$linux/run.py" build/lab-headpack build/headless-lab/wine-run --runtime $crt --restart --local-data
python -B -u "$linux/run.py" build/lab-headpack build/headless-lab/wine-limited --runtime $crt --restart --local-data --limit-mib 4096
```

* The image contains Debian, Wine and the test dependencies. Pass the Dockerfile on stdin to keep the repository, SDK and game data out of the build context. No game assets or runtime redistributables are added to the image.
* Wine 10.0's built-in `concrt140.dll` lacks the TaskCollection constructor used by this build. `--runtime` mounts only `concrt140.dll`, `msvcp140.dll`, `vcruntime140.dll` and `vcruntime140_1.dll` from a local x64 VC runtime, read-only. The runner creates a private Wine prefix and ephemeral profiles. Keep the output directory private. Never publish its logs or the game installation.
* The container runs as an unprivileged user with external networking disabled. Only its new output directory is writable on the host. It cannot reach the other labs. It receives the pristine map pair, game files, a QA settings file per role and test scripts. No existing player roster or LAN ID is mounted.
* The client enters Cordon, changes its inventory, money and health, saves the world and leaves with confirmation. `--restart` starts both processes again on the newly written checkpoint, opens admission for that character and checks identity, inventory, rounds, cash, weapon condition and health.
* On Windows, `--local-data` can isolate the cost of the Docker Desktop file bridge. It requires the compact installation. With a packed donor it uses a 12 GiB container limit and up to 2 GiB for loose files in a 3 GiB tmpfs. With loose media it uses a 36 GiB container limit and up to 25 GiB for the transfer. It streams those files into a disposable Linux tmpfs and reuses hard links across the roles. The X-Ray archives remain read-only bind mounts. With packed media, the large loose files under `db`, `spawns`, `levels`, `patches` and `main` also stay on read-only mounts. Omit `--local-data` to measure direct file access across the bridge. Transfer time and tmpfs usage are separate from the process timings and RSS. Treat the tmpfs controls separately from a production RAM estimate. A local Linux installation can bind its files directly.
* The default Dockerfile omits Xvfb and xauth. For display diagnostics only, add `--build-arg WITH_XVFB=1` to the base image build, rebuild the travel image if needed, then pass `--xvfb` to the driver. The measured runs used no display. Linux process memory comes from `/proc`, with the median of five readings after the join. RSS includes shared pages. Private resident pages and Windows private commit measure different things. The Wine service processes and filesystem are outside the two process counters. On a namespaced cgroup v2 host the test also records the whole container’s current and peak memory, anonymous pages and file cache. The `shmem` counter is part of `file`. These numbers include the mounted temporary filesystem. `--limit-mib` lowers the memory limit and gives Docker the same total for memory plus swap. Check `swap_max_mib` in the output on hosts that expose it. The game logs have to pass the same checks for the renderer, zero render resource counters and NPC hearing as on Windows. The driver also counts ODE solver warnings separately.

On the CPU-media donor, `--local-data --stage-archives` also copies all archives and bulk data into the temporary Linux filesystem, with a 25 GiB transfer budget in a 36 GiB container. This separate control isolates the cost of the Windows file bridge. The staged data use memory and disappear at container exit. Use the small transfer for the constrained-memory tests. The runner links identical small files only after checking their relative paths, sizes and contents, and makes shared staged files read-only before starting the game.

The old diagnostic base image occupied 1,772,845,282 bytes. The base image used for the last runs occupied 1,453,789,054 bytes, and the travel image including PostgreSQL 1,875,094,791 bytes. Those are local `docker image inspect` sizes before mounting any game data. Both new images passed a check for the absence of the `Xvfb` and `xauth` executables.

### Real travel in the Linux container

```powershell
Get-Content "$linux/Dockerfile.travel" -Raw | docker build -t squad3-qa-wine-travel:local -
python -B -u "$linux/run.py" build/lab-headpack build/headless-lab/wine-travel --runtime $crt --local-data --round-trip --restart
```

This optional image adds PostgreSQL 17 to the Wine image. The test creates a fresh `squad3-linux-qa` database in the container's writable layer, applies the project schema and migrations, and uses the existing Python [coordinator](travel/coordinator.py), [character store](travel/store.py) and [host protocol](travel/host.py). SQL goes through a private Unix socket. There is no Docker socket or mount of the host database. Both map processes and the full client use Wine. The harness launches them directly in place of the Windows world manager.

The [driver](test/linux/roundtrip.py) checks the identity in the destination save, absence from the origin save and active ownership in PostgreSQL for each leg of the trip. The client verifies the marker, cash, items, rounds, health and weapon condition. The destination starts before the first travel request. With `--restart` the Cordon process and player start again from the new checkpoint. The coordinator reconciles the saved character and the database before the next join. The database and Wine prefix disappear with the container. This leaves real-world supervision, long-term persistence, admission from another machine and a native Linux executable untested.

The [offline checker](load/headless_results.py) re-reads both sets of game logs after shutdown, including the hearing marker, the zero drawing counters and the confirmed leaves. It requires the host and client module lists from both joins. For the two-map case it also checks ownership and recovery in PostgreSQL. Recreate a [numeric report](load/results/headless-linux.json) for the example runs with public labels.

```powershell
python -B "$tools/load/headless_results.py" build/headless-lab --linux packed wine-run --linux limited wine-limited --linux travel wine-travel --out build/headless-lab/linux-numbers.json
```

### Container measurements

These are individual runs in Docker Desktop on Windows, with Wine 10.0 on Debian and an already populated OS cache. All runs used `--restart`. The first pair of times covers starting Cordon from the original QA checkpoint and joining it. The next pair covers restarting both processes on the new save. The container peak includes file cache, temporary files, Wine services and, in the two-map runs, the database. The staged column measures the extracted data and the transfer observed inside the container. Docker startup, creating the Wine prefix, preparing the isolated database and copying the initial profiles sit outside the process times.

The [early trials](load/results/headless-linux.json) used the build after the initial content and sound changes. Direct access on this host repeatedly crossed the Windows file bridge for thousands of small files. Staging just the small files gave most of the benefit. The image still contained Xvfb then. No test used it.

| Configuration | Staged MiB / seconds | First server RSS MiB / seconds | First client RSS MiB / seconds | Reload server RSS MiB / seconds | Rejoin client RSS MiB / seconds | Container peak MiB | ODE warnings |
|---|---:|---:|---:|---:|---:|---:|---:|
| Packed, direct mounts | direct | 1730 / 55.41 | 1668 / 54.41 | 1699 / 55.31 | 1660 / 55.31 | 4737 | 3 |
| Packed, all loose data staged | 1142 / 10.15 | 1725 / 16.24 | 1658 / 14.73 | 1703 / 15.74 | 1682 / 15.34 | 6643 | 2 |
| Packed, small files staged | 223 / 5.21 | 1703 / 16.34 | 1675 / 15.63 | 1720 / 16.44 | 1677 / 16.03 | 5011 | 0 |
| Packed, 4 GiB limit | 223 / 4.95 | 1713 / 16.44 | 1653 / 15.63 | 1717 / 16.34 | 1670 / 16.13 | 4096 | 0 |

The next five trials used the newer image, linked matching small files across processes and ran the build with the motion index. The test data came from the pruned CPU-media donor with all drawing detail levels still in its archives.

| Configuration | Staged MiB / seconds | First server RSS MiB / seconds | First client RSS MiB / seconds | Reload server RSS MiB / seconds | Rejoin client RSS MiB / seconds | Container peak MiB | ODE warnings |
|---|---:|---:|---:|---:|---:|---:|---:|
| Pruned, two maps | 82 / 8.58 | 1666 / 15.84 | 1624 / 15.23 | 1684 / 15.73 | 1609 / 15.43 | 6898 | 2 |
| Pruned, two maps, 6 GiB | 82 / 8.38 | 1689 / 15.94 | 1602 / 15.23 | 1668 / 15.83 | 1608 / 15.83 | 6115 | 3 |
| Pruned, all archives staged | 10085 / 63.13 | 1673 / 14.43 | 1638 / 14.73 | 1728 / 15.64 | 1654 / 14.83 | 15626 | 3 |
| Pruned, 4 GiB limit | 82 / 5.63 | 1661 / 16.34 | 1618 / 15.13 | 1667 / 15.83 | 1630 / 15.93 | 4096 | 2 |
| Pruned, small files staged | 82 / 5.68 | 1660 / 16.04 | 1596 / 15.33 | 1666 / 15.73 | 1626 / 15.73 | 4406 | 2 |

### Final game build in Docker

The last run used the same executable as the Windows comparison above, compact collision data, `--local-data --restart --round-trip`, the default 12 GiB container limit and no X server. The game used Wine's Windows API layer. The driver restored the saved character in Cordon and verified ownership in the disposable PostgreSQL instance after the restart. The four snapshots at join, arrival in Bar, return to Cordon and rejoin showed zero optional modules and zero sampled display and audio drivers. At the first join the map and client had 267 and 316 open descriptors respectively. The [numeric report](load/results/headless-linux.json) includes the process and memory samples.

| Configuration | Staged MiB / seconds | First server RSS MiB / seconds | First client RSS MiB / seconds | Reload server RSS MiB / seconds | Rejoin client RSS MiB / seconds | Container peak MiB | ODE warnings |
|---|---:|---:|---:|---:|---:|---:|---:|
| Collision faces, two maps | 82 / 17.08 | 1496 / 19.15 | 1387 / 16.74 | 1478 / 17.54 | 1372 / 17.14 | 6311 | 2 |

The two-map test starts Bar before moving the client. The client seconds below start with the actual travel request. PSS divides the cost of shared resident pages among processes. The last columns refer to the whole container. Swap is the maximum over the entire run. The data in memory include only the temporary files used for that particular experiment.

| Two-map test | Bar server RSS MiB / seconds | Client on Bar RSS MiB / seconds | Return to Cordon, s | Cordon / Bar / client PSS MiB at Bar | Container anon / file MiB at Bar | Peak swap MiB |
|---|---:|---:|---:|---:|---:|---:|
| Pruned, two maps | 1509 / 15.76 | 1544 / 11.20 | 11.58 | 1552 / 1389 / 1423 | 4234 / 2332 | 0 |
| Pruned, two maps, 6 GiB | 1515 / 15.73 | 1543 / 11.92 | 11.97 | 1576 / 1395 / 1421 | 4263 / 1516 | 0 |
| Pruned, all archives staged | 1523 / 15.03 | 1561 / 11.35 | 11.69 | 1542 / 1390 / 1426 | 4212 / 11063 | 0 |
| Collision faces, two maps | 1423 / 17.51 | 1355 / 12.29 | 11.74 | 1385 / 1304 / 1233 | 3795 / 2325 | 0 |

On the first pruned route, staging all archives instead of the small subset saved 1.40 s on Cordon and 0.50 s on the first join. It added about 55 s of setup and 8,728 MiB to the container peak. Leave the archives on disk for regular use here. With a 6 GiB limit and no swap, the two-map test including PostgreSQL reached 6,115 MiB, mostly reclaiming file cache. A single map and the player completed the sequence at 4 GiB, touching the limit. These runs show that the scenario fits. They leave no established safety margin for a sustained multiplayer load.

The final container peaked at 6,311 MiB and did not use swap. At Bar the three games together accounted for about 3,922 MiB of proportional set size (PSS). The rest of the container includes memory such as the filesystem cache, Wine and PostgreSQL. Do not compare Linux RSS directly with the Windows private commit column. The peak and fault counters below come from the container over the entire run. The maximum anonymous reading is the largest of the four sampled points.

| Configuration | Limit MiB | Max sampled anonymous MiB | File cache at that sample, MiB | Peak container MiB | Limit events | Major faults | File refaults | OOM events / kills |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Collision faces, two maps | 12288 | 3883 | 2328 | 6311 | 0 | 7549 | 0 | 0 / 0 |

The physics library sometimes writes `ODE Message 3: LCP internal error, s <= 0` to stderr. The [solver](../../src/3rd%20party/ode/ode/src/lcp.cpp) reports this while solving contact constraints. The last column of the startup tables counts occurrences across the run, including the restart. No gameplay assertion or process failed on those runs. [The Windows trials](load/results/headless-ode.json) captured this warning on WARP and NullRenderer too. The tests do not establish that all contacts resolve identically. The solver is unchanged.

## Native Linux feasibility

The [CMake build](native/README.md) now links standalone GNS V12 on Windows and Linux. Both the physics and transport tests passed on x86-64 with MSVC and GCC. Clang also passed the CPU test without the network package. The 100 steps reproduced y = 5.04595 and vertical speed = −9.81, with zero contacts in the air and one sphere/plane contact of depth 0.25 after repositioning.

On the offline Wine QA map two native Ubuntu ELF64 S3Load peers joined the Windows server alongside one full Windows game. During the 8-second hold both peers received AI updates. Both leaves were acknowledged with no unexpected disconnect, event error or lease conflict. In a separate Wine run the full game travelled to Bar and back, saved, restarted both processes and reconciled ownership with PostgreSQL. These are interoperability checks. The early probes below record the starting point of the port.

Local probes used GCC 13 on x86-64 Ubuntu 24.04 under WSL. Only the probes ran as Linux binaries. The Docker world above still runs through Wine.

* The unmodified workload [join](load/join.cpp) and [state](load/state.cpp) sources linked into an ELF test. It matched the QA client's protocol and message table, formed 60 HELLO messages and delivered 6,060 synthetic position packets to 59 peers each in memory. The test supplied the send function and set the ready flag locally. It exercised neither sockets nor game clients.
* Removing the two Windows DLL import attributes from a local copy of [load.cpp](load/load.cpp) let GCC compile all three workload files in C++20 mode. Linking still needed `GameNetworkingSockets_Init`, `GameNetworkingSockets_Kill` and `SteamNetworkingSockets_LibV12`. The bundled import library targets Windows. A native standalone library matching the interface is the next test for direct connections.
* A subset of the bundled single-precision ODE built with a small compatibility header for Microsoft compiler and math names. A falling body reached y = 5.04595 and vertical speed = −9.81 after 100 QuickStep calls of 10 ms from y = 10. This leaves contacts and game physics untested. LuaJIT's `lj_alloc.c` compiled to an ELF object using `mmap`. The custom Windows pool and its startup and telemetry calls still need a platform boundary.
* Eight engine translation units across core, startup, scheduling, server, transport, collision and physics stopped at the shared [MSVC runtime check](../../src/xrCore/xrCore.h) and [Windows headers](../../src/xrCore/xrCore_platform.h). The [null renderer](../../src/xrGame/xrRazom/server/xrr_null_renderer.h) still inherits the DX11 interface. The Windows build links R4 even when it creates no graphics device.

## Native Linux game

The [native build](native/README.md#native-engine-libraries) links a Linux x86-64 AVX executable for both game roles. The same game loop owns AI updates, collisions, inventory and scripted travel. It reads a Windows-created GAMMA save using the bundled LuaJIT bytecode format. Native xrCore provides mapped archive access, path handling, pthreads, timing and oneTBB. The game links the standalone GameNetworkingSockets library for direct IP. Windows and Linux builds now read [one build suffix](native/build-tag.txt). A negative test rejected the untagged server during HELLO before that correction.

The [offline driver](native/README.md#offline-game-tests) checks the real executable in `/proc`, loaded modules, world ticks, zero frame submissions, NPC hearing, Lua travel results, both checkpoint files and ownership in PostgreSQL 16. The graphical Windows variant checks GPU initialization, a matching run ID, the full game test result and the acknowledged disconnect in the Windows log. It uses a local UDP bridge over Docker exec and measures only the Linux processes inside the container.

[Measurements for both runs](load/results/native-linux.json) were taken with Ubuntu 24.04 in Docker Desktop, staged compact QA data, two maps and a temporary PostgreSQL 16 database. The native run started Cordon in 13.237 s and joined with the headless game in 13.232 s. Initial PSS was 1,254 MiB for the map and 1,111 MiB for the client. Two additional S3Load peers exchanged events and both received the disconnect acknowledgement. Their saved characters continued to occupy slots. The combined test uses three slots so the traveller can return. Bar started in 14.225 s. Travel took 11.711 s out and 10.965 s back. Restart took 13.134 s for Cordon and 13.834 s for the client. The container peak including cache was 4,540 MiB. One ODE LCP warning was recorded. No process loaded an optional media or graphics module. Data staging was timed separately. The build used the bundled LuaJIT even on the diagnostic image with extra packages installed.

**24 December 2026.** A complete Windows DX11 peer joined native Cordon, travelled to Bar and back, saved, cleanly exited and rejoined after both processes restarted. Inventory, marker, cash, ammunition, condition, health and database ownership survived. Cordon started in 13.638 s with server PSS 1,254 MiB. The graphical peer answered in 24.561 s. Travel took 14.136 and 14.244 s from request to answer. The server and peer restarted in 12.833 and 24.515 s. These are individual timings on one host. The bridge and graphics configuration affect them.

**Scope of that exercise.** It started two maps directly, with a temporary PostgreSQL, local files and direct-IP QA traffic. The 60-participant measurements in this document were made on Windows.

**60 participants on Linux, 25 December 2026.** Four maps in one container on the owner's computer, 120 seconds. [60 network clients that run around](load/results/crowd-linux.json): 40 ticks per second on every map, 0.85 to 0.92 cores and 0.8 to 0.9 GiB of private memory for each. [56 of them with four full clients](load/results/hybrid-linux.json), which traded ten times, fought, delivered a task and went to Bar and back four times: 39.8 to 40 ticks per second, 0.89 to 0.99 cores, the same memory. The longest tick around a save was 72 ms in the median and 107 ms at most. The first attempt lost Agroprom twice: the QA world still had a build from before X51. Both drivers now install the current build first, as `checks.py` always did.

**25 December 2026.** The ordinary coordinator runs on Linux with its lasting database, and so do [the same checks](ONLINE.md#on-linux) as on Windows. The first full run found what a short trip had not: a map fell whenever a boar or a snork was stopped in the middle of an attack on the run (X48). The next one was an NPC who was calmed down while crouching (X51).

**OpenXRay.** [OpenXRay](https://github.com/OpenXRay/xray-16) has a working Linux platform layer and a modular CMake build. Its [Anomaly support issue](https://github.com/OpenXRay/xray-16/issues/1373) was still open at review. We used its separation of filesystem mappings, threading and backend selection as design references. Keeping the current Monolith and xrRazom code also retains the GAMMA script and save compatibility exercised here.

## Remaining dependencies

A live Windows sample with the complete installation had 40 mapped modules per process including the game executable. The client and the map had no main window. Standard Windows libraries including `USER32`, `GDI32`, `IMM32`, `WINMM`, `SHELL32` and `DBGHELP` are still present. A loaded system library alone does not demonstrate a drawing device. The device check combines startup and draw counters, optional module names and the cross-check with a drawing client.

* The clock, frame scheduler, camera, HUD transforms, weather state, game graph, AI lighting, collision mesh and skeletal animations participate in simulation. The renderer interface still has a logical viewport, a CPU model pool and a resource registry. No GPU objects are created in stage 6.
* The game still resolves translations and atlas dimensions. Lua reads them for dialogue, inventory, trade, missions and network messages. Emitters need timing, attenuation, occlusion and sound types. Dropping those paths changes what NPCs hear. Loading a model, particle or audio header lazily can move work to its first use.
* The Windows executable still uses the Visual C++ runtime, Win32 scheduling and GameNetworkingSockets. A diagnostic switch or a drawing player can select the real renderer there. The Linux executable accepts only the windowless stage 6 engine roles. Both preserve CPU simulation data.
* Only `--headless-only` changes what is provisioned. Standard installations can still have unused texture or DLL files on disk. The optional second pass removes display data from selected stock archives. Other stock archives, font metrics and fallback sounds and meshes remain. New mod sets need their own tests before reducing that list.

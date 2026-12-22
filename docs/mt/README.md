# Multithreading track

`develop-mt` runs themrdemonized's multithreaded Modded Exes engine
(upstream branch `main`), merged in release by release. This folder holds what the track
*decides* and what each merge *did*. How the MT engine *behaves* lives in `docs/engine/` with the
rest of the engine knowledge, so each fact has one home.

| Doc | What it holds |
| --- | --- |
| [decisions.md](decisions.md) | Standing decisions with their reasons and reopen criteria, plus the open unscheduled items |
| [upstream/00_plan.md](upstream/00_plan.md) | The merge procedure: what to merge, prescribed conflict resolutions, the checks every batch runs, the batch-doc template |
| [upstream/known_defects.md](upstream/known_defects.md) | Upstream and xrRazom defects found across the merges that still hold, are fixed, or were withdrawn |

One record per merged release: what it brought, the conflicts, what touches xrRazom, the test
gate. **†** = not confirmed in-game.

| Release | Notable |
| --- | --- |
| [01_2026.7.6.md](upstream/01_2026.7.6.md) | overlap checks, defects noted |
| [02_2026.7.13.md](upstream/02_2026.7.13.md) † | pseudogiant stomp-dodge conflict, car rework |
| [03_2026.7.22.md](upstream/03_2026.7.22.md) | FS_Path publish-then-leak conflict, loading and reload callbacks |
| [04_2026.7.31.md](upstream/04_2026.7.31.md) | dynamic PDA tabs, upgrade-driven scopes, texture reload defects |
| [05_2026.8.9.md](upstream/05_2026.8.9.md) | `move_to_slot` activation byte, AI binds, Lua mouse hooks |
| [06_2026.8.16-8.17.md](upstream/06_2026.8.16-8.17.md) | actor visibility move, DXML/font/frameline UI |
| [07_2026.9.12.md](upstream/07_2026.9.12.md) | sound hooks, the destroy queue under the before-render lock, `jit.profile` |
| [08_2026.10.11.md](upstream/08_2026.10.11.md) | merged `91ae14ff9`: spawn-overlay fingerprint, `axr_main` ordering |
| [09_2026.11.27.md](upstream/09_2026.11.27.md) | merged `e42b7a15b`: five releases in one merge, the v145 toolset, attachments |
| [10_2026.12.19.md](upstream/10_2026.12.19.md) † | merged `cc812ec42`: DLSS/Streamline + FSR3, SSS 24/24.1 & Shader Bus, grass instancing, upstreamed X6/X42/X43/X44 |
| [11_2026.12.21.md](upstream/11_2026.12.21.md) † | **merged `9f50e8f16` on `upstream/modded-exes-2026.12.21`, not built or tested**: CPU affinity to P-cores / X3D, the bone lock taken before the early-out, grass shadows from local lights, DX8/DX9 fixes |

MT engine behaviour, by subject:
- [threads-timing.md](../engine/threads-timing.md): the frame and its worker threads; which xrRazom
  code runs on a worker; the threading console variables and what diverges between machines; the
  level loader; frame time during a join; merging the MT upstream.
- [mirror-npcs.md](../engine/mirror-npcs.md): NPC refresh (crows, the scheduler interval,
  `CalculateBonesThread` and the host's bubbles around peers), and actor-anchored sites.
- [networking.md](../engine/networking.md): the network threads, the dispatch pumps, and the gates
  around a level transition.

The July 2026 stage plans, diagnoses and agent prompts that used to live here were deleted after
their facts had been re-checked against the code and moved into the docs above. `git log --
docs/mt/` still has them.

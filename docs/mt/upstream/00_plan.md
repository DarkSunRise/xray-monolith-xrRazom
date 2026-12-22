# Upstream Modded Exes MT — release-by-release merge procedure

How `develop-mt` takes an upstream MT release. Used for every merge since 2026.7.6; the latest is
2026.12.21 ([`11_2026.12.21.md`](11_2026.12.21.md)). Defects still open:
[`known_defects.md`](known_defects.md).

Goal: bring `develop-mt` to the newest MT release by merging, not cherry-picking, so "based on
2026.x.y" means every commit of that release is an ancestor of our tree. One release = one merge
commit, documented in its own `NN_<release>.md` next to this file. Why merges and not cherry-picks:
[decisions.md](../decisions.md), "Upstream is merged release by release".

**Agents never contact upstream** — no issues, PRs, comments or reviews on
`themrdemonized/xray-monolith`. Upstream defects found during a merge are recorded in that
release's doc and in `known_defects.md`; what to do with them is the user's call.

## 1. Rules that hold for every merge

- Upstream: `themrdemonized/xray-monolith`, branch `main` (remote `themrdemonized`). Since 2026.12.19
  it is the MT line and the release tag sits on its head, so the tag's commit is the merge target.
  The single-threaded line is `main-legacy`; never merge it. Before 2026.12.19 the MT line was
  `all-in-one-vs2022-wpo-mt` and the tags sat on the ST branch.
- **Review the net diff.** An upstream range can carry pull-merges that a later commit reverts; read
  `git diff <prev MT target> <MT target>`, not the commit list alone.
- "No GAMMA mod uses X" in a release doc means the local GAMMA install (`D:\GAMMA`), which may
  predate the release. Rely on each doc's "fires on mirrors / host-only" note, not on the absence of
  users.

## 2. Releases merged

2026.7.6 → 9.12 ran as seven batches on one branch, `upstream/modded-exes-2026.9.12` (B6 paired
8.16 with 8.17, whose `b07fff623` reverts 8.16's slaxml change), docs `01`–`07`. 2026.10.11 followed
as one merge, doc `08`. 2026.11.9 → 11.27 (five releases) is one merge recorded as 11.27, doc `09`.
2026.12.19 and 2026.12.21 are one merge each, docs `10` and `11`. `git bisect --first-parent` walks the
merge commits if a regression needs locating.

## 3. Mechanics per merge

The merge lands on `upstream/modded-exes-<release>`, cut from `develop-mt`: one merge commit per
release, built and tested by the user. After the user's test `develop-mt` is fast-forwarded to
**exactly the tested tip**. `develop-mt` is frozen while the branch is open. If it moved anyway,
`--ff-only` fails — stop and ask the user; never redo the merge on `develop-mt` and land an
untested commit.

```
git fetch themrdemonized --tags
git switch upstream/modded-exes-<release>
git merge --no-ff <MT target> -m "merge(upstream): main <sha> = release <release>"
# resolve (§4), check (§5), commit; user builds + tests
git merge-base --is-ancestor <tag> HEAD && git merge-base --is-ancestor <MT target> HEAD
# after the user's test:
git switch develop-mt && git merge --ff-only upstream/modded-exes-<release>
```

Both ancestry checks must pass: that is the literal meaning of "based on". From 2026.11.27 upstream
releases from `dev-mt`, and the tag can sit a README-only commit past the MT head; then the MT target
alone is checked, and the release doc names the tag's extra commit.

## 4. Conflicts — standing resolutions

**README.md (every merge).** Our README is xrRazom's; upstream's lives in `README-modded-exes.md`.
Resolve with `git checkout --ours README.md`, then, **in Git Bash** (PowerShell 5.1 re-encodes
redirected output with a BOM): `git show <MT target>:README.md > README-modded-exes.md`. That file
then carries upstream's changelog for the release doc.

**Sites resolved once that a later upstream change can conflict again:**
- `FS_Path::_set` (`xrCore/LocatorAPI_defs.cpp`): keep **publish-then-leak** — assign the new
  `m_Add` / `m_Path`, never `xr_free` the old ones (`xr_free` nulls the pointer, which reopens the
  NULL window of the `$level$` rebind race). Upstream's shape for the rest of the file is taken
  ([`03_2026.7.22.md`](03_2026.7.22.md)).
- `CPseudoGigant::stomp_player` (`ai/monsters/pseudogigant/pseudo_gigant.cpp`): the caller keeps
  `if (pA != Actor()) return;`, and the jump / fall test lives in `CPseudoGigant::actor_dodges_stomp`,
  shared with the peer's no-mirror fallback in `xrr_apply_monster_ability_effect`
  (`net/xrr_rpc_monster_ability.cpp`) ([`02_2026.7.13.md`](02_2026.7.13.md)).
- `CModelPool` (`Layers/xrRender/ModelPool.{cpp,h}`): ours whole, plus upstream's additions that
  do not lock. Upstream's own `PoolLock` (2026.11.27) takes its two locks in opposite orders in
  `Discard` and `Instance_Register` ([`09_2026.11.27.md`](09_2026.11.27.md)).
- `SPAWN_VERSION` (`xrServerEntities/xrServer_Objects.h`): upstream's value, unchanged. The
  modular-scope byte is a trailing field of `CSE_ALifeItemWeapon::STATE_Write`, read whenever bytes
  remain (row S1 of [upstream-divergence.md](../../engine/upstream-divergence.md#formats)); keep it
  the last write and the last read of that class when upstream adds a weapon-STATE field. An upstream
  bump to 129 that adds a weapon-STATE field read at `> 128` misreads the saves xrRazom stamped 129
  (2026-09-26…11-11): decide that merge on its own.

## 5. Checks every merge runs

1. **Our lines survived** in every auto-merged overlap file. With `M` the merge commit and `<prev>`
   the previous MT target:
   ```
   git diff <prev> M^1 -- <f> | grep '^[+-]' | grep -v '^+++\|^---'
   git diff <MT target> M -- <f> | grep '^[+-]' | grep -v '^+++\|^---'
   ```
   The two outputs must match. This proves our lines survived — **not** that behaviour is unchanged
   (`enemy_manager.cpp` passed it in 8.16 and still interacted), so step 4 is not optional.
2. **New source files are in the projects.** `check-cpp` (`cl /Zs`) cannot see a `.cpp` missing
   from a vcxproj — that only shows as unresolved externals at the user's build:
   `git diff --diff-filter=A --name-only <prev> <MT target> -- 'src/*.cpp' 'src/*.c'`, each checked
   against the merged `.vcxproj`.
3. `.\check-cpp.ps1` on touched engine TUs (standing permission); luajit parse-check every changed
   companion script.
4. **Semantic merge** — for every function both sides touched, and every place our code hand-copies
   upstream logic, read the merged result. A three-way merge keeps a deletion silently.
5. **New Lua callbacks and binds** (`callbacks_gameobject.script`, `script_game_object*.cpp`): for
   each, does it fire for a mirror NPC or a peer avatar, and on which machine? A GAMMA mod reacting
   to a new callback on the peer is new hook surface — record it in `docs/gamma/HOOK_SURFACE.md`.
6. **Conflict resolutions.** `git show --cc M -- src/` lists the hunks that differ from both
   parents. Only this shows a resolution that kept the wrong side.
7. **Single-viewer assumptions** in adopted upstream code: code that is right for one camera or one
   `Actor()`, and degrades co-op silently with no crash. Grep the release's `+` lines for
   `vCameraPosition|CalcSSA|GetPerceivedDist|ViewBase|listener_position|Actor()|CurrentEntity`.
   Classify each hit as camera-anchored, actor-singleton or type test
   ([actor-and-avatar.md](../../engine/actor-and-avatar.md)). The bones thread centred on the host
   camera was this kind.
8. **Frame-core placement**, when the release touches `device.cpp`, `EngineThreading.cpp`,
   `Level.cpp`, `MainMenu.cpp`, `xr_object_list.cpp` or `CustomMonster.cpp`. Check that `xrr_tick` is still called only
   from `CLevel::OnFrame`, ahead of `inherited::OnFrame`, that `CLevel::OnFrame` still runs on the main
   thread on paused frames, that `CMainMenu` still registers in `seqFrame` for the app's life at a
   priority below the level's (`xrr_menu_tick` relies on running behind `CLevel::OnFrame`), and that
   `dispatch_pending` is still unreachable from
   `Sheduler.UpdateDeferred`. Check that nothing of ours runs on a worker beyond the table in
   [threads-timing.md](../../engine/threads-timing.md#xrrazom-code-on-worker-threads).
9. **Changed virtual signatures:** grep `src/xrGame/xrRazom/` for overrides. A stale override
   silently stops overriding.
10. **New projects:** upstream maintains only `engine-vs2022.sln`, which we delete. Add a new
    project's entry, its xrEngine dependency and its config rows to `src/engine.sln` by hand, or the
    link fails (LNK1181).
11. **Our vanilla fixes survived.** The fixes below are ours and upstream lacks them; a merge that
    touches the function can silently drop one (each commit body has the mechanism).
12. Before calling anything a regression, check that the code is compiled in (`#ifdef`, project
    defines) and enabled (cvar default).
13. User builds (`build.ps1`, then `build_gamma.ps1`) — never unprompted.
14. In-game gate: solo (vanilla behaviour unchanged), host + 1 peer vanilla, host + 1 peer GAMMA.
    One run puts the peer 400 m or more from the host and watches an NPC fight it: a single-viewer
    regression never crashes, and a peer standing near the host never shows it.
15. Write `NN_<release>.md` (§6) before the next merge starts.

**Vanilla fixes we carry that upstream MT lacks** (checked against `707ca7680`, 2026.11.27; † = not
run in-game):

| Fix | Function (file) | Commit |
| --- | --- | --- |
| `PoolLock` around `Pool` / `Registry` / `ModelsToDelete` | `CModelPool::Create`, `Delete`, `Discard`, … (`Layers/xrRender/ModelPool.cpp`) | `2455735d6` |
| Publish-then-leak on rebind | `FS_Path::_set` (`xrCore/LocatorAPI_defs.cpp`) | `8c21404f6` |
| Event pack flushed before 16 KB on a parent destroy | `append_packed` (`xrServer_process_event_destroy.cpp`) | `17577c849` |
| A mis-framed event pack is rejected | `NET_Event::import` (`xrGame/NET_Queue.h`) | `17577c849` |
| A dialog unregisters from the main-menu holder too | `CUIDialogWnd::~CUIDialogWnd`, `CDialogHolder` (`ui/UIDialogWnd.cpp`, `UIDialogHolder.cpp`) | `bae7a52a3` |
| Gamma ramp on another adapter's monitor | `GetContainingOutput` failure path (`Layers/xrRender/xr_effgamma.cpp`) | `f4f1c5d87` |
| Sequencer forward target resolved live † (no MT run recorded) | `CUISequencer` (`ui/UIGameTutorial.cpp`), `CInput::ReceiverBelow` (`xrEngine/Xr_input.cpp`) | `059b4ab01` |
| Edit box commits on an outside click | `CDialogHolder` mouse path, `CUIWindow::GetKeyboardFocus` | `dcacad3ac` |
| `start` refused while a quit is queued † | `CCC_Start` (`xrEngine/xr_ioc_cmd.cpp`) | `bf3e15315` |
| Modular scope index persisted | `CSE_ALifeItemWeapon::STATE_Read` / `STATE_Write`, `CWeapon::net_Spawn` | `af1ec8f78` |
| Script no-file cache as a set | `CScriptEngine` (`xrServerEntities/script_engine.*`) | `b99d05f98` |
| No `#include "../actor.cpp"` | `ui/UIMotionIcon.cpp` | `8f0b48544` |
| Negative stagger factor clamped | `CActor::lock_accel_from_monster_hit` (`Actor.h`) | `0fbaa748c` |
| Best-item cache cleared on drop | `ai_stalker_fire.cpp` | `46937320f` |
| Null guards | `CWeapon::UpdateXForm` (`9a008ec94`), `Torch.cpp` detach (`26d061aac`), `CMemoryManager::make_object_visible_somewhen` †, `xr_time.cpp` (`8385f8992`), `map_location.cpp` (`fefa0a6e8`), poltergeist `Actor()` checks (`53c875c4c`), `client_spawn_manager.cpp` `no_warning` (`5857c05f8`) | as listed |

## 6. Release document template — `NN_<release>.md`

```
# <release> — merged <date> as <merge sha>
Upstream range: <prev MT target>..<MT target>  (<N> commits)
## Worth using or noting        — new binds/callbacks/cvars/fixes we can or should adopt
                                  (e.g. a lever that replaces one of our workarounds), and
                                  anything that changes an assumption we rely on; one line
                                  each, sha + what it gives us + use now / note for later
## What upstream changed        — by theme, one line per commit group, commit shas
## Overlap files                — each file: result of §5.1
## Conflicts                    — file, resolution, why
## Must land with the merge     — own commits the user build needs (adaptations, compile fixes)
## Behaviour touching xrRazom   — callbacks/binds on mirrors/avatars, cvars, script changes
## Upstream defects found       — what, where, how we handled it (never reported by an agent)
## Our follow-up commits        — sha + one line (fixes of upstream defects, adaptations)
## Test gate                    — builds, solo/vanilla/GAMMA results, open issues
```

## 7. After each merge

- Mark the release doc implemented and add its row to the release table in `docs/mt/README.md`.
- Say "based on upstream release <release>" where a reader looks for the base (the root README's
  opening section, `README-modded-exes.md` header).
- Move the release doc's open defects into `known_defects.md`.

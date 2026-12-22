# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

xrRazom is a peer-to-peer co-op networking layer bolted onto STALKER Anomaly (xray-monolith engine). Its own code lives in `src/xrGame/xrRazom/` (C++) and `xrRazom/gamedata/scripts/` (Lua), and it modifies engine files where that is the right place — added methods (e.g. `CWeaponMagazined::RefillMagazineForMirror`), gated branches (e.g. the mirror path in `CAI_Stalker::OnItemDrop`), engine fixes, and engine features.

**The project rules are in [CONTRIBUTING.md](CONTRIBUTING.md); read it before the first change in a session.** How the C++ is cut, the engine boundary, adding a message, the handshake, `u64` in Lua and the Lua side are in [docs/guides/code_architecture.md](docs/guides/code_architecture.md). Terms: [docs/glossary.md](docs/glossary.md). This file keeps only the one-line form of each rule, plus what applies to an agent alone.

## Rules in one line each

- **Branch:** all work is on `develop-mt` (upstream `themrdemonized/main`); the single-threaded `develop` is frozen — no commits, no cherry-picks either way. MT-origin fixes (races, tick ordering, MT-only crashes) land in their own commits, never mixed with mod patches or gap fixes.
- **Engine edits:** ask "is it correct with no co-op session at all?" No → co-op hook, gated on the `bridge/xrr_bridge_core.h` predicates; an engine file includes only the `bridge/xrr_bridge_<area>.h` headers it calls, never the `core/xrr_engine_bridge.h` umbrella. Yes → engine fix or feature, ungated, own commit, a row in `docs/engine/upstream-divergence.md` in the same commit. Formats never spend upstream's version numbers. ([CONTRIBUTING.md#engine-edits](CONTRIBUTING.md#engine-edits))
- **Align with vanilla:** a sync doing markedly more than vanilla for the same visible effect, or a fix needing yet another guard/retry/defer on a hand-rolled engine substitute, is an architectural mismatch — surface it and fix the model instead of patching. Most of the commit history has been unwinding syncs that fought the engine; don't add to that pile.
- **Mod problems are triaged first:** investigate (name the mod and mechanism; the mod's source is under the GAMMA MO2 root's `mods\<name>\`, `Mo2` in `build.local.ps1`), classify (mod-specific vs general gap), then fix per class — one patch file per mod, gap fixes in their own commit. ([CONTRIBUTING.md#mod-compatibility](CONTRIBUTING.md#mod-compatibility))
- **Mirrors and avatars:** never `Local()` / `Remote()`. Use `xrr_peer_world()` inside creature-class methods, `xrr_is_npc_mirror` / `xrr_is_remote_authored` in generic code, `xrr_is_player_dummy(id)` for avatars.
- **Messages:** reuse before minting (sentinel flag, sub-action byte); a new one is four symmetric changes. ([code_architecture.md#adding-a-message](docs/guides/code_architecture.md#adding-a-message))
- **Don't cache the protocol version.** `XRR_PROTOCOL_VERSION` is canonical only in `xrr_net_handshake.cpp`; read it there.
- **`u64` netids cross Lua as decimal strings** (`core/xrr_lua_call.h`). Never `lua_pushnumber(L, (lua_Number)netid)` or a `double netid` parameter — the bug that keeps regressing.
- **Lua:** no existence guards on what always ships (`if bind_item then`, `XrrNet and XrrNet()`); `_G.MyName = value` for cross-script globals, never `setfenv`; no DLL → Lua → DLL round-trips; heavy sync logic in C++. ([CONTRIBUTING.md#scripts-and-configs](CONTRIBUTING.md#scripts-and-configs))
- **Docs:** read the matching guide (`docs/guides/README.md`) or engine doc (`docs/engine/README.md`) before changing an area. A changed mechanism, decision or known gap updates its guide in the same commit; a new engine or vanilla fact goes into the matching engine doc — not into memory. Cite code by file + function, never line number; **†** marks what was not run in-game.

## How to work here

**Push back.** If a simpler approach exists, say so. Disagreeing with the ask, out loud, before building it is wanted here. (Routine ambiguity: decide it and state the assumption — the harness already covers when to ask.)

**Simplicity first.** Minimum code that solves the problem, nothing speculative — no unrequested features, no abstractions for single-use code, no "flexibility" nobody asked for, no error handling for impossible cases. If 200 lines could be 50, rewrite it. This is *align with vanilla*, turned on your own code.

**Subagents:** allowed — review is an especially good use. Always pass an explicit `model:`: sonnet for bulk, search, and mechanical work; opus for tasks that require real thinking — never Fable. If a fan-out is going to need a big number of agents, warn the user before starting.

---

## Build & deploy

**Never run `build.ps1` or MSBuild unprompted — the user triggers builds. Run one only when the user explicitly asks for a build.**

`.\build.ps1` builds DX11-AVX, stages and deploys to every Default target; `-SkipBuild` for a script-only change. The other switches (`-Config`, `-All`, `-To`, `-Mod`, `-MCM`) are documented in the script header.

Toolchain: MSVC v145 (VS 2026), Windows SDK 10.0.26100.0 (the SDK GitHub's `windows-2025-vs2026` runner has), `/std:c++17`.  
Solution: `src/engine.sln`, project: `src/xrGame/xrRazom/xrRazom.vcxproj`.  
The steps live in `lib/` (`xrr-common`, `-compile`, `-pack`, `-stage`, `-deploy`, `-gamma`, `-fomod`); `build.ps1` / `build_gamma.ps1` / `release.ps1` are sequence and switches only.

⚠ **Install roots are per-machine and the repo guesses none.** They exist solely
in **`build.local.ps1`** (repo root, gitignored, dot-sourced by
`Initialize-XrrBuild`): `$XrrDeployTargets` — one `@{ Name; Root; Default }` row
per install — plus `$XrrGammaEnvs` (`@{ Name; Mo2; Game; Default }`) and
`$XrrGammaPeerRoot`. `build.local.example.ps1` documents every setting. **Read
`build.local.ps1` before trusting any concrete path below**, on this or any other
checkout — a fresh clone compiles and packs with no local config, and simply
never deploys.

**`-To <names>`** picks targets by name, Default or not; omit it and every
`Default` row is deployed to. A typical setup has `host` + `peer` as Default and
extra installs (a second peer, an SMB share on another machine) as opt-in rows — so
an extra install is a row rather than something hand-managed. A missing target root
is a hard error, so a deploy never silently writes nowhere; but **an opt-in target
only receives what a run names it in**, so before trusting a multi-peer log compare
`bin\AnomalyDX11AVX.exe` timestamps across the installs involved.

**GAMMA test environment:** `.\build_gamma.ps1` — same philosophy (`-SkipBuild` for script-only; `-SkipFlatten` for fast iteration; `-Mod ua,xrmpe` optional MO2 add-ons; `-Zip` release artifact) and the same `-To <names>`, over `$XrrGammaEnvs` (typically `host` Default and an opt-in row for another machine — close Mod Organizer **on that machine too**, it can't be detected from here). Host = the real GAMMA install (MO2 at the row's `Mo2`, gamePath `Game`): exes + loose companion gamedata go into `Game`, xrRazom's gamedata becomes the single top-priority MO2 mod "xrRazom Co-op". Peer = `$XrrGammaPeerRoot`, a hardlink-flattened materialization of the MO2 VFS merge, launched directly without MO2 and always driven from the first `-To` environment. Full model in the script header. The manual-build rule applies to this script too.

**Script edits:** always edit `xrRazom/gamedata/scripts/` in the repo. Never touch an install's `gamedata` directly — deploy overlays the staged tree and **prunes** every `*.script` the stage doesn't carry (configs/textures are overlaid, not pruned); any scratch file in the source dir WILL deploy. Script subfolders (`scripts/mod_patches/`) are source organisation only: `Get-XrrFlatGamedata` (`lib/xrr-common.ps1`) hoists them into a flat `scripts\` for every deploy, zip and MO2 mod, and a name clash across folders is a build error.

## Logs

Every install writes its log in place, at `<install root>\appdata\logs\xray_<windows user>.log`
(no sandbox redirect exists; the engine's `-overlaypath <dir>` re-roots `$logs$` and `$app_data_root$`,
but it has never been tried in co-op).
Resolve the roots from `build.local.ps1` — never from memory: vanilla installs =
the `Root` of the matching `$XrrDeployTargets` row; GAMMA host = the
environment's `Game` in `$XrrGammaEnvs`; GAMMA peer = `$XrrGammaPeerRoot`. A log
directory may also hold stale files from an old username — trust the freshest
mtime, not the first name match.

An install on another machine carries the **same filename** as the local ones and
its log arrives over SMB, so the `cwd="…\bin"` attribution rule below is not optional there — a remote
log is trivially mistaken for a local one once it has been copied anywhere.

⚠ **The engine TRUNCATES the log on every launch** — one `Detected CPU` header
per file, never appended. The next session destroys the previous one's evidence,
so **archive all logs before relaunching** when a run is worth keeping. The
`.bkp` beside the `.log` is the *previous* session — the only way to check
whether a warning pre-dates a change.

The on-disk log fully flushes only on clean exit (main menu → Quit, never
Alt-F4); while the game is running the most recent lines stay buffered.

Reading them:

- Attribute every line to a machine **before** reasoning — identify each install
  from its own `steam init context: cwd="…\bin"` line rather than the path you
  opened, so a stale file cannot masquerade as a fresh one.
- PowerShell matching is case-insensitive by default, and `release` contains
  `lease`. Anchor patterns on their `[xrRazom][…]` prefix; `[regex]::Matches` is
  case-sensitive when that matters.
- Read whole logs as line arrays, not as one `-Raw` blob: a `[^\r\n]*<id>[^\r\n]*`
  regex over a 3 MB string backtracks catastrophically and hangs.
- Use the `log-errors` / `log-events` skills (host), `log-health` (a long session's
  health, segment by segment, per level) and the `peer-session-triager` agent
  (host + peer together).

---

## Configs & assets

xrRazom's own configs, UI strings and the peer-proxy OMF animations live under `xrRazom/gamedata/` (`ls` it). The peer avatar profile is `configs/mod_system_xrr_proxy.ltx`. The vanilla unpack command and the script override chain are in [CONTRIBUTING.md#scripts-and-configs](CONTRIBUTING.md#scripts-and-configs); when hunting live script behaviour, grep the repo's layers (repo-root `gamedata/`, `3rd party mods/`, `xrRazom/gamedata/`) before unpacking anything.

**String tables are not UTF-8.** `configs/text/{eng,rus,ukr}/*.xml` are windows-1251 without a BOM; the Edit tool writes UTF-8 and corrupts every non-ASCII byte already there (all Cyrillic, and eng's `•` bullets), so a table with non-ASCII content is spliced from PowerShell in cp1251, never edited in place — the method is in [`docs/engine/config-loading.md`](docs/engine/config-loading.md#dxml-and-xml-loading). Every new string goes into eng, rus **and** ukr, and the three locales' `<string>` counts must match afterwards.

---

## Commit discipline

**Do not commit before the user has tested the change in-game.** "Implement this" ≠ "commit this". Wait for an explicit commit instruction after in-game verification. A request to "commit", "split into commits" or a "go" never covers untested pieces: leave those in the working tree and say which ones and why.

Commit subject `type(scope): lowercase summary` (`fix`/`feat`/`docs`/`refactor`/`test`, a scope such as `gamma`, `sync`, `join`, `ui`), then a prose body with the mechanism and why. A mod patch and a structural gap fix are separate commits.

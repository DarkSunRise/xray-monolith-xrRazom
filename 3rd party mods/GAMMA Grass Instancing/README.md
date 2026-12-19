# GAMMA Grass Instancing Shaders (SSS 24 + Atmospherics 2.69 Hashed Alpha)

Temporary opt-in shader/script override for **G.A.M.M.A.** installs running on
Modded Exes `2026.12.19`+, which introduced DX11 grass instancing (`v_detail::tc`
in `common_iostructs.h` + `StructuredBuffer<InstanceData>` in
`deffer_detail_{s,w}_flat.vs`).

Without these overrides, current GAMMA ships SSS 24 and Atmospherics 2.69 with
non-instanced shaders by default and fails shader compilation on load
(`error X3018: invalid subscript 'tc' / 'misc'`).

## Attribution / Sources

- **Ascii1457** — Screen Space Shaders 24 (`ScreenSpaceShaders_Update_24_Hotfix1.zip`,
  optional package `EX - Grass Instancing`, 5 shader files; superseded here by
  Atmospherics' Hashed Alpha versions of the same 5 files).
- **Hippobot** — Atmospherics 2.69 (`Atmospherics_2.69_SSS24.7z`, optional package
  `Feature Grass Instancing Support - Hashed Alpha`, 15 files).

All 15 files in `gamedata/` are copied **unmodified** from Atmospherics 2.69's
Hashed Alpha grass-instancing package (the merged GAMMA drop-in for
`190- Screen Space Shaders 24 - Ascii1457` + `290- Atmospherics Shaders Weathers and Reshade Latest - Hippobot`).

## Why these files are tracked in git

Unlike large third-party mod payloads (`FDDA`, `xAGNA`, `UA localization`), this
override is 15 plain-text files (~60 KB total) and mirrors the tracked
`3rd party mods/xAGNA/gamma/` precedent:

- Both local `release.ps1` and GitHub Actions (`.github/workflows/xrr-release.yml`)
  build Slim and Full bundles cleanly without manually uploading a package to the
  draft `Mod Packages` release or maintaining a `fetch_mods.ps1` recipe.
- Once GAMMA updates its own SSS 24 / Atmospherics packaging to enable grass
  instancing by default, users can untick the FOMOD option and this folder can be
  removed.

## Deployment

- **Release installer (FOMOD):** shipped loose (`Db = ''`) under
  `options\GAMMA Grass Instancing\gamedata\` in both **Slim** and **Full-Bundle**,
  on a dedicated install step visible only when the player selects **G.A.M.M.A.**,
  and **unticked by default** (`Optional`) so players on SSS 23 or updated GAMMA
  aren't broken.
- **Dev GAMMA environment:** `.\build_gamma.ps1 -Mod grass` deploys it as the
  optional MO2 mod `xrRazom GAMMA Grass Instancing`.
- **Fingerprint:** `$false` (contains no `mod_system_*.ltx` files; only shaders,
  2 MCM/imgui scripts, and 1 English XML text file).

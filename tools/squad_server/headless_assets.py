"""Files needed by a simulation-only installation. The donor stays intact."""
from pathlib import PurePath


def needs_graphics(flags):
    # Match the case-insensitive startup switches in xrr_headless.h.
    return bool({flag.lower() for flag in flags}.intersection(
        {"-s3_stock_loading", "-s3_render_precache", *(f"-s3_stage_{i}" for i in range(6))}))


def check_flags(flags, game, *, compact=False):
    if needs_graphics(flags) and (compact or (game / "s3-headless-only.txt").is_file()):
        raise ValueError("Renderer comparison switches require a complete installation")
    compare = any(flag.lower() in ("-s3_verify_vertices", "-s3_full_vertices") for flag in flags)
    if compare and (game / "s3-media.txt").is_file():
        raise ValueError("Vertex comparison requires the original models")


def check_maps(root, config):
    """Recheck the installed payload when flags change after provisioning."""
    flags = config.get("server_flags", [])
    for one in config["maps"]:
        check_flags(flags, root / "maps" / one["level"])


def keep(path: PurePath):
    parts = tuple(s.lower() for s in path.parts)
    if parts[:2] == ("db", "textures"):
        # Older fonts can have their INI metrics in the stock UI archive.
        return parts[-1] == "textures_ui.db0"
    if parts[0] == "bin":
        name = parts[-1]
        return not (name.startswith(("sl.", "nvngx_")) or
                    name in {"soft_oal.dll", "alsoft.ini", "discord_game_sdk.dll", "icuuc65.dll",
                             "icudt65.dll", "steam_api64.dll", "steam_appid.txt", "tbb.dll"})
    if parts[0] != "gamedata":
        return True
    suffix = path.suffix.lower()
    if parts[1] == "textures":
        return suffix in {".ini", ".ltx"}
    if parts[1] == "shaders":
        return False
    if parts[1] == "levels" and suffix in {".geom", ".geomx", ".snd_env", ".snd_static", ".ps_static", ".fog_vol"}:
        return False
    return suffix not in {".dds", ".thm", ".ogm", ".avi", ".blend", ".blend1"}

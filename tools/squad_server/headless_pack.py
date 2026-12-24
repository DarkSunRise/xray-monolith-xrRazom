"""Build a private compact donor with loose media in standard X-Ray archives.

Contains local game files. Never distribute it. Create a new destination for
each mod revision. The source installation and existing QA worlds stay intact.
"""
import argparse
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
import zlib

from headless_assets import keep


def publish(game, dest):
    """Keep the install atomic even when a Windows scanner briefly holds a file."""
    for delay in (0.1, 0.2, 0.4, 0.8, 1.6, None):
        try:
            return game.rename(dest)
        except PermissionError as error:
            if delay is None or getattr(error, "winerror", None) not in (5, 32, 33) or dest.exists():
                raise
            time.sleep(delay)


# Match compressor/build_mod.ltx. GetArchiveHeader inspects every archive
# for a level name and version when connecting, including media-only mods.
HEADER = (b"[header]\r\nauto_load = true\r\nlevel_name = s3_media\r\nlevel_ver = 1.0\r\n"
          b'entry_point = $fs_root$\\gamedata\\\r\ncreator = "Squad3"\r\nlink = ""\r\n')
MOUNT = b"$arch_dir_s3$ = false | false | $arch_dir$ | s3\\\r\n"
BLOCK = 2**20
MEDIA = {"meshes": {".ogf", ".omf"}, "sounds": {".ogg"},
         "particles": {".pg", ".pe"}, "levels": {".cform"}}


def member(path):
    if path.suffix.lower() not in MEDIA.get(path.parts[0].lower(), set()):
        return None
    # The VFS stores relative byte paths. Leave exotic names loose.
    name = "\\".join(path.parts)
    return name.encode("ascii") if name.isascii() and len(name) < 220 else None


def groups(files, budget=1024**3):
    """Keep offsets and relative seeks below the 32-bit limits of LocatorAPI."""
    group, size = [], 0
    for name, path in files:
        length = path.stat().st_size
        if not 0 < length <= budget:
            raise ValueError(f"unsupported file size for {path.name}")
        if group and size + length > budget:
            yield group
            group, size = [], 0
        group.append((name, path, length))
        size += length
    if group:
        yield group


def index_row(name, size, crc, offset):
    # CLocatorAPI::LoadArchive reads the byte count without its own u16.
    return (struct.pack("<HIII", 16 + len(name), size, size, crc) + name
            + struct.pack("<I", offset))


def write_archive(path, group):
    # Uncompressed header (666), file table (1) and data (0). The game maps
    # each entry read-only and can use it without running a decompressor.
    with path.open("xb") as archive:
        archive.write(struct.pack("<II", 666, len(HEADER)) + HEADER)
        index_size = sum(18 + len(name) for name, _, _ in group)
        archive.write(struct.pack("<II", 1, index_size))
        index = archive.tell()
        archive.seek(index_size + 8, 1)
        rows = []
        for name, source, size in group:
            archive.write(b"\0" * (-archive.tell() % 16))
            start = archive.tell()
            crc = 0
            with source.open("rb") as src:
                while data := src.read(BLOCK):
                    crc = zlib.crc32(data, crc)
                    archive.write(data)
            if archive.tell() != start + size:
                raise RuntimeError(f"file changed during packing: {source.name}")
            rows.append(index_row(name, size, crc, start))
        data_size = archive.tell() - index - index_size - 8
        archive.seek(index)
        archive.write(b"".join(rows))
        archive.write(struct.pack("<II", 0, data_size))


def verify(path, group):
    with path.open("rb") as archive:
        def check(ok):
            if not ok:
                raise ValueError(f"content verification failed in {path.name}")

        check(archive.read(8) == struct.pack("<II", 666, len(HEADER)))
        check(archive.read(len(HEADER)) == HEADER)
        key, index_size = struct.unpack("<II", archive.read(8))
        check(key == 1 and index_size == sum(18 + len(name) for name, _, _ in group))
        rows = []
        for name, source, size in group:
            length, real, stored, crc = struct.unpack("<HIII", archive.read(14))
            check(length == 16 + len(name) and real == stored == size)
            check(archive.read(len(name)) == name)
            rows.append((source, size, crc, struct.unpack("<I", archive.read(4))[0]))
        key, length = struct.unpack("<II", archive.read(8))
        check(key == 0 and archive.tell() + length == path.stat().st_size)
        for source, size, crc, offset in rows:
            check(offset == archive.tell() + (-archive.tell() % 16))
            archive.seek(offset)
            actual = 0
            with source.open("rb") as src:
                while data := src.read(BLOCK):
                    check(data == archive.read(len(data)))
                    actual = zlib.crc32(data, actual)
            check(actual == crc and archive.tell() == offset + size)
        check(not archive.read(1))


def mount_table(data):
    lines = data.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.startswith(b"$game_data$")]
    if len(matches) != 1 or b"$arch_dir_s3$" in data:
        raise ValueError("need the original fsgame.ltx")
    # Later VFS registrations override older ones. Load the mod data after
    # standard archives and before any remaining local loose overrides.
    lines.insert(matches[0], MOUNT)
    return b"".join(lines)


def build(source, dest, media=None):
    source, dest = source.resolve(strict=True), dest.resolve()
    if dest.exists() or dest.is_relative_to(source):
        raise ValueError("choose a new destination outside the donor")
    if not (source / "db/files.db0").is_file() or not (source / "gamedata/scripts/zcc_casual_coop.script").is_file():
        raise ValueError("use a complete Squad3 MT installation")
    table = mount_table((source / "fsgame.ltx").read_bytes())
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.parent.stat().st_dev != source.stat().st_dev:
        raise ValueError("use the same volume for hard links")

    def ordinary(path):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"unexpected link in donor: {path.name}")

    def failed(error):
        raise error

    files = []
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        game = Path(tmp) / "donor"
        scratch = Path(tmp) / "media"
        for area in ("bin", "db", "gamedata"):
            ordinary(source / area)
            for root, dirs, names in os.walk(source / area, onerror=failed):
                folder = Path(root)
                for name in dirs:
                    ordinary(folder / name)
                for name in names:
                    path = folder / name
                    ordinary(path)
                    rel = path.relative_to(source)
                    if not keep(rel) or name.lower() == "xrrazom_lan_id.bin":
                        continue
                    if area == "bin" and path.suffix.lower() not in (".dll", ".ini", ".txt"):
                        continue
                    key = member(path.relative_to(source / area)) if area == "gamedata" else None
                    if key and path.stat().st_size:
                        if media:
                            path = media.store(path, scratch / rel)
                        files.append((key, path))
                        continue
                    out = game / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    if area == "db":
                        os.link(path, out)
                    else:
                        shutil.copyfile(path, out)
        if not files or len({name.lower() for name, _ in files}) != len(files):
            raise ValueError("missing media or duplicate VFS names")
        # Retain physical roots for aliases even when all files are packed.
        for folder in MEDIA:
            (game / "gamedata" / folder).mkdir(parents=True, exist_ok=True)
        (game / "appdata").mkdir()
        for path in (source / "appdata").glob("*.ltx"):
            if path.name.lower() == "user.ltx" or path.name.lower().startswith(("grading_", "atmos_")):
                ordinary(path)
                shutil.copyfile(path, game / "appdata" / path.name)
        if not (game / "appdata/user.ltx").is_file():
            raise ValueError("missing user.ltx")
        (game / "fsgame.ltx").write_bytes(table)
        (game / "s3-packed-source.txt").write_text("Private headless donor\n", encoding="ascii")
        if media:
            for kind, counts in sorted(media.totals.items()):
                print("Stored", kind, counts, flush=True)
                if not counts["converted"]:
                    raise ValueError(f"helper converted no {kind} entries")
            variant = "models" if media.keep_waves else "models and waves"
            (game / "s3-media.txt").write_text("S3 v1 " + variant + "\n", encoding="ascii")
        archives = game / "db/s3"
        archives.mkdir()
        needed = sum(path.stat().st_size for _, path in files)
        if shutil.disk_usage(dest.parent).free < needed + 2**30:
            raise OSError("not enough space for a separate packed donor")
        count = 0
        for number, group in enumerate(groups(sorted(files)), start=1):
            path = archives / f"s3_{number:03d}.db0"
            write_archive(path, group)
            verify(path, group)
            count += len(group)
            print("Verified", path.name, len(group), "entries,", path.stat().st_size, "bytes", flush=True)
        publish(game, dest)
        print("PASS", count, "verified files,", needed, "input bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path, help="new directory outside the installation on the same volume")
    parser.add_argument("--media-helper", type=Path,
                        help="local headless_media.dll built from this tree to keep only CPU model and sound data")
    parser.add_argument("--keep-waves", action="store_true", help="use compact vertices but keep the Ogg files")
    parser.add_argument("--keep-lods", action="store_true", help="retain drawing detail levels for comparison")
    args = parser.parse_args()
    if (args.keep_waves or args.keep_lods) and not args.media_helper:
        parser.error("--keep-waves and --keep-lods require --media-helper")
    media = None
    if args.media_helper:
        from headless_media import Media
        media = Media(args.media_helper, args.keep_waves, args.keep_lods)
    build(args.source, args.dest, media)

"""Reduce selected stock X-Ray archives of a private CPU-media donor.

Use a separate directory and only trusted local game data. Never modify a
hard-linked archive. No member name is used as a path on the host filesystem.
"""
import argparse
from collections import Counter
import ctypes
import os
from pathlib import Path, PureWindowsPath
import shutil
import struct
import tempfile
import zlib

from headless_assets import keep
from headless_media import Media, chunk, model
from headless_pack import publish


MIB = 2**20
AREAS = {"levels", "textures", "meshes", "sounds", "mods"}
LEVEL_VISUALS = {".details", ".wallmarks", ".hom"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


class Codec:
    def __init__(self, path):
        self.media = Media(path)
        library = ctypes.CDLL(str(path.resolve(strict=True)))
        self.index, self.unpack, self.wave = library.s3_index, library.s3_unpack, library.s3_wave_data
        for function in (self.index, self.unpack, self.wave):
            function.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
            function.restype = ctypes.c_uint32

    @staticmethod
    def read(function, data, size):
        require(0 < size <= 256*MIB, "unexpected size")
        result = ctypes.create_string_buffer(size)
        require(function(data, len(data), result, size) == size, "archive decompression failed")
        return result.raw

    def convert(self, kind, raw):
        if kind == ".ogf":
            return model(raw, self.media.vertices)
        result = ctypes.create_string_buffer(44)
        length = self.wave(raw, len(raw), result, 44)
        require(not length or (length == 44 and result[:4] == b"S3W1"), "invalid sound information")
        return result.raw if length else raw


def exact(stream, size):
    data = stream.read(size)
    require(len(data) == size, "truncated archive")
    return data


def catalog(stream, codec):
    """The stock archives have a small header, data chunk, then a directory."""
    stream.seek(0)
    key, size = struct.unpack("<II", exact(stream, 8))
    require(key == 666 and 0 < size < MIB, "unknown archive header")
    header = exact(stream, size)
    require(b"entry_point = $fs_root$\\gamedata\\" in header, "unexpected archive mount")
    key, size = struct.unpack("<II", exact(stream, 8))
    require(key == 0, "missing archive data")
    start = stream.tell()
    end = start + size
    stream.seek(end)
    key, size = struct.unpack("<II", exact(stream, 8))
    require(key in (1, 0x80000001) and 0 < size <= 32*MIB, "missing archive directory")
    data = exact(stream, size)
    require(not stream.read(1), "unexpected extra chunk")
    if key != 1:
        require(size >= 4, "short directory")
        length, = struct.unpack_from("<I", data)
        require(0 < length <= 32*MIB, "unexpected directory length")
        data = codec.read(codec.index, data, length)
    rows = []
    pos = 0
    while pos < len(data):
        require(pos + 18 <= len(data), "short directory row")
        n, real, stored, crc = struct.unpack_from("<HIII", data, pos)
        require(16 < n < 1024 and pos + 2 + n <= len(data), "invalid directory row")
        name = data[pos+14:pos+n-2]
        offset, = struct.unpack_from("<I", data, pos+n-2)
        require((not stored and not real) or
                (0 < stored <= 256*MIB and 0 < real <= 256*MIB and start <= offset <= end - stored),
                "archive entry outside the data chunk")
        rows.append((name, real, stored, crc, offset))
        pos += n + 2
    return header, rows


def selection(name):
    if name.endswith(b"\\"):
        return "copy"
    path = PureWindowsPath(name.decode("cp1251", "replace").lower())
    require(path.parts and not path.anchor and ".." not in path.parts, "unexpected VFS entry")
    if not keep(PureWindowsPath("gamedata") / path):
        return "omit"
    if path.parts[0] == "levels" and path.suffix in LEVEL_VISUALS:
        return "omit"
    if path.suffix in (".ogf", ".ogg"):
        return path.suffix
    return "copy"


def transform(row, stream, codec, stats):
    name, real, size, crc, offset = row
    how = selection(name)
    if how == "omit":
        stats["visual_files"] += 1
        stats["visual_bytes"] += size
        return None
    if not size:
        return row[:4], b""
    stream.seek(offset)
    payload = exact(stream, size)
    if how == "copy":
        return row[:4], payload
    raw = payload if size == real else codec.read(codec.unpack, payload, real)
    require(zlib.crc32(raw) == crc, "bad source CRC")
    saved = codec.convert(how, raw)
    if len(saved) >= real:
        return row[:4], payload
    stats["models" if how == ".ogf" else "waves"] += 1
    return (name, len(saved), len(saved), zlib.crc32(saved)), saved


def reduce_archive(src, dest, codec):
    """Retain the original path order, directory markers, aliases and level header."""
    stats = Counter()
    with src.open("rb") as source, dest.open("x+b") as output:
        header, rows = catalog(source, codec)
        output.write(chunk(666, header))
        size_pos = output.tell() + 4
        output.write(chunk(0, b""))
        seen, directory = {}, []
        for row in rows:
            name, real, size, crc, offset = row
            key = (offset, real, size, crc, selection(name))
            if key not in seen:
                data = transform(row, source, codec, stats)
                if data is None:
                    continue
                (_, n, length, check), payload = data
                if length:
                    output.write(b"\0" * (-output.tell() % 16))
                    pos = output.tell()
                    output.write(payload)
                    output.seek(pos)
                    require(exact(output, length) == payload, "archive verification failed")
                else:
                    pos = 0
                seen[key] = (n, length, check, pos)
            directory.append((name, *seen[key]))
        require(directory, "empty archive")
        end = output.tell()
        output.seek(size_pos)
        output.write(struct.pack("<I", end - size_pos - 4))
        output.seek(end)
        output.write(chunk(1, b"".join(struct.pack("<HIII", 16+len(name), real, size, crc) + name
                                       + struct.pack("<I", offset)
                                       for name, real, size, crc, offset in directory)))
        require(catalog(output, codec) == (header, directory), "archive directory changed")
        stats.update(archives=1, files=len(directory), original=src.stat().st_size, stored=output.tell())
    return stats


def build(source, dest, codec):
    source, dest = source.resolve(strict=True), dest.resolve()
    require(not dest.exists() and not dest.is_relative_to(source), "choose a fresh directory outside the donor")
    require((source / "s3-media.txt").read_text("ascii").strip() == "S3 v1 models and waves" and
            (source / "s3-packed-source.txt").is_file() and (source / "db/s3/s3_001.db0").is_file(),
            "need the private CPU-media donor with sound information")
    dest.parent.mkdir(parents=True, exist_ok=True)
    require(source.stat().st_dev == dest.parent.stat().st_dev, "use the same volume for hard links")

    def ordinary(path):
        require(not path.is_junction() and not path.is_symlink(), "unexpected link in donor")

    def failed(error):
        raise error

    total = Counter()
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        game = Path(tmp) / "donor"
        for area in ("db", "bin", "gamedata", "appdata"):
            ordinary(source / area)
            for root, dirs, names in os.walk(source / area, onerror=failed):
                folder = Path(root)
                if area == "appdata":
                    dirs.clear()
                for sub in dirs:
                    ordinary(folder / sub)
                target = game / folder.relative_to(source)
                target.mkdir(parents=True)
                for name in sorted(names):
                    path = folder / name
                    ordinary(path)
                    out = target / name
                    if area == "db":
                        if folder.parent == source / "db" and folder.name in AREAS and path.suffix.lower() == ".db0":
                            stats = reduce_archive(path, out, codec)
                            total.update(stats)
                            print("Verified", folder.name, stats["files"], "entries,", stats["stored"], "bytes", flush=True)
                        else:
                            os.link(path, out)
                    elif name.lower() != "xrrazom_lan_id.bin" and (area != "appdata" or path.suffix.lower() == ".ltx"):
                        shutil.copyfile(path, out)
        for name in ("s3-packed-source.txt", "fsgame.ltx"):
            ordinary(source / name)
            shutil.copyfile(source / name, game / name)
        require(total["models"] and total["waves"] and total["visual_files"], "missing stock archives")
        (game / "s3-media.txt").write_text("S3 v1 models and waves + base\n", encoding="ascii")
        publish(game, dest)
    print("PASS", dict(sorted(total.items())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="donor made by headless_pack.py with --media-helper")
    parser.add_argument("dest", type=Path, help="new directory outside the donor")
    parser.add_argument("--media-helper", type=Path, required=True, help="trusted local build of headless_media.dll")
    args = parser.parse_args()
    build(args.source, args.dest, Codec(args.media_helper))

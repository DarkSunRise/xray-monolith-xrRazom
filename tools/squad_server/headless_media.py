"""Optional simulation media for private headless archives only.

The engine still addresses the same VFS names. Convert only understood OGF
subchunks and standard 44100 Hz sources. No input files are modified.
"""
import ctypes
from pathlib import Path
import struct


def chunks(data):
    pos = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError("truncated chunk header")
        key, size = struct.unpack_from("<II", data, pos)
        pos += 8
        if pos + size > len(data):
            raise ValueError("truncated chunk")
        yield key, data[pos:pos+size]
        pos += size


def chunk(key, data):
    return struct.pack("<II", key, len(data)) + data


def model(data, vertices, depth=0):
    """Preserve all original bytes except recognized vertex payloads and their lengths."""
    if depth > 16:
        return data
    try:
        sections = list(chunks(data))
        headers = [part for key, part in sections if key == 1]
        if len(headers) != 1 or len(headers[0]) < 2 or headers[0][0] != 4:
            return data
        kind = headers[0][1]
        result = []
        for key, part in sections:
            if key == 3 and kind in (4, 5):  # skeleton geometry, progressive or static
                part = vertices(part)
            elif key == 9 and kind in (1, 3, 10):  # hierarchy, animated or rigid skeleton
                # High bit marks a compressed chunk. Pass it through verbatim.
                part = b"".join(chunk(i, raw if i & 0x80000000 else model(raw, vertices, depth+1))
                                for i, raw in chunks(part))
            result.append(chunk(key, part))
        return b"".join(result)
    except ValueError:
        return data  # malformed or unknown container, keep the original


class Media:
    def __init__(self, library: Path, keep_waves=False):
        self.keep_waves = keep_waves
        helper = ctypes.CDLL(str(library.resolve(strict=True)))
        self.convert = helper.s3_vertices
        self.convert.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        self.convert.restype = ctypes.c_uint32
        self.info = helper.s3_wave
        self.info.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
        self.info.restype = ctypes.c_uint32
        self.totals = {}

    def vertices(self, data):
        if len(data) < 8:
            return data
        target = ctypes.create_string_buffer(len(data))
        n = self.convert(data, len(data), target, len(data))
        if not n:
            return data
        if n >= len(data) or target[4:8] != data[4:8]:
            raise RuntimeError("inconsistent compact vertex count")
        return target[:n]

    def store(self, path, scratch):
        suffix = path.suffix.lower()
        size = path.stat().st_size
        if size > 2**30:
            return path
        if suffix == ".ogf":
            data = model(path.read_bytes(), self.vertices)
        elif suffix == ".ogg" and not self.keep_waves:
            target = ctypes.create_string_buffer(44)
            n = self.info(str(path), target, len(target))
            if n and (n != 44 or target[:4] != b"S3W1"):
                raise RuntimeError("invalid wave information")
            data = target[:n]
        else:
            return path
        totals = self.totals.setdefault(suffix, dict(files=0, converted=0, original=0, stored=0))
        totals["files"] += 1
        totals["original"] += size
        if not data or len(data) >= size:
            totals["stored"] += size
            return path
        scratch.parent.mkdir(exist_ok=True, parents=True)
        with scratch.open("xb") as file:
            file.write(data)
        totals["converted"] += 1
        totals["stored"] += len(data)
        return scratch

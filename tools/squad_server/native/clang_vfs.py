"""Preserve original include spelling on case-sensitive Clang hosts."""
import json
from pathlib import Path
import sys


def directory(path, root=False):
    entries = []
    for child in sorted(path.iterdir()):
        if child.name.startswith(".") or child.is_symlink():
            continue
        if child.is_dir():
            group = directory(child)
            if group["contents"]:
                entries.append(group)
        elif child.suffix.lower() in {".h", ".hpp", ".hxx", ".inl", ".inc", ".ipp", ".c", ".cpp"}:
            entries.append({"type": "file", "name": child.name, "external-contents": str(child)})
    return {"type": "directory", "name": str(path) if root else path.name, "contents": entries}


if __name__ == "__main__":
    target = Path(sys.argv[1])
    roots = [directory(Path(arg).resolve(strict=True), True) for arg in sys.argv[2:]]
    value = json.dumps({"version": 0, "case-sensitive": False, "roots": roots})
    if not target.is_file() or target.read_text() != value:
        target.write_text(value)

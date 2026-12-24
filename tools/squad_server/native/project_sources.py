"""Read the shared source manifests without importing MSBuild or Windows SDK settings."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


def main():
    project = Path(sys.argv[1]).resolve()
    root = project.parents[1]
    units = []
    directories = {}

    def resolve(path):
        actual = root
        for name in path.relative_to(root).parts:
            if not (actual / name).exists():
                if actual not in directories:
                    directories[actual] = {p.name.lower(): p for p in actual.iterdir()}
                actual = directories[actual][name.lower()]
            else:
                actual = actual / name
        return actual

    document = ET.parse(project)
    units_xml = list(document.iterfind(".//{*}ClCompile[@Include]"))
    # In MSBuild these imports, and their paths, are relative to the project.
    for item in document.iterfind(".//{*}Import[@Project]"):
        filename = item.get("Project").replace("\\", "/")
        if filename in ("xrr_server.props", "server/xrr_server.props"):
            units_xml.extend(ET.parse(project.parent / filename).iterfind(".//{*}ClCompile[@Include]"))
    for item in units_xml:
        filename = item.get("Include").replace("\\", "/")
        if (Path(filename).name.lower() == "stdafx.cpp" or filename in sys.argv[2:]
                or filename.startswith("../3rd party/discord/")):
            continue
        if any(node.text == "true" and (not node.get("Condition") or "Release" in node.get("Condition"))
               for node in item.findall("{*}ExcludedFromBuild")):
            continue
        units.append(str(resolve((project.parent / filename).resolve())))
    print(";".join(units), end="")


if __name__ == "__main__":
    main()

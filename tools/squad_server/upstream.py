"""Rehearse an upstream merge without touching the branch, index or files.

Uses the current state of tracked files, committed or not. Exit code 1 means
that somebody has to look: conflicts, a lost server hook or a new save format.
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SERVER = "src/xrGame/xrRazom/server/"
HOOKS = (SERVER + "xrr_server_hooks.h", "src/xrEngine/xrr_server_frame.h")
PROPS = {"src/xrGame/xrRazom/xrRazom.vcxproj": r"server\xrr_server.props",
         "src/xrEngine/xrEngine.vcxproj": "xrr_server.props"}
VERSIONS = ("XRR_PROTOCOL_VERSION", "XRR_PEERS_VERSION")


def git(*args, ok=(0,)):
    done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode not in ok:
        raise SystemExit(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def hooks():
    """Functions that upstream files have to call."""
    for path in HOOKS:
        for name in re.findall(r"^[\w ]+[ *&](xrr_\w+)\(", (ROOT / path).read_text("utf-8"), re.M):
            yield name


def versions(tree):
    found = {}
    for name in VERSIONS:
        text = git("grep", "-hE", rf"\b{name}\b *=? *[0-9]+", tree, "--", "src/xrGame/xrRazom", ok=(0, 1))
        found[name] = re.findall(rf"\b{name}\b *=? *([0-9]+)", text)[:1]
    return found


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--ref", default="upstream/develop-mt")
    args.add_argument("--log", action="store_true", help="list the new commits, without merges")
    args.add_argument("--no-fetch", action="store_true", help="use the last fetched state")
    args = args.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # commit subjects hold more than a Windows code page
    remote, _, branch = args.ref.partition("/")
    if not args.no_fetch and branch:
        git("fetch", "--no-tags", remote, branch)
    ours = git("stash", "create").strip() or "HEAD"  # a loose commit, not a stash entry
    base = git("merge-base", ours, args.ref, ok=(0, 1)).strip()
    if not base:
        raise SystemExit("No common commit in this shallow clone. Run: git fetch --deepen=500 upstream")
    commits = int(git("rev-list", "--count", f"{base}..{args.ref}"))
    print(f"{args.ref}: {commits} new commits since {base[:12]}")

    if args.log:
        print(git("log", "--no-merges", "--date=short", "--format=  %h %ad %s", f"HEAD..{args.ref}"))

    changed = lambda ref: set(git("diff", "--name-only", "--no-renames", base, ref).splitlines())
    both = sorted(changed(ours) & changed(args.ref))
    result = git("merge-tree", "--write-tree", "--name-only", "--no-messages", ours, args.ref, ok=(0, 1)).split("\n")
    tree, conflicts = result[0], [line for line in result[1:] if line]
    print(f"changed on both sides: {len(both)}, in conflict: {len(conflicts)}")
    for path in both:
        print("  CONFLICT" if path in conflicts else "  merged  ", path)
    for path in sorted(set(conflicts) - set(both)):
        print("  CONFLICT", path)

    problems = len(conflicts)
    for name in hooks():
        # The definitions live in our own files. Any other mention is the call.
        calls = git("grep", "-lwF", name, tree, "--", "src", f":!{SERVER}", ":!src/xrEngine/xrr_server_frame.*",
                    ok=(0, 1))
        ours_too = calls or git("grep", "-lwF", name, ours, "--", "src", f":!{SERVER}",
                                ":!src/xrEngine/xrr_server_frame.*", ok=(0, 1))
        if ours_too and not calls:
            problems += 1
            print("LOST HOOK", name)
    for path, line in PROPS.items():
        if line not in git("show", f"{tree}:{path}"):
            problems += 1
            print("LOST PROJECT IMPORT", path)
    before, after = versions(base), versions(tree)
    for name in VERSIONS:
        if not after[name]:
            problems += 1
            print("NOT FOUND", name)
        elif before[name] != after[name]:
            problems += 1
            print("CHANGED", name, before[name], "->", after[name])
    print("Needs attention" if problems else "Clean. Build, Harness Check and one in-game run still decide.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

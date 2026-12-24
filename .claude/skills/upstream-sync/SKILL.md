---
name: upstream-sync
description: Look at what the two upstreams of this fork did, decide what to take, merge it, and find what of ours is worth giving back. Use for "what is new upstream", "merge upstream", "should we open a PR", or when a crash may already be fixed there.
---

# upstream-sync

`upstream` is Riabkov/xray-monolith-xrRazom, branch `develop-mt`: the co-op this server stands on.
`monolith` is themrdemonized/xray-monolith: the engine, which `upstream` merges release by release from
`main`. Its fixes land in `dev` first.

## Look

1. `python -B tools/squad_server/upstream.py --log` fetches, lists new commits and merges in memory.
   It reports conflicts, lost server hooks, and changes of the protocol and the save version.
2. `git fetch monolith dev main`, then
   `git log --no-merges --date=short --format="%h %ad %s" monolith/main..monolith/dev`.
3. Open pull requests and issues of both with `gh pr list` and `gh issue list`.

Read the diffs of what touches `xrGame`, `xrCore`, `xrEngine` and `gamedata/scripts`. A server draws
nothing, so skip the renderers, unless clients crash there. `upstream` writes a record of each engine
release in `docs/mt/upstream/`, and that is the fastest summary.

Ask of each change: does it fix a crash or a leak we can meet, does it touch a function we call or wrap,
does it change what a process does by default (threads, affinity, window), does it make something of ours
unnecessary? Then our own version goes.

## Take

A release about once a month, or a single fix that is needed now, by `git cherry-pick -x`.
Merge, never rebase the published branch. Then build, `Harness.ps1 -Mode Check`, all of `checks.py`,
and one `run_online.py`. Build Linux too ([how](../../../tools/squad_server/native/README.md)) and run its CTest:
a merge without conflicts can still add Windows-only code that the Linux build lacks. A new `XRR_PEERS_VERSION` needs a parser in `travel/roster.py` first.

## Give back

Good for them, not only for us. All of this has to hold:

- It is wrong or slow **without our server**, in a solo game or an ordinary co-op session.
- One concern, small, with no `s3_`, `xrr_server` or squad in it. The server itself is our idea: offer it
  only if they ask.
- The newest branch still has the problem, and no open pull request has it.
- We can say what was run and what was not. xrRazom's rule is a real host and peer session.

An engine or DXML fix goes to `monolith`, base `dev`. A co-op fix goes to `upstream`, base `develop-mt`,
by the rules of `CONTRIBUTING.md`. An engine fix belongs in `monolith`, and `upstream` gets it from there.

Prepare each on its own branch in `build/upstream-pr`, from the newest base. **Opening the pull request,
commenting or creating a fork is the owner's decision**: show the title, the text and the diff, and ask.

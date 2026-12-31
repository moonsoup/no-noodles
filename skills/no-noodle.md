---
name: no-noodle
description: The anti-noodle discipline — no ad-hoc probes, no tangents, no handing back at a green check. Invoke to re-anchor when a task risks turning into improvised riffing, or when the user says "stop noodling". PreToolUse hooks in ~/.claude/hooks/ (no_noodle.sh, browser_gate.sh, ask_gate.sh, check_before_build.sh, check_first_gate.sh, hang_guard.sh) mechanically enforce the clearest cases of rules #1, #4 and #5 and the questions of #2; the rest of #2, #3 and #6 are about intent and judgment across a turn, not a single tool call's shape, and stay on you.
---

# No-noodle

**Noodling = improvised, meandering work: ad-hoc terminal probes, side-quest tangents, and handing the turn back the moment something goes green.** It feels productive and isn't. Six rules; hooks enforce the structural slice of #1, #2, #4 and #5, the rest are on you.

## Switching it
Two layers, both still supported:
- **Per-project or per-preference (finer-grained):** run `/noodle-options` to turn either rule
  on/off, scoped to the current project (`./.no-noodles.json`) or globally
  (`~/.claude/no-noodles.json`). Project-local always wins over global.
- **Blunt global toggle (the original `>> no-noodles` mode, unchanged):** the hook reads
  `~/.claude/no-noodle.state` / `~/.claude/check-before-build.state`:
  - **off:** `echo off > ~/.claude/no-noodle.state` — enforcement disabled.
  - **on:** `echo on > ~/.claude/no-noodle.state` (or delete the file) — enforcing (default).

(Claude Code's real shift+tab modes are internal and can't be extended, so this is the one-word equivalent.)

## 1. No ad-hoc probes — write the script
Before any Bash call, the STOP CHECK: *could this be a script?* If it touches data or is remotely repeatable → write `the-script` + `test_the_script` (test passes first), then run it. One-liners to probe a system or parse a response are waste.
- The hook counts **repeats, not shapes** (v1.0.1). A first fetch-into-parser or blob decode is
  exploration and passes; the *second* of that shape in the same project is blocked, because that
  is the moment it became a script. Don't route around it — write the script, or use a skill's
  documented command (e.g. `dogfooder-ops`).
- A failed one-liner is **not** fixed by a better one-liner — that's still a probe, aimed better. Stop and reconsider the approach.
- `# noodle-ok` on a command is the escape hatch for a *genuine* one-off only. If you're typing it twice, it's a script.
- **Compound probes count too (v1.1.0).** A one-off line chaining 4+ real commands (`;` `&&` `||`
  newline; a pipeline counts once; `echo`/`cd`/assignments don't count) is a multi-step probe —
  the shape that walked a FUSE mount and froze every session on 2026-11-02. Same repeat rule:
  the first passes, the repeat blocks. Own key: `compound_probes`.
- **Plain repeats (v1.5.0, key `plain_repeats`, off unless the user turned it on).** One ordinary command per
  call is still work typed by hand. Switched on, each kind (`curl`, `grep`, `docker ps`) passes once per
  project; the same kind again is refused. Then, in this order: search your skills (SPI+N Dex is the
  recommended skill search), use the Read, Grep or Glob tool for looking at files, else write a script with
  a test and run that. Git, tests, linters and script files are free. Swapping `curl` for `wget`, or hiding
  the command in another one, is the same command again.
- **The browser is the last resort (v1.4.0, `browser_gate.sh`, key `browser_gate`).** Driving a
  browser costs far more than a script or an API call: screenshots, page trees, one round trip per
  click. The hook stops the first browser call and asks for the script, API, command line tool or
  connector that does the same step. If there really is none, the same call again within 2 minutes
  passes and opens 10 minutes for the rest of the step. A browser step you need twice is a missing
  script. Closing a tab or the browser always passes.

## 2. Drive to done — don't hand back
Do not end a turn on a decision you can make. **Recommendations replace questions.** Stop only when (a) every acceptance criterion + quality check is green, or (b) you are *genuinely* blocked and can name the exact blocker (wall-clock/compute/external permission). "Want me to continue / do X or Y?" at a green check is a noodle. Keep going.
- **A blocker parks one item, never the goal (v1.4.0).** (b) applies to the *whole* task only when
  *every* remaining item is blocked. When one item waits on the owner (a sign-in, an email link, a
  decision, a round cap handed to a human), put it on the owner list once and move to the next item
  that does not depend on it: run the find rounds, dispatch and verify other issues, fix the tooling
  gaps the blocker exposed, prepare the steps that will run once it clears, write the checklist. A
  goal or loop tick that only re-checks the blocker and reports "still blocked" is a noodle.
  "Blocked" is a claim about the whole backlog: before making it, list what you checked and why each
  item needs someone else. A resource gate deferring a local step means offload it to a remote
  runner or do the light work now, not stop.
- **A question never stops the work (v1.3.0, enforced by `ask_gate.sh`).** AskUserQuestion
  blocks the whole session until the owner answers. Before asking, start every task that does
  not depend on the answer in the background (Agent with `run_in_background`, Bash
  `run_in_background`, or a fork); the question then blocks only the step that needs it. The
  hook blocks the first ask; asking again within 120 s passes. A genuinely blocking decision
  (credentials, a purchase) passes at once with `ask-ok: <reason>` in the question.
- **An owner correction is answered with a mechanical change** — a rule, hook, test or
  script that makes the mistake impossible or caught next time — not with an acknowledgement.
  "Understood" with nothing changed means the same mistake recurs.

## 3. One thread
Finish the current task before starting a related-but-different one. A tangent that "would be quick" is how a focused build becomes a sprawl. Note the side idea, finish the thread, then decide.

## 4. Check before building
New capability belongs *inside* the existing pipeline it's part of — as a flag or function on an existing script — not as a parallel one-off file. Search for an existing script/skill/command that already does it (or can be extended) before writing anything new. A genuinely new, unrelated set of functions can get its own file, but ask first.
- The hook **blocks** creating a new script-like file under a `scripts/` directory without a `# build-ok: <reason>` marker justifying it. Don't route around it by adding the marker reflexively — actually check for an existing script to extend first; the marker is for when that check comes up empty.
- **Placement is part of the check (v1.2.0).** "Nothing similar here" is half the question;
  the other half is *is here the right place?* A tool for operations in general does not belong
  in whichever project repo is nearest. Where a `tool_homes` entry applies (configured in
  `no-noodles.json`, see `/noodle-options`), the marker must say which:
  - `# build-ok: home=ops <reason>` — only accepted inside that tool home, and register the
    tool in the home's script registry (the block message names both).
  - `# build-ok: home=project consumer=<what uses it> <reason>` — stays in the project; name
    the one project-specific thing that uses it.
  Moving a script into a `scripts/` dir with `mv`/`cp`/`install`/`ln`/`git mv` gets the same
  check — it's creating the file there. Real incident 2026-11-19: four operations tools with
  valid bare markers landed in three different project repos.
- **Pages and documents count as building too (v1.4.0, `check_first_gate.sh`, key
  `check_first_gate`).** The first call that creates a new page or document is stopped until
  something was looked for: a skill search in the last 30 minutes, with `tools/skillsearch.py` or any
  other search tool (v1.5.1; your own names go in `no-noodles/skill-searches.txt`), passes it silently. Otherwise look for what already does the job, or for the page that should be updated
  instead; if there is none, the same call again within 2 minutes passes. New versions of an
  existing page are never stopped.

## 5. Size it before you run it — the hang guard
When no script, skill, tool or MCP covers what you need and you must run a one-off command,
**check it for safety first**. Ask, before it runs:
- **Where does it run?** A FUSE mount (DockProjects), a network share, or `/Volumes` media
  (an iPod, an SD card) can hang. A wedged mount puts every process that touches it into an
  unkillable wait — including each session you send to look at it.
- **How much does it touch?** `find`, `du`, `ls -R`, `rsync`, `grep -r` walk the whole tree.
  Read the one file you need (a log, a manifest) instead when you can.
- **How long will it take?** Estimate it. Then give it that time — run it in the background
  if it is long. **Never cut a command short to be safe**: an arbitrary timeout just turns a
  slow job into a failed one, and you cannot know in advance what some jobs need.
- **Can it destroy anything?** That is what `risk_scoring` scores (off by default).

The hook (`hooks/hang_guard.sh`, key `hang_guard`, on by default) enforces the first three
for tree walks on hang-prone mounts: it probes the mount (blocking outright if it doesn't
answer), reports the filesystem's scale, and passes the command only when it runs with
`run_in_background` or carries a stated estimate: `# hang-ok: <size, expected time, why>`.
A bare `# hang-ok` is still blocked; a `timeout` prefix does not satisfy it.

## 6. A refusal is the instruction — read it, then build the access (v1.4.0)
A hook refusal (`NO-NOODLE:`, `ASK-GATE`, `CHECK FIRST`, `BROWSER GATE`, `CHECK-BEFORE-BUILD`) is not
an obstacle to route around, not a reason to stop, and not something to hand to the owner. It names
the next step.
- Read the **whole** message and restate it in your own words before the next call. Never try a
  variation of the refused call, never ask the owner for "bypass permissions", and never go on with a
  guess because the lookup was refused. The deliberate retry that some gates offer is for after you
  checked, not instead of checking.
- The missing capability is yours to build:
  1. Check what exists (skill search, code search). Compose or extend it first.
  2. If nothing covers it, make the access: a script (with its `# build-ok:` marker, in the right
     tool home), its test, and a skill whose command line runs the tested script.
  3. Invoke that skill and go on with the task. "Built it" is not the end of the task.
- In plan mode the build is step 0 of the plan. For a search you keep repeating, write a script that
  sweeps all of it in one call.

## When you catch yourself noodling
Name it, drop the riff, and return to the plan's next concrete step. If there's no plan, that's the tell — make one, then execute it.

## Weighted risk model — implementation record requirement
The risk-scoring feature (`hooks/lib_risk.sh`, `hooks/risk_gate.sh`, `hooks/risk-rules.json`,
`hooks/risk_score.py`, the risk-profile schema) has its own non-negotiable discipline on top of
the rules above: **any commit touching those files must append an entry to
`IMPLEMENTATION_LOG.md` in the same commit** — what landed, which prior-art research it applied,
any deviations from the plan, and any open questions/known limitations surfaced. This is
social/skill-level, not hook-enforced (a hook can't verify prose quality, same reasoning as rules
#2/#3 above) — self-enforce it the same way.

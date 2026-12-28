# no-noodles

**v1.1.0** — the version in `VERSION` is the single source of truth, and `install.sh` stamps it into each config dir at `$CLAUDE_CONFIG_DIR/no-noodles/VERSION` so you can tell which build a given host or container is actually running.

Anti-noodle discipline for [Claude Code](https://claude.com/claude-code), enforced two ways: **hard** (PreToolUse hooks that mechanically block specific tool-call shapes) and **soft** (a skill doc for the parts that require judgment, not pattern-matching).

> **Installing puts the docs in two places on purpose.** `$CLAUDE_CONFIG_DIR/commands/` is what makes `/no-noodle` and `/noodle-options` **invocable**; a flat `.md` under `skills/` lands on disk but is never loaded by Claude Code. Getting that wrong is not a small bug — it leaves the hooks blocking work while the document explaining what to do instead cannot be opened by the agent being corrected. See `IMPLEMENTATION_LOG.md` (2026-07-29).

## The problem

**Noodling = improvised, meandering work:** ad-hoc terminal probes instead of scripts, side-quest tangents instead of finishing the thread, handing the turn back the moment something goes green instead of driving to done, writing a new one-off file instead of extending the pipeline that already does 90% of the job. It feels productive in the moment. It isn't — it's how a codebase accumulates untracked, unreviewable, un-rerunnable one-offs, and how a single session sprawls into a dozen half-finished threads.

Four rules. Two of them are checkable from a single tool call's *shape* — those get hard-blocked. Two require understanding *intent* across a whole turn — those stay documented discipline, because a shell script can't reliably tell a genuine blocker from a lazy handback, or a real tangent from a legitimate next step.

## What's enforced, and how

| Rule | Enforcement | Why |
|---|---|---|
| **1. No ad-hoc probes** | Hard — `hooks/no_noodle.sh` | A fetch piped into a parser, or a blob decode, is unambiguous tool-shape. The FIRST is exploration and passes; the second of that shape in the same project is blocked, because that is where it became a script. |
| **2. Drive to done, don't hand back** | Soft — skill doc only | Detecting "handed back on a decision it could've made" requires reading the assistant's own closing text and knowing whether a stated blocker is real. Not a tool-call pattern; a hard block here would misfire on genuine "I'm stuck" moments. |
| **3. One thread at a time** | Soft — skill doc only | "Is this a continuation or a tangent" needs the conversation's intent, not a single call in isolation. |
| **5. Size it before you run it** | Hard — `hooks/hang_guard.sh` | A tree walk (`find`, `du`, `ls -R`, `rsync`, ...) on a FUSE / network / `/Volumes` mount is unambiguous tool-shape plus a live mount-table fact. Probes the mount; requires background or a stated estimate. Never shortens a command. |
| **4. Check before building** | Hard — `hooks/check_before_build.sh` | Creating a *new* script file under a `scripts/` directory is unambiguous tool-shape too: block it unless justified, make the case for extending an existing pipeline instead. |

### Rule 1 — `no_noodle.sh`
Counts **repeats, not shapes** (v1.0.1). The first use of a guarded shape in a project passes —
research probes shouldn't pay a tax, and blocking them is what made people route around the guard.
The **second** use of that same shape is blocked (exit 2), because the rule's own criterion has
always been repetition: *if you're typing it twice, it's a script.*

Guarded shapes:
- `curl` or `wget` piped into `python`/`python3`/`jq`/`node`/`perl`/`ruby`
- `base64 -d` / `base64 --decode` / `base64 -D`

- **compound probe** (v1.1.0): a one-off line chaining 4+ real commands — a pipeline counts
  once; `echo`, `cd` and assignments don't count. Own key `compound_probes`.

Escape hatch for a genuinely justified one-off: append `# noodle-ok` to the command.

### Rule 5 — `hang_guard.sh`
Motivated by a real incident (2026-11-02): a six-command one-off ran `find | sort | uniq -c` and
`du -sh` over thousands of carved files on a fuse-ext2 mount. The mount wedged, the session froze,
every session sent to inspect it froze too, and the shutdown stalled. No rule looked at *where*
a command walks.

For a Bash command that walks a tree on a hang-prone mount (read from the kernel mount table —
FUSE, NFS/SMB/AFP/WebDAV/sshfs, FAT/exFAT/NTFS removable media, anything under `/Volumes`):

1. It probes the mount itself (bounded, abandoning a stuck child rather than waiting on it).
   **No answer → blocked**, background or not, pointing at the `fuse-mount-recovery` skill.
2. Healthy → the block message reports the filesystem's scale (files and bytes in use), and
   the command passes when it runs with `run_in_background`, or carries a stated estimate:
   `# hang-ok: <size, expected time, why>`.

It deliberately **never asks for a timeout** and a `timeout` prefix does not satisfy it: you
cannot know in advance what some jobs need, and cutting one short turns slow into failed. Size
it, then give it the time. Reading a single named file, a plain `ls`, and invoking a script are
never blocked.

### Rule 4 — `check_before_build.sh`
Blocks (exit 2) any `Write` tool call that **creates** (not overwrites) a script-like file (`.py .sh .js .ts .rb`) inside a `scripts/` directory. New capability is presumed to belong *inside* whatever existing script already does the adjacent work — as a new flag or function — not as a parallel one-off file sitting next to it.

Escape hatch for a genuinely new, unrelated capability: include `# build-ok: <reason>` (or `// build-ok: <reason>`) anywhere in the new file's content.

**Look first with [SPI+N Dex](https://github.com/moonsoup/spi-n-dex)**, a subproduct of SPIndlebox: a few words find the skill or
the code that already does the job, without loading any of it into context. It is its own repository. `tools/skillsearch.py`
here only passes calls on to it, from `$SPI_N_DEX`, a `spi-n-dex` folder next to this one, or `~/Software/spi-n-dex`.

Both hooks exempt themselves automatically for non-matching tool calls and for test files (`test_*.py`, `*_test.py`, `*.test.js`, `*.test.ts`), so pairing a justified new script with its test doesn't require the marker twice.

## Install

```bash
git clone https://github.com/moonsoup/no-noodles.git
cd no-noodles
./install.sh
```

This copies both hooks and the skill doc into `~/.claude/` (or `$CLAUDE_CONFIG_DIR` if set) and registers both hooks under `settings.json`'s `PreToolUse` list. Safe to re-run — registration is idempotent, won't duplicate entries.

```bash
./install.sh --uninstall   # removes the copied files and hook registrations
```

## Configure

**Per-project or per-preference (finer-grained):** run the `/noodle-options` skill in Claude
Code. It asks which rule(s), which scope (this project only, or your global default), and
on/off, then writes `./.no-noodles.json` (project-local) or `~/.claude/no-noodles.json`
(global) accordingly:

```json
{ "no_ad_hoc_probes": "on", "check_before_build": "off" }
```

Resolution order (first match wins): project-local JSON → global JSON → legacy state file →
default on. Project-local always overrides global, so one project can opt out of a rule you've
otherwise turned on everywhere else, or vice versa.

**Blunt global toggle (unchanged):** each hook still reads its own state file too — on by
default, independently switchable:

```bash
echo off > ~/.claude/no-noodle.state             # disable rule 1's hook
echo off > ~/.claude/check-before-build.state    # disable rule 4's hook
# delete the file, or `echo on > <file>`, to re-enable
```

## Test

```bash
./tests/test_no_noodle.sh
./tests/test_check_before_build.sh
./tests/test_lib_config.sh
./tests/test_install.sh
```

These run the real hook scripts against synthetic JSON on stdin — the same shape Claude Code sends a PreToolUse hook — so nothing real is ever touched or executed.

## Files

```
hooks/
  no_noodle.sh           # rule 1 enforcement
  check_before_build.sh  # rule 4 enforcement
  lib_config.sh           # shared per-project/global config resolution
  lib_risk.sh             # weighted risk model: static scoring (Phase 1, not yet wired into a hook)
  risk_score.py           # the actual scoring engine lib_risk.sh wraps
  risk-rules.json         # seed rule table for the risk model
skills/
  no-noodle.md           # the full four-rule doc, invoked by name or when told "stop noodling"
  noodle-options.md      # /noodle-options -- configure per-project or global preference
tools/
  skillsearch.py         # passes calls on to SPI+N Dex (moonsoup/spi-n-dex)
tests/
  test_no_noodle.sh
  test_check_before_build.sh
  test_lib_config.sh
  test_install.sh
  test_lib_risk.sh
IMPLEMENTATION_LOG.md    # append-only build record for the risk model (required per commit)
install.sh
```

## License

MIT

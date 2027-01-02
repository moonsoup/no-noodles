# no-noodles

**v1.5.1** — the version in `VERSION` is the single source of truth, and `install.sh` stamps it into each config dir at `$CLAUDE_CONFIG_DIR/no-noodles/VERSION` so you can tell which build a given host or container is actually running.

Anti-noodle discipline for [Claude Code](https://claude.com/claude-code), enforced two ways: **hard** (PreToolUse hooks that mechanically block specific tool-call shapes) and **soft** (a skill doc for the parts that require judgment, not pattern-matching).

> **Installing puts the docs in two places on purpose.** `$CLAUDE_CONFIG_DIR/commands/` is what makes `/no-noodle` and `/noodle-options` **invocable**; a flat `.md` under `skills/` lands on disk but is never loaded by Claude Code. Getting that wrong is not a small bug — it leaves the hooks blocking work while the document explaining what to do instead cannot be opened by the agent being corrected. See `IMPLEMENTATION_LOG.md` (2026-07-29).

## The problem

**Noodling = improvised, meandering work:** ad-hoc terminal probes instead of scripts, side-quest tangents instead of finishing the thread, handing the turn back the moment something goes green instead of driving to done, writing a new one-off file instead of extending the pipeline that already does 90% of the job. It feels productive in the moment. It isn't — it's how a codebase accumulates untracked, unreviewable, un-rerunnable one-offs, and how a single session sprawls into a dozen half-finished threads.

Six rules. Where a single tool call's *shape* gives the mistake away, a hook blocks it: the clearest cases of rules 1, 4 and 5, and a question that stops the work under rule 2. The rest needs *intent* across a whole turn and stays documented discipline, because a shell script can't reliably tell a genuine blocker from a lazy handback, or a real tangent from a legitimate next step.

## What's enforced, and how

| Rule | Enforcement | Why |
|---|---|---|
| **1. No ad-hoc probes** | Hard — `hooks/no_noodle.sh` | A fetch piped into a parser, or a blob decode, is unambiguous tool-shape. The FIRST is exploration and passes; the second of that shape in the same project is blocked, because that is where it became a script. |
| **1. Scripts before the browser** | Hard — `hooks/browser_gate.sh` | Clicking through a page costs far more than a script or an API call. The first browser call is stopped with the alternatives; a deliberate retry passes. |
| **2. Drive to done, don't hand back** | Hard for questions — `hooks/ask_gate.sh`; the rest soft | A question that stops all work is a tool call, so it can be checked. Detecting "handed back on a decision it could've made" requires reading the assistant's own closing text and knowing whether a stated blocker is real. Not a tool-call pattern; a hard block here would misfire on genuine "I'm stuck" moments. |
| **3. One thread at a time** | Soft — skill doc only | "Is this a continuation or a tangent" needs the conversation's intent, not a single call in isolation. |
| **5. Size it before you run it** | Hard — `hooks/hang_guard.sh` | A tree walk (`find`, `du`, `ls -R`, `rsync`, ...) on a FUSE / network / `/Volumes` mount is unambiguous tool-shape plus a live mount-table fact. Probes the mount; requires background or a stated estimate. Never shortens a command. |
| **4. Check before building** | Hard — `hooks/check_before_build.sh` | Creating a *new* script file under a `scripts/` directory is unambiguous tool-shape too: block it unless justified, make the case for extending an existing pipeline instead. |
| **4. Check first, pages and documents** | Hard — `hooks/check_first_gate.sh` | Making a new page or document through a connector is one tool call too. It passes when a skill search ran in the last 30 minutes. |
| **6. A refusal is the instruction** | Soft — skill doc, and the wording of every block message | A blocked call names the next step. Rewording the same call until it slips through is the same call. |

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
- **plain repeats** (v1.5.0, **off by default**, own key `plain_repeats`): the shapes above look at the form of
  a line, so an agent that types one ordinary command per call passes all of them. Switched on, each *kind* of
  command (the program, plus the subcommand for tools like `docker` or `gh`) passes once per project, and the
  same kind again is refused with: search your skills, else write a script with a test.
  - Always free: git, tests, linters, tasks the project defines itself (`npm run`, `make`), and any script file
    run by its path.
  - Your own free list: `$CLAUDE_CONFIG_DIR/no-noodles/free-commands.txt`, one command per line (`docker compose`).
  - The counters hold program names only, never an argument.

Every block message starts with the next step to take, then says why the call was stopped.

Escape hatch for a genuinely justified one-off: append `# noodle-ok: <reason, three words or more>` to
the command. The reason is logged, and a shape can be waived once per project.

### Rule 1 — `browser_gate.sh`
Browser automation (screenshots, page trees, a round trip per click) is the last resort, not the default.
The first browser call is blocked (exit 2) with the cheaper ways to look at first: a script, an API, a
command-line tool, a connector, a plain fetch. If the browser really is the only way, make the same call
again within 2 minutes: it passes and opens a 10-minute window. Closing a tab or the browser always passes.

- `BROWSER_GATE_RETRY` (seconds, 120) and `BROWSER_GATE_WINDOW` (seconds, 600) change the two times.
- `$CLAUDE_CONFIG_DIR/no-noodles/browser-gate-hints.txt` holds your own alternatives; its lines are shown
  in the block message.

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

### Rule 4 — `check_first_gate.sh`
The same rule for pages and documents made through a connector: creating one is blocked (exit 2) unless a
skill search ran in the last 30 minutes, because the page, or the tool that makes it, often exists already.
Changing something that exists is never blocked. A search with any tool counts (v1.5.1): `tools/skillsearch.py`
leaves the mark the hook looks for (`~/.cache/skillsearch/last-search`), and for any other skill search, run as a
skill, in Bash or through a connector, the hook leaves it. Making the same call again within 2 minutes passes and
opens 30 minutes.

- `CHECK_FIRST_MAX_AGE` (seconds, 1800) and `CHECK_FIRST_MARK` (another mark file) change what counts as a search.
- `$CLAUDE_CONFIG_DIR/no-noodles/skill-searches.txt` holds the names of your own search tools, one per line.
  Known without it: skillsearch, skill-search, spi-n-dex, find-skills.
- `$CLAUDE_CONFIG_DIR/no-noodles/check-first-hints.txt` holds your own places to look first.

The hooks exempt themselves automatically for non-matching tool calls and for test files (`test_*.py`, `*_test.py`, `*.test.js`, `*.test.ts`), so pairing a justified new script with its test doesn't require the marker twice.

## Install

```bash
git clone https://github.com/moonsoup/no-noodles.git
cd no-noodles
./install.sh
```

This copies the hooks and the skill docs into `~/.claude/` (or `$CLAUDE_CONFIG_DIR` if set) and registers the hooks under `settings.json`'s `PreToolUse` list. Safe to re-run — registration is idempotent, won't duplicate entries.

```bash
./install.sh --uninstall   # removes the copied files and hook registrations
```

**Codex too.** The same rules, in the short form Codex reads at every start:

```bash
python3 codex/install.py --install     # a marked block in AGENTS.md in $CODEX_HOME (in AGENTS.override.md if you use that one)
python3 codex/install.py --check       # in place, outdated or missing
python3 codex/install.py --uninstall   # takes out what --install put in; your own text stays byte for byte
```

These are rules Codex is told, not hooks that stop it.

**Recommended beside it: a skill search.** Several refusals say "search your skills first", and that only helps
if the search finds the right skill without loading all of them. SPI+N Dex is the recommended one; it is a
separate tool and not public yet. `tools/skillsearch.py` in this repo does the same job in a simpler way
(`search WORDS...`, `show NAME`, `--steps [--cover F] WORDS...`). Where SPI+N Dex is installed, it passes every call on to
it: from the folder in `$SPI_N_DEX`, a `spi-n-dex` folder next to this one, or `~/Software/spi-n-dex`. `SPI_N_DEX=off`
always uses the simpler one.

## Configure

**Per-project or per-preference (finer-grained):** run the `/noodle-options` skill in Claude
Code. It asks which rule(s), which scope (this project only, or your global default), and
on/off, then writes `./.no-noodles.json` (project-local) or `~/.claude/no-noodles.json`
(global) accordingly:

```json
{ "no_ad_hoc_probes": "on", "check_before_build": "off" }
```

Resolution order (first match wins): project-local JSON → global JSON → legacy state file →
default (on, except `risk_scoring` and `plain_repeats`, which are off until you turn them on:
`{ "plain_repeats": "on" }`). Project-local always overrides global, so one project can opt out of a rule you've
otherwise turned on everywhere else, or vice versa.

**Blunt global toggle (unchanged):** each hook still reads its own state file too — on by
default, independently switchable:

```bash
echo off > ~/.claude/no-noodle.state             # disable rule 1's hook
echo off > ~/.claude/check-before-build.state    # disable rule 4's hook for scripts
echo off > ~/.claude/browser-gate.state          # disable rule 1's hook for the browser
echo off > ~/.claude/check-first-gate.state      # disable rule 4's hook for pages and documents
# delete the file, or `echo on > <file>`, to re-enable
```

## Test

```bash
bash tests/run_all.sh              # every suite, failures and summary lines only
python3 -m pytest tests/ -q        # the same suites through pytest
bash tests/test_no_noodle.sh       # one suite
```

These run the real hook scripts against synthetic JSON on stdin — the same shape Claude Code sends a PreToolUse hook — so nothing real is ever touched or executed.

## Files

```
hooks/
  no_noodle.sh           # rule 1 enforcement
  browser_gate.sh        # rule 1 enforcement, scripts before the browser
  ask_gate.sh            # rule 2 enforcement, questions that stop the work
  check_before_build.sh  # rule 4 enforcement, new scripts
  check_first_gate.sh    # rule 4 enforcement, new pages and documents
  hang_guard.sh          # rule 5 enforcement (hang_guard.py does the work)
  lib_config.sh           # shared per-project/global config resolution
  lib_risk.sh             # weighted risk model: static scoring (Phase 1, not yet wired into a hook)
  risk_score.py           # the actual scoring engine lib_risk.sh wraps
  risk-rules.json         # seed rule table for the risk model
skills/
  no-noodle.md           # the full rule doc, invoked by name or when told "stop noodling"
  noodle-options.md      # /noodle-options -- configure per-project or global preference
codex/
  AGENTS.md              # the rules in short, for Codex
  install.py             # puts them where Codex reads them at every start, checks them, takes them out
tools/
  skillsearch.py         # find an existing skill first; leaves the mark check_first_gate.sh looks for
tests/
  run_all.sh             # runs every suite below it
  test_shell_suites.py   # the shell suites for pytest
  test_*.sh, test_*.py   # one suite per hook, library or tool
IMPLEMENTATION_LOG.md    # append-only build record for the risk model (required per commit)
install.sh
```

## License

MIT

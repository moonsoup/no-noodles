---
name: noodle-options
description: Configure no-noodles enforcement (rule 1 ad-hoc-probe blocking and the browser gate, rule 4 check-before-build and the check-first gate, the weighted risk gate) per-project or globally, per individual preference. Invoke as `/noodle-options`.
---

# noodle-options

Lets the user tune no-noodles enforcement instead of it being one global on/off switch. Nine
independent switches (`no_ad_hoc_probes`, `compound_probes`, `plain_repeats`, `browser_gate`,
`check_before_build`, `check_first_gate`, `hang_guard`, `ask_gate`, `risk_scoring`), two independent
scopes (this project only, or the global default), on or off.

`plain_repeats` (v1.5.0) defaults to **off** because it reaches ordinary commands. Switched on, each kind of
command (`curl`, `grep`, `docker ps`, ...) passes once per project and the same kind again is refused: search
the skills first, else write a script with a test. Git, tests, linters, script files run by their path and the
lines in `$CLAUDE_CONFIG_DIR/no-noodles/free-commands.txt` (one command per line, e.g. `docker compose`) stay
free. Suggest it to a user who says work still gets lost to one-off Bash calls, and explain the difference first.

`risk_scoring` (docs/RISK_MODEL_PLAN.md) is a much broader surface than the other two rules —
it scores EVERY Bash command via a weighted model instead of one narrow literal pattern, and
defaults to **off** (the other two default on). Explain that difference if a user asks to turn
it on: it enforces a tiered-confirmation gate (Safe auto-allows; Caution needs an inline
`# risk-ok` marker; Danger needs that marker AND an active session-trust file; Critical needs
marker + trust + a distinct env var) rather than a binary block.

## Resolution order (how the hooks actually decide, via `hooks/lib_config.sh`)

1. Project-local `./.no-noodles.json` in the current working directory — wins over everything.
2. Global `$CLAUDE_CONFIG_DIR/no-noodles.json` (`~/.claude/no-noodles.json` by default).
3. Legacy per-rule state file (`~/.claude/no-noodle.state`, `~/.claude/check-before-build.state`)
   — the original all-or-nothing toggle, still honored, never removed.
4. Default: on for `no_ad_hoc_probes`/`compound_probes`/`browser_gate`/`check_before_build`/
   `check_first_gate`/`hang_guard`/`ask_gate`; **off** for `risk_scoring` and `plain_repeats`. (`compound_probes` and `plain_repeats` live inside
   the rule-1 hook, so turning `no_ad_hoc_probes` off silences them too.) Legacy state files for the new keys:
   `compound-probes.state`, `hang-guard.state`, `ask-gate.state`, `browser-gate.state`,
   `check-first-gate.state`, `plain-repeats.state`.

## What to do when invoked

1. Read current state before asking anything:
   - `./.no-noodles.json` (project-local, if present)
   - `$CLAUDE_CONFIG_DIR/no-noodles.json` or `~/.claude/no-noodles.json` (global, if present)
   - The two legacy `.state` files, if the JSON configs don't already cover a rule
2. Summarize the current effective state for both rules in one or two lines before asking
   anything — the user may just want to know, not change anything.
3. Ask (AskUserQuestion) what to change: which rule(s) (`no_ad_hoc_probes`, `compound_probes`,
   `plain_repeats`, `browser_gate`, `check_before_build`, `check_first_gate`, `hang_guard`, `ask_gate`,
   `risk_scoring`), which scope (this project / global), and the new value (on/off). Don't assume —
   a user who says "turn off noodle checks here" means project-local + both rules; a user who
   says "I always want check-before-build off" means global + that one rule.
4. Write only the keys that changed, preserving any other existing keys already in that JSON
   file (read-modify-write, not overwrite). Create the file if it doesn't exist yet:
   ```json
   { "no_ad_hoc_probes": "on", "check_before_build": "off" }
   ```
5. Confirm exactly what changed and where (file path + scope), and remind the user that
   project-local always wins over global if both are set — so a global "off" won't silently
   un-suppress a project that explicitly turned a rule back on locally, or vice versa.

## Tool homes (`tool_homes`, placement half of rule #4)

A list, not an on/off key. Each entry says "for files under `applies_to`, operations tools
live in `path` (scope `scope`), registered in `registry`". Project entries come first, then
global ones; the first entry whose `applies_to` contains the new file wins. Read-modify-write
it like any other key (keep existing entries):
```json
{ "tool_homes": [ { "applies_to": "~/work/IronEggShell",
                    "path": "~/work/IronEggShell/ironeggshell_ai_ops/scripts/approved",
                    "scope": "ops",
                    "registry": "~/work/IronEggShell/ironeggshell_ai_ops/script_registry/registry.yaml" } ] }
```
Where no entry applies, the original bare `# build-ok: <reason>` marker still passes. Turning
`check_before_build` off also turns placement off (same hook).

## Notes

- This only ever writes JSON config files — never touches the legacy `.state` files. A user who
  still wants the blunt global toggle can keep using `echo off > ~/.claude/no-noodle.state`
  exactly as before; nothing here removes that path.
- If asked to reset to defaults, offer to delete the specific keys (or the whole file if it's
  now empty) rather than writing `"on"` explicitly everywhere — an empty/absent config is the
  cleanest "just use the default" state, and it now falls back to project-local's fallthrough
  behavior for any keys another scope still wants to set.

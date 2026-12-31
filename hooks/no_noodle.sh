#!/usr/bin/env bash
# PreToolUse hook — the "no-noodle" guard. Blocks the ad-hoc data-probe anti-patterns
# the global CLAUDE.md prohibits (curl/wget piped into a parser; base64 blob decodes),
# forcing a script-with-a-test or a skill's documented command instead of a one-off riff.
# Input: JSON on stdin (tool_name, tool_input.command). Exit 2 = block + surface message.
# Escape hatch: append `# noodle-ok` to a command for a genuinely justified one-off.
# Discipline it enforces a slice of: ~/.claude/skills/no-noodle.md

INPUT=$(cat)
TOOL=$(echo "$INPUT" | python3 -c "import json,sys; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null)
[ "$TOOL" = "Bash" ] || exit 0

# ADJUSTABLE / SWITCHABLE — the ">> no-noodles" toggle:
#   off:  echo off > ~/.claude/no-noodle.state   (disable enforcement, like a mode)
#   on :  echo on  > ~/.claude/no-noodle.state   (or delete the file — enforce; default)
# Finer-grained, per-project or per-preference config (JSON, checked first) is
# available via the `/noodle-options` skill — see hooks/lib_config.sh.
STATE="$HOME/.claude/no-noodle.state"
HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_config.sh
source "$HOOK_DIR/lib_config.sh"
[ "$(resolve_state no_ad_hoc_probes "$STATE")" = "off" ] && exit 0

CMD=$(echo "$INPUT" | python3 -c "import json,sys; print(json.load(sys.stdin).get('tool_input',{}).get('command',''))" 2>/dev/null)

# Phase 3 observation log (docs/RISK_MODEL_PLAN.md) -- logs every Bash command
# this rule sees, for the learning loop's summary/promote tooling. Additive
# only: never affects this rule's own on/off decision below, never blocks.
( source "$HOOK_DIR/lib_observe.sh" && risk_observe "$CMD" ) >/dev/null 2>&1

# Explicit override for the rare justified one-off. Since no-noodles #6 (2026-12-01) a waiver is judged AFTER the
# shape is known (below): it must state a reason, it is logged, and one shape is waived at most once per project.
# The old open form (any `# noodle-ok` passes) stays available: {"reasoned_waivers": "off"}.
WAIVED=0
echo "$CMD" | grep -qE '# *noodle-ok' && WAIVED=1
if [ "$WAIVED" -eq 1 ] && [ "$(resolve_state reasoned_waivers "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/reasoned-waivers.state")" = "off" ]; then
  exit 0
fi

SHAPE=""
# curl/wget piped into a parser = ad-hoc API/data probe.
if echo "$CMD" | grep -qE '(curl|wget)[^|]*\|[[:space:]]*(python3?|jq|node|perl|ruby)\b'; then
  SHAPE="fetch-pipe-parser"
  REASON="a curl/wget piped into a parser is an ad-hoc data probe"
  INSTEAD="Put the fetch in a script with a test and run that, or use the documented command of a skill that already does it"
fi
# base64 decode of a blob = ad-hoc data handling.
if echo "$CMD" | grep -qE '\bbase64[[:space:]]+(-d|--decode|-D)\b'; then
  SHAPE="base64-decode"
  REASON="base64 decode is ad-hoc data handling"
  INSTEAD="Put the decode in a script with a test and run that, or use the documented command of a skill that already does it"
fi

# A hand-typed chain of several commands = an ad-hoc multi-step probe (2026-11-03:
# a six-command one-off walked a fuse-ext2 mount and froze every session; neither
# shape above matched it). Own config key, default on, so it can be switched
# independently of the original two shapes. A pipeline counts once.
#
# Deep inspection (no-noodles #6, 2026-12-01): the owner caught commands "wrap[ped] in Bash()" that "look like they
# are a skill but it's just a wrapper for more noodle" -- `ssh host 'cd x && run | grep | tail'`, `sudo bash -c
# '...'`, a heredoc program fed to python3/bash -s. The outer line is one command, so the chain inside the quoted
# string was never counted. hang_guard.inspect looks inside: deep command count, the biggest chain inside any
# ssh/shell -c string (pipe stages counted), and whether an inline program was typed.
if [ -z "$SHAPE" ]; then
  INSPECT=$(printf '%s' "$CMD" | python3 -c "import sys; sys.path.insert(0, sys.argv[1]); from hang_guard import inspect; print(inspect(sys.stdin.read()))" "$HOOK_DIR" 2>/dev/null)
  read -r NCMD RCHAIN INLINE <<<"${INSPECT:-0 0 0}"
  case "$NCMD" in ''|*[!0-9]*) NCMD=0 ;; esac
  case "$RCHAIN" in ''|*[!0-9]*) RCHAIN=0 ;; esac
  case "$INLINE" in 1) ;; *) INLINE=0 ;; esac
  CDIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  if [ "$RCHAIN" -ge "${NO_NOODLES_REMOTE_MIN:-2}" ] && [ "$(resolve_state remote_chains "$CDIR/remote-chains.state")" = "on" ]; then
    SHAPE="remote-chain"
    REASON="a quoted command string (ssh / bash -c / sudo bash -c) running $RCHAIN commands is an ad-hoc multi-step probe on the other side"
    INSTEAD="Run one remote command per call, or use the tested skill or script that already does it (search your skills first); if there is none, write it with a test and run that"
  elif [ "$INLINE" -eq 1 ] && [ "$(resolve_state inline_scripts "$CDIR/inline-scripts.state")" = "on" ]; then
    SHAPE="inline-script"
    REASON="a program typed inline (a heredoc fed to an interpreter, or a multi-line -c) is an untested one-off script"
    INSTEAD="Save the program as a file with a test and run that, or use the documented command of a skill that already does it"
  elif [ "$NCMD" -ge "${NO_NOODLES_COMPOUND_MIN:-4}" ] && [ "$(resolve_state compound_probes "$CDIR/compound-probes.state")" = "on" ]; then
    SHAPE="compound-probe"
    REASON="a one-off line chaining $NCMD commands is an ad-hoc multi-step probe"
    INSTEAD="Run the commands as separate calls (single commands are not blocked), or, if you will need them again, put them in a script with a test and run that"
  fi
fi

COUNT_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/no-noodles/shapes"
PROJECT_KEY=$(printf '%s' "${PWD:-unknown}" | tr -c 'a-zA-Z0-9' '_' | tail -c 60)

# Plain repeats (v1.5.0, own key `plain_repeats`, OFF by default). The shapes above look at the FORM of a line, so
# an agent typing one ordinary command per call (curl, then grep, then curl again) passes every one of them, and the
# work is lost with the session. Switched on, each KIND of command passes once per project and the second is refused.
# plain_repeat.py names the kinds (program and subcommand, never an argument) and leaves out what stays free: git,
# tests, linters, script files run by their path, and the user's own list in no-noodles/free-commands.txt.
if [ -z "$SHAPE" ] && [ "$(resolve_state plain_repeats "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plain-repeats.state" off)" = "on" ]; then
  KINDS=$(printf '%s' "$CMD" | python3 "$HOOK_DIR/plain_repeat.py" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/no-noodles/free-commands.txt" 2>/dev/null)
  for KIND in $KINDS; do
    if [ -f "$COUNT_DIR/plain-${KIND}__${PROJECT_KEY}" ]; then
      SHAPE="plain-$KIND"
      REASON="'$KIND' typed by hand again is work that is lost when this session ends"
      INSTEAD="Search your skills for one that already does this and use it (SPI+N Dex is the recommended skill search); if there is none, write a script with a test and run that"
      case "$KIND" in
        cat|head|tail|less|more|nl|sed|awk) INSTEAD="Read files with the Read tool. For anything else: search your skills for one that already does this (SPI+N Dex is the recommended skill search), and if there is none, write a script with a test and run that" ;;
        grep|egrep|rg|ag|find|fd|ls|tree) INSTEAD="Search with the Grep and Glob tools if you have them. Otherwise: search your skills for one that already does this (SPI+N Dex is the recommended skill search), and if there is none, write a script with a test and run that" ;;
      esac
      break
    fi
  done
  if [ -z "$SHAPE" ] && [ -n "$KINDS" ]; then
    # First time for every kind in this line: allow, and remember them.
    mkdir -p "$COUNT_DIR" 2>/dev/null
    for KIND in $KINDS; do
      echo 1 > "$COUNT_DIR/plain-${KIND}__${PROJECT_KEY}" 2>/dev/null
    done
    exit 0
  fi
fi

[ -n "$SHAPE" ] || exit 0

# Every message starts with what to do INSTEAD and only then says why (v1.4.0): an agent that reads
# "blocked, because ..." first tends to argue with the reason or try a variation; one that reads the
# next step first takes it.

# FREQUENCY, not shape, is the criterion — and always was. The rule's own words:
# "if you're typing it twice, it's a script." Blocking the FIRST use taxed genuine
# exploration exactly as hard as sloppiness, which is the friction that made people
# route around the guard instead of using it. A one-off research probe now passes; the
# repeat is where it has become a script, and that is where the block lands.
#
# Counted per project (cwd) as well as per shape, so a probe used once in each of
# several repos is not punished for the total. (COUNT_DIR and PROJECT_KEY are set above.)
mkdir -p "$COUNT_DIR" 2>/dev/null
COUNT_FILE="$COUNT_DIR/${SHAPE}__${PROJECT_KEY}"
SEEN=0
[ -f "$COUNT_FILE" ] && SEEN=$(cat "$COUNT_FILE" 2>/dev/null || echo 0)
case "$SEEN" in ''|*[!0-9]*) SEEN=0 ;; esac

if [ "$WAIVED" -eq 1 ] && [ "$SEEN" -ge 1 ]; then
  # Reasoned waiver: `# noodle-ok: <why, in at least three words>`, logged, once per shape per project. Only
  # needed on a repeat: a first use passes anyway, so it never spends the project's one waiver.
  WHY=$(printf '%s' "$CMD" | sed -nE 's/.*#[[:space:]]*noodle-ok:?[[:space:]]*(.*)$/\1/p' | head -1)
  WAIVER_LOG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/no-noodles/waivers.jsonl"
  WAIVED_FILE="$COUNT_DIR/${SHAPE}__${PROJECT_KEY}.waived"
  if [ "$(printf '%s' "$WHY" | wc -w | tr -d ' ')" -lt 3 ]; then
    echo "NO-NOODLE: $INSTEAD. Only if it really is a one-off: '# noodle-ok: <reason>', a waiver must say why, in at least three words, and it is logged for the owner. Why this was stopped: $REASON." >&2
    exit 2
  fi
  if [ -f "$WAIVED_FILE" ]; then
    echo "NO-NOODLE: $INSTEAD. Why this was stopped: $REASON, and this shape ($SHAPE) was already waived once in this project; a second waiver means it is a script now." >&2
    exit 2
  fi
  mkdir -p "$(dirname "$WAIVER_LOG")" 2>/dev/null
  python3 -c "import json,sys,time; print(json.dumps({'ts': int(time.time()), 'shape': sys.argv[1], 'cwd': sys.argv[2], 'reason': sys.argv[3], 'command': sys.argv[4][:300]}))" \
    "$SHAPE" "${PWD:-}" "$WHY" "$CMD" >> "$WAIVER_LOG" 2>/dev/null
  : > "$WAIVED_FILE"
  echo $((SEEN + 1)) > "$COUNT_FILE" 2>/dev/null
  exit 0
fi

if [ "$SEEN" -ge 1 ]; then
  echo "NO-NOODLE: $INSTEAD. Why this was stopped: $REASON, and I have seen this shape ($SHAPE) $SEEN time(s) already in this project. One is exploration; twice is a script. If this genuinely is a distinct one-off, append '# noodle-ok: <reason, three words or more>' (logged, once per shape per project). See the no-noodle skill." >&2
  exit 2
fi

# First use in this project: allow, and remember it.
echo $((SEEN + 1)) > "$COUNT_FILE" 2>/dev/null
exit 0

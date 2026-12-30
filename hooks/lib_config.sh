#!/usr/bin/env bash
# Shared config resolution for no-noodles hooks. Lets enforcement be configured
# per-project (case by case) or by individual preference, not just one global
# on/off switch -- set via the `/noodle-options` skill or by hand.
#
# Resolution order for a given rule key (first match wins):
#   1. project-local ./.no-noodles.json   { "<rule>": "on"|"off" }   (cwd of the hook)
#   2. global $CLAUDE_DIR/no-noodles.json { "<rule>": "on"|"off" }
#   3. legacy per-rule state file (unchanged, never removed -- see no_noodle.sh /
#      check_before_build.sh's original ADJUSTABLE comment)
#   4. default: on
#
# Usage: resolve_state <rule_key> <legacy_state_file> [default]
#   default (optional, "on" or "off") -- what to print when nothing at any
#   layer configures this rule. Defaults to "on" (unchanged for every existing
#   2-arg caller). A new, broader-surface rule (e.g. risk_gate.sh, which scores
#   EVERY Bash command rather than one narrow pattern) can ship opt-in by
#   passing "off" here, without changing the shared resolution chain or any
#   other rule's default.

CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"

_json_get() {
  local file="$1" key="$2"
  [ -f "$file" ] || return 0
  python3 -c "
import json, sys
try:
    with open('$file') as f:
        data = json.load(f)
    v = data.get('$key', '')
    print(v if v in ('on', 'off') else '')
except Exception:
    print('')
" 2>/dev/null
}

resolve_state() {
  local rule_key="$1" legacy_state_file="$2" default="${3:-on}"
  local v

  v=$(_json_get "./.no-noodles.json" "$rule_key")
  [ -n "$v" ] && { echo "$v"; return; }

  v=$(_json_get "$CLAUDE_DIR/no-noodles.json" "$rule_key")
  [ -n "$v" ] && { echo "$v"; return; }

  if [ -f "$legacy_state_file" ]; then
    v="$(tr -d '[:space:]' < "$legacy_state_file" 2>/dev/null)"
    [ "$v" = "off" ] && { echo "off"; return; }
    [ "$v" = "on" ] && { echo "on"; return; }
  fi

  echo "$default"
}

# --- Shared by the "send it again" gates (browser_gate.sh, check_first_gate.sh), v1.4.0 ---

# session_file <folder> <hook input json>: this session's own state file under
# $CLAUDE_DIR/no-noodles/<folder>/ (the folder is made). The session id is cleaned, so it can
# never name a file outside that folder.
session_file() {
  local dir="$CLAUDE_DIR/no-noodles/$1" sid
  sid=$(printf '%s' "$2" | python3 -c "
import json, re, sys
sid = str(json.load(sys.stdin).get('session_id') or 'no-session')
print(re.sub(r'[^A-Za-z0-9_-]', '_', sid)[:80])" 2>/dev/null)
  mkdir -p "$dir" 2>/dev/null
  printf '%s/%s\n' "$dir" "${sid:-no-session}"
}

# gate_passes <state_file> <retry_seconds> <open_seconds>
#   0 = let the call through: the window is open, or this is the deliberate second call (which
#       opens the window)
#   1 = stop it; the time is remembered, so a second call within <retry_seconds> passes
# When the state cannot be written the call is let through: a gate that can never be opened
# would be worse than none.
gate_passes() {
  local file="$1" retry="$2" open="$3" now last_block=0 open_until=0
  now=$(date +%s)
  case "$retry" in ''|*[!0-9]*) retry=120 ;; esac
  case "$open" in ''|*[!0-9]*) open=600 ;; esac
  [ -f "$file" ] && read -r last_block open_until < "$file" 2>/dev/null
  case "$last_block" in ''|*[!0-9]*) last_block=0 ;; esac
  case "$open_until" in ''|*[!0-9]*) open_until=0 ;; esac
  [ "$now" -lt "$open_until" ] && return 0
  if [ "$last_block" -gt 0 ] && [ $((now - last_block)) -le "$retry" ]; then
    { echo "0 $((now + open))" > "$file"; } 2>/dev/null
    return 0
  fi
  { echo "$now 0" > "$file"; } 2>/dev/null || return 0
  return 1
}

# show_hints <file name>: the user's own lines for a gate's message, from $CLAUDE_DIR/no-noodles/
show_hints() {
  [ -f "$CLAUDE_DIR/no-noodles/$1" ] && cat "$CLAUDE_DIR/no-noodles/$1"
  return 0
}

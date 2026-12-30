#!/usr/bin/env bash
# PreToolUse hook — rule #1 "no ad-hoc probes", for browser automation (v1.4.0).
#
# Driving a browser (Claude in Chrome, Playwright, Puppeteer) costs far more than a script or an
# API call: screenshots, page trees and one round trip per click. It is the last resort, not the
# default. The other hooks watch Bash and Write, so they never see a browser tool.
#
# The first browser call in a session is blocked (exit 2) and names what to look for first.
# Sending it again within BROWSER_GATE_RETRY seconds (default 120) passes -- that second call is
# the deliberate one -- and opens a window of BROWSER_GATE_WINDOW seconds (default 600), so the
# step is not stopped at every click. Calls that only close a tab always pass.
#
# Your own hints: the lines of $CLAUDE_CONFIG_DIR/no-noodles/browser-gate-hints.txt are shown with
# the message, e.g. which of your scripts replaces which browser step. They stay on your machine.
#
# Switch: config key `browser_gate` (default on) via /noodle-options, or the legacy
#   echo off > $CLAUDE_CONFIG_DIR/browser-gate.state
INPUT=$(cat)
case "$INPUT" in *mcp__*) ;; *) exit 0 ;; esac   # cheap: most calls are not MCP tools at all
TOOL=$(printf '%s' "$INPUT" | python3 -c "import json,sys; print(json.load(sys.stdin).get('tool_name',''))" 2>/dev/null)
case "$TOOL" in
  *tabs_close*|*browser_close) exit 0 ;;
  mcp__claude-in-chrome__*|mcp__*playwright*__browser_*|mcp__*puppeteer*) ;;
  *) exit 0 ;;
esac

HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_config.sh
source "$HOOK_DIR/lib_config.sh"
[ "$(resolve_state browser_gate "$CLAUDE_DIR/browser-gate.state")" = "off" ] && exit 0

RETRY="${BROWSER_GATE_RETRY:-120}"
gate_passes "$(session_file browser-gate "$INPUT")" "$RETRY" "${BROWSER_GATE_WINDOW:-600}" && exit 0

{
  echo "BROWSER GATE (no-noodle rule #1): First look for a script, an API, a command line tool, a connector or a plain web fetch that does this step, and use that. Why this was stopped: driving a browser costs far more (screenshots, page trees, one round trip per click). If only the browser can do it (a setting that exists nowhere else, a one-time verification page), send the same call again within ${RETRY}s: that opens a window for the rest of the step. Close the tabs when you are done."
  show_hints browser-gate-hints.txt
} >&2
exit 2

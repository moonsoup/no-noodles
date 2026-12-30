#!/usr/bin/env bash
# Tests for hooks/browser_gate.sh (rule #1, v1.4.0): the first browser call in a session is blocked
# and names the alternatives; the same call again opens a window; closing a tab always passes;
# other tools are ignored; the browser_gate key (and legacy state) turns it off.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HOOK="$HERE/../hooks/browser_gate.sh"
FAILS=0
check() {
	if [ "$2" -eq 0 ]; then echo "    OK: $1"; else echo "    FAIL: $1" >&2; FAILS=$((FAILS + 1)); fi
}

[ -f "$HOOK" ]; check "browser_gate.sh exists" $?
bash -n "$HOOK"; check "browser_gate.sh has valid bash syntax" $?

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export CLAUDE_CONFIG_DIR="$TMP/claude"
STATE="$CLAUDE_CONFIG_DIR/no-noodles/browser-gate"
mkdir -p "$CLAUDE_CONFIG_DIR"
cd "$TMP"

CHROME="mcp__claude-in-chrome__navigate"

call() { # session tool -> exit code; stderr into $ERR
	ERR="$(python3 -c "
import json, sys
print(json.dumps({'tool_name': sys.argv[2], 'session_id': sys.argv[1], 'tool_input': {'url': 'https://example.com'}}))
" "$1" "$2" | bash "$HOOK" 2>&1 >/dev/null)"
}

aged() { # session "LAST_BLOCK_AGE OPEN_FOR": write the state as if it were that old
	python3 - "$STATE/$1" "$2" "$3" <<'EOF'
import sys, time
now = int(time.time())
last = now - int(sys.argv[2]) if sys.argv[2] != "-" else 0
until = now + int(sys.argv[3]) if sys.argv[3] != "-" else 0
open(sys.argv[1], "w").write(f"{last} {until}\n")
EOF
}

call s0 Bash; check "other tools are ignored" $?
call s0 mcp__claude_ai_Gmail__search_threads; check "other MCP tools are ignored" $?
echo 'mcp__ but not json' | bash "$HOOK" >/dev/null 2>&1; check "unreadable input passes" $?

call s1 "$CHROME"; [ $? -eq 2 ]; check "first Chrome call is blocked" $?
echo "$ERR" | grep -q "BROWSER GATE"; check "the message names the gate" $?
echo "$ERR" | grep -q "First look for a script, an API"; check "the message says what to do instead" $?
call s1 "$CHROME"; check "the same call again passes" $?
call s1 mcp__claude-in-chrome__computer; check "the window is open for the next browser call" $?

for tool in mcp__playwright__browser_navigate mcp__plugin_x_playwright__browser_click mcp__puppeteer__puppeteer_navigate; do
	call "p-$tool" "$tool"; [ $? -eq 2 ]; check "blocked: $tool" $?
done

call s2 "$CHROME"; [ $? -eq 2 ]; check "sessions are independent (s2 blocked)" $?
aged s2 600 -
call s2 "$CHROME"; [ $? -eq 2 ]; check "a block older than the retry time does not count" $?
aged s2 - 300
call s2 "$CHROME"; check "an open window passes" $?
aged s2 - -5
call s2 "$CHROME"; [ $? -eq 2 ]; check "a window that has ended blocks again" $?

call s3 mcp__claude-in-chrome__tabs_close_mcp; check "closing a Chrome tab passes" $?
call s3 mcp__playwright__browser_close; check "closing the Playwright browser passes" $?
call s3 "$CHROME"; [ $? -eq 2 ]; check "closing opened no window" $?

call "../../etc/x" "$CHROME"; [ $? -eq 2 ]; check "hostile session id still gated" $?
[ ! -e "$TMP/etc/x" ] && [ ! -e "$TMP/claude/etc/x" ]; check "session id cannot escape the state folder" $?

mkdir -p "$CLAUDE_CONFIG_DIR/no-noodles"
echo "DNS records: use my-dns-tool" > "$CLAUDE_CONFIG_DIR/no-noodles/browser-gate-hints.txt"
call s4 "$CHROME"; [ $? -eq 2 ]; check "blocked with a hints file" $?
echo "$ERR" | grep -q "use my-dns-tool"; check "the user's own hints are shown" $?

echo '{"browser_gate": "off"}' > "$CLAUDE_CONFIG_DIR/no-noodles.json"
call s5 "$CHROME"; check "browser_gate off in config -> passes" $?
rm -f "$CLAUDE_CONFIG_DIR/no-noodles.json"
echo off > "$CLAUDE_CONFIG_DIR/browser-gate.state"
call s6 "$CHROME"; check "legacy browser-gate.state off -> passes" $?
rm -f "$CLAUDE_CONFIG_DIR/browser-gate.state"
call s7 "$CHROME"; [ $? -eq 2 ]; check "on again by default" $?

echo ""
if [ "$FAILS" -eq 0 ]; then
	echo "BROWSER_GATE TEST: ALL CHECKS PASSED."
else
	echo "BROWSER_GATE TEST: $FAILS CHECK(S) FAILED." >&2
	exit 1
fi

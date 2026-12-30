#!/usr/bin/env bash
# Tests for hooks/check_first_gate.sh (rule #4, v1.4.0): creating a page or document is blocked
# until something was looked for; a recent skill search passes it; the same call again opens a
# window; updates and edits are never stopped; the check_first_gate key turns it off.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HOOK="$HERE/../hooks/check_first_gate.sh"
FAILS=0
check() {
	if [ "$2" -eq 0 ]; then echo "    OK: $1"; else echo "    FAIL: $1" >&2; FAILS=$((FAILS + 1)); fi
}

[ -f "$HOOK" ]; check "check_first_gate.sh exists" $?
bash -n "$HOOK"; check "check_first_gate.sh has valid bash syntax" $?
MARK=".cache/skillsearch/last-search"
grep -qF "$MARK" "$HOOK" && grep -qF "$MARK" "$HERE/../tools/skillsearch.py"
check "the hook and tools/skillsearch.py name the same mark file" $?

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export CLAUDE_CONFIG_DIR="$TMP/claude"
export CHECK_FIRST_MARK="$TMP/last-search"
unset CHECK_FIRST_MAX_AGE
mkdir -p "$CLAUDE_CONFIG_DIR"
cd "$TMP"

PUBLISH="mcp__claude-artifacts__publish_version"
FILES="mcp__claude-artifacts__publish_files"
FROM_TYPE="mcp__claude-artifacts__create_from_type"
DOC="mcp__claude_ai_Claude_Docs__batch"
NEW_DOC='{"batch": [], "container": {"kind": "project", "create": {"name": "x"}}}'

call() { # session tool tool_input_json -> exit code; stderr into $ERR
	ERR="$(python3 -c "
import json, sys
print(json.dumps({'tool_name': sys.argv[2], 'session_id': sys.argv[1], 'tool_input': json.loads(sys.argv[3])}))
" "$1" "$2" "$3" | bash "$HOOK" 2>&1 >/dev/null)"
}

mark_age() { # seconds: the last skill search was that long ago
	python3 - "$CHECK_FIRST_MARK" "$1" <<'EOF'
import os, sys, time
open(sys.argv[1], "a").close()
t = time.time() - int(sys.argv[2])
os.utime(sys.argv[1], (t, t))
EOF
}

call s0 Bash '{"command": "ls"}'; check "other tools are ignored" $?
call s0 mcp__claude-artifacts__list_artifacts '{}'; check "reading artifacts is ignored" $?
echo 'mcp__ but not json' | bash "$HOOK" >/dev/null 2>&1; check "unreadable input passes" $?

call c1 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "a new page (publish_version) is blocked" $?
echo "$ERR" | grep -q "CHECK FIRST"; check "the message names the gate" $?
echo "$ERR" | grep -q "look for what already exists"; check "the message says what to do instead" $?
call c2 "$FILES" '{"title": "x", "files": []}'; [ $? -eq 2 ]; check "a new page (publish_files) is blocked" $?
call c3 "$FROM_TYPE" '{"type": "t"}'; [ $? -eq 2 ]; check "a new page from a type is blocked" $?
call c4 "$DOC" "$NEW_DOC"; [ $? -eq 2 ]; check "a new document is blocked" $?

call c1 "$PUBLISH" '{"title": "x", "content": "y"}'; check "the same call again passes" $?
call c1 "$DOC" "$NEW_DOC"; check "and opens the window for the rest of the build" $?
call c5 "$DOC" "$NEW_DOC"; [ $? -eq 2 ]; check "sessions are independent" $?

call u1 "$PUBLISH" '{"slug": "abc", "base_version": "1", "content": "y"}'; check "a new version of an existing page passes" $?
call u1 mcp__claude-artifacts__edit_version '{"slug": "abc", "edits": []}'; check "an edit passes" $?
call u1 "$DOC" '{"batch": [{}], "container": {"kind": "project", "id": "abc"}}'; check "changing an existing document passes" $?
call u1 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "updates open no window for a creation" $?

mark_age 5
call m1 "$PUBLISH" '{"title": "x", "content": "y"}'; check "a skill search just now passes it" $?
[ -z "$ERR" ]; check "and it passes silently" $?
mark_age 14400
call m2 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "a search four hours ago does not" $?
mark_age 600
export CHECK_FIRST_MAX_AGE=300
call m3 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "CHECK_FIRST_MAX_AGE shortens the time" $?
export CHECK_FIRST_MAX_AGE=900
call m4 "$PUBLISH" '{"title": "x", "content": "y"}'; check "CHECK_FIRST_MAX_AGE lengthens the time" $?
unset CHECK_FIRST_MAX_AGE
rm -f "$CHECK_FIRST_MARK"

mkdir -p "$CLAUDE_CONFIG_DIR/no-noodles"
echo "Status pages: use my-status-skill" > "$CLAUDE_CONFIG_DIR/no-noodles/check-first-hints.txt"
call h1 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "blocked with a hints file" $?
echo "$ERR" | grep -q "use my-status-skill"; check "the user's own hints are shown" $?

echo '{"check_first_gate": "off"}' > "$CLAUDE_CONFIG_DIR/no-noodles.json"
call o1 "$PUBLISH" '{"title": "x", "content": "y"}'; check "check_first_gate off in config -> passes" $?
rm -f "$CLAUDE_CONFIG_DIR/no-noodles.json"
echo off > "$CLAUDE_CONFIG_DIR/check-first-gate.state"
call o2 "$PUBLISH" '{"title": "x", "content": "y"}'; check "legacy check-first-gate.state off -> passes" $?
rm -f "$CLAUDE_CONFIG_DIR/check-first-gate.state"
call o3 "$PUBLISH" '{"title": "x", "content": "y"}'; [ $? -eq 2 ]; check "on again by default" $?

echo ""
if [ "$FAILS" -eq 0 ]; then
	echo "CHECK_FIRST_GATE TEST: ALL CHECKS PASSED."
else
	echo "CHECK_FIRST_GATE TEST: $FAILS CHECK(S) FAILED." >&2
	exit 1
fi

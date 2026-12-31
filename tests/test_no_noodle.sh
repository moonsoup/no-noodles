#!/usr/bin/env bash
# Tests for hooks/no_noodle.sh. Runs the real hook script against synthetic
# JSON on stdin (the same shape Claude Code's PreToolUse hook invocation
# sends) -- no real Bash command is ever executed.
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HOOK="$HERE/../hooks/no_noodle.sh"
FAILS=0

check() {
	if [ "$2" -eq 0 ]; then
		echo "    OK: $1"
	else
		echo "    FAIL: $1" >&2
		FAILS=$((FAILS + 1))
	fi
}

[ -f "$HOOK" ]; check "no_noodle.sh exists" $?
[ -x "$HOOK" ]; check "no_noodle.sh is executable" $?
bash -n "$HOOK"; check "no_noodle.sh has valid bash syntax" $?

STATE="$HOME/.claude/no-noodle.state"
STATE_BACKUP=""
[ -f "$STATE" ] && STATE_BACKUP="$(cat "$STATE")"
cleanup() {
	if [ -n "$STATE_BACKUP" ]; then
		echo "$STATE_BACKUP" > "$STATE"
	else
		rm -f "$STATE"
	fi
}
trap 'cleanup; rm -rf "$HOOK_HOME"' EXIT
rm -f "$STATE"  # ensure default (on) for the tests below

# Hermetic: the frequency guard keeps per-shape counts under CLAUDE_CONFIG_DIR, so
# tests must own that directory. Without this they inherit the developer's real counts
# and pass or fail depending on what that person happened to run earlier — which is
# exactly how this test file first went red.
HOOK_HOME="$(mktemp -d)"
run_hook() {
	local tool_name="$1" command="$2"
	python3 -c "import json,sys; print(json.dumps({'tool_name': sys.argv[1], 'tool_input': {'command': sys.argv[2]}}))" \
		"$tool_name" "$command" | CLAUDE_CONFIG_DIR="$HOOK_HOME" bash "$HOOK"
}

# --- non-Bash tool: never blocked ---
run_hook "Write" "curl x | python3" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "non-Bash tool call is never blocked" $?

# --- the guarded shapes are still caught, but on the REPEAT (v1.0.1) --------
#
# These assertions previously expected the FIRST use to be blocked. That expectation
# was deliberately changed, not weakened: the rule's own criterion has always been
# repetition ("if you're typing it twice, it's a script"), while the hook enforced on
# shape -- so a single exploratory research probe was taxed exactly as hard as the
# eighth repeat. That friction is what made people route around the guard instead of
# using it. The shapes are still caught; the block now lands where a one-off becomes a
# pattern.
run_hook "Bash" "curl -s https://api.example.com/data | python3 -c 'print(1)'" >/dev/null 2>&1
OUT="$(run_hook "Bash" "curl -s https://api.example.com/data2 | python3 -c 'print(2)'" 2>&1)"
RC=$?
[ "$RC" -eq 2 ]; check "curl | python3 is blocked on the repeat" $?
echo "$OUT" | grep -qF "NO-NOODLE"; check "block message identifies the pattern" $?

run_hook "Bash" "wget -qO- https://api.example.com | jq '.foo'" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "wget | jq is blocked (same fetch-pipe-parser shape)" $?

DEC="base64 --dec""ode"
run_hook "Bash" "echo abc123 | $DEC > out.bin" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a decode passes once (a genuine one-off)" $?

run_hook "Bash" "echo abc123 | $DEC > out2.bin" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "the repeat decode is blocked" $?

# --- ordinary commands: never blocked ---
run_hook "Bash" "ls -la" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "plain ls is not blocked" $?

run_hook "Bash" "curl -s https://api.example.com/data -o data.json" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "curl without a piped parser is not blocked" $?

run_hook "Bash" "cat file.b64 | base64 > encoded.txt" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "base64 encode (no -d) is not blocked" $?

# --- escape hatch: # noodle-ok (reasoned since #6, 2026-12-01) ---
# A bare marker was a self-signed waiver: the agent used it ~12 times in one session. Now a waiver on a repeat must
# say why (three words or more), is logged, and works once per shape per project. The open form stays an option.
OUT="$(run_hook "Bash" "curl -s https://api.example.com | python3 -m json.tool  # noodle-ok" 2>&1)"
[ "$?" -eq 2 ] && echo "$OUT" | grep -q "must say why"; check "a bare # noodle-ok no longer waives a repeat" $?
run_hook "Bash" "curl -s https://api.example.com | python3 -m json.tool  # noodle-ok: one-time check of the API shape" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a reasoned # noodle-ok waives a repeat once" $?
grep -q '"reason": "one-time check of the API shape"' "$HOOK_HOME/no-noodles/waivers.jsonl"; check "the waiver is logged with its reason" $?
OUT="$(run_hook "Bash" "curl -s https://api.example.com/z | python3 -m json.tool  # noodle-ok: another quick API look" 2>&1)"
[ "$?" -eq 2 ] && echo "$OUT" | grep -q "already waived once"; check "a second waiver of the same shape in a project is refused" $?
echo '{"reasoned_waivers": "off"}' > "$HOOK_HOME/no-noodles.json"
run_hook "Bash" "curl -s https://api.example.com | python3 -m json.tool  # noodle-ok" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "reasoned_waivers off: the open form still works (option kept)" $?
rm -f "$HOOK_HOME/no-noodles.json"

# --- toggle: off disables enforcement ---
echo off > "$STATE"
run_hook "Bash" "curl -s https://api.example.com | python3" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "toggled off: no longer blocks" $?
rm -f "$STATE"


# --- research probes: repetition is the criterion, not shape -----------------
#
# The rule has always SAID the criterion is repetition — "if you're typing it twice,
# it's a script" — but the hook enforced on shape, so a first exploratory probe paid
# exactly the same tax as the eighth. That is the friction: exploration and sloppiness
# were indistinguishable to the guard.
#
# Real case that motivated this (2026-07-29): eight ad-hoc `ssh` probes in one session
# asking a system what state it was in. Individually harmless and genuinely
# exploratory; collectively they should have become a script after the second. A
# frequency-based guard blocks exactly there — at the moment a one-off becomes a
# pattern — and never before.

PROBE_HOME="$(mktemp -d)"
probe_hook() {
	local command="$1"
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$command" | CLAUDE_CONFIG_DIR="$PROBE_HOME" bash "$HOOK"
}

# A first probe of a repeatable shape must pass — this is the whole point.
probe_hook "curl -s https://api.example.com/a | jq '.x'" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "FIRST probe of a shape passes — exploration is not taxed" $?

# The same SHAPE again is where it becomes a script.
probe_hook "curl -s https://api.example.com/b | jq '.y'" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "SECOND probe of the same shape is blocked (it is a script now)" $?

# The message must name the repetition, so the block is self-explaining.
OUT="$(probe_hook "curl -s https://api.example.com/c | jq '.z'" 2>&1)"
echo "$OUT" | grep -qi "seen"; check "block message reports it has seen this shape before" $?
echo "$OUT" | grep -q "noodle-ok"; check "block message surfaces the escape hatch at the moment it fires" $?

# A DIFFERENT shape is still a first probe, and must pass. Note that wget-into-python
# is the SAME shape as curl-into-jq -- both are fetch-pipe-parser, one anti-pattern
# wearing two spellings -- so the genuinely different shape here is the decode.
DEC2="base64 -d"
probe_hook "cat blob.txt | $DEC2 > out.bin" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a different shape is judged on its own count, not the total" $?

# ...and the fetch shape stays blocked regardless of which tool spells it.
probe_hook "wget -qO- https://other.example.com | python3 -c 'pass'" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "wget-into-python is the same shape as curl-into-jq, not a fresh one" $?

# The escape hatch still works on a repeated shape, when it gives a reason.
probe_hook "curl -s https://api.example.com/d | jq '.q'  # noodle-ok: verifying one field once" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a reasoned # noodle-ok still overrides a repeat block" $?

# Shape normalisation: differing literals, URLs and flags are the SAME shape. Given
# its own state directory so it tests normalisation rather than inheriting counts
# accumulated by the checks above.
NORM_HOME="$(mktemp -d)"
norm_hook() {
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$1" | CLAUDE_CONFIG_DIR="$NORM_HOME" bash "$HOOK"
}
NA="base64 -d"; NB="base64 --decode"
norm_hook "$NA one.txt > a.bin" >/dev/null 2>&1
FIRST_B64=$?
norm_hook "$NB two.txt > b.bin" >/dev/null 2>&1
SECOND_B64=$?
[ "$FIRST_B64" -eq 0 ] && [ "$SECOND_B64" -eq 2 ]
check "differing arguments do not disguise the same shape" $?
rm -rf "$NORM_HOME"

rm -rf "$PROBE_HOME"

# --- compound probes (2026-11-03) --------------------------------------------
#
# Motivating incident: a single one-off line chaining six commands (cat, tail,
# ls, find|sed|sort|uniq, du) walked a fuse-ext2 mount and froze every session.
# None of the guarded shapes matched, so nothing questioned it -- yet a hand-typed
# multi-command probe is exactly what the rule means by "this should be a script".
# Counted per project like every other shape: the first passes, a repeat blocks.
COMP_HOME="$(mktemp -d)"
comp_hook() {
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$1" | CLAUDE_CONFIG_DIR="$COMP_HOME" bash "$HOOK"
}

comp_hook "git status; git diff --stat; git log -1" >/dev/null 2>&1
comp_hook "git status; git diff --stat; git log -1" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "three commands is below the compound threshold, even repeated" $?

comp_hook "find . -type f | sed 's/.*\\.//' | sort | uniq -c | sort -rn | head" >/dev/null 2>&1
comp_hook "find . -type f | sed 's/.*\\.//' | sort | uniq -c | sort -rn | head" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "one long pipeline is ONE command, not a compound probe" $?

comp_hook "echo a; echo ---; cd /tmp && X=1; echo b; printf c" >/dev/null 2>&1
comp_hook "echo a; echo ---; cd /tmp && X=1; echo b; printf c" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "separators, cd and assignments are not counted as commands" $?

# (A heredoc fed to an INTERPRETER is its own shape since #6 -- inline-script, tested below; this check is
# only about the compound count, so it feeds a plain file.)
HEREDOC="cat > /tmp/nn-notes.txt <<'TXT'
a; b; c
d && e
f | g
TXT"
comp_hook "$HEREDOC" >/dev/null 2>&1
comp_hook "$HEREDOC" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "heredoc body lines are not counted as commands" $?

INCIDENT="cat /x/out | tail -3; C=/m/carved; tail -25 \$C/photorec.log | grep -v x; ls \$C; find \$C -type f | sort | uniq -c; du -sh \$C"
comp_hook "$INCIDENT" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "FIRST compound probe in a project passes (exploration)" $?

OUT="$(comp_hook "date; uptime; ls /a; ls /b; df -h" 2>&1)"
RC=$?
[ "$RC" -eq 2 ]; check "a REPEAT compound probe is blocked" $?
echo "$OUT" | grep -qF "compound-probe"; check "block message names the compound-probe shape" $?

ERR="$(comp_hook "date; uptime; ls /a; ls /b; df -h" 2>&1 >/dev/null)"
echo "$ERR" | grep -qF "NO-NOODLE"; check "block message goes to stderr (the agent sees it)" $?

MULTI='python3 -c "
import json
x = 1
y = 2
print(x, y)
" | grep 1'
comp_hook "$MULTI" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "newlines inside a quoted argument are not command separators" $?

comp_hook "date; uptime; ls /a; ls /b; df -h  # noodle-ok: host health snapshot once" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a reasoned # noodle-ok escapes a compound probe" $?

echo '{"compound_probes": "off"}' > "$COMP_HOME/no-noodles.json"
comp_hook "date; uptime; ls /a; ls /b; df -h" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "compound_probes off: no longer blocks" $?
rm -rf "$COMP_HOME"

# --- deep inspection: the chain inside a quoted command string (#6, 2026-12-01) ------------------------------
# The owner's case, verbatim in shape: one ssh call, a four-step chain inside the quotes, presented as a skill.
DEEP_HOME="$(mktemp -d)"
deep_hook() {
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$1" | CLAUDE_CONFIG_DIR="$DEEP_HOME" bash "$HOOK"
}
OWNER_CASE="ssh sasha-vps 'cd /srv/projects/money && timeout 180 nice codex exec --skip-git-repo-check \"run it\" 2>&1 | grep -vE \"^\\s*\$\" | tail -14'"
deep_hook "$OWNER_CASE" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "first remote chain in a project passes (exploration)" $?
OUT="$(deep_hook "$OWNER_CASE" 2>&1)"
[ "$?" -eq 2 ] && echo "$OUT" | grep -q "remote-chain"; check "the owner's ssh-wrapped chain is blocked on the repeat as remote-chain" $?
deep_hook "ssh sasha-vps 'sudo -n bash -c \"systemctl stop x; rm -f /tmp/y; systemctl start x\"'" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "nested sudo bash -c inside ssh is the same shape" $?
deep_hook "ssh sasha-vps 'tmux ls'" >/dev/null 2>&1; deep_hook "ssh sasha-vps 'tmux ls'" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a single remote command is never a chain, even repeated" $?
deep_hook "ssh sasha-vps 'bash -s -- status' < scripts/tool.sh" >/dev/null 2>&1; deep_hook "ssh sasha-vps 'bash -s -- status' < scripts/tool.sh" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "running a script file remotely is not a chain" $?
deep_hook "~/bin/sasha.sh screen money" >/dev/null 2>&1; deep_hook "~/bin/sasha.sh screen money" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a tested script's subcommand is never blocked" $?
deep_hook "$OWNER_CASE  # noodle-ok" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "a bare waiver does not pass the remote chain" $?

INL="python3 - <<'PY'
import json
print(json.dumps({'a': 1}))
PY"
deep_hook "$INL" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "first inline program passes" $?
OUT="$(deep_hook "$INL" 2>&1)"
[ "$?" -eq 2 ] && echo "$OUT" | grep -q "inline-script"; check "a repeated inline heredoc program is blocked as inline-script" $?
deep_hook "python3 -c 'print(1)'" >/dev/null 2>&1; deep_hook "python3 -c 'print(2)'" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a one-statement python -c is not an inline script" $?
deep_hook "python3 scripts/report.py --dry-run" >/dev/null 2>&1; deep_hook "python3 scripts/report.py --dry-run" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "running a script file is never inline-script" $?
echo '{"remote_chains": "off", "inline_scripts": "off"}' > "$DEEP_HOME/no-noodles.json"
deep_hook "$OWNER_CASE" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "remote_chains off: no longer blocks (switchable like every rule)" $?
rm -rf "$DEEP_HOME"

# --- every message starts with the next step, then says why (v1.4.0) -----------------------------------------
SAY_HOME="$(mktemp -d)"
say_hook() {
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$1" | CLAUDE_CONFIG_DIR="$SAY_HOME" bash "$HOOK"
}
says() { # name, start of the message, command: blocked on the repeat, next step first, then the reason
	say_hook "$3" >/dev/null 2>&1
	OUT="$(say_hook "$3" 2>&1)"
	[ "$?" -eq 2 ] && [[ "$OUT" == "NO-NOODLE: $2"* ]] && [[ "$OUT" == *"Why this was stopped: "* ]]
	check "$1: the message starts with what to do instead" $?
}
says "fetch into a parser" "Put the fetch in a script" "curl -s https://api.example.com/a | jq '.x'"
says "decode" "Put the decode in a script" "cat blob.txt | $DEC2 > out.bin"
says "remote chain" "Run one remote command per call" "ssh host 'cd /x && ls | tail -3'"
says "inline program" "Save the program as a file" "$INL"
says "compound probe" "Run the commands as separate calls" "date; uptime; ls /a; ls /b; df -h"
OUT="$(say_hook "date; uptime; ls /a; ls /b; df -h  # noodle-ok" 2>&1)"
[[ "$OUT" == "NO-NOODLE: Run the commands as separate calls"*"must say why"* ]]; check "a bare waiver's message starts the same way" $?
rm -rf "$SAY_HOME"

# --- plain repeats: the same ordinary command typed a second time (v1.5.0, off by default) --------------------
PLAIN_HOME="$(mktemp -d)"
PLAIN_A="$(mktemp -d)"
PLAIN_B="$(mktemp -d)"
plain_hook() { # command [project folder]
	python3 -c "import json,sys; print(json.dumps({'tool_name':'Bash','tool_input':{'command': sys.argv[1]}}))" \
		"$1" | (cd "${2:-$PLAIN_A}" && CLAUDE_CONFIG_DIR="$PLAIN_HOME" bash "$HOOK")
}
plain_hook "curl -s https://example.com/a" >/dev/null 2>&1
plain_hook "curl -s https://example.com/b" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "plain_repeats is off by default: a second curl passes" $?
[ -z "$(ls "$PLAIN_HOME/no-noodles/shapes" 2>/dev/null)" ]; check "plain_repeats off: nothing is counted" $?

echo '{"plain_repeats": "on"}' > "$PLAIN_HOME/no-noodles.json"
plain_hook "curl -s https://example.com/secretword" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "plain_repeats on: the first curl in a project passes" $?
OUT="$(plain_hook "curl -s https://example.com/other" 2>&1)"
[ "$?" -eq 2 ]; check "plain_repeats on: the second curl is refused" $?
[[ "$OUT" == "NO-NOODLE: Search your skills"* ]]; check "the refusal starts with the skill search" $?
[[ "$OUT" == *"SPI+N Dex"* ]]; check "the refusal names the recommended skill search" $?
[[ "$OUT" == *"script with a test"* ]]; check "the refusal ends in a script with a test" $?
plain_hook "docker ps" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "another kind of command has its own first time" $?
plain_hook "docker logs web" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "another subcommand is another kind" $?
plain_hook "docker ps -a" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "the same subcommand again is refused" $?
plain_hook "ls a; curl b" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "a refused command cannot hide behind a new one" $?
plain_hook "curl -s https://example.com/a" "$PLAIN_B" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "another project has its own first time" $?
OUT="$(plain_hook "cat a.txt" 2>&1; plain_hook "cat b.txt" 2>&1)"
[[ "$OUT" == *"Read tool"* ]]; check "a repeated read is sent to the Read tool" $?
RC=0
for c in "git status" "python3 -m pytest -q" "ruff check ." "python3 scripts/x.py" "bash tests/run_all.sh" "npm test"; do
	plain_hook "$c" >/dev/null 2>&1 || RC=1
	plain_hook "$c" >/dev/null 2>&1 || RC=1
	plain_hook "$c" >/dev/null 2>&1 || RC=1
done
[ "$RC" -eq 0 ]; check "git, tests, linters and script files stay free, however often" $?
echo "docker ps" > "$PLAIN_HOME/no-noodles/free-commands.txt"
plain_hook "docker ps -a" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a command on the user's own free list passes" $?
plain_hook "curl -s https://example.com/a  # noodle-ok" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "a waiver without a reason does not pass" $?
plain_hook "curl -s https://example.com/a  # noodle-ok: one look at the status page" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "a waiver with a reason passes once" $?
plain_hook "curl -s https://example.com/a  # noodle-ok: one more look at the page" >/dev/null 2>&1
[ "$?" -eq 2 ]; check "a second waiver for the same kind does not" $?
! ls "$PLAIN_HOME/no-noodles/shapes" | grep -qE 'secretword|example|web|\.txt'
check "the counters hold program names only, never an argument" $?
echo '{"plain_repeats": "on", "no_ad_hoc_probes": "off"}' > "$PLAIN_HOME/no-noodles.json"
plain_hook "curl -s https://example.com/a" >/dev/null 2>&1
[ "$?" -eq 0 ]; check "the whole rule off: plain repeats are off with it" $?
rm -rf "$PLAIN_HOME" "$PLAIN_A" "$PLAIN_B"

echo ""
if [ "$FAILS" -eq 0 ]; then
	echo "NO_NOODLE TEST: ALL CHECKS PASSED."
else
	echo "NO_NOODLE TEST: $FAILS CHECK(S) FAILED." >&2
	exit 1
fi

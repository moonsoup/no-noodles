#!/usr/bin/env bash
# PreToolUse hook — rule #4 "check before building", for pages and documents (v1.4.0).
#
# check_before_build.sh guards Write and Bash, so it never sees a page, document or deck that is
# created through an MCP tool. That is how a page gets written by hand while the skill for it
# sits unused. This covers that hole; nothing about the existing gate changes.
#
# Only CREATING asks the question (exit 2). A new version of an existing page, an edit, or a
# change to an existing document is never stopped. A creation passes when
#   - a skill search ran in the last CHECK_FIRST_MAX_AGE seconds (default 1800), because that IS
#     the check: tools/skillsearch.py touches the mark file CHECK_FIRST_MARK
#     (default ~/.cache/skillsearch/last-search) at every search. A search with any other tool
#     counts too (v1.5.1): this hook sees the call and leaves the mark itself. It knows a search by
#     its name (skillsearch, skill-search, spi-n-dex, find-skills, any spelling) in a Skill call, a
#     connector's tool or the program a Bash line runs; add your own names, one per line, in
#     $CLAUDE_CONFIG_DIR/no-noodles/skill-searches.txt;
#   - or the same call is sent again within 120 seconds, the deliberate one, which opens a
#     30-minute window for the rest of the build.
#
# Your own hints: the lines of $CLAUDE_CONFIG_DIR/no-noodles/check-first-hints.txt are shown with
# the message, e.g. which of your skills writes which kind of page. They stay on your machine.
#
# Switch: config key `check_first_gate` (default on) via /noodle-options, or the legacy
#   echo off > $CLAUDE_CONFIG_DIR/check-first-gate.state
INPUT=$(cat)
SEARCHES="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/no-noodles/skill-searches.txt"

names_a_search() { # does the call mention a skill search at all? Plain text match, starts no program
  local line
  [[ "$INPUT" == *skillsearch* || "$INPUT" == *skill?search* || "$INPUT" == *spi?n?dex* || "$INPUT" == *find?skills* ]] && return 0
  [ -f "$SEARCHES" ] || return 1
  while read -r line || [ -n "$line" ]; do
    case "$line" in ''|'#'*) continue ;; esac
    [[ "$INPUT" == *"$line"* ]] && return 0
  done < "$SEARCHES"
  return 1
}
shopt -s nocasematch
case "$INPUT" in *mcp__*) ;; *) names_a_search || exit 0 ;; esac   # cheap: most calls are neither
shopt -u nocasematch

# Is this call CREATING something? A publish with a slug is a new version of an existing page; a
# document batch without container.create changes a document that is already there.
# Or is it itself a skill search? Then it leaves the mark, whatever tool it is made with (v1.5.1).
DECIDE=$(printf '%s' "$INPUT" | python3 -c '
import json, os, re, shlex, sys
try:
    d = json.load(sys.stdin)
except Exception:
    raise SystemExit
t = d.get("tool_name") or ""
i = d.get("tool_input") or {}


def norm(text):
    return re.sub(r"[\s_]+", "-", str(text).lower())


names = ["skillsearch", "skill-search", "spi-n-dex", "find-skills"]
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        names += [norm(x.strip()) for x in f if x.strip() and not x.startswith("#")]
except (OSError, ValueError):
    pass


def named(text):
    return any(n in norm(text) for n in names)


def runs_a_search(command):
    # Only the program that is run counts, not a file name among its arguments.
    lex = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    start, hit = True, False
    try:
        words = list(lex)
    except ValueError:
        return False
    for w in words:
        if set(w) <= set(";|&()"):
            if hit:
                return True
            start = True
        elif hit:
            if w not in ("index", "show", "help", "--help", "-h", "--version"):
                return True
            hit = False
        elif start:
            base = os.path.basename(w)
            if (w[0:1] == "-" or w.isdigit() or re.match(r"[A-Za-z_]\w*=", w)
                    or re.fullmatch(r"(python|bash|sh|zsh|node|npx|uvx|uv|run|env|nice|time)[\d.]*", base)):
                continue
            start = False
            hit = named(os.path.splitext(base)[0])
    return hit


searching = (
    (t == "Skill" and named(i.get("skill") or ""))
    or (t.startswith("mcp__") and named(t))
    or (t == "Bash" and runs_a_search(str(i.get("command") or "")))
)
creating = False
if t in ("mcp__claude-artifacts__publish_version", "mcp__claude-artifacts__publish_files"):
    creating = not i.get("slug")
elif t == "mcp__claude-artifacts__create_from_type":
    creating = True
elif t == "mcp__claude_ai_Claude_Docs__batch":
    creating = bool((i.get("container") or {}).get("create"))
print("create" if creating else "search" if searching else "pass")
' "$SEARCHES" 2>/dev/null)
case "$DECIDE" in create|search) ;; *) exit 0 ;; esac

HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib_config.sh
source "$HOOK_DIR/lib_config.sh"
[ "$(resolve_state check_first_gate "$CLAUDE_DIR/check-first-gate.state")" = "off" ] && exit 0

MARK="${CHECK_FIRST_MARK:-$HOME/.cache/skillsearch/last-search}"
MAX_AGE="${CHECK_FIRST_MAX_AGE:-1800}"
case "$MAX_AGE" in ''|*[!0-9]*) MAX_AGE=1800 ;; esac
if [ "$DECIDE" = "search" ]; then   # never stopped, whether the mark could be written or not
  { mkdir -p "$(dirname "$MARK")" && touch "$MARK"; } 2>/dev/null
  exit 0
fi
if [ -f "$MARK" ]; then
  MTIME=$(python3 -c "import os,sys; print(int(os.path.getmtime(sys.argv[1])))" "$MARK" 2>/dev/null)
  case "$MTIME" in ''|*[!0-9]*) MTIME=0 ;; esac
  [ "$MTIME" -gt 0 ] && [ $(($(date +%s) - MTIME)) -le "$MAX_AGE" ] && exit 0
fi

gate_passes "$(session_file check-first "$INPUT")" 120 1800 && exit 0

{
  echo "CHECK FIRST (no-noodle rule #4): Before writing a page or document by hand, look for what already exists: a skill that writes this kind of page (search your skills, e.g. python3 tools/skillsearch.py search WORDS), and an existing page that should be UPDATED instead (updates are never stopped here). Why this was stopped: this call CREATES a new one. A skill search in the last $((MAX_AGE / 60)) minutes passes this by itself. If you have checked and it really is new, send the same call again within 120s: that opens a 30-minute window for the rest of the build."
  show_hints check-first-hints.txt
} >&2
exit 2

#!/usr/bin/env python3
# build-ok: new capability (rule 1, plain repeats) -- hang_guard.inspect counts and
# measures commands; nothing here says WHICH ordinary command a line runs. The
# splitting and wrapper handling are hang_guard's own functions, not a second copy.
"""Rule 1, plain repeats (v1.5.0) -- name the kind(s) of ordinary command a Bash line runs.

The other shapes of rule 1 look at the form of a line (a fetch into a parser, a chain, an inline program). An
agent that types `curl`, then `grep`, then `curl` again, one plain command per call, passes all of them, and what
it did is lost when the session ends. With the key `plain_repeats` on, no_noodle.sh lets each kind through once
per project and refuses the second.

A kind is the program's name, plus the subcommand for tools that have them (`docker-ps`, `gh-pr-view`). It never
holds an argument: kinds become file names under $CLAUDE_CONFIG_DIR/no-noodles/shapes.

Free, however often: git; tests and linters; tasks a project defines itself (`npm run x`, `make x`); any script
file run by its path; the search tools this package names; words that do no work of their own (cd, echo, ...); and
whatever the user lists in $CLAUDE_CONFIG_DIR/no-noodles/free-commands.txt, one command per line ("docker compose").

Usage: plain_repeat.py [FREE_FILE] < command     prints the counted kinds, one per line (nothing = free)
"""
from __future__ import annotations

import os
import re
import shlex
import sys

from hang_guard import (INTERPRETERS, MARKER_RE, SHELLS, TRIVIAL_WORDS, _skip_prefixes, _split_outside_quotes,
                        _strip_heredocs, inner_strings)

SYSTEM_BINS = {"/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/local/bin", "/usr/local/sbin", "/opt/homebrew/bin",
               "/opt/homebrew/sbin", "/snap/bin"}
# Shell words that stand in front of a command, and those that only hold a construct together.
LEADING_WORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{"}
CONSTRUCT_WORDS = {"for", "case", "select", "function", "done", "fi", "esac", "}", "in"}
NO_WORK = TRIVIAL_WORDS | {"[", "[[", "test", "exit", "return", "wait", "source", ".", "unset", "read", "shift", "trap",
                           "pwd", "which", "type", "hash", "mkdir"}
FREE_PROGRAMS = {"git", "pytest", "ruff", "flake8", "mypy", "pyright", "pylint", "black", "isort", "tox", "nox", "coverage",
                 "eslint", "prettier", "tsc", "jest", "vitest", "mocha", "shellcheck", "shfmt", "bats", "phpunit",
                 "phpstan", "phpcs", "rspec", "rubocop", "golangci-lint", "make", "ctest", "spindlebox", "skillsearch"}
FREE_MODULES = {"pytest", "unittest", "doctest", "ruff", "flake8", "mypy", "pylint", "black", "isort", "coverage", "tox",
                "nox", "py_compile", "compileall"}
FREE_SUBCOMMANDS = {"npm": {"test", "t", "run", "run-script", "start"}, "yarn": {"test", "run", "start", "build", "lint"},
                    "pnpm": {"test", "run", "start", "build", "lint"}, "bun": {"test", "run"},
                    "cargo": {"test", "clippy", "fmt", "check", "build"}, "go": {"test", "vet", "fmt", "build"}}
# Runners whose next word is the real program.
RUNNERS = {("npx",), ("bunx",), ("uvx",), ("uv", "run"), ("poetry", "run"), ("pipenv", "run"), ("bundle", "exec")}
SUBCOMMAND_TOOLS = set(FREE_SUBCOMMANDS) | {
    "docker", "podman", "kubectl", "helm", "brew", "gh", "glab", "aws", "gcloud", "az", "pip", "pip3", "uv", "poetry",
    "terraform", "systemctl", "launchctl", "journalctl", "heroku", "vercel", "netlify", "wrangler", "supabase", "stripe",
    "apt", "apt-get", "dnf", "wp", "composer"}
# Flags in front of a subcommand that take a value: the value must not be taken for the subcommand.
VALUE_FLAGS = {"-n", "--namespace", "--context", "--kubeconfig", "-H", "--host", "-c", "-l", "--log-level", "--config",
               "--profile", "--region", "--output", "--endpoint-url", "-R", "--repo", "--project", "--account", "--prefix",
               "-w", "--workspace", "-C", "--cwd", "--filter", "-f", "--file", "-p", "--project-name", "--env-file",
               "--project-directory", "--path", "--chdir", "--api-key", "--token", "--scope"}
# A second word is kept only when it is one of these, so an argument can never get into a kind.
SECOND_WORDS = {"list", "ls", "view", "show", "get", "describe", "create", "edit", "update", "delete", "rm", "remove",
                "close", "merge", "status", "checks", "diff", "comment", "review", "ready", "run", "start", "stop",
                "restart", "up", "down", "logs", "ps", "exec", "build", "pull", "push", "inspect", "prune", "cp", "mv",
                "sync", "deploy", "watch", "download", "upload", "clone", "sync-status"}
# Behind a pipe these only trim what the command in front of them printed.
FILTERS = {"head", "tail", "sort", "uniq", "wc", "tr", "cut", "tee", "sed", "awk", "grep", "egrep", "rg", "jq", "cat", "less",
           "more", "column", "nl", "rev", "fold", "paste"}
INLINE = "-inline"
UNNAMED = "variable-command"
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._+-]*$")
SUB_RE = re.compile(r"^[a-z][a-z0-9-]*$")
ASSIGN_RE = re.compile(r"^\w+\+?=")
SUBSTITUTION_RE = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def _safe(kind: str) -> str:
    kind = re.sub(r"[^a-z0-9._+-]", "", kind.lower()).lstrip(".")[:60]
    return kind or UNNAMED


def _tokens(text: str) -> list[str]:
    try:
        toks = shlex.split(text, comments=True)
    except ValueError:
        toks = text.split()
    return [t for t in toks if not re.match(r"^\d*[<>]", t)]


def _words_after(toks: list[str]) -> list[str]:
    """The first two plain words after the program, with flags and their values left out."""
    out, i = [], 1
    while i < len(toks) and len(out) < 2:
        if toks[i].startswith("-"):
            i += 2 if toks[i] in VALUE_FLAGS else 1
            continue
        out.append(toks[i])
        i += 1
    return out


def _interpreter_kind(base: str, toks: list[str]) -> str:
    """'' when a script file or a free module is run, else the kind of what was typed inline."""
    i = 1
    while i < len(toks):
        t = toks[i]
        if t == "-m" and i + 1 < len(toks):
            return "" if toks[i + 1].split(".")[0] in FREE_MODULES else f"{base}-{toks[i + 1]}"
        if t in ("-", "-s") or re.match(r"^-[A-Za-z]*[cer]$", t):
            return base + INLINE
        if not t.startswith("-"):
            return ""
        i += 1
    return base + INLINE


def _kinds_of(toks: list[str], behind_pipe: bool, depth: int) -> list[str]:
    while toks and toks[0] in LEADING_WORDS:
        toks = toks[1:]
    if not toks or toks[0] in CONSTRUCT_WORDS:
        return []
    if toks[0] == "command" and len(toks) > 1 and toks[1] in ("-v", "-V"):
        return []
    whole, toks = toks, _skip_prefixes(toks)
    if not toks or toks[0] in NO_WORK:
        # `echo "$(df -h)"` and `X="$(curl ...)"`: the work is inside the quotes.
        found = []
        for word in whole:
            for m in SUBSTITUTION_RE.finditer(word):
                found += _line_kinds(m.group(1) or m.group(2) or "", depth + 1)
        return found
    for runner in RUNNERS:
        if tuple(toks[:len(runner)]) == runner:
            rest = toks[len(runner):]
            while rest and rest[0].startswith("-"):
                rest = rest[1:]
            if rest:
                return _kinds_of(rest, behind_pipe, depth)
    folder, base = os.path.split(toks[0])
    inner = inner_strings(toks)
    if base in SHELLS and inner:
        return _line_kinds(inner[0], depth + 1)
    if base == "ssh":
        return ["ssh"] if not inner or _line_kinds(inner[0], depth + 1) else []
    if base.rstrip("0123456789.") in INTERPRETERS | {"python"}:
        kind = _interpreter_kind(base, toks)
        return [kind] if kind else []
    if folder and folder not in SYSTEM_BINS:
        return []  # a script file (or a project's own program) run by its path
    if not NAME_RE.match(base):
        return [UNNAMED]
    if base in FREE_PROGRAMS or (behind_pipe and base in FILTERS):
        return []
    if base in SUBCOMMAND_TOOLS:
        words = _words_after(toks)
        if words and SUB_RE.match(words[0]):
            if words[0] in FREE_SUBCOMMANDS.get(base, ()):
                return []
            second = [w for w in words[1:] if w in SECOND_WORDS]
            return ["-".join([base, words[0], *second])]
    return [base]


def _line_kinds(cmd: str, depth: int = 0) -> list[str]:
    if depth > 3:
        return []
    found = []
    for statement in _split_outside_quotes(_strip_heredocs(MARKER_RE.sub("", cmd)), False):
        for n, stage in enumerate(_split_outside_quotes(statement, True)):
            found += _kinds_of(_tokens(stage), n > 0, depth)
    return found


def load_free(path: str) -> set[str]:
    """The user's own free list: one command per line, `#` starts a comment."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = [line.split("#")[0].split() for line in f]
    except OSError:
        return set()
    return {_safe("-".join(words)) for words in lines if words}


def kinds(cmd: str, free: set[str] | None = None) -> list[str]:
    """The kinds of plain command in this line that count, each once, in the order they stand."""
    out = []
    for kind in map(_safe, _line_kinds(cmd)):
        if kind in out or any(kind == f or kind.startswith(f + "-") for f in free or ()):
            continue
        out.append(kind)
    return out


if __name__ == "__main__":
    for each in kinds(sys.stdin.read(), load_free(sys.argv[1]) if len(sys.argv) > 1 else None):
        print(each)

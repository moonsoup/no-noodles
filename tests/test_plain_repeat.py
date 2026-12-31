#!/usr/bin/env python3
"""Tests for hooks/plain_repeat.py: which kind(s) of plain command a Bash line runs.

Run: python3 tests/test_plain_repeat.py   (or through pytest / tests/run_all.sh)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(HERE, "..", "hooks")
sys.path.insert(0, HOOKS)

from plain_repeat import kinds, load_free  # noqa: E402

COUNTED = [
    # command, the kinds that are counted
    ("curl -s https://api.example.com/v1/items?token=abc", ["curl"]),
    ("grep -rn 'needle' src/", ["grep"]),
    ("/usr/bin/grep x file", ["grep"]),
    ("sudo nice -n 10 du -sh /var", ["du"]),
    ("cat notes.txt", ["cat"]),
    ("cd /repo && ls -la", ["ls"]),
    ("ls a; curl b; ls c", ["ls", "curl"]),
    # a filter behind a pipe is part of the command in front of it; another program behind a pipe is not
    ("grep a file | sort | uniq -c | head -5", ["grep"]),
    ("cat body.json | curl -d @- https://example.com", ["cat", "curl"]),
    # tools with subcommands: the subcommand is the kind
    ("docker ps -a", ["docker-ps"]),
    ("docker logs web", ["docker-logs"]),
    ("docker compose up -d", ["docker-compose-up"]),
    ("gh pr view 12", ["gh-pr-view"]),
    ("gh api repos/example/project", ["gh-api"]),
    ("npm install left-pad", ["npm-install"]),
    ("kubectl get pods", ["kubectl-get"]),
    # interpreters without a script file
    ("python3 -c 'print(1)'", ["python3-inline"]),
    ("node -e 'console.log(1)'", ["node-inline"]),
    ("python3 -m json.tool data.json", ["python3-json.tool"]),
    # a command string for another shell
    ("bash -c 'wc -l file'", ["wc"]),
    ("ssh host 'df -h'", ["ssh"]),
    ("ssh -p 22 host uptime", ["ssh"]),
    # shell words around a command, and commands inside $( )
    ("for f in *.txt; do wc -l \"$f\"; done", ["wc"]),
    ("if [ -f x ]; then cat x; fi", ["cat"]),
    ("X=$(curl -s https://example.com)", ["curl"]),
    ("echo \"now: $(df -h)\"", ["df"]),
    ("$TOOL --list", ["variable-command"]),
]

FREE = [
    # tests, linters and git
    "git status", "git log --oneline -5", "git add a b && git commit -m 'x'", "sudo git pull",
    "pytest -q", "python3 -m pytest tests/ -q", "python -m unittest", "ruff check .", "npx eslint src",
    "npm test", "npm run build", "yarn test", "make test", "cargo test", "cargo clippy", "go test ./...",
    "uv run pytest -q", "shellcheck hooks/x.sh", "tsc --noEmit",
    # script files run by their path
    "python3 scripts/report.py --month 3", "bash tests/run_all.sh", "./deploy.sh --check", "node tools/build.js",
    "/home/me/tools/thing.sh watch", "python3 -I scripts/a.py", "bash -x scripts/a.sh", "bin/release",
    "ssh host /opt/app/deploy.sh --check", "ssh host 'git pull'",
    # the search tools this package names
    "spindlebox show a.b", "skillsearch search words",
    # words that do no work of their own
    "cd /repo", "echo hello", "export A=1", "A=1", "true", "sleep 2", "source venv/bin/activate", "pwd",
    "which python3", "command -v node", "mkdir -p out", "", "# only a comment",
]


def test_counted_commands():
    bad = [(c, kinds(c), want) for c, want in COUNTED if kinds(c) != want]
    assert not bad, bad


def test_free_commands():
    bad = [(c, kinds(c)) for c in FREE if kinds(c)]
    assert not bad, bad


def test_no_argument_ever_shows():
    for word in ("needle", "token", "abc", "example", "notes", "left-pad", "pods", "web", "repos"):
        for c, _ in COUNTED:
            for k in kinds(c):
                assert word not in k, (c, k)


def test_a_kind_is_safe_as_a_file_name():
    for c in ("../../etc/passwd x", "'a b' c", "Foo$BAR x", "é x", "./x;y", "a" * 300):
        for k in kinds(c):
            assert k and len(k) <= 60 and all(ch in "abcdefghijklmnopqrstuvwxyz0123456789._+-" for ch in k), k
            assert not k.startswith("."), k


def test_the_users_own_free_list():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "free-commands.txt")
        with open(path, "w") as f:
            f.write("# my own\ndocker compose\nkubectl   # all of it\n\n")
        free = load_free(path)
    assert kinds("docker compose up", free) == []
    assert kinds("docker ps", free) == ["docker-ps"]
    assert kinds("kubectl get pods", free) == []
    assert kinds("curl x", free) == ["curl"]
    assert load_free("/no/such/file") == set()


def test_as_a_program():
    run = subprocess.run([sys.executable, os.path.join(HOOKS, "plain_repeat.py"), "/no/such/file"],
                         input="ls a; curl b", capture_output=True, text=True)
    assert run.returncode == 0 and run.stdout.split() == ["ls", "curl"], run


def main() -> int:
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  OK: {name}")
            except AssertionError as e:
                fails += 1
                print(f"  FAIL: {name}: {e}")
    print("PLAIN_REPEAT TEST: " + ("ALL CHECKS PASSED." if not fails else f"{fails} CHECK(S) FAILED."))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

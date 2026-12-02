#!/usr/bin/env python3
"""Unit tests for hang_guard's deep inspection (no-noodles #6): each case returns quickly and correctly."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
import hang_guard as h  # noqa: E402

CASES = [
    # (command, remote_chain >= 2?, inline_script?)
    ("ssh sasha-vps 'cd /x && timeout 180 nice codex exec \"go\" 2>&1 | grep -v y | tail -14'", True, False),
    ("ssh sasha-vps 'sudo -n bash -c \"systemctl stop x; rm -f /tmp/y; systemctl start x\"'", True, False),
    ("sudo -n bash -c 'a; b'", True, False),
    ("ssh sasha-vps 'tmux ls'", False, False),
    ("ssh sasha-vps 'bash -s -- status' < scripts/tool.sh", False, False),
    ("~/bin/sasha.sh screen money", False, False),
    ("python3 scripts/report.py --dry-run", False, False),
    ("python3 -c 'print(1)'", False, False),
    ("python3 - <<'PY'\nimport json\nprint(1)\nPY", False, True),
    ("ssh h 'bash -s' <<'EOF'\nls\nEOF", False, True),
    ("cat > f.txt <<'T'\na; b; c\nT", False, False),
    ("python3 -c 'import a; import b; print(1)'", False, True),
    ("ls -la", False, False),
]


def main() -> int:
    fails = 0
    for cmd, chain, inline in CASES:
        t0 = time.time()
        got_chain = h.remote_chain(cmd) >= 2
        got_inline = h.inline_script(cmd)
        dt = time.time() - t0
        ok = got_chain == chain and got_inline == inline and dt < 1.0
        print(f"  {'OK' if ok else 'FAIL'}: {cmd[:60]!r} chain={got_chain} inline={got_inline} {dt:.3f}s")
        fails += not ok
    print("DEEP INSPECT TEST: " + ("ALL CHECKS PASSED." if not fails else f"{fails} FAILED."))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

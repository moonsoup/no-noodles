"""Runs every bash suite of this folder under pytest: `python3 -m pytest tests/ -q`.

Each suite gets a HOME of its own, so none of them can touch the state files of the person who
runs the tests. `tests/run_all.sh`, or one suite by hand, works as before.
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def pytest_generate_tests(metafunc):
    metafunc.parametrize("suite", sorted(HERE.glob("test_*.sh")), ids=lambda p: p.stem)


def test_shell_suite(suite, tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    env["HOME"] = str(tmp_path)
    (tmp_path / ".claude").mkdir()  # there on every machine that runs Claude Code; test_no_noodle.sh writes into it
    # the python that runs pytest, so a version manager that needs the real HOME is not asked
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env['PATH']}"
    ran = subprocess.run(["bash", str(suite)], env=env, cwd=HERE.parent, text=True, capture_output=True, timeout=600)
    assert ran.returncode == 0, f"{ran.stdout[-3000:]}\n{ran.stderr[-3000:]}"

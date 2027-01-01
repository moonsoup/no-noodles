"""codex/install.py against a made-up Codex folder; the real one is never touched."""
import os
import pathlib
import subprocess
import sys

import pytest

CODEX = pathlib.Path(__file__).resolve().parents[1] / "codex"
RULES = (CODEX / "AGENTS.md").read_text()


@pytest.fixture
def box(tmp_path):
    def run(*args, home=tmp_path):
        r = subprocess.run([sys.executable, str(CODEX / "install.py"), *args], env={**os.environ, "CODEX_HOME": str(home)},
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    return tmp_path, run


def test_install_check_and_uninstall_leave_nothing_behind(box):
    home, run = box
    assert run("--check")[0] == 1
    assert run("--install")[0] == 0
    assert RULES.strip() in (home / "AGENTS.md").read_text()
    assert run("--check")[0] == 0
    assert run("--uninstall")[0] == 0
    assert list(home.iterdir()) == []


def test_twice_is_one_block_and_an_old_block_is_renewed(box):
    home, run = box
    run("--install")
    path = home / "AGENTS.md"
    first = path.read_text()
    run("--install")
    assert path.read_text() == first
    path.write_text(first.replace("No-noodle diet", "Old diet"))
    assert run("--check") == (1, f"outdated: {path.resolve()}\n")
    run("--install")
    assert path.read_text() == first


def test_your_own_lines_stay(box):
    home, run = box
    (home / "AGENTS.md").write_text("Speak plainly.\n")
    run("--install")
    text = (home / "AGENTS.md").read_text()
    assert "Speak plainly." in text and RULES.strip() in text
    run("--uninstall")
    assert (home / "AGENTS.md").read_text() == "Speak plainly.\n"


def test_the_block_goes_into_the_file_codex_reads(box):
    home, run = box
    (home / "AGENTS.override.md").write_text("Mine first.\n")
    run("--install")
    assert RULES.strip() in (home / "AGENTS.override.md").read_text() and not (home / "AGENTS.md").exists()


def test_an_empty_override_is_ignored_as_codex_does(box):
    home, run = box
    (home / "AGENTS.override.md").write_text("\n")
    run("--install")
    assert RULES.strip() in (home / "AGENTS.md").read_text()


def test_refusals_change_nothing(box):
    home, run = box
    (home / "AGENTS.md").write_text("<!-- no-noodle diet: start -->\nhalf\n")
    assert run("--install")[0] == 2 and "half" in (home / "AGENTS.md").read_text()
    (home / "AGENTS.md").write_text("x" * 32 * 1024)
    assert run("--install")[0] == 2 and len((home / "AGENTS.md").read_text()) == 32 * 1024
    assert run("--install", home=home / "none")[0] == 2
    assert run()[0] == 2 and run("--force")[0] == 2


def test_the_rules_stay_short_and_start_with_the_mark_others_look_for():
    assert RULES.startswith("# No-noodle diet\n")
    assert len(RULES.encode()) < 4096

"""codex/install.py against a made-up Codex folder; the real one is never touched. Everything is compared as bytes: a comparison as
text would hide a changed line end."""
import importlib.util
import os
import pathlib
import stat
import subprocess
import sys

import pytest

CODEX = pathlib.Path(__file__).resolve().parents[1] / "codex"
RULES = (CODEX / "AGENTS.md").read_bytes()
START, END = b"<!-- no-noodle diet: start -->", b"<!-- no-noodle diet: end -->"


@pytest.fixture
def box(tmp_path):
    home = tmp_path / "codex-home"
    home.mkdir()

    def run(*args, home=home):
        r = subprocess.run([sys.executable, str(CODEX / "install.py"), *args], env={**os.environ, "CODEX_HOME": str(home)},
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    return home, run


def test_install_check_and_uninstall_leave_nothing_behind(box):
    home, run = box
    assert run("--check")[0] == 1
    assert run("--install")[0] == 0
    assert RULES.strip() in (home / "AGENTS.md").read_bytes()
    assert run("--check")[0] == 0
    assert run("--uninstall")[0] == 0
    assert list(home.iterdir()) == []


def test_twice_is_one_block_and_an_old_block_is_renewed(box):
    home, run = box
    run("--install")
    path = home / "AGENTS.md"
    first = path.read_bytes()
    run("--install")
    assert path.read_bytes() == first
    path.write_bytes(first.replace(b"No-noodle diet", b"Old diet"))
    assert run("--check") == (1, f"outdated: {path.resolve()}\n")
    run("--install")
    assert path.read_bytes() == first


@pytest.mark.parametrize("mine", [b"Speak plainly.\n", b"no last newline", b"\n\nMine", b"  \n", b"", b"A\r\nB", b"\xff\xfe not text\n",
                                  b"In prose: `" + START + b"` up to `" + END + b"`.\n"])
def test_your_own_file_comes_back_byte_for_byte(box, mine):
    """The file is the user's. What the installer cannot give back exactly, it must not touch."""
    home, run = box
    path = home / "AGENTS.md"
    path.write_bytes(mine)
    assert run("--install")[0] == 0
    assert mine in path.read_bytes() and RULES.strip() in path.read_bytes() and run("--check")[0] == 0
    assert run("--uninstall")[0] == 0
    assert path.read_bytes() == mine


def test_text_written_around_the_block_later_stays(box):
    home, run = box
    run("--install")
    path = home / "AGENTS.md"
    path.write_bytes(b"Above.\n" + path.read_bytes() + b"\nBelow.\n")
    run("--uninstall")
    assert path.read_bytes() == b"Above.\n\nBelow.\n"


def test_an_editor_that_turned_the_line_ends_does_not_make_it_outdated(box):
    home, run = box
    run("--install")
    path = home / "AGENTS.md"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert run("--check")[0] == 0
    run("--uninstall")
    assert list(home.iterdir()) == []


def test_uninstall_without_a_block_touches_nothing(box):
    home, run = box
    path = home / "AGENTS.md"
    path.write_bytes(b"")
    before = path.stat()
    assert run("--uninstall") == (0, "nothing to remove\n")
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


@pytest.mark.parametrize("mode", [0o600, 0o4644])
def test_the_mode_of_your_file_stays(box, mode):
    home, run = box
    path = home / "AGENTS.md"
    path.write_bytes(b"private\n")
    path.chmod(mode)
    run("--install")
    assert stat.S_IMODE(path.stat().st_mode) == mode


@pytest.mark.parametrize("text", [b"new\n", None])
def test_a_save_by_an_editor_in_the_meantime_is_kept(tmp_path, text):
    """Only a moment inside the program can show it, so this one calls the function."""
    spec = importlib.util.spec_from_file_location("codex_install", CODEX / "install.py")
    install = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(install)
    path = tmp_path / "AGENTS.md"
    path.write_bytes(b"saved just now\n")
    with pytest.raises(install.Refused):
        install.put(path, text, b"as it was read\n")
    assert path.read_bytes() == b"saved just now\n" and [p.name for p in tmp_path.iterdir()] == ["AGENTS.md"]


def test_the_block_goes_into_the_file_codex_reads(box):
    home, run = box
    (home / "AGENTS.override.md").write_bytes(b"Mine first.\n")
    run("--install")
    assert RULES.strip() in (home / "AGENTS.override.md").read_bytes() and not (home / "AGENTS.md").exists()


def test_an_empty_override_is_ignored_as_codex_does(box):
    home, run = box
    (home / "AGENTS.override.md").write_bytes(b"\n")
    run("--install")
    assert RULES.strip() in (home / "AGENTS.md").read_bytes()


def test_an_override_added_later_is_found_missing_and_uninstall_clears_both(box):
    """Else the rules come back by themselves on the day the override goes away."""
    home, run = box
    run("--install")
    (home / "AGENTS.override.md").write_bytes(b"Mine first.\n")
    assert run("--check")[0] == 1
    run("--install")
    assert run("--check")[0] == 0
    run("--uninstall")
    assert [p.name for p in home.iterdir()] == ["AGENTS.override.md"]
    assert (home / "AGENTS.override.md").read_bytes() == b"Mine first.\n"


def test_a_linked_file_stays_a_link_and_its_target_is_never_deleted(box, tmp_path):
    """Keeping AGENTS.md in a dotfiles folder is normal. A blank target is still somebody's file."""
    home, run = box
    real = tmp_path / "dotfiles.md"
    real.write_bytes(b" \n")
    (home / "AGENTS.md").symlink_to(real)
    run("--install")
    assert (home / "AGENTS.md").is_symlink() and RULES.strip() in real.read_bytes()
    run("--uninstall")
    assert (home / "AGENTS.md").is_symlink() and real.read_bytes() == b" \n"


def test_a_linked_file_that_holds_only_the_block_is_emptied_not_deleted(box, tmp_path):
    home, run = box
    run("--install")
    real = tmp_path / "dotfiles.md"
    (home / "AGENTS.md").rename(real)
    (home / "AGENTS.md").symlink_to(real)
    run("--uninstall")
    assert (home / "AGENTS.md").is_symlink() and real.read_bytes() == b""


def test_a_link_waiting_under_a_draft_name_is_not_followed(box, tmp_path):
    home, run = box
    other = tmp_path / "other"
    other.write_bytes(b"keep")
    (home / "AGENTS.md.no-noodle-new").symlink_to(other)
    assert run("--install")[0] == 0
    assert other.read_bytes() == b"keep"


def test_many_at_once_end_in_one_whole_block(box):
    home, _ = box
    (home / "AGENTS.md").write_bytes(b"Mine.\n")
    runs = [subprocess.Popen([sys.executable, str(CODEX / "install.py"), "--install"], env={**os.environ, "CODEX_HOME": str(home)},
                             stdout=subprocess.DEVNULL) for _ in range(6)]
    assert [r.wait() for r in runs] == [0] * 6
    text = (home / "AGENTS.md").read_bytes()
    assert text.count(START) == 1 and text.endswith(b"\n\nMine.\n")
    assert [p.name for p in home.iterdir()] == ["AGENTS.md"]


def test_refusals_change_nothing(box):
    home, run = box
    path = home / "AGENTS.md"
    for text in (START + b"\nhalf\n", END + b"\n" + START + b"\n", (START + b"\nx\n" + END + b"\n") * 2, b"x" * 32 * 1024):
        path.write_bytes(text)
        assert run("--install")[0] == 2 and path.read_bytes() == text
    assert run("--install", home=home / "none")[0] == 2
    assert run()[0] == 2 and run("--force")[0] == 2


def test_a_folder_that_cannot_be_written_is_a_refusal_without_leftovers(box):
    home, run = box
    (home / "AGENTS.md").write_bytes(b"Mine.\n")
    home.chmod(0o500)
    try:
        code, said = run("--install")
    finally:
        home.chmod(0o700)
    assert code == 2 and said.startswith("REFUSED") and [p.name for p in home.iterdir()] == ["AGENTS.md"]
    assert (home / "AGENTS.md").read_bytes() == b"Mine.\n"


def test_a_file_that_grew_too_long_can_still_be_cleared(box):
    home, run = box
    run("--install")
    path = home / "AGENTS.md"
    path.write_bytes(path.read_bytes() + b"\n" + b"x" * 32 * 1024)
    assert run("--uninstall")[0] == 0 and path.read_bytes() == b"x" * 32 * 1024


def test_the_rules_stay_short_and_start_with_the_mark_others_look_for():
    assert RULES.startswith(b"# No-noodle diet\n")
    assert len(RULES) < 4096

"""tools/skillsearch.py against a throwaway config dir."""
import os
import pathlib
import subprocess
import sys

TOOL = pathlib.Path(__file__).resolve().parents[1] / "tools" / "skillsearch.py"
os.environ["SPI_N_DEX"] = "off"  # test the search in this repository, not one installed on this machine


def setup(tmp):
    root = tmp / "cfg"
    s = root / "skills" / "ies-backup"
    s.mkdir(parents=True)
    (s / "SKILL.md").write_text("---\nname: ies-backup\ndescription: Back up one IES site to Drive\n"
                                "allowed-tools: Bash(bash /x/backup.sh*) Read\n---\n## Run\n!`bash /x/backup.sh`\n"
                                "SECRET BODY TEXT\n")
    c = root / "commands"
    c.mkdir()
    (c / "deploy-site.md").write_text("Deploy the site from main\n\nsteps...\n")
    p = root / "plugins" / "x" / "skills" / "mail-check"
    p.mkdir(parents=True)
    (p / "SKILL.md").write_text("---\nname: mail-check\ndescription: Check mail delivery for alerts\n---\nbody\n")
    (root / "projects" / "junk" / "skills" / "nope").mkdir(parents=True)
    (root / "projects" / "junk" / "skills" / "nope" / "SKILL.md").write_text("---\nname: nope\n---\n")
    env = dict(os.environ, SKILLSEARCH_ROOTS=str(root), SKILLSEARCH_INDEX=str(tmp / "idx.json"),
               SKILLSEARCH_LAST=str(tmp / "mark" / "last-search"))
    return lambda *a: subprocess.run([sys.executable, str(TOOL), *a], env=env, capture_output=True, text=True)


def test_every_search_leaves_a_mark_for_the_check_first_gate(tmp_path):
    run = setup(tmp_path)
    mark = tmp_path / "mark" / "last-search"
    run("index")
    run("show", "ies-backup")
    assert not mark.exists()  # building the index or showing one skill is not a search
    for args in (("search", "backup"), ("backup",), ("--steps", "backup"), ("search", "zzzz")):
        run(*args)
        assert mark.exists(), args
        mark.unlink()


def test_a_mark_that_cannot_be_written_never_fails_the_search(tmp_path):
    run = setup(tmp_path)
    (tmp_path / "mark").write_text("a file where the folder should be")
    r = run("search", "backup")
    assert r.returncode == 0 and r.stdout.startswith("ies-backup:")


def test_index_finds_skills_commands_and_plugins_not_project_data(tmp_path):
    run = setup(tmp_path)
    r = run("index")
    assert r.returncode == 0 and r.stdout.startswith("indexed 3 skills")


def test_search_ranks_by_name_then_description(tmp_path):
    run = setup(tmp_path)
    out = run("search", "backup").stdout.splitlines()
    assert out[0] == "ies-backup: Back up one IES site to Drive"
    assert run("search", "mail", "alerts").stdout.splitlines()[0].startswith("mail-check:")
    assert run("search", "deploy").stdout.startswith("deploy-site: Deploy the site from main")
    assert run("search", "zzzz").stdout.strip() == "(no matching skill)"
    assert run("backup").stdout.splitlines()[0].startswith("ies-backup:")  # bare words mean search


def test_show_gives_tools_and_commands_but_not_the_body(tmp_path):
    run = setup(tmp_path)
    out = run("show", "ies-backup").stdout
    assert "description: Back up one IES site to Drive" in out
    assert "tools: Bash(bash /x/backup.sh*), Read" in out and "runs: bash /x/backup.sh" in out
    assert "SECRET BODY TEXT" not in out
    assert run("show", "mail-check").stdout.count("tools: (not limited)") == 1
    assert run("show", "none").stdout.strip() == "(no skill named none)"


def steps_env(tmp, spindle_out=None):
    """A runner with a fake spindlebox on PATH (or none) and private learned/misses files."""
    run = setup(tmp)
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    if spindle_out is not None:
        f = bin_dir / "spindlebox"
        f.write_text("#!/bin/sh\necho \"$*\" >> \"$SPINDLE_LOG\"\nprintf '%s' \"$SPINDLE_OUT\"\n")
        f.chmod(0o755)
    env = dict(os.environ, SKILLSEARCH_ROOTS=str(tmp / "cfg"), SKILLSEARCH_INDEX=str(tmp / "idx.json"),
               SKILLSEARCH_LEARNED=str(tmp / "learned.json"), SKILLSEARCH_MISSES=str(tmp / "misses.log"),
               SKILLSEARCH_LAST=str(tmp / "last-search"),
               SPINDLE_OUT=spindle_out or "", SPINDLE_LOG=str(tmp / "spindle.log"),
               PATH=f"{bin_dir}:/usr/bin:/bin")
    return lambda *a: subprocess.run([sys.executable, str(TOOL), *a], env=env, capture_output=True, text=True), run


def test_steps_1_finds_a_skill_without_touching_spindlebox(tmp_path):
    run, _ = steps_env(tmp_path, "x.y.z  some code\n")
    r = run("--steps", "backup", "drive")
    assert r.returncode == 0 and r.stdout.splitlines()[0] == "FOUND (1 skills)"
    assert "ies-backup:" in r.stdout and not (tmp_path / "spindle.log").exists()


def test_steps_2_finds_code_learns_it_and_step_1_finds_it_next_time(tmp_path):
    run, _ = steps_env(tmp_path, "pocket.deploy.helper  deploy a reviewed build\n")
    r = run("--steps", "reviewed", "build", "deploy")
    assert r.returncode == 0 and r.stdout.startswith("FOUND (2 code, learned for next time)")
    assert "pocket.deploy.helper" in r.stdout
    again = run("--steps", "reviewed", "build", "deploy")
    assert again.stdout.splitlines()[0] == "FOUND (1 skills)" and "code:pocket.deploy.helper" in again.stdout
    assert (tmp_path / "spindle.log").read_text().count("\n") == 1  # second time never asked spindlebox
    run("--steps", "reviewed", "build", "deploy")
    import json
    assert len(json.loads((tmp_path / "learned.json").read_text())) == 1  # never stored twice


def test_steps_3_not_found_fails_and_logs_the_miss(tmp_path):
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "qqqq", "zzzz")
    assert r.returncode == 1 and r.stdout.startswith("NOT FOUND") and "no code matches" in r.stdout
    assert "qqqq zzzz" in (tmp_path / "misses.log").read_text()


def test_steps_without_spindlebox_says_so(tmp_path):
    run, _ = steps_env(tmp_path, None)
    r = run("--steps", "qqqq")
    assert r.returncode == 1 and "spindlebox is not installed" in r.stdout


def test_steps_a_weak_one_word_match_is_not_found(tmp_path):
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "backup", "kubernetes", "terraform", "helm")
    assert r.returncode == 1  # 'backup' alone covers 1 of 4 words


def test_not_found_lists_near_misses(tmp_path):
    # owner 2026-12-07: a 7-word search hid auth0-setup (3 of 7 words) behind a flat NOT FOUND
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "backup", "kubernetes", "terraform", "helm")
    assert r.returncode == 1 and r.stdout.startswith("NOT FOUND")
    assert "NEAR ies-backup (covers 1 of 4):" in r.stdout


def test_not_found_without_any_overlap_has_no_near_lines(tmp_path):
    run, _ = steps_env(tmp_path, "")
    assert "NEAR" not in run("--steps", "qqqq", "zzzz").stdout


def test_cover_slider_loosens_the_bar(tmp_path):
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "--cover", "0.25", "backup", "kubernetes", "terraform", "helm")
    assert r.returncode == 0 and r.stdout.splitlines()[0] == "FOUND (1 skills)" and "ies-backup:" in r.stdout


def test_cover_slider_can_tighten_the_bar(tmp_path):
    run, _ = steps_env(tmp_path, "")
    assert run("--steps", "backup", "drive", "kubernetes").returncode == 0      # 2 of 3 meets half
    assert run("--steps", "--cover", "1", "backup", "drive", "kubernetes").returncode == 1


def test_cover_slider_has_no_float_rounding_error(tmp_path):
    # 10 words x 0.3 is 3.0000000000000004 in floating point; the bar must be 3, not 4
    run, _ = steps_env(tmp_path, "")
    words = ["backup", "drive", "site"] + [f"q{i}x" for i in range(7)]
    r = run("--steps", "--cover", "0.3", *words)
    assert r.returncode == 0 and "ies-backup:" in r.stdout


def test_a_word_inside_another_word_does_not_count(tmp_path):
    # 2026-12-07: "sign" matched "design", so unrelated skills crowded the NEAR list
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "ploy")  # inside "deploy", not the start of a word
    assert r.returncode == 1 and "NEAR" not in r.stdout
    assert run("--steps", "deplo").returncode == 0  # the start of a word still counts


def test_filler_words_do_not_dilute_the_bar(tmp_path):
    run, _ = steps_env(tmp_path, "")
    r = run("--steps", "backup", "in", "the")  # only 'backup' carries meaning
    assert r.returncode == 0 and "ies-backup:" in r.stdout


def test_cover_slider_bad_values_are_usage_errors(tmp_path):
    run, _ = steps_env(tmp_path, "")
    for bad in ("0", "1.5", "x"):
        assert run("--steps", "--cover", bad, "backup").returncode == 2
    assert run("--steps", "backup", "--cover").returncode == 2


def test_a_new_skill_is_found_at_once_not_after_an_hour(tmp_path):
    run = setup(tmp_path)
    assert run("search", "lean").stdout.strip() == "(no matching skill)"
    import time
    time.sleep(1.1)  # mtime resolution
    s = tmp_path / "cfg" / "skills" / "lean-check"
    s.mkdir()
    (s / "SKILL.md").write_text("---\nname: lean-check\ndescription: Prove the rule in Lean\n---\n")
    assert run("search", "lean").stdout.startswith("lean-check:")


def test_old_search_unchanged(tmp_path):
    run, _ = steps_env(tmp_path, "x  y\n")
    assert run("search", "backup").stdout.splitlines()[0].startswith("ies-backup:")


def test_bad_usage(tmp_path):
    run = setup(tmp_path)
    assert run().returncode == 2 and run("search").returncode == 2 and run("show").returncode == 2


def pass_on(tmp, *args, folder=None, home=None):
    """Run the tool with a stand-in SPI+N Dex that prints what it was given."""
    other = (folder or tmp / "elsewhere") / "tools"
    other.mkdir(parents=True)
    (other / "skillsearch.py").write_text("import os, sys\nprint('SPIN', sys.argv[1:], os.environ['SPI_N_DEX'])\nsys.exit(7)\n")
    env = dict(os.environ, HOME=str(home or tmp), SKILLSEARCH_LAST=str(tmp / "mark"))
    env.pop("SPI_N_DEX", None)
    if not folder:
        env["SPI_N_DEX"] = str(other.parent)
    return subprocess.run([sys.executable, str(TOOL), *args], env=env, capture_output=True, text=True)


def test_an_installed_spi_n_dex_gets_the_call_and_its_answer_comes_back(tmp_path):
    r = pass_on(tmp_path, "--steps", "--cover", "0.3", "two words")
    assert (r.returncode, r.stdout) == (7, "SPIN ['--steps', '--cover', '0.3', 'two words'] off\n")
    assert (tmp_path / "mark").exists()


def test_spi_n_dex_is_found_in_the_home_folder_and_show_leaves_no_mark(tmp_path):
    beside = TOOL.parents[2] / "spi-n-dex"
    if beside.exists():
        import pytest
        pytest.skip("a spi-n-dex folder next to this repository comes first")
    r = pass_on(tmp_path, "show", "x", folder=tmp_path / "Software" / "spi-n-dex")
    assert r.stdout == "SPIN ['show', 'x'] off\n" and not (tmp_path / "mark").exists()


def test_without_spi_n_dex_the_search_here_still_works(tmp_path):
    run = setup(tmp_path)
    assert run("search", "backup").stdout.startswith("ies-backup:")

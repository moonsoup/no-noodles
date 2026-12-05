"""tools/skillsearch.py against a throwaway config dir."""
import os
import pathlib
import subprocess
import sys

TOOL = pathlib.Path(__file__).resolve().parents[1] / "tools" / "skillsearch.py"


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
    env = dict(os.environ, SKILLSEARCH_ROOTS=str(root), SKILLSEARCH_INDEX=str(tmp / "idx.json"))
    return lambda *a: subprocess.run([sys.executable, str(TOOL), *a], env=env, capture_output=True, text=True)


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


def test_bad_usage(tmp_path):
    run = setup(tmp_path)
    assert run().returncode == 2 and run("search").returncode == 2 and run("show").returncode == 2

"""tools/skillsearch.py only passes the call on to SPI+N Dex (its own repository, with its own tests)."""
import os
import pathlib
import shutil
import subprocess
import sys

TOOL = pathlib.Path(__file__).resolve().parents[1] / "tools" / "skillsearch.py"


def fake_dex(folder, says):
    (folder / "tools").mkdir(parents=True)
    (folder / "tools" / "skillsearch.py").write_text(f"import sys\nprint({says!r}, sys.argv[1:])\nsys.exit(1)\n")


def run(tmp, *args, **env):
    old = tmp / "repos" / "no-noodles" / "tools" / "skillsearch.py"
    old.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(TOOL, old)
    clean = {k: v for k, v in os.environ.items() if k != "SPI_N_DEX"}
    return subprocess.run([sys.executable, str(old), *args], env={**clean, "HOME": str(tmp / "home"), **env},
                          capture_output=True, text=True)


def test_passes_arguments_and_exit_code_to_the_repo_beside_it(tmp_path):
    fake_dex(tmp_path / "repos" / "spi-n-dex", "beside")
    r = run(tmp_path, "--steps", "--cover", "0.3", "two words")
    assert r.returncode == 1 and r.stdout.strip() == "beside ['--steps', '--cover', '0.3', 'two words']"


def test_the_named_folder_comes_first(tmp_path):
    fake_dex(tmp_path / "repos" / "spi-n-dex", "beside")
    fake_dex(tmp_path / "else", "named")
    assert run(tmp_path, "x", SPI_N_DEX=str(tmp_path / "else")).stdout.startswith("named")


def test_the_home_checkout_is_found_last(tmp_path):
    fake_dex(tmp_path / "home" / "Software" / "spi-n-dex", "home")
    assert run(tmp_path, "x").stdout.startswith("home")


def test_without_it_says_where_to_get_it(tmp_path):
    r = run(tmp_path, "x")
    assert r.returncode == 3 and "moonsoup/spi-n-dex" in r.stderr and r.stdout == ""

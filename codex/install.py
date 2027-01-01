#!/usr/bin/env python3
"""Put the no-noodle rules where Codex reads them at every start.

  python3 codex/install.py --check | --install | --uninstall

Codex has no skills folder that this package could use; it reads ONE file of standing instructions from $CODEX_HOME (~/.codex):
AGENTS.override.md if that holds text, else AGENTS.md. The rules go into that file as a marked block. Everything else in it is yours
and stays as it is, and --uninstall takes out the block only.

Exit: 0 done (or, with --check, in place and up to date), 1 with --check when missing or outdated, 2 when it refuses.
"""
import os
import pathlib
import sys

RULES = pathlib.Path(__file__).resolve().parent / "AGENTS.md"
START, END = "<!-- no-noodle diet: start -->", "<!-- no-noodle diet: end -->"
CODEX_LIMIT = 32 * 1024     # Codex reads no more than this by default (project_doc_max_bytes)


class Refused(Exception):
    pass


def target(home: pathlib.Path) -> pathlib.Path:
    override = home / "AGENTS.override.md"
    if override.exists() and override.read_text().strip():
        return override.resolve()
    return (home / "AGENTS.md").resolve()


def split(text: str) -> tuple:
    """(before, block or None, after). Half a block means somebody edited it: refuse, do not guess."""
    if (text.count(START), text.count(END)) == (0, 0):
        return text, None, ""
    if (text.count(START), text.count(END)) != (1, 1) or text.index(START) > text.index(END):
        raise Refused("the marked block is damaged: repair or delete it by hand")
    before, rest = text.split(START)
    block, after = rest.split(END)
    return before, block.strip("\n"), after


def with_block(text: str, rules: str) -> str:
    before, block, after = split(text)
    wanted = f"{START}\n{rules.strip()}\n{END}"
    if block is not None:
        return before + wanted + after
    return f"{wanted}\n" + (f"\n{text}" if text.strip() else "")


def without_block(text: str) -> str:
    before, block, after = split(text)
    return text if block is None else before + after.lstrip("\n")


def main(argv: list) -> int:
    if len(argv) != 1 or argv[0] not in ("--check", "--install", "--uninstall"):
        raise Refused("use --check, --install or --uninstall")
    home = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")
    if not home.is_dir():
        raise Refused(f"no Codex folder at {home}")
    path, rules = target(home), RULES.read_text()
    old = path.read_text() if path.exists() else ""
    if argv[0] == "--check":
        block = split(old)[1]
        state = "missing" if block is None else "in place" if block == rules.strip() else "outdated"
        print(f"{state}: {path}")
        return 0 if state == "in place" else 1
    new = with_block(old, rules) if argv[0] == "--install" else without_block(old)
    if len(new.encode()) > CODEX_LIMIT:
        raise Refused(f"{path} would pass the {CODEX_LIMIT} bytes that Codex reads")
    if new.strip():
        draft = path.with_name(path.name + ".no-noodle-new")
        draft.write_text(new)
        draft.replace(path)
    else:
        path.unlink(missing_ok=True)
    print(f"{'installed' if argv[0] == '--install' else 'removed'}: {path}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Refused, OSError) as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        sys.exit(2)

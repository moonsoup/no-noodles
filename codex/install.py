#!/usr/bin/env python3
"""Put the no-noodle rules where Codex reads them at every start.

  python3 codex/install.py --check | --install | --uninstall

A skill is read when something calls for it; these rules have to hold in every task. So they go into the file of standing instructions
that Codex reads from $CODEX_HOME (~/.codex) each time: AGENTS.override.md if that holds text, else AGENTS.md. They are one marked
block there. Everything else in the file is yours: --uninstall takes out the block and, where the block stands first as --install put it,
the one empty line under it. A file that is a link stays a link; outside $CODEX_HOME, what it points to is written or emptied, never
deleted. A save by an editor is noticed up to the moment of the write, not during it: close the file before you run this.

Exit: 0 done (or, with --check, in place and up to date), 1 with --check when missing or outdated, 2 when it refuses. A refusal never
leaves a file half written. Nearly all come before the first write; if the second of two files fails, the first one is already done,
and running it again is safe.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import pathlib
import re
import stat
import sys
import tempfile

RULES = pathlib.Path(__file__).resolve().parent / "AGENTS.md"
START, END = b"<!-- no-noodle diet: start -->", b"<!-- no-noodle diet: end -->"
# Only a mark that has a line to itself counts: the same words inside somebody's prose are theirs.
MARKS = [re.compile(rb"^" + re.escape(mark) + rb"(?=\r?$)", re.M) for mark in (START, END)]
LIMIT = 32 * 1024     # where Codex cuts project instructions unless told otherwise; nobody should have to find out about a cut file


class Refused(Exception):
    pass


def read(path: pathlib.Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def files(home: pathlib.Path) -> list:
    """The file Codex reads first, then the other one. An old block may still sit in that one."""
    override, plain = home / "AGENTS.override.md", home / "AGENTS.md"
    first = [override, plain] if (read(override) or b"").strip() else [plain, override]
    return list(dict.fromkeys(path.resolve() for path in first))


def split(text: bytes) -> tuple:
    """(before, block or None, after). Anything but one whole block means somebody edited it: refuse, do not guess."""
    starts, ends = ([m.span() for m in mark.finditer(text)] for mark in MARKS)
    if not starts and not ends:
        return text, None, b""
    if (len(starts), len(ends)) != (1, 1) or starts[0][0] > ends[0][0]:
        raise Refused("the marked block is damaged: repair or delete it by hand")
    return text[:starts[0][0]], text[starts[0][1]:ends[0][0]].replace(b"\r\n", b"\n").strip(b"\n"), text[ends[0][1]:]


def with_block(text: bytes | None, rules: bytes) -> bytes:
    wanted = START + b"\n" + rules + b"\n" + END
    if text is None:
        return wanted + b"\n"
    before, block, after = split(text)
    return before + wanted + after if block is not None else wanted + b"\n\n" + text


def without_block(text: bytes) -> bytes | None:
    """None: there was no file before the block. The empty line under the block is what tells an empty file from no file."""
    before, _, after = split(text)
    after = re.sub(rb"\A\r?\n", b"", after)
    if not before and not after:
        return None
    return before + (after if before else re.sub(rb"\A\r?\n", b"", after))


def unchanged(path: pathlib.Path, was: bytes | None) -> None:
    """Asked right before the write: an editor may have saved since the file was read."""
    if read(path) != was:
        raise Refused(f"{path} changed in the meantime: run it again")


def put(path: pathlib.Path, text: bytes | None, was: bytes | None) -> None:
    """All or nothing, and with the mode and the owner that the file had."""
    if text is None:
        unchanged(path, was)
        path.unlink()
        return
    like = path.stat() if path.exists() else None
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "wb") as draft:
            draft.write(text)
            draft.flush()
            new = os.fstat(handle)
            if like and (like.st_uid, like.st_gid) != (new.st_uid, new.st_gid):
                os.fchown(handle, like.st_uid, like.st_gid)
            os.fchmod(handle, stat.S_IMODE(like.st_mode) if like else 0o644)     # last: text and a new owner clear mode bits
        unchanged(path, was)
        os.replace(name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise


def main(argv: list) -> tuple:
    if len(argv) != 1 or argv[0] not in ("--check", "--install", "--uninstall"):
        raise Refused("use --check, --install or --uninstall")
    home = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")
    if not home.is_dir():
        raise Refused(f"no Codex folder at {home}")
    rules, lock = RULES.read_bytes().strip(), os.open(home, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)     # from the first read to the last write; it goes when this program ends
    active, *others = files(home)
    if argv[0] == "--check":
        block = split(read(active) or b"")[1]
        state = "missing" if block is None else "in place" if block == rules else "outdated"
        return (0 if state == "in place" else 1), f"{state}: {active}"
    old = {path: read(path) for path in (active, *others)}
    holds = [path for path, text in old.items() if text is not None and split(text)[1] is not None]
    if argv[0] == "--install":
        new = {path: with_block(old[path], rules) for path in dict.fromkeys([active, *holds])}
        if len(new[active]) > LIMIT:
            raise Refused(f"{active} would pass {LIMIT} bytes, and Codex may cut what is over")
    else:
        new = {path: without_block(old[path]) for path in holds}
    for path, text in new.items():
        if text is None and path.parent != home.resolve():
            text = b""     # behind a link: somebody's file in another folder, so emptied at most
        if text != old[path]:
            put(path, text, old[path])
    if argv[0] == "--install":
        return 0, f"installed: {active}"
    return 0, "removed: " + " ".join(map(str, holds)) if holds else "nothing to remove"


if __name__ == "__main__":
    try:
        code, said = main(sys.argv[1:])
    except (Refused, OSError) as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        sys.exit(2)
    print(said)
    sys.exit(code)

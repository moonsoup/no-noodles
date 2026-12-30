#!/usr/bin/env python3
"""skillsearch: find the right skill without loading any skill into context.

  skillsearch.py index                 build the index (name, description, tools, commands) of every skill
  skillsearch.py search WORDS...       ranked list: name and one-line description
  skillsearch.py show NAME             one skill's description, the tools it may use and the commands it runs,
                                       WITHOUT its body text
  --spindle                            (search) also list matching code from the spindlebox index, if installed
  --steps WORDS...                     owner's stepped search (2026-12-05): one call, context stays small
                                         1. skills + learned hits: a good match -> "FOUND (1 skills)", exit 0
                                         2. else spindlebox --all-projects: hits -> saved to the learned file so
                                            step 1 finds them next time -> "FOUND (2 code, learned)", exit 0
                                         3. else "NOT FOUND", exit 1, and the miss is logged (repeated misses =
                                            something worth building)
                                       A good match covers at least half the search words.
                                       Learned: SKILLSEARCH_LEARNED or ~/.cache/skillsearch/learned.json;
                                       misses: SKILLSEARCH_MISSES or ~/.cache/skillsearch/misses.log.

Skills are found under each config dir's skills/ (SKILL.md) and commands/ (*.md), plugins included.
Roots: SKILLSEARCH_ROOTS (colon separated) or ~/.claude and ~/.claude-ies. Index: SKILLSEARCH_INDEX or
~/.cache/skillsearch/index.json. Search and show rebuild the index when it is missing or older than 1 hour.
Every search (not index, not show) touches SKILLSEARCH_LAST or ~/.cache/skillsearch/last-search: that is how the
check-first gate (hooks/check_first_gate.sh) knows that somebody looked before building.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
ROOTS = [p for p in os.environ.get("SKILLSEARCH_ROOTS", f"{HOME}/.claude:{HOME}/.claude-ies").split(":") if p]
INDEX = os.environ.get("SKILLSEARCH_INDEX", f"{HOME}/.cache/skillsearch/index.json")
LAST = os.environ.get("SKILLSEARCH_LAST", f"{HOME}/.cache/skillsearch/last-search")
MAX_AGE = 3600
SKIP = {".git", "node_modules", "cache", "projects", "todos", "shell-snapshots", "statsig", "sessions"}


def front(text):
    """(frontmatter dict, body) of a markdown file; values are single-line strings."""
    meta, body = {}, text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end > 0:
            for line in text[4:end].splitlines():
                key, sep, val = line.partition(":")
                if sep and key.strip() and not key.startswith((" ", "\t")):
                    meta[key.strip()] = val.strip().strip("\"'")
            body = text[end + 4:]
    return meta, body


def skill_files(root):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        parts = dirpath.split(os.sep)
        for f in files:
            if f == "SKILL.md" or (f.endswith(".md") and "commands" in parts):
                yield os.path.join(dirpath, f)


def entry(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            meta, body = front(fh.read())
    except OSError:
        return None
    name = meta.get("name") or (os.path.basename(os.path.dirname(path)) if path.endswith("SKILL.md")
                                else os.path.basename(path)[:-3])
    desc = meta.get("description") or next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
    tools = re.findall(r"[A-Za-z_][\w-]*(?:\([^)]*\))?", meta.get("allowed-tools", ""))
    cmds = [c.strip() for c in re.findall(r"!`([^`]+)`", body)]
    return {"name": name, "description": desc, "tools": tools, "commands": cmds, "path": path}


def build():
    seen, out = set(), []
    for root in ROOTS:
        if not os.path.isdir(root):
            continue
        for path in skill_files(root):
            real = os.path.realpath(path)
            e = None if real in seen else entry(path)
            seen.add(real)
            if e and (e["name"], e["description"]) not in seen:  # the same skill copied into both config dirs
                seen.add((e["name"], e["description"]))
                out.append(e)
    os.makedirs(os.path.dirname(INDEX), exist_ok=True)
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"built": time.time(), "skills": out}, fh)
    os.replace(tmp, INDEX)
    return out


def newest_skill_change():
    """Latest modification time of any skill file (or its folder, for added/removed skills)."""
    newest = 0.0
    for root in ROOTS:
        if not os.path.isdir(root):
            continue
        for path in skill_files(root):
            try:
                newest = max(newest, os.path.getmtime(path), os.path.getmtime(os.path.dirname(path)))
            except OSError:
                pass
    return newest


def load():
    try:
        with open(INDEX, encoding="utf-8") as fh:
            data = json.load(fh)
        built = data.get("built", 0)
        if time.time() - built < MAX_AGE and newest_skill_change() <= built:
            return data["skills"]
    except (OSError, ValueError, KeyError):
        pass
    return build()


def score(e, words):
    name, desc = e["name"].lower(), e["description"].lower()
    return sum(3 * (w in name) + (w in desc) for w in words)


def search(words, spindle=False, limit=15):
    words = [w.lower() for w in words if len(w) > 1]
    hits = sorted(((score(e, words), e) for e in load()), key=lambda x: (-x[0], x[1]["name"]))
    lines = [f"{e['name']}: {e['description'][:160]}" for s, e in hits if s > 0][:limit]
    if spindle and shutil.which("spindlebox"):
        r = subprocess.run(["spindlebox", "search", " ".join(words), "--all-projects"], capture_output=True,
                           text=True, timeout=60)
        lines += ["-- code (spindlebox):"] + r.stdout.splitlines()[:limit]
    return lines or ["(no matching skill)"]


LEARNED = os.environ.get("SKILLSEARCH_LEARNED", f"{HOME}/.cache/skillsearch/learned.json")
MISSES = os.environ.get("SKILLSEARCH_MISSES", f"{HOME}/.cache/skillsearch/misses.log")


def learned():
    try:
        with open(LEARNED, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def covered(e, words):
    text = (e["name"] + " " + e["description"] + " " + " ".join(e.get("words", []))).lower()
    return sum(w in text for w in words)


def spindle_hits(words, limit):
    if not shutil.which("spindlebox"):
        return None
    try:
        r = subprocess.run(["spindlebox", "search", " ".join(words), "--all-projects"], capture_output=True,
                           text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [ln.rstrip() for ln in r.stdout.splitlines() if ln.strip()]
    if r.returncode != 0 or not lines or re.match(r"(?i)^(no |0 )", lines[0]):
        return []
    return lines[:limit]


def steps(words, limit=10):
    words = [w.lower() for w in words if len(w) > 1]
    need = max(1, (len(words) + 1) // 2)
    pool = [dict(e, kind="skill") for e in load()] + [dict(e, kind="learned") for e in learned()]
    hits = sorted(((covered(e, words), score(e, words), e) for e in pool), key=lambda x: (-x[0], -x[1], x[2]["name"]))
    good = [e for c, s, e in hits if c >= need][:limit]
    if good:
        return 0, ["FOUND (1 skills)"] + [f"{e['name']}: {e['description'][:160]}" for e in good]
    code = spindle_hits(words, limit)
    if code:
        known = learned()
        names = {e["name"] for e in known}
        for ln in code:
            name = "code:" + ln.split()[0]
            if name not in names:
                known.append({"name": name, "description": ln[:200], "words": words})
                names.add(name)
        os.makedirs(os.path.dirname(LEARNED), exist_ok=True)
        tmp = LEARNED + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(known, fh)
        os.replace(tmp, LEARNED)
        return 0, ["FOUND (2 code, learned for next time)"] + code
    os.makedirs(os.path.dirname(MISSES), exist_ok=True)
    with open(MISSES, "a", encoding="utf-8") as fh:
        fh.write(time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()) + "\t" + " ".join(words) + "\n")
    why = "spindlebox is not installed" if code is None else "no code matches either"
    return 1, [f"NOT FOUND: no skill covers '{' '.join(words)}' and {why}. Build it (check-before-build), "
               "then carry on."]


def show(name):
    for e in load():
        if e["name"] == name:
            out = [f"name: {e['name']}", f"description: {e['description']}",
                   "tools: " + (", ".join(e["tools"]) or "(not limited)")]
            out += ["runs: " + c for c in e["commands"]] or ["runs: (no commands; instructions only)"]
            return out + [f"file: {e['path']}"]
    return [f"(no skill named {name})"]


def mark_search():
    """Leave the time of this search for the check-first gate; a search never fails over it."""
    try:
        os.makedirs(os.path.dirname(LAST) or ".", exist_ok=True)
        with open(LAST, "w", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime()))
    except OSError:
        pass


def main(argv):
    spindle = "--spindle" in argv
    argv = [a for a in argv if a != "--spindle"]
    if "--steps" in argv:
        words = [a for a in argv if a not in ("--steps", "search")]
        if not words:
            print("usage: skillsearch.py --steps WORDS...", file=sys.stderr)
            return 2
        rc, lines = steps(words)
        mark_search()
        print("\n".join(lines))
        return rc
    if argv[:1] == ["index"] and len(argv) == 1:
        print(f"indexed {len(build())} skills -> {INDEX}")
    elif argv[:1] == ["search"] and len(argv) > 1:
        print("\n".join(search(argv[1:], spindle)))
        mark_search()
    elif argv and argv[0] not in ("index", "search", "show"):  # bare words mean search
        print("\n".join(search(argv, spindle)))
        mark_search()
    elif argv[:1] == ["show"] and len(argv) == 2:
        print("\n".join(show(argv[1])))
    else:
        print("usage: skillsearch.py index | search WORDS... [--spindle] | show NAME", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

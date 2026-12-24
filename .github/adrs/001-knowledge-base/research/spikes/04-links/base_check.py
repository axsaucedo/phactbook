#!/usr/bin/env python3
"""Copy of the wiki's base_check.py for spike 04, with the sweep over a whole tree removed, so it can only read one named base.

Usage: base_check.py --names BASE
"""
import os, re, subprocess, sys, time
from urllib.parse import unquote

SKIP = {"node_modules", ".git", ".venv", "venv", "target", "dist", "build", "__pycache__", "worktrees", "deps",
        "site-packages", "tmp", "vendor", ".pixi"}
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(<?([^)>\s]+)>?[^)]*\)")
WIKI = re.compile(r"\[\[([^\]|#]+)[^\]]*\]\]")
FENCE = re.compile(r"^(\x60{3}|~~~).*?^\1", re.S | re.M)
CODE = re.compile(r"\x60[^\x60\n]*\x60")


def pages(base):
    found = {}
    for d, ds, fs in os.walk(base):
        ds[:] = [x for x in ds if x not in SKIP]
        for f in fs:
            if f.lower().endswith(".md"):
                p = os.path.join(d, f)
                found[os.path.relpath(p, base)] = open(p, errors="replace").read()
    return found


def check(base):
    got = pages(base)
    index = next((n for n in ("index.md", "README.md", "readme.md") if n in got), None)
    stems = {os.path.splitext(os.path.basename(n))[0].lower(): n for n in got}
    names = {n.lower(): n for n in got}
    out, broken = {n: set() for n in got}, []
    kinds = {"links": 0, "wikilinks": 0}
    for name, text in got.items():
        text = CODE.sub("", FENCE.sub("", text))
        for t in LINK.findall(text):
            t = unquote(t.split("#")[0])
            if not t or re.match(r"[a-z][a-z0-9+.-]*:", t, re.I):
                continue
            kinds["links"] += 1
            rel = os.path.normpath(os.path.join(os.path.dirname(name), t))
            if rel in got:
                out[name].add(rel)
            elif not t.startswith("/") and not os.path.exists(os.path.join(base, rel)):
                broken.append((name, t))
        for t in WIKI.findall(text):
            kinds["wikilinks"] += 1
            t = t.strip().lower()
            hit = names.get(t + ".md") or names.get(t) or stems.get(t.split("/")[-1])
            if hit:
                out[name].add(hit)
            else:
                broken.append((name, t))
    reached, todo = {index}, [index]
    while todo:
        for n in out.get(todo.pop(), ()):
            if n not in reached:
                reached.add(n)
                todo.append(n)
    linked = set().union(*out.values()) if out else set()
    listed = out.get(index, set()) | {index}
    log = next((n for n in got if os.path.basename(n).lower() == "log.md"), None)
    return {"pages": len(got), "KB": sum(len(t.encode()) for t in got.values()) // 1024, **kinds,
            "broken links": broken, "not in the index": sorted(set(got) - listed),
            "not reached from the index": sorted(set(got) - reached), "no page links to it": sorted(set(got) - linked - {index}),
            "front matter": sum(t.startswith("---") for t in got.values()),
            "graded pages": sum(bool(re.search(r"\*\*(measured|read|reported)", t)) for t in got.values()),
            "log": log}


def log_history(base, log):
    """[commits in which the log lost or changed a line it had, commits that touch it], or None without git."""
    try:
        r = subprocess.run(["git", "log", "--format=", "--numstat", "--no-merges", "--", log], cwd=base,
                           capture_output=True, text=True, timeout=30)
        rows = [l.split("\t") for l in r.stdout.splitlines() if "\t" in l]
        return [sum(x[1] not in ("0", "-") for x in rows), len(rows)]
    except (OSError, subprocess.SubprocessError):
        return None


HISTORY = "log edits that removed a line"
if sys.argv[1] == "--names":
    r = check(sys.argv[2])
    if r["log"]:
        r[HISTORY] = log_history(sys.argv[2], r["log"])
    for k, v in r.items():
        print(k, len(v) if isinstance(v, list) and k != HISTORY else "", v)
    sys.exit()

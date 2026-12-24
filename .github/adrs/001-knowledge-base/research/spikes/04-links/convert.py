"""Rewrite a copy of a Markdown base into the two other link styles, so the same broken links must come out.

Usage: convert.py BASE OUT   writes OUT/noext and OUT/wikilink
"""
import os, re, shutil, sys

LINK = re.compile(r"(?<![!\x60])\[([^\]\[|]*)\]\((?![a-z]+:)([^)#\s]+)\.md(#[^)\s]*)?\)")
base, out = sys.argv[1:]
for style in ("noext", "wikilink"):
    shutil.rmtree(f"{out}/{style}", ignore_errors=True)
    shutil.copytree(base, f"{out}/{style}")
    n = 0
    for d, _, fs in os.walk(f"{out}/{style}"):
        for f in fs:
            if f.endswith(".md"):
                p = os.path.join(d, f)
                here = os.path.relpath(d, f"{out}/{style}")

                def sub(m):
                    if style == "noext":
                        return f"[{m[1]}]({m[2]}{m[3] or ''})"
                    return f"[[{os.path.normpath(os.path.join(here, m[2]))}{m[3] or ''}|{m[1]}]]"
                text, k = LINK.subn(sub, open(p).read())
                n += k
                open(p, "w").write(text)
    print(style, "links rewritten:", n)

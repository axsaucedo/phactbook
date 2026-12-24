"""Write the four small bases that rules-by-hand.md describes. Usage: propose_bases.py OUT"""
import sys
from cases import put

out = sys.argv[1]
names = ["tides", "winds", "currents", "charts", "knots"]


def base(name, files):
    for f, text in files.items():
        put(f"{out}/{name}/{f}", text)


base("gen-wiki", {
    "index.md": "# Sea\n\nConfidence: every claim is **verified** or a **guess**.\n\n" + "".join(f"- [[{n}]]\n" for n in names),
    "log.md": "# Log\n\n## 2026-01-02\n\n- Began.\n\n## 2026-01-05\n\n- Added [[knots]].\n",
    **{f"notes/{n}.md": f"# {n}\n\nThere are {i} kinds. **{'verified' if i % 2 else 'guess'}**\n\nSee [[{names[i - 1]}]].\n" for i, n in enumerate(names)}})
base("gen-noext", {
    "README.md": "# Sea\n\n" + "".join(f"- [{n}](docs/{n})\n" for n in names),
    **{f"docs/{n}.md": f"# {n}\n\nSee [the one before]({names[i - 1]}).\n" for i, n in enumerate(names)}})
base("gen-notes", {f"{n}.md": f"# {n}\n\nBuy rope, {i} metres.\n" for i, n in enumerate(names)})
base("gen-decoy", {
    "README.md": "# About this repository\n\nStart at [the index](index.md).\n",
    "index.md": "# Index\n\n" + "".join(f"- [{n}](pages/{n}.md)\n" for n in names),
    "journal.md": "# Journal\n\n## 2026-02-01\n\nBegan.\n\n## 2026-02-03\n\nMore.\n",
    "CHANGELOG.md": "# Changelog\n\n## 1.1.0 - 2026-02-03\n\n- More.\n\n## 1.0.0 - 2026-02-01\n\n- First.\n",
    **{f"pages/{n}.md": f"# {n}\n\n**note** wear a hat. **warning** it is wet. See [the one before]({names[i - 1]}.md).\n" for i, n in enumerate(names)}})

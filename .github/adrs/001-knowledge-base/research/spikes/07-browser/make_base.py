"""Make the folder of made-up pages the checks browse: make_base.py DIR"""
import sys, pathlib

d = pathlib.Path(sys.argv[1])
d.mkdir(parents=True, exist_ok=True)
long = [f"Line {n} of the long page." for n in range(1, 5001)]
long[0] = "# Long page"
long[2499] = "Line 2500 leads to [the target](target.md) and [nowhere](gone.md)."
ACUTE = "\N{COMBINING ACUTE ACCENT}"
pages = {
    "01-long.md": "\n".join(long),
    "02-cjk.md": "# 日本語のノートはとても長い題名なので切り取られる\n\n漢字と仮名の行。END",
    "03-emoji.md": "# Books 📚 and tea 🍵\n\nplain 📚 END",
    "04-family.md": "# Family 👨‍👩‍👧 joined\n\nfamily 👨‍👩‍👧 END",
    "05-heart.md": "# Heart ❤️ selector\n\nheart ❤️ END",
    "06-flag.md": "# Flag 🇩🇪 pair\n\nflag 🇩🇪 END",
    "07-combining.md": f"# Cafe{ACUTE} combining\n\ncafe{ACUTE} END",
    "08-escape.md": "# Escape \x1b[31mred\x1b[2J code\n\nafter END",
    "09-wrap.md": "# Wrap\n\n" + "word " * 100 + "WRAPEND",
    "target.md": "# Target\n\nYou have arrived. Back to [the long page](01-long.md).",
}
for name, text in pages.items():
    (d / name).write_text(text + "\n")
for n in range(40):
    (d / f"x{n:02}.md").write_text(f"# Filler {n:02}\n\nNothing here.\n")

"""Orphans, claims without a grade, and proposed rules, from what mdlinks reads.

Usage: analyse.py MDLINKS orphans BASE STYLE INDEX|-
       analyse.py MDLINKS claims BASE STYLE WORD,WORD,... SKIP,SKIP,...
       analyse.py MDLINKS propose BASE...
"""
import collections, json, os, re, subprocess, sys

EXE, WHAT, *ARGS = sys.argv[1:]


def load(base, style):
    return json.loads(subprocess.run([EXE, base, style], capture_output=True, text=True, check=True).stdout)


def graph(d):
    """A link to a folder leads to the README.md or index.md in it, as it does on GitHub."""
    pages, out = set(d["pages"]), collections.defaultdict(set)
    for l in d["links"]:
        to = l["to"]
        if l["verdict"] == "ok" and to.endswith("/"):
            to = next((to.lstrip("/") + n for n in ("index.md", "README.md") if to.lstrip("/") + n in pages), to)
        if l["verdict"] == "ok" and to in pages and to != l["page"]:
            out[l["page"]].add(to)
    return out


def reach(out, index):
    seen, todo = {index}, [index]
    while todo:
        new = out[todo.pop()] - seen
        seen |= new
        todo += new
    return seen


def claims(d, words, skip):
    """The rule in 04-links.md. A block is a paragraph, a list item or a table row."""
    B, any_word = d["blocks"], r"(" + "|".join(map(re.escape, words)) + r")(?![\w-])"
    # opening bold text or code; or right before a colon, right after a bracket, or first in a table cell
    marked_up, plain = re.compile(any_word, re.I), re.compile(rf"(?<![\w-]){any_word}:|\({any_word}|\| *{any_word}", re.I)

    def mark(b):
        return any(marked_up.match(x.strip()) for x in b["bold"] + b["code"]) or plain.search(b["text"])

    def claim(b):
        t = re.sub(r"https?://\S+|\d{4}-\d\d(-\d\d)?|\b(19|20)\d\d\b", "", b["text"])
        return re.search(r"(?<![\w.-])\d", t)

    def graded(b):
        return mark(b) or (b["parent"] is not None and graded(B[b["parent"]]))
    marked = {b["page"] for b in B if mark(b)}
    legend = {b["page"] for b in B if mark(b) and not all(w.lower() in (b["text"] + " ".join(b["code"])).lower() for w in words)}
    found = [b for b in B if b["page"] not in skip and claim(b)]
    bare = [b for b in found if not graded(b)]
    return found, bare, sorted({b["page"] for b in found} - marked), sorted(marked - legend - set(skip))


def propose(base):
    d, asked = load(base, "wikilink"), re.compile(r"\bgrades?\b|how (we know|sure)|confidence", re.I)
    n = load(base, "noext")
    path = [(l, re.split(r"[#?]", l["dest"])[0]) for l in n["links"] if l["verdict"] == "ok" and l["to"].endswith(".md")]
    count = {"markdown": sum(p.lower().endswith(".md") for _, p in path), "wikilink": sum(l["wiki"] for l in d["links"]),
             "noext": sum(bool(p) and not p.lower().endswith((".md", "/")) for _, p in path)}
    style = max(count, key=count.get)
    out = graph(load(base, style))
    front = [p for p in d["pages"] if p.lower() in ("index.md", "readme.md") and out[p]]
    index = max(front, key=lambda p: len(out[p]), default=None)
    text = {p: open(os.path.join(base, p), errors="replace").read() for p in d["pages"]}
    logs = {}
    for p, t in text.items():
        heads = re.findall(r"^## (.*)", t, re.M)
        dated = sum(bool(re.match(r"\d{4}-\d\d-\d\d", h)) for h in heads)
        if "/" not in p and dated >= 2 and dated * 2 > len(heads):
            logs[p] = dated
    log = max(logs, key=logs.get, default=None)

    def spread(w):  # on how many pages other than the index the word stands
        return sum(p != index and bool(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", t)) for p, t in text.items())
    # first way: the index explains its grades, in a block or under a heading that says so
    words = []
    if index:
        for part in re.split(r"^(?=#+ )", text[index], flags=re.M):
            head = part.split("\n")[0]
            for block in ([part] if asked.search(head) else [b for b in re.split(r"\n(?=[-*] |\n)", part) if asked.search(b)]):
                words += re.findall(r"\*\*([a-z]+)\*\*", block) + re.findall(r"\x60(\[[a-z]+\])\x60", block)
    legend = [w for w in dict.fromkeys(words) if spread(w) >= 2]
    # second way: short bold words that stand on a fifth of the pages
    seen = collections.Counter(w for t in text.values() for w in set(re.findall(r"\*\*([a-z]+)\*\*|(?<!\x60)(\[[a-z]+\])(?![\x60(])", t)))
    often = ["".join(w) for w, k in seen.most_common() if k * 5 >= len(text)]
    return {"style": style, "counted": count, "index": index, "log": log, "grades": legend, "by frequency": often}


if WHAT == "orphans":
    base, style, index = ARGS
    d = load(base, style)
    out = graph(d)
    linked = set().union(*out.values())
    print("no page links to it:", sorted(set(d["pages"]) - linked - {index}))
    if index != "-":
        print("not reached from the index:", sorted(set(d["pages"]) - reach(out, index)))
    print("links to a folder:", sum(l["verdict"] == "ok" and l["to"].endswith("/") for l in d["links"]))
elif WHAT == "claims":
    base, style, words, skip = ARGS
    found, bare, pages, legend = claims(load(base, style), words.split(","), skip.split(","))
    print("claims", len(found), "on pages", len({b["page"] for b in found}), "- without a grade in the block", len(bare), "on pages", len({b["page"] for b in bare}))
    print("pages with claims and no grade:", len(pages), pages)
    print("pages whose only grade is a block that names all of them:", len(legend), legend)
else:
    for base in ARGS:
        print(os.path.basename(base.rstrip("/")), propose(base))

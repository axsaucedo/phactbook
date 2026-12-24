"""Compare the tools with the hand answers on the made-up bases, and with each other on one real base.

Usage: compare.py made OUT MDLINKS        every case, and where a tool differs from the hand answer
       compare.py real BASE MDLINKS       sets of (page, target) that each tool calls broken
Run with: uv run --with markdown-it-py==4.0.0 python compare.py ...
"""
import collections, json, os, re, subprocess, sys
from urllib.parse import unquote, urljoin, urlsplit
from markdown_it import MarkdownIt

HERE = os.path.dirname(os.path.abspath(__file__))


def run(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).stdout


def lychee(base, *more):
    """{page: [(verdict, url, line)]}, and what was found on each page."""
    r = subprocess.run(["lychee", "--offline", "-n", "-T", "2", "--format", "json", "-vv", "--no-ignore", "--hidden", "--root-dir",
                        os.path.abspath(base), *more, "."], cwd=base, capture_output=True, text=True)
    if not r.stdout.strip().startswith("{"):
        sys.exit(r.stderr[:2000])
    got, out = json.loads(r.stdout), collections.defaultdict(list)
    for key, verdict in (("success_map", "ok"), ("error_map", "broken"), ("excluded_map", "external")):
        for page, hits in got[key].items():
            for h in hits:
                out[os.path.normpath(page)].append((verdict, h["url"], (h.get("span") or {}).get("line")))
    return out


def base_check(base):
    out = collections.defaultdict(list)
    for l in run(sys.executable, f"{HERE}/base_check.py", "--names", base).splitlines():
        if l.startswith("broken links"):
            for page, t in eval(l.split(" ", 3)[3]):
                out[page].append(("broken", t, None))
    return out


def mdlinks(exe, base, style):
    out = collections.defaultdict(list)
    for l in json.loads(run(exe, base, style))["links"]:
        out[l["page"]].append((l["verdict"], l["dest"], l["line"]))
    return out


def second(base):
    """Another CommonMark parser, and Python's own URL rules, with the spelling of names compared exactly."""
    names = {os.path.relpath(os.path.join(d, x), base) for d, ds, fs in os.walk(base) for x in ds + fs} | {"."}
    dirs = {n for n in names if os.path.isdir(os.path.join(base, n))}
    md, out = MarkdownIt("commonmark").enable("table"), collections.defaultdict(list)
    md.validateLink = lambda url: True
    for page in sorted(n for n in names if n.lower().endswith(".md")):
        text = open(os.path.join(base, page), encoding="utf-8", errors="replace", newline="").read()
        text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
        for tok in md.parse(text):
            for t in tok.children or ():
                if t.type not in ("link_open", "image"):
                    continue
                dest = t.attrs.get("href", t.attrs.get("src"))
                u = urlsplit(urljoin("file:///b/a/s/e/" + page, dest))
                if u.scheme != "file" or u.netloc:
                    verdict = "external"
                elif not u.path.startswith("/b/a/s/e") or dest.startswith("/"):
                    verdict = "outside"
                else:
                    p = unquote(u.path[len("/b/a/s/e/"):])
                    verdict = "ok" if (p.rstrip("/") or ".") in (dirs if p.endswith("/") or not p else names) else "broken"
                out[page].append((verdict, dest, None))
    return out


def verdict(hits):
    kinds = {h[0] for h in hits}
    return next((k for k in ("broken", "ok", "external", "outside") if k in kinds), "none")


if sys.argv[1] == "made":
    out, exe = sys.argv[2], sys.argv[3]
    expected = json.load(open(f"{out}/expected.json"))
    for style, more in (("markdown", []), ("wikilink", ["--include-wikilinks", "--base-url", "ROOT"]), ("noext", ["--fallback-extensions", "md"])):
        base = os.path.abspath(f"{out}/{style}")
        more = [("file://" + base + "/") if m == "ROOT" else m for m in more]
        tools = {"lychee": lychee(base, *more), "base_check": base_check(base), "mdlinks": mdlinks(exe, base, style)}
        if style == "markdown":
            tools["markdown-it"] = second(base)
            tools["lychee+anchors"] = lychee(base, "--include-fragments")
        if style == "wikilink":
            tools["lychee+md"] = lychee(base, *more, "--fallback-extensions", "md")
        right = collections.Counter()
        cases = [(k.split("/")[1], v) for k, v in expected.items() if k.startswith(style + "/")]
        print(f"\n## {style}: {len(cases)} cases", " ".join(more))
        for page, (answer, source) in cases:
            row = {}
            for tool, got in tools.items():
                v = verdict(got.get(page, []))
                # base_check says only what is broken, so only that half can be compared
                good = (v == "broken") == (answer == "broken") if tool == "base_check" else v == answer
                right[tool] += good
                right[tool + " broken-or-not"] += (v == "broken") == (answer == "broken")
                if not good:
                    row[tool] = v + " " + " ".join(h[1].split("/" + style + "/")[-1] for h in got.get(page, []))
            if row:
                print(f"{page[:-3]:22} want {answer:8} {source:6}", row)
        print(dict(right))
else:
    base, exe = os.path.abspath(sys.argv[2]), sys.argv[3]

    def target(page, dest):
        if dest.startswith("file://"):
            return os.path.relpath(unquote(urlsplit(dest).path), base)
        return os.path.normpath(os.path.join(os.path.dirname(page), unquote(dest.split("#")[0].split("?")[0])))

    tools = {"lychee": lychee(base), "base_check": base_check(base), "mdlinks": mdlinks(exe, base, "markdown"), "markdown-it": second(base)}
    sets = {}
    for tool, got in tools.items():
        bad = [(p, target(p, h[1])) for p, hs in got.items() for h in hs if h[0] == "broken"]
        sets[tool] = set(bad)
        print(f"{tool:12} broken {len(bad):4}, different {len(sets[tool]):4}, pages {len({p for p, _ in bad}):3}, inside the base {sum(not t.startswith('..') for _, t in sets[tool])};",
              "all links", dict(collections.Counter(h[0] for hs in got.values() for h in hs)))
    both = set.intersection(*(sets[t] for t in ("lychee", "base_check", "mdlinks")))
    print("in all of lychee, base_check, mdlinks:", len(both))
    for t, s in sets.items():
        print("only outside that common set:", t, sorted(s - both)[:12])
    print("by folder of the page:", collections.Counter(os.path.dirname(p) or "." for p, _ in sets["lychee"]))
    anch = lychee(base, "--include-fragments")
    print("with --include-fragments:", sum(h[0] == "broken" for hs in anch.values() for h in hs))

"""Spike 05: our search against ripgrep.

python3 search.py cases FIND WORKDIR    made-up pages, one oddity each (WORKDIR is made anew)
python3 search.py real FIND BASE        words, phrases and pairs taken from the pages of a real base, read-only
"""
import os, random, re, shutil, subprocess, sys, unicodedata
from pathlib import Path

ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
# The reference. --text: a NUL byte hides nothing. Pages are picked from its answer by name, because
# a type (-t) brings hidden files back and a glob (-g) brings back ignored ones as well.
RG = ["rg", "--no-config", "--no-ignore-dot", "--text"]


def run(cmd, base, data=None, codes=(0,)):
    # rg reads its standard input when it is not told where to look, so it always gets one that is empty
    r = subprocess.run(cmd, cwd=base, input=data or b"", capture_output=True, env=ENV)
    if r.returncode not in codes:
        raise RuntimeError((cmd, r.returncode, r.stderr))
    return r.stdout.decode()


def rg(base, *args):
    return {x.removeprefix("./") for x in run([*args, "."], base, codes=(0, 1)).splitlines()}


def pages(names):
    return {n for n in names if n.endswith(".md")}


def rg_word(base, word, files):
    """Pages whose text has the word, and pages whose name has it."""
    order = sorted(files)
    names = "".join(Path(f).stem + "\n" for f in order).encode()
    hits = run(["rg", "--no-config", "-n", "-i", "-F", "-e", word, "-"], base, names, (0, 1))
    return pages(rg(base, *RG, "-l", "-i", "-F", "-e", word)), {order[int(h.split(":")[0]) - 1] for h in hits.splitlines()}


def ours(find, base, queries, *mode):
    r = subprocess.run([find, str(base), *mode], input="\n".join("\t".join(q) for q in queries).encode(),
                       capture_output=True, env=ENV, check=True)
    print(r.stderr.decode().strip())
    return [set(filter(None, row.split("\t"))) for row in r.stdout.decode().split("\n")]


def cases(find, work):
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    git = lambda *a: run(["git", *a], work)
    git("init", "-q")

    def page(name, body):
        p = work / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode())

    # name, body, query, does our rule want the page. Written before either program ran.
    rows = [
        ("plain.md", "a needle01 here", "needle01", True),
        ("upper.md", "a NEEDLE02 here", "needle02", True),
        ("lower.md", "a needle03 here", "Needle03", True),
        ("crlf.md", "a needle04\r\nnext\r\n", "needle04", True),
        ("nul-before.md", b"x\0y\nneedle05\n", "needle05", True),
        ("nul-after.md", b"needle06\n\0\n", "needle06", True),
        ("latin1.md", b"caf\xe9 needle07\n", "needle07", True),
        ("latin1-word.md", b"caf\xe908\n", "café08", False),
        ("utf16le.md", b"\xff\xfe" + "needle09\n".encode("utf-16-le"), "needle09", True),
        ("utf16be.md", b"\xfe\xff" + "needle10\n".encode("utf-16-be"), "needle10", True),
        ("utf16-nobom.md", "needle11\n".encode("utf-16-le"), "needle11", False),
        ("utf8bom.md", b"\xef\xbb\xbfneedle12\n", "needle12", True),
        ("umlaut.md", "Über13", "über13", True),
        ("sigma.md", "ΟΔΟΣ 14", "οδος 14", True),
        ("sigma-inside.md", "ΟΔΟΣ35 ΟΔΟΣ", "οδοσ35 οδος", True),
        ("sharp-s.md", "STRASSE15", "straße15", False),
        ("capital-sharp-s.md", "STRAẞE16", "straße16", True),
        ("dotted-i.md", "İstanbul17", "istanbul17", False),
        ("kelvin.md", chr(0x212A) + "elvin18", "kelvin18", True),
        ("decomposed.md", unicodedata.normalize("NFD", "café19"), unicodedata.normalize("NFC", "café19"), False),
        ("two-lines.md", "needle20\nnext20\n", "needle20 next20", False),
        ("regex.md", "a.b*c(21", "a.b*c(21", True),
        ("regex-not.md", "aXbbc22", "a.b*c22", False),
        ("dash.md", "--needle23", "--needle23", True),
        ("front.md", "---\ntags: needle24\n---\n", "needle24", True),
        ("name-needle25.md", "nothing", "needle25", True),
        ("needle26/page.md", "nothing", "needle26", False),
        ("notes.txt", "needle27", "needle27", False),
        ("UPPER-EXT.MD", "needle28", "needle28", False),
        (".hidden.md", "needle29", "needle29", False),
        (".folder/page.md", "needle30", "needle30", False),
        ("ignored.md", "needle31", "needle31", False),
        ("tracked-ignored.md", "needle32", "needle32", True),
        ("dot-ignore.md", "needle33", "needle33", True),
        ("untracked.md", "needle34", "needle34", True),
        ("link.md", None, "needle36", False),
    ]
    for name, body, *_ in rows:
        if body is not None:
            page(name, body)
    page("target.txt", "needle36")
    (work / "link.md").symlink_to("target.txt")
    page("deleted.md", "gone")
    page(".gitignore", "ignored.md\ntracked-ignored.md\n")
    page(".ignore", "dot-ignore.md\n")
    git("add", "-A")
    git("add", "-f", "tracked-ignored.md")
    git("rm", "-q", "--cached", "untracked.md")
    (work / "deleted.md").unlink()

    files = pages(rg(work, *RG, "--files"))
    queries = [(r[2],) for r in rows]
    mine, naive = ours(find, work, queries), ours(find, work, queries, "naive")
    print("| Page | Our rule | rg -i -F | rg, as the reference | naive | ours |\n|---|---|---|---|---|---|")
    say = lambda s, want: ("found" if s else "not found") if s == want else ("**found**" if s else "**not found**")
    for (name, _, q, want), m, n in zip(rows, mine, naive):
        text, names = rg_word(work, q, files)
        got = [name in s for s in (rg(work, "rg", "--no-config", "-l", "-i", "-F", "-e", q), text | names, n, m)]
        print("|", " | ".join([name, "found" if want else "not found", *(say(g, want) for g in got)]), "|")
    print("pages of rg:", len(files), "; every .md:", len(pages(rg(work, *RG, "--files", "--no-ignore", "--hidden"))))
    print("the empty pattern finds", len(pages(rg(work, *RG, "-l", "-F", "-e", ""))), "pages")
    r = subprocess.run([*RG, "-F", "-e", "a\nb", "."], cwd=work, capture_output=True)
    print("a pattern with a line break: exit", r.returncode, r.stderr.decode().splitlines()[0])
    for more in (["-g", "*.md"], ["--type-add", "page:*.md", "-tpage"]):
        got = rg(work, "rg", "--no-config", "--no-ignore-dot", "--files", *more)
        print(" ".join(more), "brings back", sorted(got - files), "and leaves out", sorted(files - got))


def real(find, base):
    files = pages(rg(base, *RG, "--files"))
    texts = {f: (base / f).read_text() for f in sorted(files)}
    low = {f: t.lower() for f, t in texts.items()}
    rnd = random.Random(5)
    rows = [x for t in texts.values() for x in t.splitlines() if len(x.split()) > 6]
    words = rnd.sample(sorted({w for x in rows for w in re.findall(r"[^\W\d_]{4,}", x)}), 20)
    phrases = []
    for x in rnd.sample(rows, 12):
        w = x.split(" ")
        i = rnd.randrange(len(w) - 2)
        phrases.append(" ".join(w[i:i + 3]))
    terms = [t for t in words + phrases + ["e", "log", "Append", "agent", "|", "**measured**", "ü", ".md)", "zzzzqq"] if t.strip()]
    hits = {t: rg_word(base, t, files) for t in terms}
    queries = [(t,) for t in terms] + [tuple(rnd.sample(terms, rnd.choice((2, 2, 3)))) for _ in range(150)]
    same = full = 0
    for q, m in zip(queries, ours(find, base, queries)):
        want = set.intersection(*(hits[t][0] | hits[t][1] for t in q))
        same += want == m
        full += bool(want)
        if want != m:
            print("differs:", q, sorted(want ^ m)[:5])
    print(f"{same} of {len(queries)} queries give the same pages as rg, {full} of them find any; {len(files)} pages")

    caps = sorted({w for t in texts.values() for w in re.findall(r"\b[A-Z][a-z]{3,}\b", t)})
    counts = [(w, sum(w.lower() in t for t in low.values()), sum(w in t for t in texts.values())) for w in caps]
    print(f"smart case: {sum(a > b for _, a, b in counts)} of {len(caps)} capitalised words miss pages,",
          f"{sum(a > 2 * b for _, a, b in counts)} miss more than half")
    print("(word, any case, this case):", [x for x in counts if x[0] in ("Append", "Search", "Verification", "Terminal", "Agents")])
    apart = line = 0
    for _ in range(300):
        a, b = rnd.sample(sorted(set(re.findall(r"[a-z]{5,}", low[rnd.choice(sorted(low))]))), 2)
        both = [x for x in low.values() if a in x and b in x]
        apart += len(both)
        line += sum(any(a in y and b in y for y in x.splitlines()) for x in both)
    print(f"300 pairs of words, each from one page: {apart} pages hold both, {line} hold them on one line")
    stems = [(w, f) for f in low for w in re.findall(r"[a-z]{4,}", Path(f).stem.lower())]
    print(f"words of file names that the page's own text lacks: {sum(w not in low[f] for w, f in stems)} of {len(stems)}")
    raw = [(base / f).read_bytes() for f in files]
    print("pages with NUL:", sum(b"\0" in r for r in raw), "; with CR:", sum(b"\r" in r for r in raw),
          "; with decomposed letters:", sum(unicodedata.normalize("NFC", t) != t for t in texts.values()))


(cases if sys.argv[1] == "cases" else real)(str(Path(sys.argv[2]).resolve()), Path(sys.argv[3]).resolve())

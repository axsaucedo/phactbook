"""Features 4 to 7: broken links, pages nothing leads to, a rewritten log, and claims without a grade."""
import collections, io, random, tarfile, subprocess

import pytest

from refs import PHACTORY, WIKI, edit, lychee, only, places, put, git_pages

SHARED = {"plain.md": "# Plain\n", "a b.md": "# Space\n", "größe.md": "# Accent\n", "paren(1).md": "# Paren\n", "v1.2.md": "# Dot\n",
          "sub/page.md": "# Page\n", "sub/README.md": "# Sub\n", "pic.png": "x", "Makefile": "x"}


def broken_per_page(box, name, cases, rules, more=()):
    """One page for each case, and one check of them all: how many broken links kb sees where the answer says how many."""
    base = box.base(f"{name}/kb", {**SHARED, **dict(more), **{f"case{i:02}.md": text for i, (text, _) in enumerate(cases)}}, rules)
    put(base.parent / "outside.md", "# Outside\n")
    got = only(box.check(box.add(base)), "broken-link")
    wrong = [(text, f"want {n}, got {got[f'case{i:02}.md']}") for i, (text, n) in enumerate(cases) if got[f"case{i:02}.md"] != n]
    assert not wrong
    assert sum(got.values()) == sum(n for _, n in cases), "and none anywhere else"
    return base


def made_links(seed, targets):
    """Pages full of links in many forms. The answers come from lychee, never from here."""
    pick, files = random.Random(seed), {}
    forms = ("[x]({})", '[x]({} "title")', "![x]({})", "- [x]({})", "> [x]({})", "**[x]({})** and [y](plain.md)", "| a |\n|---|\n| [x]({}) |",
             "~~~\n[x]({})\n~~~", "~[x]({})~".replace("~", chr(96)), "<!-- [x]({}) -->", "    [x]({})", "text\n[x]({}) text")
    for n in range(24):
        folder = pick.choice(("", "sub/", "sub/deep/"))
        up = "../" * folder.count("/")
        lines = [pick.choice(forms).format(pick.choice((up, up, "")) + pick.choice(targets)) for _ in range(12)]
        files[f"{folder}made{n:02}.md"] = f"# Made {n}\n\n" + "\n\n".join(lines) + "\n"
    return files


@pytest.mark.live
@pytest.mark.parametrize("real", [WIKI, PHACTORY], ids=["wiki", "phactory"])
def test_the_same_broken_links_as_lychee_on_a_real_base(box, real):
    if not real.is_dir():
        pytest.skip(f"not run: {real} is not here")
    name = box.add(real, "--accept")
    for _ in range(3):  # Others write into the wiki while this runs, so ask the reference before and after.
        before = lychee(real)
        got = places(box.check(name))
        if before == lychee(real):
            break
    assert got == before


@pytest.mark.live
def test_the_same_broken_links_as_lychee_while_a_base_changes(box):
    targets = ("plain.md", "gone.md", "a%20b.md", "gr%C3%B6%C3%9Fe.md", "größe.md", "paren(1).md", "sub/page.md", "sub/gone.md", "sub", "sub/",
               "nodir/", "pic.png", "gone.png", "plain.md#x", "gone.md#x", "plain.md?x=1", "./plain.md", "sub/../plain.md", "Makefile", "plain",
               "https://example.com/gone.md", "mailto:a@example.com", "#here")
    base = box.base("made", {**SHARED, **made_links(1, targets)})
    box.add(base)
    first = lychee(base)
    assert sum(first.values()) > 40 and places(box.check("made")) == first
    (base / "plain.md").unlink()
    (base / "sub/page.md").rename(base / "sub/gone.md")
    put(base / "gone.png", "x")
    second = lychee(base)
    assert second != first and places(box.check("made")) == second


@pytest.mark.live
def test_the_same_broken_links_as_lychee_without_extensions(box):
    targets = ("plain", "gone", "plain.md", "a%20b", "sub/page", "sub/gone", "sub/", "plain#x", "gone#x", "./plain", "größe", "sub/../plain")
    base = box.base("made", {**SHARED, **made_links(2, targets)}, 'links = "no-extension"\n')
    # An image that points at a page is the one form here where lychee is known to be wrong for us.
    for page in base.rglob("*.md"):
        page.write_text(page.read_text().replace("![x]", "[x]"))
    want = lychee(base, "--fallback-extensions", "md")
    assert sum(want.values()) > 20 and places(box.check(box.add(base))) == want


@pytest.mark.spec
def test_what_is_a_link_and_where_it_leads(box):
    """Answers from CommonMark, GFM and RFC 3986, written by hand: the number of broken links on a page."""
    t = chr(96)
    broken_per_page(box, "spec", [
        ("[x](gone.md 'title')", 1), ("[x](gone.md (title))", 1), ("[x](  gone.md  )", 1), ("[x] (gone.md)", 0), ("[x](gone.md", 0),
        ("[x][]\n\n[X]: gone.md", 1), ("[x][a]\n\n[a]: gone.md\n[a]: plain.md", 1), ("[x][a]\n\n[a]: plain.md\n[a]: gone.md", 0),
        ("[a]: gone.md", 0), ("[x][a]", 0), ("> - [x](gone.md)", 1), ("***[x](gone.md)***", 1), ("# [x](gone.md)", 1),
        (f"{t}{t} {t} [x](gone.md) {t}{t}", 0), (f"{t}[x](gone.md)", 1), ("a\n\t[x](gone.md)", 1), ("a\n\n\t[x](gone.md)", 0),
        (f"~~~\n{t * 3}\n[x](gone.md)\n~~~", 0), (f"1. a\n\n   {t * 3}\n   [x](gone.md)\n   {t * 3}\n\n   [x](gone.md)", 1),
        ("[x](pl&#97;in.md)", 0), ("[x](%70lain.md)", 0), ("[x](plain.md?raw#top)", 0), ("[x](?a)", 0), ("[x]()", 0), ("[x](././plain.md)", 0),
        ("[a](gone.md) and [b](gone.md)", 2), ("[![i](gone.png)](gone.md)", 2), ("\\![x](gone.md)", 1), ("[x\\](gone.md)", 0),
        ("[x](HTTPS://example.com/gone.md)", 0), ("[x](tel:123)", 0), ("[x](//example.com/gone.md)", 0), ("[x](<a b.md>)", 0), ("[x](a b.md)", 0),
        ("<!--\n\n[x](gone.md)\n\n-->", 0), ("<pre>\n\n[x](gone.md)\n\n</pre>", 0), ("<div>\n\n[x](gone.md)\n\n</div>", 1),
        ("| a |\n|---|\n| [x](gone.md) |", 1), ("# T\r\n\r\n[x](gone.md)\r\n", 1), ("[x](sub\\page.md)", 1), ("[x](../outside.md)", 0), ("[x](../gone.md)", 1),
    ], "")


@pytest.mark.rule
def test_links_where_only_our_own_rule_speaks(box):
    known, unknown = "0123456789abcdef0123456789abcdef", "f" * 32
    base = broken_per_page(box, "house", [
        ("[x](Plain.md)", 1), ("[x](Sub/page.md)", 1), ("[x](gro" + chr(0x308) + "ße.md)", 1), ("[x](plain.md/)", 1), ("[x](sub)", 0),
        ("[x](/sub/page.md)", 0), ("[x](/gone.md)", 1), ("[x](plain.md#gone)", 0), ("[x](.hidden.md)", 0), ("[x](plain)", 1),
        ('text <a href="gone.md">x</a> <img src="gone.png">', 0), ('---\nsee: "[x](gone.md)"\n---\n[x](gone.md)\n', 1), ("[[gone]]", 0),
        (b"caf\xe9 [x](gone.md)", 1), (f"[x](:/{known})", 0), (f"[x](:/{unknown})", 1), (f"![x](:/{unknown})", 1),
    ], "", {".hidden.md": "x", "note.md": f'---\ntitle: "Note"\njoplin_id: {known}\n---\nText.\n'})
    name = next(b["name"] for b in box.bases() if b["path"] == str(base))
    before = sum(only(box.check(name), "broken-link").values())
    (base / "note.md").unlink()
    assert sum(only(box.check(name), "broken-link").values()) == before + 1, "the page with that id is gone"


@pytest.mark.rule
def test_wikilinks(box):
    t = chr(96)
    broken_per_page(box, "wiki", [
        ("[[plain]]", 0), ("[[gone]]", 1), ("[[PLAIN]]", 0), ("[[plain.md]]", 0), ("[[plain|label]] [[gone|label]]", 1), ("[[plain#gone]]", 0),
        ("[[#here]]", 0), ("[[ a b ]]", 0), ("[[sub/page]]", 0), ("[[page]]", 0), ("[[gone/page]]", 1), ("[[ub/page]]", 1), ("[[v1.2]]", 0),
        ("![[pic.png]] ![[gone.png]]", 1), ("[[sub]]", 1), (f"{t}[[gone]]{t}\n\n~~~\n[[gone]]\n~~~", 0), ("| a |\n|---|\n| [[plain\\|b]] [[gone\\|b]] |", 1),
        ('---\nup: "[[gone]]"\n---\n', 0), ("[x](plain.md) [x](gone.md)", 1), ("[[größe]]", 0),
    ], 'links = "wiki"\n')


@pytest.mark.rule
def test_listed_reached_and_linked(box):
    index = "# Trees\n\n- [Ash](ash.md)\n- [Birch](birch.md)\n"
    base = box.base("trees", {"README.md": index, "ash.md": "# Ash\n\nBeside [the elm](kinds/elm.md).\n", "birch.md": "# Birch\n",
                              "kinds/elm.md": "# Elm\n", "log.md": LOG}, "")
    box.add(base)

    def rules(which):
        put(base / "kb.toml", f'index = "README.md"\ncomplete = "{which}"\nlog = "log.md"\n')  # Nothing leads to the log, and that is fine.
        got = box.check("trees")
        assert not [f for f in got if f["rule"] in {"listed": ["not-reached"], "reached": ["not-listed"]}[which]]
        return set(only(got, "not-" + which)), set(only(got, "no-links-to")), set(only(got, "broken-link"))

    assert rules("listed") == ({"kinds/elm.md"}, set(), set())
    assert rules("reached") == (set(), set(), set())
    put(base / "fir.md", "# Fir\n\n[Pine](pine.md) and [myself](fir.md)\n"), put(base / "pine.md", "# Pine\n\n[Fir](fir.md)\n"), put(base / "oak.md", "# Oak\n")
    assert rules("reached") == ({"fir.md", "pine.md", "oak.md"}, {"oak.md"}, set()), "two pages that only know each other are not reached"
    edit(base / "ash.md", "[the elm](kinds/elm.md)", "the elm")
    assert rules("reached") == ({"fir.md", "pine.md", "oak.md", "kinds/elm.md"}, {"oak.md", "kinds/elm.md"}, set())
    (base / "birch.md").unlink()
    assert rules("listed") == ({"fir.md", "pine.md", "oak.md", "kinds/elm.md"}, {"oak.md", "kinds/elm.md"}, {"README.md"})
    put(base / "README.md", "# Trees\n" + "".join(f"\n- [x]({p})\n" for p in ("ash.md", "fir.md", "pine.md", "oak.md", "kinds/elm.md")))
    assert rules("listed") == (set(), set(), set())
    put(base / "kb.toml", "")
    put(base / "README.md", "# Trees\n"), put(base / "latin.md", b"# caf\xe9\n"), put(base / "sixteen.md", b"\xff\xfe" + "# Text\n".encode("utf-16-le"))
    assert [(f["file"], f["line"], f["rule"]) for f in box.check("trees")] == [("latin.md", 1, "not-text"), ("sixteen.md", 1, "not-text")]
    (base / "latin.md").unlink(), (base / "sixteen.md").unlink()
    assert box.check("trees") == [], "notes with almost no rules have nothing to report"


LOG = "# Log\n\nNewest last.\n\n## 2026-01-01\n\n- one\n- two\n\n## 2026-01-02\n\n- three\n"


def log_base(box):
    base = box.base("days", {"log.md": LOG}, 'log = "log.md"\n')
    return base, box.add(base)


@pytest.mark.live
def test_a_log_that_grows_and_one_that_does_not_as_git_counts(box):
    """Plain committed edits, where git's count of removed lines is known to be right."""
    base, name = log_base(box)
    seen = []
    for old, new in (("- three\n", "- three\n- four\n"), ("- four\n", "- four\n\n## 2026-01-03\n\n- five\n"), ("- two\n", "- too\n"), ("- five\n", "- five\n- six\n")):
        edit(base / "log.md", old, new)
        box.commit(base)
        removed = [row.split("\t")[1] for row in box.git(base, "log", "--numstat", "--format=", "--", "log.md").splitlines() if row]
        seen.append(any(n != "0" for n in removed))
        assert bool(only(box.check(name), "log-rewritten")) == seen[-1], (old, new)
    assert seen == [False, False, True, True]


@pytest.mark.rule
def test_the_log_step_by_step_in_a_subfolder(box):
    repo = box.base("repo", {"above.md": "# Above\n"}, None)
    base = box.base("repo/days", {"log.md": LOG}, 'log = "log.md"\n', git=False)  # A folder of a repository, as most bases are.
    box.commit(repo)
    name, log = box.add(base), base / "log.md"

    def rewritten():
        got = only(box.check(name), "log-rewritten")
        assert set(got) <= {"log.md"}
        return bool(got)

    def commit(text):
        put(log, text), box.commit(base)

    assert not rewritten()
    put(log, LOG + "- fuor\n")
    assert not rewritten()
    put(log, LOG + "- four\n")
    assert not rewritten(), "a typo is free until the commit"
    commit(LOG + "- four\n")
    now = LOG + "- four\n"
    put(log, now.replace("- one\n", ""))
    assert rewritten(), "an old line is gone, not committed yet"
    box.git(base, "checkout", "-q", "log.md")
    assert not rewritten()
    log.unlink()
    assert rewritten(), "the log is deleted by hand"
    commit(now.replace("- one", "- won"))
    commit(now.replace("- one", "- won") + "- five\n")
    assert rewritten()
    commit(now + "- five\n")
    assert not rewritten(), "putting the line back clears it"
    commit((now + "- five\n").replace("Newest last.", "Add below.").replace("\n\n", "\n").replace("\n", "\r\n"))
    assert not rewritten(), "the words above, empty lines and line ends are not entries"
    now = now + "- five\n"
    box.git(base, "switch", "-qc", "side"), commit(now + "- left\n")
    box.git(base, "switch", "-q", "main"), commit(now + "- right\n")
    box.git(base, "merge", "-q", "--no-commit", "-s", "ours", "side")
    commit(now + "- left\n- right\n")
    assert not rewritten(), "a merge that keeps both"
    commit(now + "- right\n")
    assert rewritten(), "and then one side is lost"


@pytest.mark.rule
def test_a_log_with_a_past_and_a_log_nobody_can_check(box):
    base, name = log_base(box)
    edit(base / "log.md", "- one", "- won"), box.commit(base)
    assert only(box.check(name), "log-rewritten")
    since = box.git(base, "rev-parse", "HEAD").strip()
    # The same past in a folder without rules: the proposal already accepts it, and names the commit.
    copy = box.root / "copy"
    box.git(box.root, "clone", "-q", base, copy), (copy / "kb.toml").unlink()
    told = box.json("add", copy, "--accept")["rules"]
    assert told["log"] == "log.md" and since.startswith(told["log_since"]) and len(told["log_since"]) >= 7
    assert not only(box.check("copy"), "log-rewritten")

    put(base / "kb.toml", f'log = "log.md"\nlog_since = "{since[:9]}"\n'), box.commit(base)
    assert box.check(name) == []
    edit(base / "log.md", "- two", "- too"), box.commit(base)
    assert only(box.check(name), "log-rewritten"), "only the past is accepted"

    # The same fault in a copy that has lost its history, and in a folder without git: not checked, and it says so.
    put(base / "kb.toml", 'log = "log.md"\n'), box.commit(base)
    box.git(box.root, "clone", "-q", "--depth", "1", base.as_uri(), box.root / "shallow")
    plain = box.base("plain", {"log.md": LOG}, 'log = "log.md"\n', git=False)
    for folder in (box.root / "shallow", plain):
        assert [f["rule"] for f in box.check(box.add(folder))] == ["not-checked"], folder


@pytest.mark.rule
def test_pages_with_numbers_and_no_grade(box):
    t = chr(96)
    pages = {  # text, is it reported
        "bare": ("It takes 40 ms.", True), "list": ("- 3 of 7 fail", True), "table": ("| n |\n|---|\n| 12 |", True), "percent": ("About 9% are lost.", True),
        "words": ("Nobody keeps it.", False), "date": ("Seen on 2026-12-24 and in 2025-11, after 2024.", False), "code": (f"Run {t}sleep 5{t}.\n\n~~~\n40\n~~~", False),
        "name": ("The M4 and utf-8 and v1.2.", False), "address": ("See https://example.com/7/8 there.", False),
        "bold": ("It takes 40 ms (**measured**).", False), "bold-more": ("**Measured on the laptop:** 40 ms.", False), "tag": (f"It takes 40 ms {t}read{t}.", False),
        "colon": ("Reported: 40 ms.", False), "bracket": ("It takes 40 ms (read, in the source).", False), "square": ("It takes 40 ms [read, in the source].", False),
        "heading": ("## The machine (measured)\n\nIt takes 40 ms.", False), "heading-word": ("## What was measured\n\nIt takes 40 ms.", True),
        "heading-number": ("## The 7 steps\n\nNo more.", False), "cell": ("| n | how |\n|---|---|\n| 12 | measured |", False),
        "word": ("Nobody has measured the 40 ms.", True), "read-only": ("A read-only copy of 40 MB.", True),
        "elsewhere": ("It takes 40 ms.\n\nThe other takes 50 ms. **read**", False),
    }
    base = box.base("graded", {**{f"{n}.md": f"# {n}\n\n{text}\n" for n, (text, _) in pages.items()}, "README.md": "# Pages\n\nEach takes 40 ms.\n", "log.md": LOG + "- 5 more\n"},
                    'index = "README.md"\nlog = "log.md"\ngrades = ["measured", "read", "reported"]\n')
    box.add(base)
    assert only(box.check("graded"), "ungraded") == collections.Counter(f"{n}.md" for n, (_, bad) in pages.items() if bad)
    edit(base / "bold.md", "(**measured**)", "")
    edit(base / "bare.md", "ms.", "ms, **read**.")
    got = only(box.check("graded"), "ungraded")
    assert got["bold.md"] == 1 and "bare.md" not in got
    put(base / "kb.toml", 'index = "README.md"\n')
    assert not only(box.check("graded"), "ungraded"), "no grades in the rules, so none are asked for"


@pytest.mark.rule
def test_findings_as_text_and_the_exit_code(box):
    sea = box.base("sea", {"deep water.md": "---\ntitle: Deep\n---\n# Deep\n\nFine.\n\nThen [a](gone.md)\nand [b](lost.md).\n"})
    land = box.base("land", {"README.md": "# Land\n", "hill.md": "# Hill\n"}, 'index = "README.md"\ncomplete = "listed"\n')
    box.add(sea), box.add(land)
    assert places(box.check("sea")) == {("deep water.md", 8): 1, ("deep water.md", 9): 1}, "lines count from the top of the file"
    lines = box.kb("check", "sea", code=1).splitlines()
    assert [n for n in (8, 9) for x in lines if f"deep water.md:{n}: " in x] == [8, 9]
    assert "deep water.md:" not in lines[-1] and len(lines[-1]) > 20, "the last line says what was not checked"
    assert "hill.md:" in box.kb("check", "land"), "a note does not fail the command"
    for args in ([], ["sea", "land"], ["land", "sea"], [sea, "land"]):
        assert {f["base"] for f in box.check(*args)} == {"sea", "land"}, args
        box.kb("check", *args, code=1)
    box.kb("check", "sea", "nowhere", code=2)
    edit(sea / "deep water.md", "gone.md", "deep%20water.md"), put(sea / "lost.md", "# Found\n")
    assert box.check("sea") == []
    assert len(box.kb("check", "sea").strip().splitlines()[-1]) > 20, "a clean base says it too"


@pytest.mark.recorded
def test_the_wiki_as_spike_04_counted_it(box):
    """Counts taken on 2026-12-24 at one commit: broken links by lychee and two parsers, listed pages by the wiki's own base_check.py.

    The spike has 37 pages without a grade. Four of them carry it in a heading, as in "## The machine (measured)", which counts by
    ADR-001: concepts/contribution-volume, context/local-environment, entities/hyperloop and entities/intent-operator. So 33.
    """
    commit, repo = "5e5c654456318b7b55e555f2f544ed557c086220", WIKI.parents[3]
    r = subprocess.run(["git", "-C", repo, "archive", commit], capture_output=True, env=box.env)
    if r.returncode:
        pytest.skip("not run: the recorded commit is not here")
    copy = box.root / "copy"
    copy.mkdir()
    tarfile.open(fileobj=io.BytesIO(r.stdout)).extractall(copy, filter="tar")
    box.git(copy, "init", "-q"), box.git(copy, "add", "-A", "-f", "."), box.git(copy, "commit", "-qm", "x")
    base = copy / WIKI.relative_to(repo)
    assert len(git_pages(base)) == 169
    counts = {}
    for which in ("listed", "reached"):
        put(base / "kb.toml", f'index = "README.md"\ncomplete = "{which}"\nlog = "log.md"\ngrades = ["measured", "read", "reported"]\n')
        name = box.add(base)
        counts |= collections.Counter(f["rule"] for f in box.check(name))
    assert counts == {"broken-link": 100, "not-listed": 46, "not-reached": 11, "no-links-to": 10, "ungraded": 33}

"""Where each link leads, on the made-up pages of cases.py: against lychee where it is right, and against the hand answers."""
import subprocess

import pytest
from cases import FILES, LYCHEE_WRONG, STYLES
from conftest import ROOT, lychee, need, put

MORE = {"markdown": [], "wiki": ["--include-wikilinks", "--base-url", "BASE", "--fallback-extensions", "md"], "no-extension": ["--fallback-extensions", "md"]}
CASES = [(style, name, answer, *(source or ["HOUSE"])) for style, cases in STYLES.items() for name, _, answer, *source in cases]


@pytest.fixture(scope="module")
def made(shared_kb):
    """One base for each style, with every case as a page. Both programs run once for each, not once for each case."""
    out = {}
    put(shared_kb.folder / "outside.md", "# Outside the base\n")
    for style, cases in STYLES.items():
        pages = {f"{name}.md": text if isinstance(text, bytes) else text + "\n" for name, text, *_ in cases}
        root = shared_kb.base(style, {**FILES, **pages}, rules=f'links = "{style}"\n')
        shared_kb("add", root)
        out[style] = {f["file"][:-3] for f in shared_kb.json("check", style, code=1) if f["rule"] == "broken-link"}
    return shared_kb, out


@pytest.fixture(scope="module")
def theirs(made):
    kb, _ = made
    return {style: {p[:-3] for p in lychee(kb.folder / style, *[f"file://{kb.folder / style}/" if m == "BASE" else m for m in more])}
            for style, more in MORE.items()}


@pytest.mark.parametrize("style, name, broken", [
    pytest.param(style, name, answer == "broken", marks=pytest.mark.rule if source == "HOUSE" else pytest.mark.spec, id=f"{style}-{name}")
    for style, name, answer, source in CASES])
def test_broken_or_not_by_the_hand_answer(made, style, name, broken):
    assert (name in made[1][style]) == broken


@pytest.mark.live
@pytest.mark.parametrize("style, name", [
    pytest.param(style, name, id=f"{style}-{name}") for style, name, *_ in CASES if name not in LYCHEE_WRONG[style]])
def test_broken_or_not_as_lychee_says(made, theirs, style, name):
    assert (name in made[1][style]) == (name in theirs[style])


@pytest.mark.spec
def test_what_commonmark_calls_no_link_is_not_listed(made):
    kb, _ = made
    for name in ("space-raw", "ref-unused", "code-span-double", "code-fence-in-list", "html-block", "autolink-path"):
        assert kb.json("show", f"markdown/{name}")["links"] == [], name


@pytest.mark.rule
@pytest.mark.parametrize("page, target, leads", [
    ("markdown/up-and-down", "sub/../plain.md", "markdown/plain.md"), ("markdown/folder", "sub", "markdown/sub/README.md"),
    ("markdown/empty", "", "markdown/empty.md"), ("markdown/http", "https://example.com/missing.md", None),
    ("markdown/image-ok", "pic.png", None), ("markdown/outside-ok", "../outside.md", None), ("markdown/inline-missing", "missing.md", None),
    ("wiki/w-name-only", "page", "wiki/sub/page.md"), ("wiki/w-ambiguous", "same", "wiki/one/same.md"), ("wiki/w-case", "PLAIN", "wiki/plain.md"),
    ("no-extension/n-both", "both", "no-extension/both.md"), ("no-extension/n-dot", "v1.2", "no-extension/v1.2.md"),
])
def test_where_a_link_leads(made, page, target, leads):
    assert made[0].json("show", page)["links"] == [{"target": target, "page": leads, "line": 1}]


@pytest.mark.rule
def test_a_joplin_link_is_broken_only_without_a_page_that_has_the_id(kb):
    known, unknown = "0" * 31 + "a", "0" * 31 + "b"
    root = kb.base("notes", {"a.md": f'---\ntitle: "A"\njoplin_id: {known}\n---\nText\n', "b.md": f"[x](:/{known})\n\n[y](:/{unknown})\n"}, rules="")
    kb("add", root)
    [finding] = kb.json("check", code=1)
    assert (finding["file"], finding["line"], finding["rule"]) == ("b.md", 3, "broken-link") and unknown in finding["message"]
    assert [x["page"] for x in kb.json("show", "notes/a")["backlinks"]] == ["notes/b.md"]


@pytest.mark.rule
def test_a_link_out_and_back_in_is_checked_like_any_other(kb):
    kb("add", kb.base("b", {"a.md": "[x](../b/c.md)\n[y](../b/C.md)\n", "c.md": ""}, rules=""))
    assert [f["line"] for f in kb.json("check", code=1)] == [2]


@pytest.fixture(scope="module")
def zk(shared_kb):
    """zk's sample notebook at the commit of spike 04. It is GPL, so it is fetched into ./tmp and never committed."""
    root, commit = ROOT / "tmp/zk", "6b290378f1fe95ca92f0cfaf4bf943778d60f809"
    recorded = root / "tests/cmd-list-filter-orphan.tesh"
    if not recorded.is_file():
        root.mkdir(parents=True, exist_ok=True)
        try:
            for call in (["init", "-q"], ["fetch", "-q", "--depth", "1", "https://github.com/zk-org/zk", commit], ["checkout", "-q", "FETCH_HEAD"]):
                subprocess.run(["git", "-C", root, *call], check=True, capture_output=True, timeout=120, env=shared_kb.env)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            pass
    need(recorded.is_file(), "zk's recorded orphan list")
    lines = [line[1:].split(" ", 1) for line in recorded.read_text().splitlines() if line.startswith(">")]
    notebook = shared_kb.base("zk", {}, git=False)
    subprocess.run(["cp", "-R", f"{root}/tests/fixtures/full-sample/.", notebook], check=True)
    # Findings about links to a page need an index, so one of the pages that is no orphan plays it.
    (notebook / "kb.toml").write_text('links = "no-extension"\nindex = "2cl7.md"\n')
    shared_kb("add", notebook)
    return shared_kb, dict(lines)


@pytest.mark.recorded
def test_pages_without_links_to_them_are_zks_orphans(zk):
    kb, orphans = zk
    assert len(orphans) == 11
    assert {f["file"] for f in kb.json("check", "zk", code=1) if f["rule"] == "no-links-to"} == set(orphans)


@pytest.mark.recorded
def test_titles_are_those_that_zk_prints(zk):
    kb, orphans = zk
    assert {p["path"]: p["title"] for p in kb.json("pages", "zk") if p["path"] in orphans} == orphans


@pytest.mark.live
def test_broken_links_of_zks_notebook_are_those_of_lychee(zk):
    kb, _ = zk
    pages, broken = {p["path"] for p in kb.json("pages", "zk")}, [f for f in kb.json("check", "zk", code=1) if f["rule"] == "broken-link"]
    theirs = {(p, line) for p, lines in lychee(kb.folder / "zk", "--fallback-extensions", "md").items() if p in pages for line in lines}
    assert broken and {(f["file"], f["line"]) for f in broken} == theirs

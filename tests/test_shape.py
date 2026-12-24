"""Planted faults: a sound base first, then one change, and exactly the finding that belongs to it."""
import pytest

pytestmark = pytest.mark.rule  # ADR-001

RULES = 'index = "index.md"\ncomplete = "listed"\nlog = "log.md"\ngrades = ["measured", "read"]\n'
SOUND = {
    "index.md": "# Sea\n\n- [Tides](pages/tides.md)\n- [Winds](pages/winds.md)\n",
    "log.md": "# Log\n\n## 2026-01-02\n\n- Began with 2 pages.\n",
    "pages/tides.md": "# Tides\n\nThere are 2 a day (measured). See [winds](winds.md).\n",
    "pages/winds.md": "# Winds\n\nNo number here. See [tides](tides.md).\n",
}


@pytest.fixture
def sea(kb):
    root = kb.base("sea", SOUND, rules=RULES)
    kb("add", root)
    assert kb.json("check") == []
    kb.root = root
    return kb


def found(kb, code=0):
    return [(f["file"], f["line"], f["rule"], f["severity"]) for f in kb.json("check", code=code)]


def test_a_page_is_renamed_and_its_links_stay(sea):
    sea.git(sea.root, "mv", "pages/winds.md", "pages/wind.md")
    assert found(sea, 1) == [("index.md", 4, "broken-link", "error"), ("pages/tides.md", 3, "broken-link", "error"),
                             ("pages/wind.md", 1, "not-listed", "note"), ("pages/wind.md", 1, "no-links-to", "note")]
    sea.git(sea.root, "mv", "pages/wind.md", "pages/winds.md")
    assert found(sea) == []


def test_an_index_line_goes_away(sea):
    index = sea.root / "index.md"
    index.write_text(SOUND["index.md"].replace("- [Winds](pages/winds.md)\n", ""))
    assert found(sea) == [("pages/winds.md", 1, "not-listed", "note")]
    (sea.root / "kb.toml").write_text(RULES.replace("listed", "reached"))  # tides still leads there
    assert found(sea) == []


def test_a_new_page_that_nobody_links_to(sea):
    (sea.root / "pages/new.md").write_text("# New\n\n[itself](new.md)\n")
    assert found(sea) == [("pages/new.md", 1, "not-listed", "note"), ("pages/new.md", 1, "no-links-to", "note")]
    (sea.root / "kb.toml").write_text(RULES.replace("listed", "reached"))
    assert found(sea) == [("pages/new.md", 1, "not-reached", "note"), ("pages/new.md", 1, "no-links-to", "note")]
    (sea.root / "kb.toml").write_text('log = "log.md"\n')  # without an index every private note would be a finding
    assert found(sea) == []


@pytest.mark.parametrize("text, graded", [
    ("There are 3.", False), ("There are none.", True), ("3 (measured)", True), ("3 [read]", True), ("Measured: 3", True), ("**Read** 3", True),
    ("3 `measured`", True), ("3, and nobody has measured it", False), ("3, it is read-only", False), ("3 (read-only)", False),
    ("3, [read the docs](tides.md)", False), ("On 2026-12-24 and in 2025.", True), ("Version v2 and x-3 and 1st", False), ("Version v2 and x-3", True),
    ("Code `3`", True), ("https://example.com/3/4", True), ("- a list with 3", False), ("- 3\n\n  (read) in the same item", True),
    ("| a |\n|---|\n| 3 |", False), ("| a | b |\n|---|---|\n| 3 | read |", True), ("| a |\n|---|\n| `x` read 3 |", False),
    ("## The numbers (measured)\n\nThere are 3.", True), ("- a\n\n  ~~~\n  3\n  ~~~", True), ("## 3 numbers", True),
])
def test_a_page_with_a_number_needs_a_grade(sea, text, graded):
    (sea.root / "pages/winds.md").write_text(f"# Winds\n\n{text}\n")
    assert found(sea) == ([] if graded else [("pages/winds.md", 1, "ungraded", "note")])


def test_a_page_that_is_not_utf8_is_named_and_still_read(sea):
    (sea.root / "pages/winds.md").write_bytes(b"# Winds\n\ncaf\xe9 [x](gone.md)\n")
    assert found(sea, 1) == [("pages/winds.md", 3, "broken-link", "error"), ("pages/winds.md", 1, "not-text", "note")]


def test_the_text_output(sea):
    (sea.root / "pages/winds.md").write_text("# Winds\n\n[x](gone.md) [y](\x1b[31mred.md)\n")
    out = sea("check", code=1).out
    assert "pages/winds.md:3: " in out and "gone.md" in out and "\x1b" not in out
    assert "not whether a claim is true" in out.splitlines()[-1]


def test_a_base_that_cannot_be_read_does_not_stop_the_others(sea):
    other = sea.base("other", {"a.md": "[x](gone.md)"}, rules="")
    sea("add", other)
    (sea.root / "kb.toml").write_text(RULES + "indx = 1\n")
    r = sea("check", "--json", code=2)
    assert "sea" in r.err and "indx" in r.err and str(sea.root / "kb.toml") in r.err and "gone.md" in r.out
    sea.root.rename(sea.folder / "moved")
    r = sea("check", code=2)
    assert "sea" in r.err and "gone.md" in r.out
    assert sea("check", "sea", "--json", code=2).out == ""


@pytest.mark.parametrize("rules", [
    'link = "wiki"', 'links = "html"', 'complete = "listed"', 'index = "gone.md"', 'index = "Index.md"', 'index = "pages"', 'log = "gone.md"',
    'log = "pages"', 'log = "../sea/log.md"', 'grades = []', 'grades = [""]', 'grades = "read"', 'log_since = "HEAD"',
    'log = "log.md"\nlog_since = "3f2a1c9"', 'log = "log.md"\nlog_since = ""', 'index = "index.md"\ncomplete = "all"', "not toml",
])
def test_wrong_rules_are_an_error_that_names_the_file(sea, rules):
    (sea.root / "kb.toml").write_text(rules + "\n")
    r = sea("check", "--json", code=2)
    assert r.out == "" and str(sea.root / "kb.toml") in r.err


@pytest.mark.parametrize("name", ["kb.toml", "index.md"])
def test_the_rules_or_the_index_go_away(sea, name):
    (sea.root / name).unlink()
    assert name in sea("check", "--json", code=2).err

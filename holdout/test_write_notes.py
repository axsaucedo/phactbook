"""Feature 14: one thought, one line, one page, and found again."""
import datetime, json, re, subprocess

import pytest

from refs import KB, SLOW, put
from sea import Sea


@pytest.fixture
def notes(box):
    at = box.base("notes", {"rope.md": "# Rope\n"})
    box.add(at, "--notes")
    return at


def read(path):
    """Front matter and body, in the format of spike 02: texts are JSON strings, and the body starts right after the closing line."""
    start, head, body = path.read_bytes().decode().split("---\n", 2)
    assert start == ""
    return dict(x.split(": ", 1) for x in head.splitlines()), body.removesuffix("\n")


@pytest.mark.live
def test_a_thought_is_written_from_anywhere_and_found_again(box, notes):
    sea = Sea(box)
    put(notes / "rope.md", "# Rope\n\nHalf a thought\n")
    before = datetime.datetime.now(datetime.UTC) - datetime.timedelta(milliseconds=1)
    out = box.kb("note", "Call", "the plumber:", 'the "old" one, über Mittag', cwd=sea.at)
    text = 'Call the plumber: the "old" one, über Mittag'
    page = "notes/call-the-plumber-the-old-one-über-mittag.md"
    head, body = read(box.root / page)
    assert body == text == json.loads(head["title"])
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", head["created"]) and head["updated"] == head["created"]
    assert before <= datetime.datetime.fromisoformat(head["created"]) <= datetime.datetime.now(datetime.UTC)
    assert set(head) == {"title", "created", "updated"}, "no key that belongs to an import"
    commit = box.git(notes, "rev-parse", "HEAD").strip()
    assert str(notes) in out and commit[:7] in out and "main" in out
    assert box.git(notes, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", commit).strip("\0") == page.removeprefix("notes/")
    assert box.git(notes, "status", "--porcelain") == " M rope.md\n"
    for cwd in ("/", sea.at, notes):
        assert box.find("plumber", "ÜBER", cwd=cwd) == [page]
    assert box.json("show", page)["title"] == text and box.check("notes") == []


@pytest.mark.rule
def test_the_same_thought_twice(box, notes):
    got = [box.json("note", t)["page"] for t in ("rope", "Rope!", "rope")]
    assert got == ["notes/rope-2.md", "notes/rope-3.md", "notes/rope-4.md"], "no page is ever written over"
    assert (notes / "rope.md").read_text() == "# Rope\n"
    (notes / "rope-3.md").unlink()  # Deleted by hand and not committed: the name is not free yet.
    assert box.json("note", "rope")["page"] == "notes/rope-5.md"
    both = [subprocess.Popen([KB, "note", "eel", "--json"], cwd="/", env=box.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
    pages = [json.loads(p.communicate(timeout=SLOW)[0])["page"] for p in both]
    assert sorted(pages) == ["notes/eel-2.md", "notes/eel.md"], "two panes at the same moment"
    assert box.git(notes, "status", "--porcelain") == " D rope-3.md\n"


@pytest.mark.rule
def test_a_thought_that_starts_with_a_dash(box, notes):
    got = json.loads(box.kb("note", "--json", "--", "-5", "degrees", "--json"))
    assert got["page"] == "notes/5-degrees-json.md" and read(notes / "5-degrees-json.md")[1] == "-5 degrees --json"
    head = box.git(notes, "rev-parse", "HEAD")
    for wrong in (["-5", "degrees"], ["buy", "--rope"], [], [""], [" "], ["--"], ["\n"]):
        box.kb("note", *wrong, code=2)
    assert box.git(notes, "rev-parse", "HEAD") == head and box.git(notes, "status", "--porcelain") == ""


@pytest.mark.rule
def test_thoughts_that_make_poor_file_names(box, notes):
    wave = "\N{WATER WAVE}"
    for text, name, title in (("../../etc/a: b\\c?", "etc-a-b-c", None), ("!?", "untitled", None), ("日本 の海", "日本-の海", None), ("a" * 250, "a" * 100, "a" * 100),
                              (wave * 99 + "xyz", "x", wave * 99 + "x"), ("ü" * 99, "ü" * 50, None), ("first line\n\nsecond: line\n---\n", "first-line", "first line"),
                              ('title: "x"\ttab', "title-x-tab", None)):
        got = box.json("note", text)
        head, body = read(box.root / got["page"])
        assert got["page"] == f"notes/{name}.md", text
        assert body == text.removesuffix("\n") and json.loads(head["title"]) == (title or text)
        assert box.json("show", got["page"])["title"] == (title or text)
    assert box.git(notes, "status", "--porcelain") == ""


@pytest.mark.rule
def test_no_place_for_a_thought(box):
    assert "kb add --notes" in box.kb_error("note", "rope", code=3)
    box.add(box.base("sea", {"a.md": "# A\n"}))
    assert "kb add --notes" in box.kb_error("note", "rope", code=3), "a base is not taken for the notes by itself"
    theirs = box.base("theirs", {"a.md": "# A\n"}, None)
    before = {p: p.read_bytes() for p in theirs.rglob("*") if p.is_file()}
    box.run("add", theirs, "--accept", "--notes")
    box.kb("note", "rope", code=3)
    assert {p: p.read_bytes() for p in theirs.rglob("*") if p.is_file()} == before

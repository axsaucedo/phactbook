"""kb note and kb edit, and what a write looks like on a terminal."""
import json
import re

import pytest
from conftest import KB, put
from test_look import cells, screen, DEEP, NEON

pytestmark = pytest.mark.rule  # ADR-002, and spike 02 for the front matter


@pytest.fixture
def notes(kb):
    root = kb.base("notes", {})
    kb("add", root, "--accept", "--own", "--notes")
    return root


def test_a_note_is_one_page_and_one_commit(kb, notes):
    said = kb.json("note", "Buy rope:", "30 m, \"blue\"")
    assert said["page"] == "notes/buy-rope-30-m-blue.md" and said["commit"] == kb.git(notes, "rev-parse", "HEAD").strip()
    text = (notes / "buy-rope-30-m-blue.md").read_text()
    front = re.fullmatch(r'---\ntitle: (".*")\ncreated: (\S+)\nupdated: (\S+)\n---\n(.*)', text, re.S)
    assert json.loads(front[1]) == 'Buy rope: 30 m, "blue"' == front[4] and front[2] == front[3]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", front[2])
    assert kb.json("pages", "notes")[0]["title"] == 'Buy rope: 30 m, "blue"'
    assert kb.git(notes, "status", "--porcelain") == ""


def test_the_names_of_notes(kb, notes):
    pages = [kb.json("note", text)["page"][6:] for text in ("Same", "same", "SAME!", "index", "\n\n  First line\nsecond", "\xdcber Stra\xdfe", "?!")]
    assert pages == ["same.md", "same-2.md", "same-3.md", "index-2.md", "first-line.md", "\xfcber-stra\xdfe.md", "untitled.md"]
    long = kb.json("note", "word " * 60)["page"][6:]
    assert len(long.encode()) <= 103 and kb.json("show", "notes/" + long)["title"] == ("word " * 20).strip()
    tab = kb.json("note", "one\ttwo")["page"]
    assert tab == "notes/one-two.md" and kb.json("show", tab)["title"] == "one\ttwo"
    kb("note", "  ", code=2)
    kb("note", code=2)


def test_without_a_place_for_notes(kb):
    assert "kb add --notes" in kb("note", "x", code=3).err
    kb("add", kb.base("read", {"a.md": ""}), "--accept", "--notes")
    kb("note", "x", code=3)


@pytest.fixture
def w(kb):
    root = kb.base("w", {"a.md": "one\n", "log.md": "- start\n"}, rules='log = "log.md"\n')
    kb("add", root)
    tool = kb.folder / "my editor"
    put(tool, '#!/bin/sh\n[ "$1" = --fast ] && shift\necho "$1" > "$0.saw"\necho two >> "$1"\n')
    tool.chmod(0o755)
    kb.env["EDITOR"] = f"'{tool}' --fast"
    return root


def test_edit_commits_what_was_saved(kb, w):
    said = kb.json("edit", "w/a", "--log", "- two")
    assert said["commit"] == kb.git(w, "rev-parse", "HEAD").strip() and (kb.folder / "my editor.saw").read_text().strip() == str(w / "a.md")
    assert kb.git(w, "show", "HEAD:a.md") == "one\ntwo\n" and kb.git(w, "show", "HEAD:log.md").endswith("- two\n")
    assert kb.git(w, "status", "--porcelain") == ""
    assert kb.json("edit", "w/a", "--log", "- no", env={"VISUAL": "true"})["commit"] is None  # nothing was saved


def test_when_an_edit_stays_uncommitted(kb, w):
    head = kb.git(w, "rev-parse", "HEAD")
    r = kb("edit", "w/a")
    assert "--log" in r.out and "not committed" in r.out
    kb.git(w, "checkout", "-q", "a.md")
    r = kb("edit", "w/a", "--json")
    assert json.loads(r.out)["commit"] is None and "--log" in r.err and "not committed" in r.err  # the log wants a line
    assert kb.json("edit", "w/a", "--log", "- x")["commit"] is None  # it had uncommitted changes before
    assert kb.json("edit", "w/log", "--log", "- x")["commit"] is None
    assert "w/a.md" in kb("edit", "w/a", "--log", "- x", env={"VISUAL": "false"}, code=2).err
    assert kb.git(w, "rev-parse", "HEAD") == head and kb.git(w, "status", "--porcelain") == " M a.md\n M log.md\n"


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_edit_leaves_earlier_words_that_git_was_told_to_look_away_from(kb, w, flag):
    kb.git(w, "update-index", flag, "a.md")
    assert kb.json("edit", "w/a", "--log", "- two")["commit"], "a clean page is committed as ever"
    kb.git(w, "update-index", flag, "a.md")  # that commit took the mark away
    head = kb.git(w, "rev-parse", "HEAD")
    put(w / "a.md", "one\ntwo\nnot committed\n")
    assert kb.json("edit", "w/a", "--log", "- x")["commit"] is None
    assert kb.git(w, "rev-parse", "HEAD") == head and (w / "a.md").read_text() == "one\ntwo\nnot committed\ntwo\n"


def test_somebody_writes_the_page_while_the_editor_is_open(kb, w):
    inner = f"'{KB}' write w/a.md --read {kb.json('show', 'w/a')['version']} --log '- theirs' < '{kb.folder}/theirs' >&2 && echo mine > "
    put(kb.folder / "theirs", "theirs\n")
    r = kb("edit", "w/a", "--log", "- mine", "--json", env={"VISUAL": inner})
    assert json.loads(r.out)["commit"] is None and "meanwhile" in r.err and "not committed" in r.err
    assert kb.git(w, "show", "HEAD:a.md") == "theirs\n" and (w / "a.md").read_text() == "mine\n"
    assert kb.git(w, "status", "--porcelain") == " M a.md\n"


def test_edit_in_a_base_that_is_not_ours(kb, w):
    root = kb.base("theirs", {"a.md": "one\n"})
    kb("add", root, "--accept")
    assert kb.json("edit", "theirs/a")["commit"] is None and (root / "a.md").read_text() == "one\ntwo\n"
    assert kb.git(root, "status", "--porcelain") == " M a.md\n"


def test_the_look_of_writes(kb, w):
    kb("edit", "w/a", "--log", "- two")
    for call in (["history", "w/a"], ["diff", "w/a"], ["undo", "w/a"]):
        plain = kb(*call).out if call[0] != "undo" else ""
        assert "\x1b" not in plain
        rows = [cells(line)[0] for line in screen(kb, *call, env={"PH_PANE": "1"})]
        assert {c[3] for c in rows[0]} == {DEEP} and NEON in {c[2] for c in rows[0]}, call

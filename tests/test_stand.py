"""What the name of a base means where you stand: in another worktree, and beside a base of the same name. ADR-001."""
import json
import subprocess

import pytest
from conftest import KB, put
from test_browse import open_

pytestmark = pytest.mark.live  # git says on which branch a write landed


def write(kb, at, page, *more, text="# New\n", code=0):
    r = subprocess.run([KB, "write", page, *more, "--json"], input=text.encode(), cwd=at, env=kb.env, capture_output=True, timeout=120)
    assert r.returncode == code, r.stderr
    return json.loads(r.stdout) if code == 0 else r.stderr.decode()


@pytest.fixture
def two(kb):
    """A repository with two bases, one with its rules in the config, and a worktree beside it where both have changed."""
    root = kb.base("proj", {"docs/kb/a.md": "# Main\n", "docs/kb/kb.toml": "", "read/b.md": "# Main b\n", "src/x.rs": ""})
    kb("add", root / "docs/kb", "--name", "own")
    kb("add", root / "read", "--accept")
    kb("add", kb.base("other", {"o.md": "# Other\n"}, rules=""))
    side = kb.folder / "side"
    kb.git(root, "worktree", "add", "-q", side, "-b", "side")
    put(side / "docs/kb/a.md", "# Side\n\n[x](gone.md) moonside\n")
    put(side / "read/b.md", "# Side b\n")
    kb.commit(side)
    return kb, root, side


@pytest.mark.parametrize("sub", ["", "src", "read", "docs/kb"])
def test_anywhere_in_a_worktree_each_name_means_this_checkout(two, sub):
    kb, root, side = two
    at, head = side / sub, kb.git(root, "rev-parse", "main")
    assert {p["page"]: p["title"] for p in kb.json("pages", at=at)} == {"own/a.md": "Side", "read/b.md": "Side b", "other/o.md": "Other"}
    assert kb.json("show", "own/a", at=at)["title"] == "Side" and kb.json("show", "own/a", at=root / "src")["title"] == "Main"
    assert [f["line"] for f in kb.json("check", "own", at=at, code=1)] == [3] and kb.json("check", "own", at=root) == []
    assert [p["page"] for p in kb.json("find", "moonside", at=at)] == ["own/a.md"]
    assert len(kb.json("history", "own/a", at=at)) == 2 and "moonside" in kb.json("diff", "own/a", at=at)["diff"]
    assert {b["name"]: b["path"] for b in kb.json("bases", at=at)} == {"own": str(side / "docs/kb"), "read": str(side / "read"), "other": str(kb.folder / "other")}
    said = write(kb, at, "own/new", "--new")
    assert (said["branch"], said["folder"]) == ("side", str(side / "docs/kb")) and (side / "docs/kb/new.md").exists()
    kb("undo", "own/new", at=at)
    kb("edit", "own/a", at=at, env={"VISUAL": "sh -c 'echo more >> \"$1\"' x"})
    assert kb.git(side, "show", "side:docs/kb/a.md").endswith("more\n")
    assert kb.git(root, "rev-parse", "main") == head and kb.git(root, "status", "--porcelain") == ""


def test_a_base_that_this_branch_lacks_is_read_where_it_is_registered_and_never_written(two):
    kb, root, side = two
    kb.git(root, "worktree", "add", "-q", "--orphan", "-b", "bare", kb.folder / "bare")
    bare, head = kb.folder / "bare", kb.git(root, "rev-parse", "main")
    put(bare / "docs/kb/notes.txt", "a folder of that name, and no base\n")
    kb("add", root / "docs/kb", "--notes")
    for at in (bare, bare / "docs/kb"):
        page = kb.json("show", "own/a", at=at)
        assert page["title"] == "Main" and kb.json("pages", "own", at=at)[0]["title"] == "Main"
        for said in (write(kb, at, "own/new", "--new", code=3), write(kb, at, "own/a", "--read", page["version"], code=3),
                     kb("undo", "own/a", at=at, code=3).err, kb("note", "x", at=at, code=3).err,
                     kb("edit", "own/a", at=at, code=3, env={"VISUAL": "touch opened; false"}).err):
            assert "branch" in said and str(root / "docs/kb") in said, said
    assert kb.git(root, "rev-parse", "main") == head and kb.git(root, "status", "--porcelain") == ""
    assert not list(kb.folder.rglob("opened"))


def test_a_base_that_only_this_branch_still_has(two):
    kb, root, side = two
    kb.git(root, "rm", "-rq", "docs")
    kb.git(root, "commit", "-qm", "gone here")
    assert not (root / "docs").exists() and kb.json("show", "own/a", at=side)["title"] == "Side"
    assert write(kb, side, "own/new", "--new")["branch"] == "side"


def test_two_names_for_one_folder_list_its_pages_once(two):
    kb, root, side = two
    kb("add", side / "docs/kb", "--name", "mine")
    assert [p["page"] for p in kb.json("pages", at=side)] == ["mine/a.md", "read/b.md", "other/o.md"]
    assert kb.json("show", "own/a", at=side)["title"] == kb.json("show", "mine/a", at=side)["title"] == "Side"


def test_the_browser_at_the_top_of_a_worktree(two, open_, monkeypatch):
    kb, root, side = two
    head = kb.git(root, "rev-parse", "main")
    monkeypatch.chdir(side)
    t = open_(kb, "open", "own/a", EDITOR="sh -c 'echo more >> \"$1\"' x")
    assert t.page()[0] == "Side"
    t.press("e")
    assert "own/a.md is committed" in t.status
    assert kb.git(side, "show", "side:docs/kb/a.md").endswith("more\n") and kb.git(root, "rev-parse", "main") == head

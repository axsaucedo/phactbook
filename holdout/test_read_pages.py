"""Feature 9: the list of pages, and one page with its version, links and backlinks."""
import re

import pytest

from refs import edit, git_pages, only, put


@pytest.mark.live
def test_pages_are_those_git_lists(box):
    """The base lies in a dot folder of a repository, as real ones do, and git says which files count."""
    repo = box.base("repo", {".gitignore": "drafts/\nkept.md\n", "above.md": "# Not in the base\n"}, None)
    base = repo / ".notes/kb"
    for name in ("a b.md", "Über uns/größe.md", "日本.md", 'say "hi".md', "it's.md", "tab\there.md", "deep/er/page.md", "README.md", "gone.md", "kept.md",
                 "drafts/no.md", ".hidden.md", ".dot/no.md", "UPPER.MD", "notes.txt", "draft.md.bak"):
        put(base / name, f"# {name}\n")
    put(base / "kb.toml", "")
    (base / "link.md").symlink_to("notes.txt")
    (base / "folder.md").mkdir()
    box.commit(repo)
    box.git(repo, "add", "-f", ".notes/kb/kept.md")
    (base / "gone.md").unlink()  # Deleted by hand. git still lists it.
    put(base / "new.md", "# New\n")
    name = box.add(base)
    want = git_pages(base)
    assert {"kept.md", "new.md", "日本.md", "tab\there.md"} <= want and not want & {"gone.md", "link.md", ".hidden.md", "drafts/no.md"}
    assert sorted(box.pages(name)) == sorted(want), "each once"
    (base / "a b.md").rename(base / "c d.md")
    assert sorted(box.pages(name)) == sorted(git_pages(base))


@pytest.mark.live
def test_a_page_in_conflict_is_listed_once(box):
    sea = box.base("sea", {"tides.md": "# Tides\n\none\n"})
    box.add(sea)
    box.git(sea, "switch", "-qc", "side")
    edit(sea / "tides.md", "one", "two"), box.commit(sea)
    box.git(sea, "switch", "-q", "main")
    edit(sea / "tides.md", "one", "three"), box.commit(sea)
    box.git(sea, "merge", "-q", "side", ok=False)
    assert box.git(sea, "ls-files", "-co").count("tides.md") == 3, "git names each side"
    assert box.pages("sea") == ["tides.md"]
    assert box.find("tides") == ["sea/tides.md"]


@pytest.mark.rule
def test_folders_without_git_or_without_a_commit(box):
    files = {"a.md": "# A\n\n[b](sub/b.md)\n", "sub/b.md": "# B\n\n[a](../a.md)\n", ".hidden.md": "# No\n"}
    plain, young = box.base("plain", files, git=False), box.base("young", files, git=False)
    box.git(young, "init", "-q")
    empty = box.base("empty", {}, git=False)
    for folder in (plain, young, empty):
        name = box.add(folder)
        assert sorted(box.pages(name)) == ([] if folder == empty else ["a.md", "sub/b.md"])
        assert box.check(name) == []
    assert [b["page"] for b in box.json("show", "plain/a.md")["backlinks"]] == ["plain/sub/b.md"]


@pytest.mark.rule
def test_titles_and_the_archive(box):
    notes = box.base("notes", {
        "call.md": '---\ntitle: "Call: the \\"old\\" plumber"\ncreated: 2022-04-15T05:20:01.234Z\n---\n# Not this\n',
        "heading.md": "Some words first.\n\n# The *real* heading\n",
        "fence.md": "~~~\n# In code\n~~~\n\n# After code\n",
        "bare-name.md": "Nothing but text.\n",
        "archive/done.md": "# Bought rope\n",
    })
    box.add(notes)
    put(notes / "empty-title.md", '---\ntitle: ""\n---\n# From the heading\n')
    listed = box.json("pages", "notes")
    assert {p["page"] for p in listed if p["archived"]} == {"notes/archive/done.md"}
    assert box.json("show", "notes/archive/done.md")["archived"] is True
    titles = {p["page"]: p["title"] for p in listed if not p["archived"]}
    assert titles == {"notes/empty-title.md": "From the heading",
                      "notes/call.md": 'Call: the "old" plumber', "notes/heading.md": "The real heading",
                      "notes/fence.md": "After code", "notes/bare-name.md": "bare-name"}
    text = box.kb("pages", "notes")
    assert all(page in text and title in text for page, title in titles.items())
    assert "done.md" not in text and re.search(r"\b1\b", text), "the text leaves out what is archived and says how many"
    assert "notes/archive/done.md" in box.kb("pages", "--all")
    assert box.find("rope") == ["notes/archive/done.md"], "what is put away can still be found"


@pytest.mark.live
def test_a_version_is_the_blob_that_git_gives(box):
    first = "# Tides\r\n\r\nEbb \N{WATER WAVE} & flow, über alles\r\nno line break at the end"
    sea = box.base("sea", {"tides.md": first, "empty.md": ""})
    box.add(sea)

    def blob(page):
        return box.git(sea, "hash-object", "--no-filters", page).strip()

    page = box.json("show", "sea/tides.md")
    assert (page["page"], page["text"], page["version"]) == ("sea/tides.md", first, blob("tides.md"))
    assert page["version"] in box.kb("show", "sea/tides.md")
    assert box.json("show", "sea/empty.md")["version"] == blob("empty.md")
    edit(sea / "tides.md", "Ebb", "High")  # Not committed: the files are the truth.
    now = box.json("show", "sea/tides.md")
    assert "High" in now["text"] and now["version"] == blob("tides.md") != page["version"]
    edit(sea / "tides.md", "High", "Ebb")
    assert box.json("show", "sea/tides.md") == page


@pytest.mark.rule
def test_links_and_backlinks_follow_the_edits(box):
    sea = box.base("sea", {
        "tides.md": "# Tides\n\nSee [winds](more/strong%20winds.md#gusts), [more](more/), ![p](pic.png), [web](https://example.com) and [gone](gone.md).\n",
        "more/strong winds.md": "# Winds\n\nBack to [tides](../tides.md) and [tides][t] again.\n\n[t]: /tides.md\n",
        "more/README.md": "# More\n\n~~~\n[not a link](../tides.md)\n~~~\n", "pic.png": "x"})
    box.add(sea)

    def back(page, **more):
        return {b["page"] for b in box.json("show", page, **more)["backlinks"]}

    links = box.json("show", "sea/tides.md")["links"]
    assert [(x["target"], x["page"], x["line"]) for x in links] == [
        ("more/strong%20winds.md#gusts", "sea/more/strong winds.md", 3), ("more/", "sea/more/README.md", 3),
        ("pic.png", None, 3), ("https://example.com", None, 3), ("gone.md", None, 3)]
    assert back("sea/tides.md") == {"sea/more/strong winds.md"}
    assert back("sea/more/README.md") == {"sea/tides.md"}, "a link to a folder leads to its README"
    assert "sea/more/strong winds.md" in box.kb("show", "sea/tides.md")
    assert back("sea/tides.md", cwd=sea / "more") == {"sea/more/strong winds.md"}
    put(sea / "gone.md", "# No longer gone\n")
    assert back("sea/gone.md") == {"sea/tides.md"}
    (sea / "more/strong winds.md").unlink()
    assert back("sea/tides.md") == set()


@pytest.mark.rule
def test_what_is_not_a_page_is_not_shown(box):
    sea = box.base("sea", {"tides.md": "# Tides\n", ".hidden.md": "secret\n", ".gitignore": "drafts/\n", "drafts/a.md": "secret\n", "a.txt": "secret\n"})
    put(box.root / "secret.md", "secret\n")
    box.add(sea)
    for wrong in ("sea/none.md", "sea/.hidden.md", "sea/drafts/a.md", "sea/a.txt", "sea/../secret.md", "sea/Tides.md", "land/tides.md", "sea", ""):
        box.kb("show", wrong, code=2)
        box.kb("show", wrong, "--json", code=2)


@pytest.mark.rule
def test_names_from_where_you_stand(box):
    files = {"tides.md": "# Tides\n", "more/winds.md": "# Winds\n", "land/hills.md": "# Hills in the sea\n"}
    sea, land = box.base("sea", files), box.base("land", {"hills.md": "# Hills on land\n", "roads.md": "# Roads\n\n[x](gone.md)\n"})
    box.add(sea), box.add(land)

    def page(name, cwd):
        return box.json("show", name, cwd=cwd)["page"]

    for name, cwd in (("sea/tides.md", "/"), ("sea/tides", "/"), ("tides.md", sea), ("tides", sea), ("sea/tides", sea), ("sea/tides", land)):
        assert page(name, cwd) == "sea/tides.md", (name, cwd)
    assert page("more/winds", sea) == "sea/more/winds.md"
    assert "sea/land/hills.md" in (told := box.run("show", "land/hills", cwd=sea).stderr.decode()) and "land/hills.md" in told, "two pages fit"
    box.kb("show", "land/hills", cwd=sea, code=2)
    assert page("land/hills", land) == "land/hills.md"
    box.kb("show", "tides", cwd="/", code=2)
    box.kb("show", "Tides", cwd=sea, code=2)
    # A base may be a folder, and standing in one does not make a call without a base smaller.
    for args, cwd in ((["."], land), ([land], "/"), (["../land"], sea), (["land"], "/"), ([], sea)):
        assert only(box.check(*args, cwd=cwd), "broken-link") == {"roads.md": 1}, (args, cwd)
    assert box.check(".", cwd=sea) == []
    assert set(box.pages(".", cwd=sea)) == set(files)
    # A folder with rules is a base where you stand in it, registered or not.
    lake = box.base("lake", {"fish.md": "# Fish\n\n[x](gone.md)\n"})
    assert page("fish", lake) == "lake/fish.md"
    assert only(box.check(".", cwd=lake), "broken-link") == {"fish.md": 1}
    assert {b["name"] for b in box.bases()} == {"sea", "land"}


@pytest.mark.rule
def test_a_linked_worktree_of_a_registered_base(box):
    """An agent in a worktree reads its own checkout, and everybody else the registered one."""
    repo = box.base("repo", {"docs/kb/tides.md": "# Tides\n\nmain\n", "docs/kb/kb.toml": ""}, None)
    sea, tree = repo / "docs/kb", box.root / "agent"
    name = box.add(sea, "--name", "sea")
    box.git(repo, "worktree", "add", "-q", tree, "-b", "agent")
    here = tree / "docs/kb"
    edit(here / "tides.md", "main", "agent [x](gone.md)"), put(here / "new.md", "# New\n\nagent\n"), box.commit(tree)
    assert "agent" in box.json("show", "sea/tides.md", cwd=here)["text"]
    assert box.json("show", "tides", cwd=here)["page"] == "sea/tides.md", "with the name of the registered base"
    assert set(box.pages(name, cwd=here)) == {"tides.md", "new.md"}
    assert set(box.find("agent", "--base", name, cwd=here)) == {"sea/tides.md", "sea/new.md"}
    for args in ([name], ["."]):
        assert only(box.check(*args, cwd=here), "broken-link") == {"tides.md": 1}, args
    for cwd in ("/", sea, repo):
        assert "main" in box.json("show", "sea/tides.md", cwd=cwd)["text"], cwd
        assert box.pages(name, cwd=cwd) == ["tides.md"] and box.check(name, cwd=cwd) == [], cwd
    assert [b["path"] for b in box.bases()] == [str(sea)]

"""Feature 3: telling kb about a folder and its rules, and the list of bases."""
import json

import pytest

from refs import edit, only, put, toml, tree

SEA = {"index.md": "# Sea\n\n- [Tides](tides.md)\n", "tides.md": "# Tides\n\nThe water moves.\n"}


@pytest.mark.rule
def test_add_list_and_forget(box):
    sea = box.base("sea", SEA, 'index = "index.md"\n')
    assert box.bases() == [], "no config file yet, so no bases"
    assert box.add(sea) == "sea"
    [b] = box.bases()
    assert b["own"] is True and b["notes"] is False and b["rules"]["index"] == "index.md"
    assert "sea" in box.kb("bases")
    kept = tree(sea)
    box.kb("remove", "sea")
    assert box.bases() == []
    assert tree(sea) == kept, "forgetting a base leaves its files alone"
    box.kb("remove", "sea", code=2)
    assert box.add(sea, "--name=the sea", "--notes") == "the sea"
    assert box.bases()[0]["notes"] is True
    assert "the sea/tides.md" in box.find("water")


@pytest.mark.rule
def test_a_folder_without_rules_gets_a_proposal_first(box):
    ours, theirs = box.base("ours", SEA, None), box.base("theirs", SEA, None)
    before = tree(box.root)
    assert box.kb("add", theirs).strip()
    told = box.json("add", theirs)
    rules = told["rules"]
    assert (rules["links"], rules["index"], rules["complete"]) == ("markdown", "index.md", "reached")
    assert told["accepted"] is False and told["counts"] and (told["name"], told["path"]) == ("theirs", str(theirs))
    assert tree(box.root) == before, "a proposal changes nothing, no config and no folder"
    assert box.bases() == []

    folder = tree(theirs)
    assert box.add(theirs, "--accept") == "theirs"
    assert tree(theirs) == folder, "a folder that is not ours is never written to"
    put(theirs / "winds.md", "# Winds\n\n[gone](gone.md)\n")
    assert only(box.check("theirs"), "broken-link") == {"winds.md": 1}
    assert box.bases()[0]["own"] is False
    put(theirs / "kb.toml", 'links = "wiki"\n'), put(theirs / "winds.md", "# Winds\n\n[[gone]] and [[lost]]\n")
    assert only(box.check("theirs"), "broken-link") == {"winds.md": 2}, "the folder's own rules win over the config"

    edit(ours / "tides.md", "moves", "moves twice"), put(ours / "winds.md", "# Winds\n"), box.git(ours, "add", "winds.md")
    told = box.json("add", ours, "--accept", "--own")
    assert told["accepted"] is True and toml(ours / "kb.toml") == told["rules"] == rules
    assert box.git(ours, "show", "--no-color", "--format=", "--name-status", "HEAD").split() == ["A", "kb.toml"], "one commit with the rules only"
    assert box.git(ours, "status", "--porcelain").splitlines() == [" M tides.md", "A  winds.md"], "what others were doing stays as it was"

    bare = box.base("bare", SEA, None, git=False)
    before = tree(box.root)
    box.kb("add", bare, "--accept", "--own", code=3)
    assert tree(box.root) == before, "nothing to commit into, so nothing is written"


@pytest.mark.rule
def test_a_new_base_begins_in_an_empty_folder(box):
    new = box.root / "new"
    new.mkdir()
    box.git(new, "init", "-q")
    assert box.add(new, "--accept", "--own") == "new"
    assert toml(new / "kb.toml") == {"links": "markdown"}
    assert box.git(new, "log", "--format=%an").split() == ["Holdout"], "the first commit of the repository"
    assert box.git(new, "status", "--porcelain") == ""
    assert box.pages("new") == [] == box.check("new") and box.find("water") == []
    put(new / "tides.md", "# Tides\n\nWater. [gone](gone.md)\n")
    assert box.pages("new") == ["tides.md"] and box.find("water") == ["new/tides.md"]
    assert only(box.check("new"), "broken-link") == {"tides.md": 1}


@pytest.mark.rule
def test_a_proposal_reads_the_folder(box):
    """The answers are written by hand, and the bases are not those of the spike."""
    days = "# Diary\n\n## 2026-03-01\n\n- Began.\n\n## 2026-03-04\n\n- More.\n"
    names = ["ash", "birch", "cedar", "dogwood", "elm"]
    ring = {n: names[i - 1] for i, n in enumerate(names)}
    made = {
        "wiki": ({"index.md": "# Trees\n" + "".join(f"\n- [[{n}]]\n" for n in names), "diary.md": days,
                  **{f"kinds/{n}.md": f"# {n}\n\nNext to [[{o}|the other]].\n" for n, o in ring.items()}},
                 {"links": "wiki", "index": "index.md", "log": "diary.md"}),
        "bare": ({"README.md": "# Trees\n" + "".join(f"\n- [{n}](kinds/{n})\n" for n in names),
                  **{f"kinds/{n}.md": f"# {n}\n\nNext to [the other]({o}).\n" for n, o in ring.items()}},
                 {"links": "no-extension", "index": "README.md"}),
        "graded": ({"README.md": "# Trees\n\nHow we know: each claim is **seen** or **told**.\n" + "".join(f"\n- [{n}](kinds/{n}.md)\n" for n in names),
                    **{f"kinds/{n}.md": f"# {n}\n\nIt has {i + 2} rings. **{('seen', 'told')[i % 2]}**\n" for i, n in enumerate(names)}},
                   {"links": "markdown", "index": "README.md", "grades": ["seen", "told"]}),
        "loose": ({f"{n}.md": f"# {n}\n\nBuy one.\n" for n in names}, {"links": "markdown"}),
    }
    for name, (files, want) in made.items():
        got = box.json("add", box.base(name, files, None))["rules"]
        if "index" in want:
            want["complete"] = "reached"
        assert {k: sorted(v) if isinstance(v, list) else v for k, v in got.items()} == want, name


@pytest.mark.rule
def test_paths_as_people_type_them(box):
    sea = box.base("home/work/deep sea", SEA)
    for path, cwd in ((".", sea), ("../deep sea/", sea), ("work/deep sea", box.home), ("~/work/deep sea", box.root)):
        box.kb("add", path, cwd=cwd)
        [b] = box.bases()
        assert b["path"] == str(sea), (path, "is kept as a whole path, so it holds from everywhere")
        assert sorted(box.pages(b["name"], cwd="/")) == ["index.md", "tides.md"]
        box.kb("remove", b["name"])
    # Without KB_CONFIG the config lies in the home folder, which here has no .config yet.
    del box.env["KB_CONFIG"]
    box.add(sea)
    assert (box.home / ".config/kb/config.toml").is_file()


@pytest.mark.rule
def test_adding_twice_and_adding_nonsense(box):
    sea, other = box.base("sea", SEA), box.base("other/sea", SEA)
    box.add(sea)
    box.kb("add", sea)
    assert len(box.bases()) == 1
    assert "--name" in box.run("add", other).stderr.decode()
    box.kb("add", other, code=3)
    assert [b["path"] for b in box.bases()] == [str(sea)], "a name that is taken keeps its folder"
    assert box.add(other, "--name", "north") == "north"
    before = tree(box.config.parent)
    box.kb("add", box.root / "nowhere", code=2)
    box.kb("add", sea / "tides.md", code=2)
    box.kb("add", box.base("third", SEA), "--name", "a/b", code=2)
    assert tree(box.config.parent) == before


@pytest.mark.rule
def test_a_base_whose_folder_is_gone(box):
    sea, land = box.base("sea", SEA), box.base("land", {"hills.md": "# Hills\n\nThe water runs down. [x](gone.md)\n"})
    box.add(sea), box.add(land)
    sea.rename(box.root / "moved")
    assert {b["name"] for b in box.bases()} == {"sea", "land"}
    for args, field, want in ((["find", "water"], "page", "land/hills.md"), (["check"], "file", "hills.md")):
        r = box.run(*args, "--json")
        assert [x[field] for x in json.loads(r.stdout)] == [want], "the other base still answers"
        assert r.returncode == 2 and b"sea" in r.stderr, "but the answer is not whole, and it says why"
    assert box.run("check", "sea").returncode == 2
    assert box.run("find", "sand").returncode == 2, "nothing found is not certain"
    box.kb("remove", "sea")
    assert only(box.check(), "broken-link") == {"hills.md": 1}


@pytest.mark.rule
def test_rules_that_make_no_sense(box):
    sea = box.base("sea", SEA, 'links = "markdown"\n')
    box.add(sea)
    assert box.check("sea") == []
    for wrong in ('links = "wikis"\n', 'complete = "yes"\nindex = "index.md"\n', "links = \n", 'index = "start.md"\n', 'log = "log.md"\n',
                  'index = ["index.md"]\n', 'log = "tides.md"\nlog_since = "0123abc"\n'):
        put(sea / "kb.toml", wrong)
        r = box.run("check", "sea")
        assert r.returncode == 2 and b"kb.toml" in r.stderr, (wrong, r)


@pytest.mark.rule
def test_one_mistyped_key_does_not_switch_a_check_off(box):
    """An agent edits the rules, and the log is rewritten in the same hour."""
    log = "# Log\n\n## 2026-01-01\n\n- one\n- two\n"
    sea = box.base("sea", {**SEA, "log.md": log}, 'index = "index.md"\nlog = "log.md"\n')
    land = box.base("land", {"hills.md": "# Hills\n\n[x](gone.md)\n"})
    box.add(sea), box.add(land)
    edit(sea / "kb.toml", "log =", "lgo ="), edit(sea / "log.md", "- one\n", ""), box.commit(sea)
    r = box.run("check", "--json")
    assert r.returncode == 2 and b"kb.toml" in r.stderr and b"lgo" in r.stderr
    assert {f["base"] for f in json.loads(r.stdout)} == {"land"}, "the other base is still checked"
    edit(sea / "kb.toml", "lgo =", "log =")
    assert only(box.check("sea"), "log-rewritten")


@pytest.mark.rule
def test_reading_writes_nothing(box):
    sea = box.base("sea", {**SEA, "log.md": "# Log\n\n## 2026-01-01\n\n- one\n"}, 'index = "index.md"\ncomplete = "reached"\nlog = "log.md"\n')
    box.add(sea)
    edit(sea / "tides.md", "moves", "moves twice")
    put(sea / "new.md", "# New\n\n[gone](gone.md)\n")
    before = tree(box.root)
    for args, code in ((["bases"], 0), (["pages"], 0), (["show", "sea/tides.md"], 0), (["find", "water"], 0), (["check"], 1), (["skill"], 0)):
        box.kb(*args, code=code)
        assert tree(box.root) == before, args

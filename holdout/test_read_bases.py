"""Feature 3: telling kb about a folder and its rules, and the list of bases."""
import pytest

from refs import edit, put, toml, tree

SEA = {"index.md": "# Sea\n\n- [Tides](tides.md)\n", "tides.md": "# Tides\n\nThe water moves.\n"}


@pytest.mark.rule
def test_add_list_and_forget(box):
    sea = box.base("sea", SEA, 'index = "index.md"\n')
    assert box.bases() == [], "no config file yet, so no bases"
    assert box.add(sea) == "sea"
    assert "sea" in box.kb("bases")
    kept = tree(sea)
    box.kb("remove", "sea")
    assert box.bases() == []
    assert tree(sea) == kept, "forgetting a base leaves its files alone"
    box.kb("remove", "sea", code=2)
    assert box.add(sea) == "sea"


@pytest.mark.rule
def test_a_folder_without_rules_gets_a_proposal_first(box):
    ours, theirs = box.base("ours", SEA, None), box.base("theirs", SEA, None)
    before = tree(box.root)
    assert box.kb("add", theirs).strip()
    rules = box.json("add", theirs)["rules"]
    assert (rules["links"], rules["index"]) == ("markdown", "index.md")
    assert tree(box.root) == before, "a proposal changes nothing, no config and no folder"
    assert box.bases() == []

    folder = tree(theirs)
    assert box.add(theirs, "--accept") == "theirs"
    assert tree(theirs) == folder, "a folder that is not ours is never written to"
    put(theirs / "winds.md", "# Winds\n\n[gone](gone.md)\n")
    assert ("winds.md", "broken-link") in {(f["file"], f["rule"]) for f in box.check("theirs")}

    box.add(ours, "--accept", "--own")
    assert toml(ours / "kb.toml") == rules, "the same pages, so the same rules"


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
        # What a proposal says about complete is open, so it is not compared.
        assert {k: sorted(v) if isinstance(v, list) else v for k, v in got.items() if k != "complete"} == want, name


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
    box.kb("add", other, code=3)
    assert [b["path"] for b in box.bases()] == [str(sea)], "a name that is taken keeps its folder"
    before = tree(box.config.parent)
    box.kb("add", box.root / "nowhere", code=2)
    box.kb("add", sea / "tides.md", code=2)
    assert tree(box.config.parent) == before


@pytest.mark.rule
def test_a_base_whose_folder_is_gone(box):
    sea, land = box.base("sea", SEA), box.base("land", {"hills.md": "# Hills\n\nThe water runs down.\n"})
    box.add(sea), box.add(land)
    sea.rename(box.root / "moved")
    assert {b["name"] for b in box.bases()} == {"sea", "land"}
    assert "land/hills.md" in box.run("find", "water").stdout.decode(), "the other base still answers"
    box.kb("check", "sea", code=2)
    box.kb("check", code=2)  # A check that could not look is not a good one.
    box.kb("remove", "sea")
    assert box.check() == []


@pytest.mark.rule
def test_rules_that_make_no_sense(box):
    sea = box.base("sea", SEA, 'links = "markdown"\n')
    box.add(sea)
    assert box.check("sea") == []
    for wrong in ('links = "wikis"\n', 'complete = "yes"\nindex = "index.md"\n', "links = \n", 'indx = "index.md"\n'):
        put(sea / "kb.toml", wrong)
        box.kb("check", "sea", code=2)
    # An index that is not there must not look like a complete base.
    put(sea / "kb.toml", 'index = "start.md"\ncomplete = "listed"\n')
    assert box.run("check", "sea", "--json").stdout.strip() != b"[]"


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

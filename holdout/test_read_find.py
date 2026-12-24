"""Feature 8: a search finds the pages an exact search would find."""
import random, re

import pytest

from refs import PHACTORY, WIKI, edit, git_pages, put, rg


@pytest.mark.live
@pytest.mark.parametrize("real", [WIKI, PHACTORY], ids=["wiki", "phactory"])
def test_the_same_pages_as_ripgrep_on_a_real_base(box, real):
    if not real.is_dir():
        pytest.skip(f"not run: {real} is not here")
    name = box.add(real, "--accept")
    texts = [(real / p).read_text(errors="replace") for p in sorted(git_pages(real))]
    pick = random.Random(24)
    words = pick.sample(sorted({w for t in texts for w in re.findall(r"\w{4,}", t)}), 8)
    lines = [x.split() for t in texts for x in t.splitlines() if len(x.split()) > 8 and "  " not in x.strip()]
    phrases = [" ".join(x[2:5]) for x in pick.sample(lines, 4)]
    pairs = [pick.sample(sorted(set(re.findall(r"\w{5,}", pick.choice([t for t in texts if len(t) > 500])))), 2) for _ in range(6)]
    for query in [*([w] for w in words + phrases), *pairs, ["AGENT", "test"], ["**"], ["](", "http"], ["zqxjkv"]]:
        for _ in range(3):  # Others write into the wiki while this runs, so ask the reference before and after.
            before = rg(real, *query)
            got = box.find("--base", name, "--", *query)
            if before == rg(real, *query):
                break
        assert sorted(got) == sorted(f"{name}/{p}" for p in before), query


@pytest.mark.live
def test_the_same_pages_as_ripgrep_while_a_base_changes(box):
    sea = box.base("sea", {
        "ebb and flow.md": "# Moon\n\nPulls the water.\n", "größe.md": "Über alles\n", "crlf.md": "one line\r\nwater line\r\n",
        "nul.md": b"x\0y\nwater\n", "latin.md": b"caf\xe9 water\n", "mark.md": "a.b*c (water) [x]\n", "front.md": "---\ntags: Water\n---\n",
        ".hidden.md": "water\n", "drafts/a.md": "water\n", ".gitignore": "drafts/\n", "water.txt": "water\n", "water/flat.md": "calm\n"})
    box.add(sea)
    queries = (["water"], ["WATER"], ["über"], ["a.b*c"], ["ebb"], ["flow", "moon"], ["one", "water"], ["one water"], ["flat"], ["[x]"], ["lin"])

    def same():
        for q in queries:
            assert sorted(box.find(*q)) == sorted("sea/" + p for p in rg(sea, *q)), q

    same()
    edit(sea / "ebb and flow.md", "water", "sand")
    put(sea / "new page.md", "Water, not committed.\n")
    (sea / "nul.md").unlink()
    same()
    (sea / "front.md").rename(sea / "water front.md")
    box.commit(sea)
    same()


@pytest.mark.rule
def test_what_a_search_is_where_ripgrep_is_no_witness(box):
    """ripgrep shares its library for letter case, and leaves out a committed page that .gitignore names."""
    sea = box.base("sea", {
        "sigma.md": "ΟΔΟΣ ΟΔΟΣ\n", "strasse.md": "STRASSE\n", "sixteen.md": b"\xff\xfe" + "herring\n".encode("utf-16-le"),
        "kept.md": "cod\n", "salt-water.md": "# Brine\n\nheavy\n", "two.md": "red\nblue\n", "deep/page.md": "nothing\n", "OLD.MD": "cod\n"})
    put(sea / ".gitignore", "kept.md\n")
    box.commit(sea)
    box.add(sea)
    for words, want in ((["οδος"], ["sigma"]), (["οδοσ οδοσ"], ["sigma"]), (["straße"], []), (["herring"], ["sixteen"]), (["cod"], ["kept"]),
                        (["salt", "HEAVY"], ["salt-water"]), (["heavy", "salt", "brine"], ["salt-water"]), (["red", "blue"], ["two"]), (["red blue"], []),
                        (["salt water"], []), (["deep"], []), (["salt-water.md"], []), (["r.d"], []), (["red", "cod"], [])):
        assert box.find(*words) == [f"sea/{w}.md" for w in want], words
    [two] = box.json("find", "BLUE", "red")
    assert sorted((m["line"], m["text"]) for m in two["matches"]) == [(1, "red"), (2, "blue")], "the first line for each word"


@pytest.mark.rule
def test_order_and_every_way_to_name_a_base(box):
    sea = box.base("sea", {"a.md": "water\n", "b/z.md": "water\n", "c.md": "water\n", "m-water.md": "x\n", "z/a-Water.md": "x\n"})
    land = box.base("land", {"a.md": "water and salt\n", "b-salt.md": "water\n", "salt-water.md": "x\n"})
    box.add(sea), box.add(land)
    want = ["sea/m-water.md", "sea/z/a-Water.md", "sea/a.md", "sea/b/z.md", "sea/c.md"]
    for args in (["water", "--base", "sea"], ["--base", "sea", "water"], ["--base=sea", "water"], ["water", "--base=sea"], ["--base=sea", "--", "water"],
                 ["-b", "sea", "water"], ["water", "-b", "sea"], ["water", "--base", sea]):
        assert box.find(*args) == want, args
        assert [x for x in re.findall(r"sea/[\w/-]+\.md", box.kb("find", *args))] == want, (args, "a pipe gives the same, each page once")
    assert box.find("water") == [*want[:2], "land/salt-water.md", *want[2:], "land/a.md", "land/b-salt.md"], "names first, then by base, then by path"
    assert box.find("salt", "water") == ["land/salt-water.md", "land/a.md", "land/b-salt.md"], "a name has to hold every word to come first"
    assert box.find("water", cwd=sea) == box.find("water", cwd="/")


@pytest.mark.rule
def test_nothing_found_and_wrong_calls(box):
    assert box.json("find", "water", code=1) == [], "no base at all"
    box.add(box.base("sea", {"a.md": "water --flag\n"}))
    assert box.json("find", "sand", code=1) == []
    assert box.kb("find", "sand", code=1).strip() == "" or "sea/" not in box.kb("find", "sand", code=1)
    assert box.find("--", "--flag") == ["sea/a.md"], "after -- everything is a word"
    for wrong in ([], [""], ["water", ""], ["a\nb"], ["water", "--base"], ["water", "--base", "land"], ["water", "--base="], ["--flag"], ["water", "-x"], ["water", "--jso"]):
        box.kb("find", *wrong, code=2)

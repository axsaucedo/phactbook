"""kb find gives the pages that hold every word: against ripgrep, run beside it on the same files."""
import json
import random
import re
import subprocess
from pathlib import Path
from shutil import which

import pytest
from conftest import PHACTORY, WIKI, need, put

# --text: a NUL byte hides nothing. Pages are picked from the answer by name, since -g and -t bring ignored and hidden files back.
RG = ["rg", "--no-config", "--no-ignore-dot", "--text"]


def rg(base, *args, data=b""):
    need(which("rg"), "ripgrep")
    r = subprocess.run([*RG, *args], cwd=base, input=data, capture_output=True, timeout=120)
    assert r.returncode in (0, 1), r.stderr
    return r.stdout.decode(errors="replace").splitlines()


def by_rg(base, words):
    """The pages that hold every word in the text or in the file name, as spike 05 asks ripgrep for them."""
    files = [f.removeprefix("./") for f in rg(base, "--files", ".") if f.endswith(".md")]
    names = "".join(Path(f).stem + "\n" for f in files).encode()
    found = set(files)
    for word in words:
        text = {f.removeprefix("./") for f in rg(base, "-l", "-i", "-F", "-e", word, ".")}
        named = {files[int(hit.split(":")[0]) - 1] for hit in rg(base, "-n", "-i", "-F", "-e", word, "-", data=names)}
        found &= text | named
    return found


def find(kb, *words, code=None, **more):
    """The pages kb finds. No page is exit 1."""
    r = kb("find", "--json", *words, code=code, **more)
    pages = json.loads(r.out)
    assert code is not None or r.returncode == (0 if pages else 1)
    return pages


def paths(pages):
    return {p["path"] for p in pages}


@pytest.mark.live
@pytest.mark.parametrize("path", [WIKI, PHACTORY], ids=["wiki", "phactory"])
def test_the_real_bases_give_the_pages_of_ripgrep(kb, path):
    need(path.is_dir(), str(path))
    kb("add", path, "--name", "real", "--accept")
    dice = random.Random(5)
    rows = [row for p in kb.json("pages") for row in (path / p["path"]).read_text().splitlines() if len(row.split()) > 6]
    words = dice.sample(sorted({w for row in rows for w in re.findall(r"[^\W\d_]{4,}", row)}), 12)
    phrases = [" ".join(row.split(" ")[1:4]) for row in dice.sample(rows, 8)]
    terms = [t for t in [*words, *phrases, "e", "LOG", "|", "**measured**", ".md)", "zzzzqq"] if t.strip()]
    some = 0
    for query in [(t,) for t in terms] + [tuple(dice.sample(terms, dice.choice((2, 2, 3)))) for _ in range(20)]:
        found = paths(find(kb, "--", *query))
        assert found == by_rg(path, query), query
        some += bool(found)
    assert some > 20


@pytest.mark.live
def test_a_base_that_changes_between_searches(kb):
    root = kb.base("w", {"tide.md": "The moon pulls.\n", "wind.md": "Nothing of it.\n", "sub/both.md": "Moon\n\nand TIDE\n"}, rules="")
    kb("add", root)

    def both(*words):
        found = paths(find(kb, *words))
        assert found == by_rg(root, words)
        return found
    assert both("moon") == {"tide.md", "sub/both.md"} and both("tide", "moon") == {"tide.md", "sub/both.md"}
    (root / "wind.md").write_text("Now of the Moon.\n")
    assert both("moon") == {"tide.md", "sub/both.md", "wind.md"}
    (root / "tide.md").write_text("Pulled away.\n")
    assert both("moon") == {"sub/both.md", "wind.md"} and both("tide") == {"tide.md", "sub/both.md"}
    (root / "tide.md").rename(root / "moon phase.md")
    (root / "sub/both.md").unlink()
    assert both("moon") == {"moon phase.md", "wind.md"} and both("tide") == set()
    put(root / ".gitignore", "wind.md\n")
    kb.git(root, "rm", "-q", "--cached", "wind.md")
    assert both("moon") == {"moon phase.md"}


CASES = [  # name, body, what is asked, whether our rule wants the page: spike 05, written before either program ran
    ("plain.md", "a needle01 here", "needle01", True), ("upper.md", "a NEEDLE02 here", "needle02", True),
    ("lower.md", "a needle03 here", "Needle03", True), ("crlf.md", "a needle04\r\nnext\r\n", "needle04", True),
    ("nul-before.md", b"x\0y\nneedle05\n", "needle05", True), ("nul-after.md", b"needle06\n\0\n", "needle06", True),
    ("latin1.md", b"caf\xe9 needle07\n", "needle07", True), ("latin1-word.md", b"caf\xe908\n", "caf\xe908", False),
    ("utf16le.md", b"\xff\xfe" + "needle09\n".encode("utf-16-le"), "needle09", True),
    ("utf16be.md", b"\xfe\xff" + "needle10\n".encode("utf-16-be"), "needle10", True),
    ("utf16-nobom.md", "needle11\n".encode("utf-16-le"), "needle11", False), ("utf8bom.md", b"\xef\xbb\xbfneedle12\n", "needle12", True),
    ("umlaut.md", "\xdcber13", "\xfcber13", True), ("sigma.md", "ΟΔΟΣ 14", "οδος 14", True), ("sigma-inside.md", "ΟΔΟΣ35 ΟΔΟΣ", "οδοσ35 οδος", True),
    ("sharp-s.md", "STRASSE15", "straße15", False), ("capital-sharp-s.md", "STRAẞE16", "straße16", True),
    ("dotted-i.md", "İstanbul17", "istanbul17", False), ("kelvin.md", chr(0x212A) + "elvin18", "kelvin18", True),
    ("decomposed.md", "cafe" + chr(0x301) + "19", "caf\xe919", False), ("two-lines.md", "needle20\nnext20\n", "needle20 next20", False),
    ("regex.md", "a.b*c(21", "a.b*c(21", True), ("regex-not.md", "aXbbc22", "a.b*c22", False), ("dash.md", "--needle23", "--needle23", True),
    ("front.md", "---\ntags: needle24\n---\n", "needle24", True), ("name-needle25.md", "nothing", "needle25", True),
    ("needle26/page.md", "nothing", "needle26", False), ("notes.txt", "needle27", "needle27", False), ("UPPER-EXT.MD", "needle28", "needle28", False),
    (".hidden.md", "needle29", "needle29", False), (".folder/page.md", "needle30", "needle30", False), ("ignored.md", "needle31", "needle31", False),
    ("tracked-ignored.md", "needle32", "needle32", True), ("dot-ignore.md", "needle33", "needle33", True), ("untracked.md", "needle34", "needle34", True),
]


@pytest.fixture(scope="module")
def odd(shared_kb):
    root = shared_kb.base("odd", {name: body for name, body, *_ in CASES} | {".ignore": "dot-ignore.md\n"}, rules="")
    put(root / ".gitignore", "ignored.md\ntracked-ignored.md\n")
    shared_kb.git(root, "rm", "-q", "--cached", "untracked.md", "ignored.md")
    shared_kb("add", root)
    return shared_kb, root


@pytest.mark.parametrize("name, word, wanted", [
    # A page that is committed although .gitignore names it is the one place where ripgrep is wrong for us.
    pytest.param(name, word, wanted, marks=pytest.mark.rule if name == "tracked-ignored.md" else pytest.mark.live, id=name)
    for name, _, word, wanted in CASES])
def test_one_oddity_each(odd, name, word, wanted):
    kb, root = odd
    found = paths(find(kb, "--", word))
    assert (name in found) == wanted
    if name != "tracked-ignored.md":
        assert found == by_rg(root, [word])


@pytest.fixture
def two(kb):
    for name, files in (("b", {"z.md": "# Zed\n\nmoon\r\nmoon and tide\n", "tide moon.md": "# Named\n", "archive/old.md": "x\nmoon tide\n"}),
                        ("a", {"a.md": "tide\nmoon\n", "c.md": "only the moon\n", "sub/moontide.md": ""})):
        kb("add", kb.base(name, files, rules=""))
    return kb


@pytest.mark.rule
def test_the_order_and_the_fields(two):
    found = find(two, "moon", "tide")
    assert [p["page"] for p in found] == ["b/tide moon.md", "a/sub/moontide.md", "b/archive/old.md", "b/z.md", "a/a.md"]
    assert found[2]["archived"] is True and found[0]["matches"] == []
    assert found[3] == {"page": "b/z.md", "base": "b", "path": "z.md", "title": "Zed", "archived": False,
                        "matches": [{"line": 3, "text": "moon"}, {"line": 4, "text": "moon and tide"}]}
    assert found[2]["matches"] == [{"line": 2, "text": "moon tide"}]  # one line for both words
    assert found[4]["matches"] == [{"line": 1, "text": "tide"}, {"line": 2, "text": "moon"}]


@pytest.mark.rule
def test_one_base_a_phrase_and_the_end_of_the_options(two):
    pages = lambda *call, **more: [p["page"] for p in find(two, *call, **more)]
    for call in (["-b", "a"], ["--base", "a"], ["--base=a"], ["-b=a"], ["-b", two.folder / "a"]):
        assert pages("moon", *call) == ["a/sub/moontide.md", "a/a.md", "a/c.md"]
    assert pages("the moon") == ["a/c.md"] and pages("moon the") == []
    put(two.folder / "a/dash.md", "--json -b --\n")
    assert pages("--", "--json", "-b", "--") == ["a/dash.md"]
    out = two("find", "the moon").out
    assert out.splitlines()[0].startswith("a/c.md") and "1" in out and "only the moon" in out


@pytest.mark.rule
@pytest.mark.parametrize("call", [[], [""], ["moon", ""], ["a\nb"], ["moon", "-b"], ["moon", "-b", "nowhere"], ["moon", "--smart"]])
def test_a_wrong_call(two, call):
    assert two("find", *call, code=2).out == ""


@pytest.mark.rule
def test_a_base_that_cannot_be_read_does_not_stop_the_others(two):
    (two.folder / "b/kb.toml").write_text("lnks = 1\n")
    r = two("find", "moon", "--json", code=2)
    assert "a/c.md" in r.out and '"b/' not in r.out and "lnks" in r.err
    assert two("find", "moon", "-b", "b", "--json", code=2).out == ""
    assert two("find", "zzz", code=2).out == ""
    assert two("find", "zzz", "-b", "a", "--json", code=1).out == "[]\n"

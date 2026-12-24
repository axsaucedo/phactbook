"""Pages that are odd or big, and whether they can be read."""
import re, time

import pytest

from browse import CTRL_D, CTRL_U

FAMILY = "\N{MAN}\N{ZERO WIDTH JOINER}\N{WOMAN}\N{ZERO WIDTH JOINER}\N{GIRL}"
HEART, FLAG = "\N{HEAVY BLACK HEART}\N{VARIATION SELECTOR-16}", "\N{REGIONAL INDICATOR SYMBOL LETTER D}\N{REGIONAL INDICATOR SYMBOL LETTER E}"
HAN = "\N{CJK UNIFIED IDEOGRAPH-6F22}"


@pytest.mark.rule
def test_wide_letters_do_not_push_anything_aside(box, sit):
    """Beside a list of wide titles stands a page whose lines all begin the same, so each has to begin in the same cell."""
    titles = [HAN * 40, "A" + HAN * 40, "\N{WATER WAVE} waves", FAMILY + " family", HEART + " heart", FLAG + " flag", "cafe\N{COMBINING ACUTE ACCENT} noir", "\N{HANGUL SYLLABLE GA}" * 9]
    files = {f"w{n}.md": f"# {x}\n\n{x} END\n" for n, x in enumerate(titles)}
    box.add(box.base("sea", {"a.md": "# Marks\n\n" + "\n\n".join(f"MARK{n:02}" for n in range(40)) + "\n", **files}))
    t = sit()
    t.go("sea", "Marks")
    marks = t.where("MARK")
    assert len(marks) > 10 and len({x for x, _ in marks}) == 1, marks
    assert t.where("waves") and t.where("heart") and t.where("noir")
    t.press("h")
    for title in ("waves", "family", "heart", "flag", "noir"):
        t.choose(title)
        assert f"{title} END" in t.text(), "the page shows the whole line"


@pytest.mark.rule
def test_control_codes_stay_text(box, sit):
    """In a title, in a page, and in the name of a file. The terminal is never told to do what a page says."""
    nasty = "\x1b[31mred\x1b[2J\x1b]0;owned\x07 \x9b7m\x1b[?47l\x08\x7f"
    box.add(box.base("sea", {"a.md": f"# Title {nasty} end\n\nBody {nasty} END\n", "b\x1b[35m.md": "No heading here.\n",
                             "c.md": f"---\ntitle: Front \x1b[36m matter\n---\n\n~~~\ncode {nasty} CODE\n~~~\n"}))
    t = sit()
    t.go("sea", "Title")
    assert re.search(r"Body \S+\[31mred", t.text()), "something stands for the code, so that a person sees it was there"
    assert re.search(r"Body .*red.*END", t.text(), re.S)
    t.press("h", "j", "j", "j", "G", "g", "g")
    t.search("red")
    for code in (b"\x1b[31m", b"\x1b[35m", b"\x1b[36m", b"\x1b]0;", b"\x07", b"\xc2\x9b", b"\x1b[?47l", b"\x08\x7f"):
        assert code not in t.raw, code


@pytest.mark.rule
def test_five_thousand_lines(box, sit):
    box.add(box.base("sea", {"long.md": "# Long\n\n" + "\n\n".join(f"Row {n:04} here." for n in range(1, 2501)) + "\n", "z.md": "# Zed\n"}))
    row = re.compile(r"Row \d{4}")
    t = sit("open", "sea/long")
    began = time.monotonic()
    t.press("G")
    assert t.view(row)[-1] == "Row 2500"
    t.press("g", "g")
    assert t.view(row)[0] == "Row 0001"
    seen = set(t.view(row))
    for _ in range(40):
        t.press(CTRL_D)
        seen |= set(t.view(row))
    assert seen == {f"Row {n:04}" for n in range(1, len(seen) + 1)} and len(seen) > 100, "no line is jumped over"
    t.press(*[CTRL_U] * 40)
    assert t.view(row)[0] == "Row 0001"
    assert time.monotonic() - began < 20, "about 85 keys. A slow machine gets a quarter of a second for each"


@pytest.mark.rule
@pytest.mark.parametrize("cols", [130, 40])
def test_one_very_long_line(box, sit, cols):
    """A paragraph on one line, as many editors write it, and a word that is longer than any window."""
    box.add(box.base("sea", {"a.md": "# One line\n\n" + " ".join(f"w{n:04}" for n in range(1500)) + "\n\n" + "x" * 3000 + "THE-END\n"}))
    t = sit("open", "sea/a", cols=cols, rows=30)
    word, seen = re.compile(r"\bw\d{4}\b"), []
    while new := [w for w in t.view(word) if w not in seen]:
        seen += new
        t.press(CTRL_D)
    assert seen == [f"w{n:04}" for n in range(1500)], "every word can be read, whole and in order"
    t.press("G")
    assert t.where("END"), "and the end of the long word"


@pytest.mark.rule
def test_tables_code_and_lists_read_well(box, sit):
    page = f"""# Mixed

A paragraph with **strong** words, *leaning* ones and code.

| Name | Height |
|---|---|
| Low | T1 |
| A very high one | T2 |
| {HAN * 3} | T3 |

~~~python
def tide(hour):
    if hour:
        return "high"
~~~

- first
  - second
    - third
      1. fourth

> Quoted words.
"""
    box.add(box.base("sea", {"a.md": page}))
    t = sit("open", "sea/a")

    def at(text):
        return t.where(text)[0]

    assert len({at(x)[0] for x in ("Height", "T1", "T2", "T3")}) == 1, "a column of a table stands straight"
    assert not t.where("|---|"), "the line below the head is drawn and not shown as typed"
    (a, y), (b, y2), (c, y3) = at("def tide(hour):"), at("if hour:"), at('return "high"')
    assert (b - a, c - a) == (4, 8) and (y2 - y, y3 - y) == (1, 2), "code keeps its lines and its steps"
    steps = [at(x)[0] for x in ("first", "second", "third", "fourth")]
    assert steps == sorted(set(steps)), "each level stands further in"
    assert "strong words" in t.text().replace("**", "") and t.where("Quoted words.")


@pytest.mark.rule
def test_pages_that_are_hardly_pages(box, sit):
    """Nothing in it, not UTF-8, only front matter, and a title that is not the name of the file."""
    box.add(box.base("sea", {"empty.md": "", "bytes.md": b"# Bytes\n\n\xff\xfe\x00 after\n", "front.md": "---\ntitle: Only a title\n---\n",
                             "slug.md": "---\ntitle: What it is called\n---\n\n# Another heading\n\nWords.\n", "crlf.md": "# Windows\r\n\r\nOne.\r\nTwo.\r\n"}))
    t = sit()
    t.go("sea")
    for title in ("empty", "Bytes", "Only a title", "What it is", "Windows"):
        t.choose(title)
        t.press("l", "n", "G", "h")
    t.choose("What it is")
    assert "Words." in t.text()

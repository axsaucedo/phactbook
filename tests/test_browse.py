"""The browser, walked through in a pseudo-terminal as a person would. What it promises stands in ADR-003."""
import ctypes
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest
from conftest import KB, WIKI, need
from term import Term

NEON, DEEP, CHOSEN = "b82cff", "370d4d", "32224d"
FOCUS = "\x1b[I"  # what a terminal sends when its window gets the focus
LONG = "# Long\n\n" + "\n\n".join(f"Paragraph {n} of the long page." for n in range(1, 301)) + "\n"
SEA = {
    "index.md": "# Sea\n\n- [Tide](water/tide.md), [Moon](moon.md)\n- [nowhere](gone.md) and [the web](https://example.com/x)\n- [Down](long.md#the-end)\n",
    "moon.md": "# Moon\n\nThe moon pulls the sea.\n\nBack to [the sea](index.md).\n\n" + "word " * 200 + "\n\nThe second moon.\n",
    "long.md": LONG + "\n## The end\n\nThis is the end.\n",
    "water/tide.md": "---\ntitle: Tide\nupdated: 2026-12-20\n---\nHigh and low, by the [moon](../moon.md).\n",
    "water/deep/wave.md": "# Wave\n\nA wave.\n",
    "archive/old.md": "# Old wreck\n\nIt sank.\n",
}


class Browser(Term):
    def __init__(self, kb, *args, cols=130, rows=30, **env):
        super().__init__([KB, *args], cols, rows, {**kb.env, "TERM": "xterm-256color", "LANG": "en_US.UTF-8", "KB_MOTION": "off", **env})

    @property
    def status(self):
        return self.screen.display[-1]

    def columns(self):
        """Where each box begins and ends."""
        row = [self.screen.buffer[0][x].data for x in range(self.screen.columns)]
        return list(zip([x for x, c in enumerate(row) if c == "╭"], [x for x, c in enumerate(row) if c == "╮"]))

    def rows(self, n):
        """The texts in a column, which -1 counts from the right."""
        left, right = self.columns()[n]
        out = []
        for y in range(1, self.screen.lines - 2):
            out.append("".join(self.screen.buffer[y][x].data for x in range(left + 2, right)).rstrip())
        return out

    def title(self, n):
        left, right = self.columns()[n]
        return "".join(self.screen.buffer[0][x].data for x in range(left, right)).strip("╭─ ")

    def chosen(self, n):
        """The row of a column that stands on the ground of the chosen one."""
        left, _ = self.columns()[n]
        at = [y for y in range(1, self.screen.lines - 2) if self.screen.buffer[y][left + 3].bg == CHOSEN]
        assert len(at) == 1, (at, self.text())
        return self.rows(n)[at[0] - 1]

    def page(self):
        return self.rows(-1)


@pytest.fixture
def sea(kb):
    kb("add", kb.base("sea", SEA, rules='index = "index.md"\n'))
    return kb


@pytest.fixture
def open_(request):
    """Starts a browser that is closed when the check ends."""
    def start(*args, **more):
        t = Browser(*args, **more)
        request.addfinalizer(t.close)
        t.wait(lambda: t.frames() > 0, "the first frame")
        return t
    return start


# What really happens to a program that stays open all day.

@pytest.mark.rule
def test_another_process_changes_the_page_that_is_open(sea, open_):
    page = sea.folder / "sea/long.md"
    t = open_(sea, "open", "sea/long")
    t.press(*"jjjjjjjjjjjjjjjjjjjjj")
    first = t.page()[0]
    assert first == "Paragraph 10 of the long page."
    script = "import sys; p = sys.argv[1]; s = open(p).read(); open(p, 'w').write(s.replace('# Long', '# Long\\n\\nnew\\n\\nand new').replace('Paragraph 12 of', 'CHANGED'))"
    subprocess.run([sys.executable, "-c", script, page], check=True)
    before = t.text()
    t.press("l")
    assert t.text() == before  # nothing is read on a key
    t.press(FOCUS)
    assert t.page()[0] == first and t.page()[4] == "CHANGED the long page."
    page.write_text(page.read_text().replace(first + "\n\n", ""))
    t.press("r")  # the line is gone, so its number counts
    assert t.page()[0] == "Paragraph 11 of the long page."
    page.unlink()
    t.press(FOCUS)
    assert "sea/long.md is gone" in t.status and "Paragraph" not in t.text()
    t.press("j", "k", "h", "l")


@pytest.mark.rule
def test_a_window_of_any_size_keeps_the_place(sea, open_):
    t = open_(sea, "open", "sea/long")
    t.press("\x04", "\x04")
    first = t.page()[0]
    for cols, rows in ((60, 30), (200, 30), (90, 30), (130, 30)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n)
        assert t.page()[0] == first and len(t.columns()) == (1 if cols < 64 else 2 if cols < 100 else 3)
        assert "long.md" in t.title(-1)
    for cols, rows in ((5, 2), (1, 1), (9, 4), (30, 5), (130, 1), (3, 40), (130, 30)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n)
        t.press("?", "?", "/", "x", "\x1b", "j", "k")
    assert t.page()[0] == first


@pytest.mark.rule
def test_the_way_through_small_windows_leads_back_to_the_same_picture(kb, open_):
    long = [f"Paragraph {n} of the page. " + "It is long enough to be broken where the window is narrow. " * 6 for n in range(100)]
    kb("add", kb.base("wiki", {"long.md": "# Long\n\n" + "\n\n".join(long) + "\n"}, rules=""))
    t = open_(kb, "open", "wiki/long", rows=36)
    t.press("\x04", "\x04", "\x04", "j")
    before, first = t.text(), t.page()[0]
    for cols, rows in ((60, 36), (200, 50), (40, 10), (5, 2), (1, 1), (130, 36), (80, 24), (300, 400), (130, 1), (130, 36)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n)
        if rows >= 10:
            words = " ".join(t.page()).split()
            assert " ".join(first.split()[:4]) in " ".join(words), (cols, rows)
    assert t.text() == before
    t.resize(40, 10)
    t.press("j")  # a step of the reader's own is a new place
    assert t.page()[0] != first


@pytest.mark.rule
def test_a_narrow_window_shows_the_column_with_the_focus(sea, open_):
    t = open_(sea, cols=50)
    assert [t.title(n).split()[0] for n in range(len(t.columns()))] == ["bases", "sea"]
    t.press("l")
    assert len(t.columns()) == 1 and t.title(0).startswith("sea")
    t.press("l")
    assert len(t.columns()) == 1 and t.title(0).startswith("sea/water/tide.md")


@pytest.mark.rule
@pytest.mark.parametrize("how", [signal.SIGTERM, signal.SIGHUP, signal.SIGINT, "q", "\x03"])
def test_the_terminal_is_given_back(sea, open_, how):
    t = open_(sea, "open", "sea/long")
    assert not any(t.restored().values())
    if isinstance(how, str):
        t.send(how)
        assert t.end() == 0
    else:
        t.press("/", "m")
        os.kill(t.p.pid, how)
        assert t.end() == -how  # as a program ends that does not catch it
    assert all(t.restored().values()), t.restored()
    for mode in (b"1004", b"2004"):  # reports of the focus, marks round a paste
        assert t.raw.rfind(b"\x1b[?" + mode + b"l") > t.raw.rfind(b"\x1b[?" + mode + b"h") > -1
    assert t.raw.rfind(b"\x1b[?2026h") < t.raw.rfind(b"\x1b[?1049l")


@pytest.mark.rule
def test_it_starts_where_it_ended(sea, open_):
    t = open_(sea, "open", "sea/long")
    t.press("\x04", "\x04")
    shown = t.page()
    t.send("q")
    assert t.end() == 0
    t = open_(sea)
    assert t.page() == shown
    t.press("g", "g")
    os.kill(t.p.pid, signal.SIGKILL)
    t.end()
    (sea.folder / "sea/long.md").unlink()  # the page is gone, and that is no error
    t = open_(sea)
    assert t.title(1).startswith("sea")


ODD = {
    "empty.md": "", "front.md": "---\ntitle: Only front\nupdated: 2026-01-01\n---\n", "cr.md": "# A\r\n\r\nb [x](empty.md)\r\n",
    "utf16.md": "# Wide\n\nmoon".encode("utf-16"), "bytes.md": b"# Bytes \xff\xfe\x80\n\n\x00\x01 moon\n", "tab\there.md": "# T\ta\x1b[31mb\n",
    "deep.md": "> - 1. > a [l](cr.md)\n>   - b\n>     ~~~\n>     moon   \n>\n>     x\n>     ~~~\n\n- \n- [ ]\n- # h\n\n1. a\n\n   b\n\n   | a |\n   |---|\n   | moon |\n",
    "table.md": "|" + "a moon|" * 30 + "\n|" + "-|" * 30 + "\n|" + "wide words 日本|" * 30 + "\n\n|a|b|\n|-|-|\n|x|\n||\n",
    "long.md": "x" * 5000 + " moon\n\n" + "日本" * 2000 + "\n\n[](cr.md)[^1] <b>x</b><br>y\n\n[^1]: note\n\n<div>\nmoon\n</div>\n", "a/b/c/d/e.md": "[up](../../../../cr.md#a) ![p](p.png)",
}


@pytest.mark.rule
@pytest.mark.parametrize("seed", range(4))
def test_any_keys_on_odd_pages_in_any_window(sea, open_, seed):
    sea("add", sea.base("odd", ODD, rules='index = "cr.md"\ncomplete = "listed"\n'))
    t, dice = open_(sea), random.Random(seed)
    keys = [*"jjjjkkhlllGggnnnNbc/?rmoxe", *"/moon", "\r", "\r", "\r", "\x1b", "\x1b", "\t", "\x1b[Z", "\x0f", "\x0f", "\x04", "\x15", "\x1b[A", "\x1b[B", "\x7f", FOCUS, '"', " "]
    done = []
    for _ in range(400):
        if dice.random() < 0.05:
            size = dice.choice([(130, 30), (130, 30), (70, 20), (40, 9), (12, 5), (1, 1), (4, 3), (300, 60)])
            same = size == (t.screen.columns, t.screen.lines)
            done.append(size)
            n = t.resize(*size)
            t.wait(lambda: same or t.frames() > n, f"a frame after {done[-20:]}")  # the kernel tells nobody of the same size
        done.append(dice.choice(keys))
        n = t.frames()
        t.send(done[-1])
        t.wait(lambda: t.frames() > n, f"a frame after {done[-20:]}")
    t.resize(131, 30)
    t.wait(lambda: len(t.columns()) == 3)
    t.press("\x1b", "\x1b")
    assert len(t.columns()) == 3


# Moving and reading.

@pytest.mark.rule
def test_moving_fills_the_next_column(sea, open_):
    t = open_(sea)
    names = [re.sub(r"[│├╰ ]*(.*?) +\d+$", r"\1", r) for r in t.rows(0) if r]
    assert names == ["sea", "water", "deep", "archive"]
    assert [r.split("  ")[0] for r in t.rows(1) if r] == ["Tide", "Sea", "Long", "Moon", "Wave"]  # the dated one, then by path
    assert t.page()[0].startswith("High and low")
    t.press("h", "j")
    assert t.chosen(1).startswith("Tide") and len([r for r in t.rows(1) if r]) == 2
    t.press("G")
    assert [r for r in t.rows(1) if r] == ["Old wreck"] and "It sank." in t.page()
    t.press("g", "g", "l", "j")
    assert t.chosen(1) == "Sea" and t.page()[0] == "Sea" and " Sea " in t.status
    t.press("G")
    assert t.chosen(1) == "Wave"
    t.press("l", "l", "l")
    assert t.title(-1).startswith("sea/water/deep/wave.md")
    t.press("\t", "j", "\x1b[Z", "\x1b[Z", "k")  # round to the first column, down, back over the page to the list, up
    assert t.chosen(0).split()[1] == "water"


@pytest.mark.rule
def test_a_page_is_drawn_to_be_read(kb, open_):
    text = """---
title: The real title
updated: 2026-12-23T08:09:10.000Z
secret: hidden
---
## Head *two*

- one item that is long enough to be wrapped in a column that is as narrow as this one, and so it needs a second row
  1. deeper
- [x] done

| Name | Text |
|---|--:|
| 日本 | a |
| 👨‍👩‍👧 | [bb](x.md) |
| plain | **ccc** |

> quoted

~~~sh
code  stays	as it is
~~~

Escape \x1b[31mred\x1b[0m &lt; and `ticks`.
"""
    kb("add", kb.base("a", {"x.md": text}, rules=""))
    t = open_(kb, "open", "a/x", cols=80)
    page = t.page()
    assert page[0] == "Head two" and "secret" not in t.text() and "The real title" in t.status and "2026-12-23 08:09" in t.status
    assert page[2].startswith("• one item") and page[3].startswith("  ") and page[3].strip()
    assert any(r == "  1. deeper" for r in page) and "✓ done" in page
    left, _ = t.columns()[-1]
    head = next(y for y in range(30) if "Name" in t.screen.display[y])
    bar = next(x for x in range(left + 1, 80) if t.screen.buffer[head][x].data == "│")
    assert [t.screen.buffer[head + n][bar].data for n in range(5)] == list("│┼│││")
    ends = [max(x for x in range(left + 2, 78) if t.screen.buffer[head + n][x].data.strip()) for n in (0, 2, 3, 4)]
    assert len(set(ends)) == 1  # the second column stands at its right edge
    assert "▎ quoted" in page and " code  stays    as it is" in page
    assert "Escape ␛[31mred␛[0m < and ticks." in page and b"\x1b[31mred" not in t.raw


@pytest.mark.rule
def test_links_and_the_way_back(sea, open_):
    t = open_(sea, "open", "sea/index")
    t.press("n")
    assert "link 1 of 5" in t.status and "water/tide.md" in t.status
    t.press("n")
    before = t.text()
    t.press("\r")
    assert t.page()[0] == "Moon" and t.chosen(1) == "Moon"
    t.press("\x0f")
    assert t.text() == before
    t.press("n")
    assert "there is no page gone.md" in t.status
    t.press("\r")
    assert "gone.md" in t.status and t.page()[0] == "Sea"
    t.press("n", "\r")
    assert "https://example.com/x" in t.status and t.page()[0] == "Sea"
    t.press("n", "\r")
    assert t.title(-1).startswith("sea/long.md") and "The end" in t.page()
    t.press("\x0f", "N", "N", "N", "N", "\r")
    assert t.page()[0].startswith("High")
    t.press("n", "\r", "n", "\r")
    assert t.page()[0] == "Sea"
    t.press("\x0f", "\x0f", "\x0f")
    assert "link 1 of 5" in t.status
    t.press("\x0f")
    assert "where you began" in t.status


@pytest.mark.rule
def test_search_while_typing(sea, open_):
    t = open_(sea)
    t.press("l", "j")
    before = t.text()
    t.press("/", *"moon")
    assert "/ moon" in t.status and t.title(1).startswith("search sea")
    assert [r for r in t.rows(1) if r] == ["Moon", "Sea", "Tide"]  # the one with the word in its name comes first
    assert t.page()[0] == "Moon"
    t.press("\x1b[B")
    assert t.chosen(1) == "Sea" and t.page()[0] == "Sea"
    t.press("\x1b")
    assert t.text() == before
    t.press("/", *"MOON sea", "\x0e", "\r")
    assert "match 1 of" in t.status and t.title(1).startswith("sea")
    count = int(re.search(r"match 1 of (\d+)", t.status)[1])
    assert count == 5  # Moon, moon, sea, sea, moon
    t.press("n", "n", "n", "n")
    assert "match 5 of 5" in t.status and "The second moon." in t.page()
    t.press("n", "N", "N")
    assert "match 4 of 5" in t.status
    t.press("\x1b", "n")
    assert "link 1 of 1" in t.status
    t.press("\x0f")
    assert t.text() == before
    t.press("/", *"nosuchword", "\r")
    assert "nothing to open" in t.status
    t.press("\x7f" * 1, "\x03")
    assert t.text() == before


@pytest.mark.rule
def test_a_paste_is_one_text_and_never_keys(sea, open_):
    t = open_(sea)
    before = t.text()
    t.press("\x1b[200~qqq\nq\x1b[201~")
    assert t.text() == before
    t.press("/", "\x1b[200~second\nmoon\x1b[201~")
    assert "/ second moon" in t.status and [r for r in t.rows(1) if r] == ["Moon"]


@pytest.mark.live
def test_a_search_of_the_real_wiki_finds_what_ripgrep_finds(kb, open_):
    need(shutil.which("rg") and WIKI.is_dir(), "ripgrep or the wiki")
    kb("add", WIKI, "--accept", "--name", "wiki")
    t = open_(kb)
    pages = {p["path"] for p in kb.json("pages", "wiki")}
    for word in ("harness", "Überblick", "tokens per"):
        files = subprocess.run(["rg", "-liF", "--hidden", "--no-ignore", word, WIKI], capture_output=True, text=True).stdout.split("\n")
        found = {os.path.relpath(f, WIKI) for f in files if f} & pages
        named = {p for p in pages if word.lower() in os.path.basename(p).lower()}
        t.press("/", f'"', *word, '"')
        assert int(t.title(1).split()[-1]) == len(found | named), word
        t.press("\x1b")


@pytest.mark.rule
def test_backlinks_and_findings(sea, open_):
    t = open_(sea, "open", "sea/moon")
    before = t.text()
    t.press("b")
    assert [r.split("  ")[0] for r in t.rows(1) if r] == ["Sea", "Tide"] and t.page()[0] == "Sea"
    t.press("\x1b")
    assert t.text() == before
    t.press("b", "j", "\r")
    assert t.page()[0].startswith("High") and "link 1 of 1" in t.status
    t.press("\x0f")
    assert t.text() == before
    t.press("c")
    assert t.rows(1)[0].startswith("✕ index.md:4") and "the link gone.md leads nowhere" in t.status
    assert len([r for r in t.rows(1) if r]) == len(sea.json("check", code=1))
    t.press("\r")
    assert t.page()[0] == "Sea" and "gone.md" in t.status
    t.press("\x0f")
    assert t.text() == before
    (sea.folder / "sea/index.md").write_text("# Sea\n")
    t.press("r", "h", "g", "g", "c")
    assert "leads nowhere" not in t.text()


@pytest.mark.rule
def test_all_bases_in_one_search(sea, open_):
    sea("add", sea.base("sky", {"star.md": "# Star\n\nNo moon here.\n"}, rules=""))
    t = open_(sea)
    t.press("/", *'"no moon"')
    assert not any(t.rows(1))
    t.press("\t")
    assert t.rows(1)[0].startswith("Star") and t.title(1).startswith("search all bases")
    t.press("\r")
    assert t.chosen(0).startswith("sky") and t.title(-1).startswith("sky/star.md")
    t.press("\x0f")
    assert t.chosen(0).startswith("sea")


@pytest.mark.rule
def test_a_base_that_cannot_be_read_and_none_at_all(kb, open_):
    t = open_(kb)
    assert "kb add PATH" in t.text()
    t.press("j", "l", "j", "b", "c", "n", "\r", "v", "/", "x", "\r", "\x1b", "r", "?", "x")
    kb("add", kb.base("a", {"x.md": "# X\n"}, rules=""))
    kb("add", kb.base("b", {"y.md": "# Y\n"}, rules=""))
    t.press("r")
    assert "X" in t.rows(1)
    shutil.rmtree(kb.folder / "a")
    t.press(FOCUS, "h", "h", "g", "g")
    assert t.rows(0)[0].startswith("✕ a") and "is gone" in " ".join(t.page())
    t.press("j")
    assert t.rows(1)[0] == "Y" and t.page()[0] == "Y"


@pytest.mark.rule
def test_ph_view_and_the_keys(sea, open_):
    t = open_(sea, "open", "sea/moon")
    t.press("v")
    assert "needs a pane of ph" in t.status
    # A stand-in: the real one draws over what the owner is looking at.
    fake, asked = sea.folder / "bin/ph", sea.folder / "asked"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "$@" > {asked}\n')
    fake.chmod(0o755)
    t = open_(sea, "open", "sea/moon", PH_PANE="p1", PATH=f"{fake.parent}:{sea.env['PATH']}")
    t.press("v")
    assert asked.read_text().strip() == f"view {(sea.folder / 'sea/moon.md').resolve()}"
    t.press("\x1b")
    before = t.text()
    t.press("?")
    assert all(f" {key} " in t.text() for key in ("gg G", "^o", "Enter", "keys"))
    t.press("q")  # closes the list of keys, and not the browser
    assert t.text() == before


@pytest.mark.rule
def test_a_wrong_call_never_takes_the_screen(sea):
    t = Browser(sea, "open", "sea/nope")
    assert t.end() == 2 and b"\x1b[?1049h" not in t.raw and b"no page sea/nope" in t.raw
    t.close()
    r = sea("open", "sea/moon", code=2)
    assert r.out == "" and "terminal" in r.err
    assert sea("open", "sea/moon", "--json", code=2).out == ""
    assert "kb open" in sea(code=2).out


# The look: the numbers are those of phactory's docs/look.md, as the rules file has them.

def colours(t, xs, y):
    return {t.screen.buffer[y][x].fg for x in xs}


@pytest.mark.rule
def test_the_exact_colours(sea, open_):
    t = open_(sea, "open", "sea/moon", PH_PANE="p1")
    (a, b), _, (e, f) = t.columns()
    last = t.screen.lines - 1
    assert colours(t, (e, f), 5) == {NEON} and colours(t, (a, b), 5) == {"544078"}
    assert colours(t, range(e + 2, e + 6), 1) == {NEON}
    assert {(t.screen.buffer[last][x].fg, t.screen.buffer[last][x].bg) for x in range(0, 6)} == {(NEON, DEEP)}
    assert t.chosen(1) == "Moon" and t.screen.buffer[20][2].bg == "default"
    t.press("h")
    assert colours(t, (e, f), 5) == {"544078"}
    t = open_(sea)
    (a, _), *_ = t.columns()
    ph = open_(sea, PH_PANE="")  # set but empty is not set
    for t in (t, ph):
        assert t.screen.buffer[20][2].bg == "10081c" and not re.search(rb"184;44;255|55;13;77", t.raw)
        assert t.screen.buffer[0][0].fg == "a870ff" and t.screen.buffer[0][1].fg == "9f73ff"  # one turn in 56 cells
    t = open_(sea, "open", "sea/index", NO_COLOR="1")
    t.press("n")
    assert not re.search(rb"\x1b\[[0-9;]*[34]8[;:]", t.raw)
    left, _ = t.columns()[1]
    assert [t.screen.buffer[y][left + 3].reverse for y in range(1, 4)] == [False, True, False]


@pytest.mark.rule
def test_in_ph_no_letter_turns_its_colour_itself(sea, open_):
    t = open_(sea, "open", "sea/index", PH_PANE="p1")
    left, _ = t.columns()[-1]
    y = next(y for y in range(30) if "Tide, Moon" in t.screen.display[y])
    link, heading = t.screen.buffer[y][left + 4], t.screen.buffer[1][left + 2]
    assert "Tide".find(link.data) >= 0 and (link.fg, link.underscore) == (NEON, True)
    assert (heading.data, heading.fg, heading.underscore) == ("S", NEON, False)
    t.press("n", "b", "\x1b", "c", "j", "\x1b", "/", *"moon", "\r", "n", "?")
    assert not re.search(rb"168;112;255|0;176;255|255;94;135", t.raw)
    assert b"168;112;255" in open_(sea, "open", "sea/index").raw


@pytest.mark.rule
def test_no_row_is_wasted_and_a_long_title_is_whole_on_the_last(kb, open_):
    title = "A title that is much too long for the narrow column in the middle of the window"
    kb("add", kb.base("a", {f"{n:02}.md": f"# {title} {n}\n\nx\n" for n in range(40)}, rules=""))
    t = open_(kb)
    t.press("l")
    assert "…" in t.rows(1)[0] and f"{title} 0" in t.status and all(t.rows(1)) and t.page()[0]


@pytest.mark.rule
def test_one_frame_for_each_event(sea, open_):
    t = open_(sea)
    n = t.frames()
    events = ["j", "k", "x", "\x1b[O", FOCUS, "/", "m", "\x1b", "?", "?", "g", "\x1b[200~p\x1b[201~", "r"]
    t.press(*events)
    while t.pump(0.5):
        pass
    assert t.frames() == n + len(events)


def grounds(t, n):
    left, _ = t.columns()[n]
    return [t.screen.buffer[y][left + 3].bg for y in range(1, t.screen.lines - 2)]


@pytest.mark.rule
def test_the_chosen_row_glides_and_no_key_waits(kb, open_):
    kb("add", kb.base("a", {f"{n:02}.md": f"# Page {n}\n\nx\n" for n in range(20)}, rules=""))
    t = open_(kb, KB_MOTION="on")
    t.press("l")
    while t.pump(0.4):
        pass
    seen = []
    t.send("jjjjjjjjjj")
    t.wait(lambda: " Page 10 " in t.status)
    assert grounds(t, 1)[10] != CHOSEN  # the state is told before the ground has arrived
    began = time.monotonic()
    while grounds(t, 1)[10] != CHOSEN or len({*grounds(t, 1)}) != 2:
        t.pump(1)
        seen.append(tuple(grounds(t, 1)))
        assert time.monotonic() - began < 20
    assert len(set(seen)) > 2  # it was between two rows on its way
    assert grounds(t, 1) == [CHOSEN if n == 10 else "10081c" for n in range(27)]


class Usage(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in ("user", "system", "idle_wakes", "wakes", "a", "b", "c", "d", "e", "f")]


@pytest.mark.live
def test_at_rest_nothing_wakes_it(sea, open_):
    """The kernel counts the wake-ups."""
    need(sys.platform == "darwin", "proc_pid_rusage")
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")

    def usage():
        u = Usage()
        assert lib.proc_pid_rusage(t.p.pid, 0, ctypes.byref(u)) == 0
        return u.idle_wakes + u.wakes

    t = open_(sea, KB_MOTION="on")
    t.press("l", "j", "j")
    while t.pump(1):
        pass
    before, sent = usage(), len(t.raw)
    assert before > 0  # it counts
    assert not t.pump(5)
    assert (usage(), len(t.raw)) == (before, sent)

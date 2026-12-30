"""The look of printed output: the exact colours on a terminal, and not one code anywhere else."""
import fcntl
import os
import pty
import re
import struct
import subprocess
import termios
import unicodedata

import pytest
from conftest import KB

pytestmark = pytest.mark.rule  # the owner's colours, as the rules file lists them
NEON, DEEP = (184, 44, 255), (55, 13, 77)
TURN = [(168, 112, 255), (0, 176, 255), (255, 94, 135)]
AMBER, GREEN, RED = (251, 183, 41), (41, 201, 121), (255, 92, 92)
CODE = re.compile(r"\x1b\[([0-9;]*)m")
CALLS = [["bases"], ["pages"], ["show", "sea/index"], ["find", "tide", "moon"], ["check"], ["add", "."], ["help"], ["help", "add"], ["skill"]]


def screen(kb, *args, cols=80, env=None, at=None, errors=False):
    """What the program sends to a terminal of this width, line by line."""
    main, side = pty.openpty()
    fcntl.ioctl(side, termios.TIOCSWINSZ, struct.pack("HHHH", 24, cols, 0, 0))
    out, err = (subprocess.PIPE, side) if errors else (side, subprocess.PIPE)
    p = subprocess.Popen([KB, *map(str, args)], stdin=side, stdout=out, stderr=err, env={**kb.env, **(env or {})}, cwd=at or kb.folder)
    os.close(side)
    raw = b""
    while True:
        try:
            more = os.read(main, 65536)
        except OSError:
            break
        if not more:
            break
        raw += more
    os.close(main)
    other = p.stdout if errors else p.stderr
    assert other.read() == b"" and p.wait(60) in ((2, 3) if errors else (0, 1))
    other.close()
    return raw.decode().replace("\r\n", "\n").removesuffix("\n").split("\n")


def cells(line):
    """Each character with its place, its colour and its ground."""
    out, fg, bg, x, at = [], None, None, 0, 0
    while at < len(line):
        if code := CODE.match(line, at):
            n = [int(v or 0) for v in code[1].split(";")]
            while n:
                if n[0] == 0:
                    fg, bg, n = None, None, n[1:]
                else:
                    assert n[0] in (38, 48) and n[1] == 2, f"not a 24-bit colour: {code[0]!r}"
                    fg, bg, n = (tuple(n[2:5]), bg, n[5:]) if n[0] == 38 else (fg, tuple(n[2:5]), n[5:])
            at = code.end()
            continue
        assert line[at] != "\x1b", repr(line)
        out.append((line[at], x, fg, bg))
        x += 0 if unicodedata.combining(line[at]) else 2 if unicodedata.east_asian_width(line[at]) in "WF" else 1
        at += 1
    assert (fg, bg) == (None, None), f"no reset at the end of {line!r}"
    return out, x


def turned(x, y):
    at = (x + y) % 56 / 56 * 3
    a, b = TURN[int(at)], TURN[(int(at) + 1) % 3]
    return tuple(p + (q - p) * (at % 1) for p, q in zip(a, b, strict=True))


@pytest.fixture
def sea(kb):
    files = {"index.md": "# The sea\n\n- [Tides](tides.md)\n- [Gone](gone.md) with a rather long line behind it that says nothing at all, only to be long\n",
             "tides.md": "# Tides, and what the moon has to do with them, told at some length for a narrow window\n\nThe tide follows the MOON.\n",
             "日本語/海.md": "# 海と潮の満ち引きについて、とても長い題名をつけたページ、さらに長く長く続く\n\ntide moon\n", "lone.md": "# Lone\n"}
    kb("add", kb.base("sea", files, rules='index = "index.md"\ncomplete = "listed"\n'))
    kb("add", kb.base("calm", {"a.md": "# Calm\n"}, rules=""))
    kb.base("new", {"README.md": "[a](a.md)", "a.md": ""})
    return kb


@pytest.mark.parametrize("call", CALLS, ids=" ".join)
def test_without_a_terminal_or_with_no_color_there_is_no_code(sea, call):
    at = sea.folder / "new"
    for env in ({}, {"PH_PANE": "1"}):
        for more in ([], ["--json"]):
            assert "\x1b" not in sea(*call, *more, at=at, env=env, code=None).out
        assert "\x1b" not in "".join(screen(sea, *call, "--json", at=at, env=env))
        assert "\x1b" not in "".join(screen(sea, *call, at=at, env={**env, "NO_COLOR": "1"}))
    assert "\x1b" in "".join(screen(sea, *call, at=at, env={"NO_COLOR": ""}))


@pytest.mark.parametrize("call", CALLS, ids=" ".join)
def test_in_ph_what_glows_is_the_two_neon_colours(sea, call):
    lines = [cells(line)[0] for line in screen(sea, *call, at=sea.folder / "new", env={"PH_PANE": "1"})]
    seen = {c[2] for line in lines for c in line} | {c[3] for line in lines for c in line}
    assert NEON in seen and not seen & set(TURN)
    if call != ["skill"]:
        first = lines[0]
        assert {c[3] for c in first} == {DEEP} and NEON in {c[2] for c in first}


@pytest.mark.parametrize("call", CALLS, ids=" ".join)
@pytest.mark.parametrize("env", [{}, {"PH_PANE": ""}], ids=["unset", "empty"])
def test_elsewhere_what_glows_turns_by_its_place(sea, call, env):
    lines, row = [], 0
    for line, width in map(cells, screen(sea, *call, cols=200, at=sea.folder / "new", env=env)):
        lines.append((row, line))
        row += max(1, -(-width // 200))  # the text of a page is not cut, so the terminal breaks a long line itself
    colours = {c[2] for _, line in lines for c in line} | {c[3] for _, line in lines for c in line}
    assert not colours & {NEON, DEEP}
    glows = [(x, y, fg) for y, line in lines for char, x, fg, _ in line
             if fg and char != " " and all(abs(a - b) <= 1 for a, b in zip(fg, turned(x, y), strict=True))]
    assert len(glows) > 5
    others = {fg for y, line in lines for char, x, fg, _ in line
              if fg and char != " " and not all(abs(a - b) <= 1 for a, b in zip(fg, turned(x, y), strict=True))}
    assert len(others - {AMBER, GREEN, RED}) <= 2, others  # the text on the title line and the secondary text


def test_the_turn_begins_in_the_exact_purple_on_the_first_letter(sea):
    for call in (["bases"], ["pages"], ["check"], ["find", "tide"], ["help"], ["show", "sea/index"]):
        char, x, fg, _ = cells(screen(sea, *call)[0])[0][0]
        assert (x, fg) == (0, TURN[0]) and char != " ", call


def test_states_have_their_colour_and_their_mark_and_nothing_else_has(sea):
    lines = [cells(line)[0] for line in screen(sea, "check", at=sea.folder)]
    marks = {(char, fg) for line in lines for char, _, fg, _ in line if char in "✕▲●"}
    assert marks == {("✕", RED), ("▲", AMBER), ("●", GREEN)}
    for call in (["pages"], ["bases"], ["show", "sea/index"], ["find", "tide"]):
        used = {c[2] for line in screen(sea, *call) for c in cells(line)[0]}
        assert not used & {RED, AMBER, GREEN}, call
    (sea.folder / "calm/kb.toml").unlink()
    r = subprocess.run([KB, "bases"], env=sea.env, capture_output=True)
    assert b"kb.toml is gone" in r.stderr


def test_an_error_message_is_marked_in_red_on_a_terminal_only(sea):
    for env in ({}, {"PH_PANE": "1"}):
        first = cells(screen(sea, "show", "sea/nowhere", env=env, errors=True)[0])[0]
        assert "".join(c[0] for c in first).startswith("kb: ") and {c[2] for c in first[:3]} == {RED}
    assert "\x1b" not in "".join(screen(sea, "show", "sea/nowhere", env={"NO_COLOR": "1"}, errors=True))
    assert "\x1b" not in sea("show", "sea/nowhere", code=2, env={"PH_PANE": "1"}).err


def test_findings_stand_under_their_page(sea):
    text = ["".join(c[0] for c in cells(line)[0]) for line in screen(sea, "check")]
    page = text.index("index.md")
    assert "gone.md" in text[page + 1] and text[page + 1].split()[:2] == ["✕", "4"]
    assert text.count("lone.md") == 1 and len([t for t in text[text.index("lone.md") + 1:] if t.startswith(" ")]) >= 2
    assert "not whether a claim is true" in text[-1]


@pytest.mark.parametrize("cols", [40, 80, 200])
def test_columns_line_up_and_fit_the_window(sea, cols):
    for call in (["bases"], ["pages"], ["check"], ["find", "tide", "moon"], ["help"], ["help", "add"]):
        for env in ({}, {"NO_COLOR": "1"}):
            rows = [cells(line) for line in screen(sea, *call, cols=cols, env=env)]
            assert all(width <= cols for _, width in rows), (call, cols)
    rows = ["".join(c[0] for c in line) for line, _ in [cells(line) for line in screen(sea, "pages", cols=cols, env={"NO_COLOR": "1"})]]
    starts = set()
    for row in rows[1:]:
        at = re.search(r"\S  +(?=\S)", row)
        starts.add(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in row[:at.end()]))
    assert len(starts) == 1
    if cols == 40:
        assert any("…" in row for row in rows)


def test_a_list_has_no_blank_row_above_or_below(sea):
    for call in CALLS:
        text = ["".join(c[0] for c in cells(line)[0]).strip() for line in screen(sea, *call, at=sea.folder / "new")]
        assert text[0] and text[-1], call


def test_a_reader_that_stops_early(sea):
    sea("add", sea.base("many", {f"{i:04}.md": f"# Page {i}\n\ntide\n" for i in range(3000)}, git=False, rules=""))
    for call in (["pages"], ["pages", "--json"], ["find", "tide"]):
        with subprocess.Popen([KB, *call], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=sea.env) as p:
            assert p.stdout.readline()
            p.stdout.close()
            assert p.stderr.read() == b"" and p.wait(60) == 0

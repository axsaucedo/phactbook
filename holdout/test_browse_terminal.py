"""The browser and what is around it: the terminal it borrows, ph, the colours, what moves, and rest."""
import colorsys, re, time

import pytest

from browse import CTRL_C, CTRL_D, DEEP, ESC, NEON, SELECT, TURN, Shore, program
from term import wakes

SIXTEEN = re.compile(rb"\x1b\[(?:[\d;]*;)?(?:3[0-7]|4[0-7]|9[0-7]|10[0-7]|[34]8;5;\d+)m")


def rgb(colour):
    return tuple(int(colour[n:n + 2], 16) for n in (0, 2, 4))


def many(box):
    """25 pages, all in view."""
    box.add(box.base("sea", {f"p{n:02}.md": f"# Page {n:02}\n\nBody of {n:02}.\n" for n in range(25)}))


@pytest.mark.live
@pytest.mark.parametrize("key", ["q", CTRL_C], ids=["q", "ctrl-c"])
def test_the_terminal_afterwards(box, sit, key):
    """The terminal itself is asked for its line mode. The last screen of the shell is there again."""
    Shore(box)
    t = sit("open", "sea/tides")
    assert t.restored(), "the check itself: while it runs the terminal is not as before"
    t.press(CTRL_D, "/", "t", ESC)
    t.send(key)
    assert t.end() in ((0,) if key == "q" else (0, 130)) and t.restored() == []


@pytest.mark.rule
def test_a_page_that_is_not_there(box, sit):
    """kb open with a wrong name says so on the shell's screen, and never takes the terminal."""
    Shore(box)
    assert box.run("open", "sea/nowhere").returncode == 2
    raw = box.tty("open", "sea/nowhere")
    assert b"nowhere" in raw and b"\x1b[?1049h" not in raw


@pytest.mark.rule
def test_the_list_of_keys(box, sit):
    Shore(box)
    t = sit("open", "sea/tides")
    t.press(CTRL_D)
    here = t.view()
    t.press("?")
    said = t.text().lower()
    assert not [w for w in ("search", "backlink", "finding", "edit", "thought", "ph view", "quit", "ctrl-o", "ctrl-d") if w not in said.replace("^", "ctrl-")]
    t.press(ESC)
    assert t.view() == here


@pytest.mark.rule
def test_ph_view(box, sit):
    """Never the real ph, since it takes the owner's focus: a stand-in writes down how it was called."""
    shore, asked = Shore(box), box.root / "asked"
    ph = program(box.root / "bin/ph", f'printf "%s\\n" "$@" >> "{asked}"\necho "no such luck" >&2\nexit "$(cat "{box.root}/code")"')
    path = f"{ph.parent}:{box.env['PATH']}"
    (box.root / "code").write_text("0")
    t = sit("open", "sea/tides", PATH=path)
    here = t.view()
    t.press("v")
    assert not asked.exists() and "ph" in t.last_row(), "not in ph: it says so and starts nothing"
    t = sit("open", "sea/tides", PATH=path, PH_PANE="p1")
    t.press("v")
    t.until(asked.exists, "the call")
    t.quiet()
    assert asked.read_text().split("\n")[:-1] == ["view", str(shore.at / "tides.md")], "the popup, and never a tab"
    assert t.view() == here
    (box.root / "code").write_text("1")
    t.press("v")
    t.see("no such luck")
    t = sit("open", "sea/tides", PH_PANE="p1")  # No ph on the PATH.
    t.press("v", "j")
    assert t.p.poll() is None and t.view()


def everything(t):
    """The colours of what a person comes across: columns, a page, a chosen link, findings, search, a question, the keys."""
    seen = set()
    for keys in ([], ["l"], ["l"], ["c"], [ESC, "/", "r"], [ESC, "a"], [ESC, "?"], [ESC]):
        t.press(*keys)
        seen |= {(c.fg, c.bg, c.data) for _, _, c in t.cells()}
        rows = t.screen.display
        assert rows[0].strip() and rows[-1].strip(), "no blank row at the top or at the bottom"
    assert not SIXTEEN.search(re.sub(rb"[34]8;2;\d+;\d+;\d+", b"", t.raw)), "24-bit colours only"
    return seen


@pytest.mark.rule
def test_the_neon_of_ph(box, sit):
    Shore(box)
    seen = everything(sit(PH_PANE="p1"))
    assert any(f == NEON and d.strip() for f, _, d in seen), "letters or lines glow"
    assert any(b == DEEP for _, b, _ in seen) and any(b == SELECT for _, b, _ in seen)
    assert not {f for f, _, _ in seen} & set(TURN.values()), "the shader turns the colour there, and not kb"


@pytest.mark.rule
def test_the_turning_colours_elsewhere(box, sit):
    Shore(box)
    t = sit(cols=200, rows=60)
    seen = everything(t)
    assert b"184;44;255" not in t.raw and b"55;13;77" not in t.raw, "the two colours are a signal for ph and nothing else"
    letters = [rgb(f) for f, _, d in seen if d.strip() and f != "default"]
    for name, want in TURN.items():
        assert min(sum(abs(a - b) for a, b in zip(c, rgb(want))) for c in letters) < 40, f"nothing on the screen is {name}"
    grounds = {b for _, b, _ in seen}
    assert SELECT in grounds and "default" not in grounds, "every cell has a ground"
    assert max(max(rgb(b)) for b in grounds) < 130, "all grounds are dark"
    most = max(grounds, key=[c.bg for _, _, c in t.cells()].count)
    hue, _, value = colorsys.rgb_to_hsv(*(v / 255 for v in rgb(most)))
    assert 0.6 < hue < 0.9 and value < 0.25, f"very dark purple, and not {most}"


@pytest.mark.spec
def test_no_color(box, sit):
    """no-color.org. What is chosen has to be seen without colour too."""
    many(box)
    t = sit(NO_COLOR="1", PH_PANE="p1")
    t.press("l", "h", "h", "l")
    before = [(c.data, c.reverse, c.bold, c.underscore) for _, _, c in t.cells()]
    t.press("j")
    after = [(c.data, c.reverse, c.bold, c.underscore) for _, _, c in t.cells()]
    assert not re.search(rb"\x1b\[(?:[\d;]*;)?[34]8;", t.raw) and not SIXTEEN.search(t.raw)
    assert sum(a != b for a, b in zip(before, after)) > 10, "the chosen row shows"


@pytest.mark.rule
def test_ten_keys_at_once(box, sit):
    """The state changes first. All ten are taken while the row still moves, and it comes to rest where it would without motion."""
    many(box)
    calm = sit(cols=130, rows=40)
    t = sit(cols=130, rows=40, motion=True)
    for x in (calm, t):
        x.go("sea", "Page 00")
        x.press("h")
    calm.press(*"j" * 10)
    ahead, waited = [], []
    for _ in range(3):
        began = time.monotonic()
        t.send("jjjjjjjjjj")
        t.see("Body of 10.")
        told = time.monotonic()
        waited.append(told - began)
        moving = not any("Page 10" in row for row in t.chosen())
        t.quiet()
        ahead.append((moving, t.last - told))
        assert any("Page 10" in row for row in t.chosen())
        assert [(c.data, c.fg, c.bg) for _, _, c in t.cells()] == [(c.data, c.fg, c.bg) for _, _, c in calm.cells()], "the same picture in the end"
        t.press("g", "g")
        t.see("Body of 00.")
    assert min(waited) < 0.2, ("all ten are taken within the time of one movement", waited)
    assert max(ahead)[0] and max(a for _, a in ahead) > 0.05, ("the page is there before the row is", ahead)


@pytest.mark.rule
def test_a_movement_takes_200_ms(box, sit):
    """From row 0 to row 24 and back. The machine can only make it later, so the best of several counts."""
    many(box)
    t = sit(cols=130, rows=40, motion=True)
    t.go("sea", "Page 00")
    t.press("h")
    x = t.where("Page 24")[0][0]
    top, bottom = (next(y for a, y in t.where(f"Page {n}") if a == x) for n in ("00", "24"))
    want = rgb(SELECT)
    ground = t.screen.buffer[bottom][x].bg
    zero = (0, 0, 0) if ground == "default" else rgb(ground)

    def place():
        """Where the chosen ground lies now, from 0 to 1 on the way down."""
        part = []
        for y in range(top, bottom + 1):
            bg = t.screen.buffer[y][x].bg
            now = zero if bg == "default" else rgb(bg)
            part.append(max(0, now[2] - zero[2]) / (want[2] - zero[2]))
        return sum(n * p for n, p in enumerate(part)) / sum(part) / (bottom - top) if sum(part) else None

    took, half = [], []
    for n in range(6):
        down = n % 2 == 0
        frames, began = t.frames(), time.monotonic()
        t.send("G" if down else "gg")
        way = []
        while time.monotonic() - max(began, t.last) < 0.4:
            if t.pump(0.02) and t.frames() > frames:
                at = place()
                if at is not None:
                    way.append((time.monotonic() - began, at if down else 1 - at))
        took.append(t.last - began)
        assert abs(way[-1][1] - 1) < 0.01, "it arrives"
        steps = [p for _, p in way]
        assert all(b >= a - 0.01 for a, b in zip(steps, steps[1:])), ("it never goes back", way)
        half += [p for s, p in way if 0.08 <= s <= 0.12]
    assert min(took) >= 0.15, ("it moves and does not jump", took)
    assert min(took) <= 0.35, ("200 ms and what a loaded machine adds", took)
    # At 100 ms the curve is at 94 per cent, and an even speed at 50.
    assert half and max(half) > 0.8, ("fast at first and then settling", half)


@pytest.mark.live
def test_at_rest_nothing_happens(box, sit):
    """The kernel counts the wake-ups. First a movement, then a quiet moment, then ten seconds."""
    Shore(box)
    t = sit("open", "sea/tides", motion=True, PH_PANE="p1")
    t.press("h", "j", "k", "l", CTRL_D)
    for left in (2, 1, 0):
        t.quiet(1)
        before, sent = wakes(t.p.pid), len(t.raw)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            t.pump(end - time.monotonic())
        woken, wrote = wakes(t.p.pid) - before, len(t.raw) - sent
        if (woken, wrote) == (0, 0):
            return
    raise AssertionError(f"{woken} wake-ups and {wrote} bytes in 5 seconds of rest, three times in a row")

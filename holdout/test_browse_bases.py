"""What a person sees when a base is empty, missing or not there at all, and in windows of any size."""
import shutil

import pytest

from browse import CTRL_D, CTRL_O, CTRL_U, ENTER, ESC, TAB, Shore
from refs import tree

# Every key of the browser but q, a and e, which are looked at elsewhere.
KEYS = ["j", "k", "h", "l", TAB, "G", "g", "g", "n", "N", ENTER, "b", ESC, "c", ESC, "v", "r", CTRL_O, CTRL_D, CTRL_U, "/", "x", ENTER, ESC, "?", ESC, "l", "e"]


def lives(t):
    """It takes every key, and then it ends as it should."""
    t.press(*KEYS)
    assert t.text().strip()
    t.press(ESC)
    t.send("q")
    assert t.end() == 0 and t.restored() == []


@pytest.mark.rule
def test_no_base_at_all(box, sit):
    """The first minute with the program."""
    t = sit()
    assert "kb add" in t.text(), "it says what to do"
    t.press("a")
    if "--notes" not in t.text():
        t.type("a thought")
        t.press(ENTER)
    assert "--notes" in t.text(), "a thought has no place yet, and it says how to make one"
    t.press(ESC)
    lives(t)


@pytest.mark.rule
def test_an_empty_base(box, sit):
    at = box.base("void", {})
    box.add(at)
    before = tree(at)
    t = sit()
    assert "void" in t.text()
    lives(t)
    assert tree(at) == before


@pytest.mark.rule
def test_a_base_whose_folder_is_gone(box, sit):
    """An unplugged disk or a folder that was moved. The others go on."""
    Shore(box)
    lost = box.base("lost", {"a.md": "# Lost\n"})
    box.add(lost)
    shutil.move(lost, box.root / "moved")
    t = sit()
    assert "lost" in t.text(), "it is named"
    t.go("sea", "Reefs")
    assert "Coral arrives slowly" in t.text()
    lives(t)
    # It goes away while the browser is open, and comes back.
    shutil.move(box.root / "moved", lost)
    t = sit()
    t.go("lost", "Lost")
    shutil.move(lost, box.root / "moved")
    t.press("r", *KEYS)
    shutil.move(box.root / "moved", lost)
    t.press("r")
    t.go("lost", "Lost")


@pytest.mark.rule
@pytest.mark.parametrize("cols, rows", [(40, 10), (200, 60)])
def test_a_small_and_a_large_window(box, sit, cols, rows):
    """A pane beside an agent, and the whole screen. The same walk works in both."""
    Shore(box)
    t = sit(cols=cols, rows=rows)
    t.go("sea", "Tides")
    assert t.view()[0] == "Tide 001" and len(t.view()) >= rows // 2 - 3, "most of the window shows the page"
    while not t.where("the reef"):
        t.press(CTRL_D)
    t.press("n")
    here = t.view()
    t.press(ENTER)
    assert "Coral arrives" in t.text()
    t.press(CTRL_O)
    assert t.view() == here
    t.search("steady")
    t.press(ENTER)
    assert "Steady they blow" in t.text()
    t.press("?")
    assert "quit" in t.text().lower() or rows == 10


@pytest.mark.rule
def test_a_resize_in_the_middle_of_a_page(box, sit):
    """A pane is split and closed again. What stood at the top is still in view, and back in the old size the picture is the same."""
    Shore(box)
    t = sit("open", "sea/tides")
    t.press(*[CTRL_D] * 3)
    here, picture = t.view(), t.text()
    for cols, rows in ((60, 36), (200, 50), (40, 10), (5, 2), (1, 1), (130, 36)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n, f"a frame of {cols} by {rows}")
        t.quiet()
        if cols >= 40:
            assert here[0] in t.view(), (cols, rows)
    assert t.text() == picture
    t.press("j")
    assert t.view() != here or t.text() != picture

"""Features 12 and 13 as a person uses them: whole walks from sitting down to standing up again."""
import re

import pytest

from browse import BACK, CTRL_D, CTRL_O, DOWN, ENTER, ESC, FILES, FOCUS_IN, FOCUS_OUT, NVIM, SHIFT_TAB, STEP, TAB, UP, Shore, notes, program, tides
from refs import tree
from sea import signed, solid

HAN = "\N{CJK UNIFIED IDEOGRAPH-6F22}"
BY_HAND = 'for f; do :; done; echo "By hand." >> "$f"'


@pytest.mark.rule
def test_a_morning_of_reading(box, sit):
    """Open, three columns, a long page, a link, and back to the same place, twice. And reading writes nothing."""
    shore = Shore(box)
    place = str(box.config.parent / "browser.json")  # ADR-003: on q it remembers the page and the line there, and only there.
    before = tree(shore.top, box.config.parent)
    t = sit()
    t.go("sea", "Tides")
    assert t.view()[0] == "Tide 001"
    t.press(CTRL_D)
    assert t.view() and "Tide 001" not in t.view(), "half a screen at a time"
    while not t.where("the reef"):
        t.press(CTRL_D)
    plain = t.style("the reef")
    t.press("n")
    here = t.view()
    assert "Tide 060" in here and t.style("the reef") != plain, "the chosen link is in view and looks chosen"
    for _ in range(2):  # Back at the page the same link is still chosen, so Enter follows it again.
        t.press(ENTER)
        assert "Coral arrives slowly" in t.text() and not t.view()
        t.press(CTRL_O)
        assert t.view() == here, "the same place"
    t.press("g", "g")
    assert t.view()[0] == "Tide 001"
    t.press("G")
    assert t.view()[-1] == "Tide 120"
    t.send("q")
    assert t.end() == 0 and t.restored() == []
    after = tree(shore.top, box.config.parent)
    after.pop(place, None)
    assert after == before, "reading changes no file but the remembered place"


@pytest.mark.rule
def test_the_same_with_the_other_keys(box, sit):
    """Tab and the arrows. Moving down the pages shows each at once."""
    Shore(box)
    t = sit()
    t.press("h", "h", TAB)
    t.choose("Reefs")
    assert "Coral arrives slowly" in t.text(), "a page shows as soon as it is chosen"
    at = t.chosen()
    t.press(UP)
    assert t.chosen() != at
    t.press(DOWN)
    assert t.chosen() == at
    t.choose("Tides")
    t.press(TAB, *[DOWN] * 6)
    assert t.view() and "Tide 001" not in t.view()
    t.press(SHIFT_TAB)
    t.choose("Reefs")
    assert "Coral arrives slowly" in t.text()


@pytest.mark.rule
def test_a_folder_shows_what_is_in_it(box, sit):
    Shore(box)
    t = sit()
    t.press("h", "h")
    t.choose("winds")
    assert "Trade winds" in t.text() and "Reefs" not in t.text() and "Logbook" not in t.text()
    t.press("l", "l")
    assert "Steady they blow" in t.text()


@pytest.mark.rule
def test_a_link_out_of_a_folder_and_one_that_leads_nowhere(box, sit):
    Shore(box)
    t = sit("open", "sea/winds/trade")
    assert "Steady they blow" in t.text()
    t.press("n", "n", ENTER)
    assert "gone.md" in t.text() and "Steady they blow" in t.text(), "it says which page is not there, and stays"
    t.press("N", ENTER)
    assert "Coral arrives slowly" in t.text()
    t.press(CTRL_O)
    assert "Steady they blow" in t.text()
    t.press(CTRL_O)  # There is nothing left to go back to.
    assert "Steady they blow" in t.text()


@pytest.mark.live
def test_searching_while_typing(box, sit):
    """The list follows every letter, and kb find is the judge of what has to stand in it. That one is checked against ripgrep."""
    pages = {"Alfa": "Coral reef", "Bravo": "Corsair", "Charlie": "Harbour coral", "Delta": "Copper kettle", "Echo": "A reef of coral", "Foxtrot": "Unrelated"}
    box.add(box.base("sea", {f"{n.lower()}.md": f"# {n}\n\n{w}.\n" for n, w in pages.items()}))
    t = sit()
    t.go("sea", "Alfa")  # This page holds all that is typed, so it may stay on the screen.
    t.press("/")
    typed = ""
    for letter in "coral reef":
        t.press(letter)
        typed += letter
        want = {p.split("/")[1].removesuffix(".md").capitalize() for p in box.find(*typed.split(), "--base", "sea")}
        assert {n for n in pages if n in t.text()} == want, typed
    t.press(*[BACK] * 6)
    assert "Charlie" in t.text(), "fewer letters, more pages"
    t.type("zzz")
    assert not [n for n in pages if n != "Alfa" and n in t.text()]
    t.press(ESC)
    assert "Coral reef." in t.text()
    t.go("sea", "Foxtrot")  # The whole list is back.


@pytest.mark.rule
def test_opening_a_result_and_the_next_match(box, sit):
    rest = tides(80).split("\n\n", 1)[1]
    Shore(box, files={**FILES, "tides.md": tides(more=f"\nA rare walrus one.\n\n{rest}\nThe same Walrus two.\n")})
    t = sit()
    t.go("sea", "Tides")
    t.press(*[CTRL_D] * 2)
    here = t.view()
    t.search("walrus")
    t.press(ESC)
    assert t.view() == here, "giving up a search leaves the person where they were"
    t.search("walrus")
    t.press(ENTER)
    assert "walrus one" in t.text() and "Walrus two" not in t.text(), "the page opens at the match"
    t.press("n")
    assert "Walrus two" in t.text() and "walrus one" not in t.text()
    t.press("N")
    assert "walrus one" in t.text()
    t.press(CTRL_O)
    assert t.view() == here, "back from a search as from a link"


@pytest.mark.rule
def test_backlinks_and_findings(box, sit):
    Shore(box)
    t = sit("open", "sea/tides")
    t.press(*[CTRL_D] * 2)
    here = t.view()
    t.press("c")
    assert "gone.md" in t.text(), "the one broken link of the base"
    t.press(ENTER)
    assert "Steady they blow" in t.text(), "Enter opens the page of a finding"
    t.press(CTRL_O)
    assert t.view() == here
    t.press("b")
    assert "Contents" in t.text() or "index" in t.text()
    t.press(ESC)
    assert t.view() == here, "looking at a list and closing it changes nothing"
    t.go("sea", "Reefs")
    t.press("b")
    t.choose("Trade")
    t.press(ENTER)
    assert "Steady they blow" in t.text()
    t.press(CTRL_O)
    assert "Coral arrives slowly" in t.text()


@pytest.mark.live
def test_a_thought_on_the_way(box, sit):
    """Any letter is a letter while typing, also those that are keys. Git says what was kept."""
    Shore(box)
    at = notes(box)
    count = lambda: int(box.git(at, "rev-list", "--count", "HEAD"))
    t, start = sit("open", "sea/tides"), count()
    t.press(*[CTRL_D] * 2)
    here = t.view()
    t.press("a", ENTER)  # Nothing typed, nothing kept.
    t.press("a")
    t.type("never mind")
    t.press(ESC)
    t.press("a")
    t.type("Ask Bo: quay? jkhe/n")
    t.press(BACK)
    t.type(f" b\xfcro {HAN} v2")
    t.send(ENTER)
    t.until(lambda: count() > start, "a commit with the thought")
    t.quiet()
    assert count() == start + 1 and box.git(at, "status", "--porcelain") == "", "one thought, one commit"
    [name] = [n for n in box.git(at, "show", "--name-only", "--format=", "-z", "HEAD").split("\0") if n]
    assert box.git(at, "show", f"HEAD:{name}").split("\n---\n", 1)[1].strip() == f"Ask Bo: quay? jkhe/ b\xfcro {HAN} v2"
    assert t.view() == here, "and the person reads on"
    t.go("thoughts", "Ask Bo")


@pytest.mark.live
def test_a_thought_is_pasted(box, sit):
    """Three lines from the clipboard. The second one would quit the browser if it were taken for keys."""
    at = notes(box)
    t = sit()
    t.press("a")
    t.paste("Three things\nquit smoking\ne-mail Bo")
    assert t.p.poll() is None, "a paste is text and never keys"
    t.send(ENTER)
    t.until(lambda: len(box.pages("thoughts")) == 1, "the note")
    t.quiet()
    assert solid((at / box.pages("thoughts")[0]).read_text().split("\n---\n", 1)[1]) == ["Three things", "quit smoking", "e-mail Bo"]


@pytest.mark.live
def test_editing_in_neovim(box, sit):
    """A real Neovim, twice. Neovim says where it opened and git what was committed."""
    shore = Shore(box)
    shore.others()
    t = sit("open", "sea/tides", EDITOR=f"{NVIM} --clean")
    t.press(*[CTRL_D] * 3)
    here, start = t.view(), shore.head()
    line, name = t.edits(":q\r")
    assert name == "tides.md" and f"Tide {(line - 2) // STEP + 1:03}" in here, "at a line in view, where a blank line goes with the tide below it"
    assert t.view() == here and shore.head() == start, "nothing changed, so nothing is asked and nothing committed"
    t.edits(f":%s/{here[2]} comes in/{here[2]} is late/ | wq\r")
    t.asks_for_the_log()
    t.type("Tides by hand, quickly.")
    t.send(ENTER)
    t.until(lambda: shore.head() != start, "a commit")
    t.quiet()
    assert t.view() == here and f"{here[2]} is late" in t.text(), "the same place, with the new words"
    assert shore.git("rev-parse", "HEAD~").strip() == start and shore.changed() == {"tides.md", "log.md"}, "one commit"
    assert signed(shore.git("show", "HEAD", "--format=", "--no-color", "-U0", "--", "tides.md")) == [f"-{here[2]} comes in.", f"+{here[2]} is late."]
    assert re.fullmatch(r"(- )?Tides by hand, quickly\.", shore.lines("log.md")[-1])
    shore.intact()


@pytest.mark.live
def test_no_log_line_leaves_the_edit_uncommitted(box, sit):
    shore = Shore(box)
    t = sit("open", "sea/reefs", EDITOR=str(program(box.root / "ed", BY_HAND)))
    t.send("e")
    t.asks_for_the_log()
    t.press(ESC)
    assert "not committed" in t.text() and "By hand." in t.text(), "and it says so"
    assert shore.head() == shore.start and shore.git("status", "--porcelain") == " M reefs.md\n"


@pytest.mark.live
def test_a_base_that_is_not_ours(box, sit):
    """It is opened in the editor like any other, and never committed."""
    theirs = box.base("theirs", {"a.md": "# A page of theirs\n\nOld words.\n"}, None)
    box.add(theirs, "--accept")
    head = box.git(theirs, "rev-parse", "HEAD")
    t = sit("open", "theirs/a", EDITOR=str(program(box.root / "ed", BY_HAND)))
    t.send("e")
    t.see("By hand.")
    t.quiet()
    assert "not committed" in t.text()
    assert box.git(theirs, "rev-parse", "HEAD") == head and box.git(theirs, "status", "--porcelain") == " M a.md\n"


@pytest.mark.live
@pytest.mark.parametrize("script", ["exit 3", None], ids=["fails", "is-not-there"])
def test_an_editor_that_fails(box, sit, script):
    shore = Shore(box)
    ed = program(box.root / "ed", script) if script else box.root / "no-such-program"
    t = sit("open", "sea/tides", EDITOR=str(ed))
    t.press(*[CTRL_D] * 2)
    here = t.view()
    t.send("e")
    t.see("editor")
    t.quiet()
    assert t.view() == here and shore.head() == shore.start and shore.git("status", "--porcelain") == ""
    t.press("j", "j")
    assert t.view() != here, "it goes on"
    t.send("q")
    assert t.end() == 0 and t.restored() == []


@pytest.mark.live
def test_an_agent_writes_meanwhile(box, sit):
    """New pages and new words appear when the person comes back or presses r, and the place is kept."""
    shore = Shore(box)
    t = sit("open", "sea/tides")
    assert t.modes_left().get(1004), "it asks the terminal to report the focus"
    t.press(*[CTRL_D] * 2)
    here = t.view()
    t.press(FOCUS_OUT)
    for page, key in (("Kelp", FOCUS_IN), ("Squid", "r")):
        shore.add(f"sea/{page.lower()}", f"# {page}\n\nBy an agent.\n", f"- [{page}]({page.lower()}.md): new", f"- Added {page}.")
        shore.write("sea/tides", tides(more=f"\nTold by {page}.\n"), log=f"- Tides, with {page}.")
        t.press(key)
        assert t.view() == here, "the place is kept"
        t.press("G")
        assert f"Told by {page}" in t.text(), "the open page is read again"
        t.go("sea", page)
        assert "By an agent." in t.text()
        t.go("sea", "Tides")
        t.press("g", "g", *[CTRL_D] * 2)
        assert t.view() == here


@pytest.mark.live
def test_an_agent_takes_the_open_page_away(box, sit):
    shore = Shore(box)
    t = sit("open", "sea/reefs")
    shore.git("rm", "-q", "reefs.md")
    shore.git("commit", "-qm", "no more")
    t.press("r")
    assert "reefs" in t.text().lower(), "it says what is gone"
    t.press("n", ENTER, "b", ESC, "j", "k")
    t.go("sea", "Tides")
    t.press("g", "g")
    assert "Tide 001" in t.view()


@pytest.mark.live
def test_an_agent_writes_the_page_that_is_in_the_editor(box, sit):
    """The person saves the old text over the agent's. Both stay: the agent's in git, the person's on disk."""
    at = box.base("loose", {"a.md": "# A\n\nOld words.\n"})
    box.add(at)
    agent = program(box.root / "agent", f'printf "# A\\n\\nBy an agent.\\n" > "{at}/a.md"; git -C "{at}" commit -qam agent')
    ed = program(box.root / "ed", f'for f; do :; done; cp "$f" "$f.old"; "{agent}"; mv "$f.old" "$f"; echo "By hand." >> "$f"')
    t = sit("open", "loose/a", EDITOR=str(ed))
    t.send("e")
    t.see("not committed")
    assert box.git(at, "show", "HEAD:a.md") == "# A\n\nBy an agent.\n" and (at / "a.md").read_text() == "# A\n\nOld words.\nBy hand.\n"
    assert box.git(at, "log", "-1", "--format=%s") == "agent\n"

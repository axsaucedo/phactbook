"""A person at kb in a terminal. The checks say what the person does and sees, and nothing about where on the screen it stands.

What the checks take for granted, beside the ADRs, is here and nowhere else:
- a frame is marked as in spike 07, and every event is answered with one, also when nothing changes;
- the chosen row of a column stands on the ground SELECT, as the rules file says;
- moving in the first two columns shows at once what is chosen, as Joplin does.
"""
import re

from refs import KB, SLOW
from sea import RULES, Sea
from term import Term

NEON, DEEP, SELECT = "b82cff", "370d4d", "32224d"
TURN = {"purple": "a870ff", "blue": "00b0ff", "pink": "ff5e87"}
ESC, ENTER, BACK, CTRL_C, CTRL_D, CTRL_O, CTRL_U = "\x1b", "\r", "\x7f", "\x03", "\x04", "\x0f", "\x15"
TAB, SHIFT_TAB, UP, DOWN, FOCUS_IN, FOCUS_OUT = "\t", "\x1b[Z", "\x1b[A", "\x1b[B", "\x1b[I", "\x1b[O"
NVIM = "/opt/homebrew/bin/nvim"
TIDE, STEP = re.compile(r"Tide \d{3}"), 2


def tides(count=120, link=60, more=""):
    """A long page. Tide 001 stands in line 3, and each next one STEP lines below, so that no two flow together."""
    said = {link: "Tide %03d leads to [the reef](reefs.md), see there."}
    return "# Tides\n\n" + "\n\n".join(said.get(n, "Tide %03d comes in.") % n for n in range(1, count + 1)) + "\n" + more


FILES = {
    "index.md": "# Contents\n\n- [Tides](tides.md): how it moves\n- [Reefs](reefs.md): what grows\n- [Currents](currents.md): where it goes\n- [Trade winds](winds/trade.md): from the east\n",
    "log.md": "# Logbook\n\nAppend-only. Newest last.\n\n## 2026-01-05\n\n- Began with the tides.\n",
    "tides.md": tides(),
    "reefs.md": "# Reefs\n\nCoral arrives slowly here.\n",
    "currents.md": "# Currents\n\nThey go round.\n",
    "winds/trade.md": "# Trade winds\n\nSteady they blow. See [reefs](../reefs.md) and [nothing](gone.md).\n",
}


class Browser(Term):
    def __init__(self, box, *args, cols=130, rows=36, motion=False, cwd=None, **env):
        self.box, self.motion = box, motion
        super().__init__([KB, *map(str, args)], cols, rows, {**box.env, "EDITOR": "/usr/bin/true", **({} if motion else {"KB_MOTION": "off"}), **env}, cwd or box.root)
        self.wait(lambda: self.frames() and self.text().strip(), "a first screen", SLOW)
        self.quiet()

    def press(self, *keys):
        super().press(*keys)
        if self.motion:
            self.quiet()

    def type(self, text):
        self.press(*text)

    def paste(self, text):
        """As a terminal does it: in brackets if the program asked for them, else as if every letter were typed, line ends as Enter."""
        on = self.modes_left().get(2004)
        text = text.replace("\n", "\r")
        self.send(f"\x1b[200~{text}\x1b[201~" if on else text)
        self.quiet()

    # What the person sees.

    def chosen(self):
        return self.runs(SELECT)

    def view(self, what=TIDE):
        """The marked lines in view, from the top. The same ones mean the same place."""
        return what.findall(self.text())

    def last_row(self):
        return self.screen.display[-1]

    def style(self, text):
        """How the first cell of this text looks."""
        (x, y), *_ = self.where(text)
        return self.screen.buffer[y][x]._replace(data="")

    # Where the person goes.

    def choose(self, name):
        """Down and up the column until the chosen row holds this name."""
        for key in ("j", "k"):
            for _ in range(80):
                if any(name in row for row in self.chosen()):
                    return
                before = self.chosen()
                self.press(key)
                if self.chosen() == before:
                    break
        raise AssertionError(f"{name!r} cannot be chosen, only {self.chosen()}:\n{self.text()}")

    def go(self, base, page=None):
        """From anywhere to the bases, to the pages of one, and into a page."""
        self.press(ESC, "h", "h")
        self.choose(base)
        self.press("l")
        if page:
            self.choose(page)
            self.press("l")

    def search(self, words):
        self.press("/")
        self.type(words)

    def edits(self, script):
        """Press e and work in a real Neovim. It is there when it has taken a screen of its own, and keys sent before could go to kb."""
        n = self.raw.count(b"\x1b[?1049h")
        self.send("e")
        self.until(lambda: self.raw.count(b"\x1b[?1049h") > n, "Neovim's start")
        self.send(":set ls=2 stl=at-%l-of-%t-end\r")
        self.wait(lambda: re.search(r"at-\d+-of-.*?-end", self.text()), "Neovim's word on where it is", SLOW)
        line, name = re.search(r"at-(\d+)-of-(.*?)-end", self.text()).groups()
        self.send(script)
        self.wait(lambda: self.raw.count(b"\x1b[?1049h") > n + 1 and "-end" not in self.text(), "kb after Neovim", SLOW)
        self.quiet()
        return int(line), name

    def asks_for_the_log(self):
        self.wait(lambda: re.search(r"\blog\b", self.last_row(), re.I), "a question for the log line on the last row")


class Shore(Sea):
    """The base that is read in most walks: an index, a log, a folder, a long page, and one link that leads nowhere."""

    def __init__(self, box, files=FILES, rules=RULES):
        super().__init__(box, files=files, rules=rules)


def notes(box, name="thoughts"):
    """A base for thoughts, begun as a person begins one."""
    at = box.root / name
    box.git(box.root, "init", "-q", at)
    box.kb("add", at, "--accept", "--own", "--notes")
    return at


def program(at, script):
    """A small program that a person could have on their machine."""
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text("#!/bin/sh\n" + script + "\n")
    at.chmod(0o755)
    return at

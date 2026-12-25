"""The faults that a review of the built program found, each as the person or the agent meets it. The answers are in the ADRs."""
import json, os, pty, re, stat, subprocess

import pytest

from browse import ENTER, program
from refs import KB, SLOW, edit, only, put
from sea import FILES, Sea

BY_HAND = 'for f; do :; done; echo "By hand." >> "$f"'


def sh(script, cwd, env):
    """Runs what a message gives, letter for letter, as somebody who pastes it into a shell."""
    r = subprocess.run(["/bin/sh", "-e", "-c", script], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
    assert r.returncode == 0, (script, r)


def commands(said, *starts):
    """The commands in a message. Each begins with one of these and goes to the end of its line. A quoted word is a mention and no command."""
    found = re.findall(rf"(?m)(?<![\w'\"`-])((?:{'|'.join(starts)})\b.*)$", said)
    assert found, f"the message gives no command to copy: {said}"
    return "\n".join(found)


class Fleet:
    """One repository with two registered bases, sea and thoughts, and a worktree of it on the branch agent. A third base, late, came
    to main after that, so the branch does not have it. The page sea/tides says in which checkout it lies."""

    def __init__(self, box):
        self.box, self.main, self.tree = box, box.root / "repo", box.root / "agent"
        for name, text in {"docs/sea/tides.md": "# Tides\n\nmain\n", "docs/sea/winds/trade.md": "# Trade winds\n", "docs/sea/kb.toml": "",
                           "docs/thoughts/rope.md": "# Rope\n", "docs/thoughts/kb.toml": "", "code/x.txt": "x\n"}.items():
            put(self.main / name, text)
        box.git(box.root, "init", "-q", self.main)
        box.commit(self.main, "start")
        box.add(self.main / "docs/sea")
        box.add(self.main / "docs/thoughts", "--notes")
        box.git(self.main, "worktree", "add", "-q", self.tree, "-b", "agent")
        edit(self.tree / "docs/sea/tides.md", "main", "agent, see [x](gone.md)")
        box.commit(self.tree, "by the agent")
        put(self.main / "docs/late/squid.md", "# Squid\n"), put(self.main / "docs/late/kb.toml", "")
        box.commit(self.main, "one more base")
        box.add(self.main / "docs/late")
        self.start = self.on("main")

    def on(self, branch):
        """The commits of a branch, by git."""
        return self.box.git(self.main, "rev-list", branch).split()

    def untouched(self):
        assert self.on("main") == self.start, "nothing lands on main"
        assert self.box.git(self.main, "status", "--porcelain") == "", "the files of the main checkout are as they were"


@pytest.mark.live
@pytest.mark.parametrize("stand", [".", "code", "docs", "docs/sea", "docs/sea/winds", "docs/thoughts"])
def test_in_a_worktree_a_name_means_the_folder_of_this_checkout(box, stand):
    """An agent stands anywhere in its worktree. git says on which branch each write lands."""
    fleet = Fleet(box)
    cwd = fleet.tree / stand
    # The thoughts come first: standing in docs/sea, a program that knows only the base around it is right about sea.
    writes = [box.json("note", "a thought", cwd=cwd)]
    fleet.untouched()
    assert "agent" in box.json("show", "sea/tides", cwd=cwd)["text"]
    assert box.find("agent", cwd=cwd) == box.find("agent", "--base", "sea", cwd=cwd) == ["sea/tides.md"]
    assert only(box.check(cwd=cwd), "broken-link") == only(box.check("sea", cwd=cwd), "broken-link") == {"tides.md": 1}
    writes.append(box.json("write", "sea/new", "--new", cwd=cwd, data=b"# New\n"))
    assert set(box.pages("sea", cwd=cwd)) == {"tides.md", "winds/trade.md", "new.md"} and "new.md" in box.pages(cwd=cwd)
    writes.append(box.json("write", "sea/tides", "--read", box.json("show", "sea/tides", cwd=cwd)["version"], cwd=cwd, data=b"# Tides\n\nagain\n"))
    assert [v["commit"] for v in box.json("history", "sea/tides", cwd=cwd)][0] == writes[-1]["commit"]
    writes.append(box.json("undo", "sea/tides", cwd=cwd))
    writes.append(box.json("edit", "sea/tides", cwd=cwd, env={"EDITOR": str(program(box.root / "ed", BY_HAND))}))
    fleet.untouched()
    assert fleet.on("agent")[:5] == [w["commit"] for w in reversed(writes)], "five writes, five commits on the branch of the worktree"
    assert {w["branch"] for w in writes} == {"agent"}
    assert [w["folder"] for w in writes] == [str(fleet.tree / "docs" / n) for n in ("thoughts", "sea", "sea", "sea", "sea")]
    assert (fleet.tree / "docs/sea/tides.md").read_text() == "# Tides\n\nagent, see [x](gone.md)\nBy hand.\n"
    assert box.git(fleet.tree, "status", "--porcelain") == ""
    for other in ("/", fleet.main, fleet.main / "docs/sea"):
        assert box.json("show", "sea/tides", cwd=other)["text"] == "# Tides\n\nmain\n", "for everybody else the name means what it meant"

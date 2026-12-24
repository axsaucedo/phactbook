"""Feature 10 under a real SIGKILL: HEAD holds all of a write or nothing of it, and the next command puts the rest right.

The moments are given by the clock and by git's own hooks, never by a name inside kb.
"""
import time

import pytest

from refs import SLOW, tree
from sea import LAYOUTS, MOVED, REEFS, Sea, kill

KILLS = 15
CALL = ["write", "sea/reefs", "--new", "--index", REEFS["line"], "--log", REEFS["log"]]


def eel(n):
    return ["write", f"sea/eel{n}", "--new", "--index", f"- [Eel](eel{n}.md)", "--log", f"- Eel {n}."], f"# Eel {n}\n"


def parts(sea, n):
    """Which of the three changes of a write HEAD holds."""
    return [sea.held(f"eel{n}.md") == f"# Eel {n}\n".encode(), f"- [Eel](eel{n}.md)" in sea.lines("index.md"), f"- Eel {n}." in sea.lines("log.md")]


@pytest.mark.live
@pytest.mark.parametrize("nth", range(3), ids=LAYOUTS)
def test_killed_at_any_moment(box, nth):
    sea = Sea(box, LAYOUTS[nth])
    sea.others()
    branch = sea.common() / sea.git("symbolic-ref", "HEAD").strip()
    moved, took = [], []
    for n in (100, 101, 102):  # How long a write takes, and when in it the branch moves.
        args, body = eel(n)
        old, start = branch.read_bytes(), time.time()
        p = sea.start_kb(*args, data=body)
        while p.poll() is None and branch.read_bytes() == old:
            time.sleep(0.002)
        moved.append(time.time() - start)
        assert p.wait(SLOW) == 0
        took.append(time.time() - start)
    sea.intact()
    move, end = sorted(moved)[1], sorted(took)[1]
    # Half of the kills before the branch moves and half after it, where the files on disk follow.
    moments = [move * (i + 0.5) / 7 for i in range(7)] + [move + (end - move) * i / 7 for i in range(8)]
    for n in range(nth, KILLS, 3):  # The three layouts share the length of a write between them.
        args, body = eel(n)
        group = n % 2 == 0
        p = sea.start_kb(*args, data=body)
        time.sleep(moments[n])
        kill(p, group)
        first = parts(sea, n)
        if group:  # With its git gone too, HEAD can be judged at once.
            assert len(set(first)) == 1, (n, first, "HEAD holds a part")
        box.kb("pages", "sea", cwd=sea.at)  # Reading goes on.
        again = n % 4 > 1  # The same agent tries again, or another one comes next.
        call, text = (args, body) if again else eel(200 + n)
        r = box.run(*call, cwd=sea.at, data=text.encode())
        stale = [x for x in sea.locks() if x.name == "HEAD.lock"]
        if stale:  # A killed git left it, empty. Nobody can say whose it is, so kb names it and a person removes it.
            assert r.returncode == 3 and b"HEAD.lock" in r.stderr, r
            stale[0].unlink()
            r = box.run(*call, cwd=sea.at, data=text.encode())
        there = parts(sea, n)
        assert len(set(there)) == 1, (n, there, "HEAD holds a part")
        if again:
            assert there[0] and r.returncode in (0, 3), (n, r, "it lands now, or is refused because the first one landed")
        else:
            assert r.returncode == 0 and all(parts(sea, 200 + n)), (n, r)
        assert len(sea.git("rev-list", "HEAD", "--", f"eel{n}.md").split()) == there[0], "landed once"
        assert sea.lines("log.md").count(f"- Eel {n}.") == there[0] == sea.lines("index.md").count(f"- [Eel](eel{n}.md)")
        sea.intact()
        print(f"kill {n}: HEAD held {'all' if first[0] else 'none'}, the next command ended with {r.returncode}")


@pytest.mark.live
@pytest.mark.parametrize("layout", [*LAYOUTS, "young"])
def test_killed_right_after_the_branch_moved(box, layout):
    """The write has landed, and the files on disk do not know it yet."""
    sea = Sea(box, layout)
    sea.others()
    young = layout == "young"
    sea.kill_in_hook("reference-transaction", MOVED, *(CALL[:3] if young else CALL), data=REEFS["body"])
    landed = sea.head()
    assert sea.held("reefs.md").decode() == REEFS["body"]
    # A command that reads says so and leaves it.
    before = tree(sea.at, box.root / "settings"), sea.git("ls-files", "-s"), sea.locks()
    for args in (["pages", "sea"], ["find", "FOREIGN"], ["show", "sea/FOREIGN page"]):
        r = box.run(*args, cwd=sea.at)
        assert r.returncode == 0 and b"reefs.md" in r.stderr, (args, r, "names the page whose write was cut short")
    assert (tree(sea.at, box.root / "settings"), sea.git("ls-files", "-s"), sea.locks()) == before
    # The next one that writes finishes it.
    got = sea.write("eel", "# Eel\n", None if young else "- [Eel](eel.md)", None if young else "- Eel.", new=True)
    assert "reefs.md" in str(got["repaired"]), "and says which"
    assert sea.git("rev-parse", "HEAD~").strip() == landed
    assert (sea.at / "reefs.md").read_text() == REEFS["body"]
    sea.intact()
    assert not sea.write("eel", "# Eel 2\n", log=None if young else "- Eel.")["repaired"], "once is enough"


@pytest.mark.live
@pytest.mark.parametrize("group", [True, False], ids=["with its git", "alone"])
def test_killed_before_the_branch_moved(box, group):
    sea = Sea(box)
    sea.others()
    sea.kill_in_hook("pre-commit", "", *CALL, data=REEFS["body"], group=group)
    assert sea.head() == sea.start and not (sea.at / "reefs.md").exists()
    sea.add("reefs", REEFS["body"], REEFS["line"], REEFS["log"])
    assert sea.git("rev-parse", "HEAD~").strip() == sea.start, "the second try is the only one that lands"
    sea.intact()


@pytest.mark.live
def test_a_person_commits_after_the_kill(box):
    """Their staging area is older than HEAD now. A plain commit from it would take the write out again."""
    sea = Sea(box)
    sea.others()
    sea.kill_in_hook("reference-transaction", MOVED, *CALL, data=REEFS["body"])
    sea.git("commit", "-qm", "theirs", ok=False)  # git may refuse this. It may not do harm.
    assert sea.held("reefs.md") and REEFS["line"] in sea.lines("index.md") and REEFS["log"] in sea.lines("log.md")
    sea.write("tides", "# Tides\n", log="- Tides.")
    if sea.signed("diff", "--cached"):
        sea.git("commit", "-qm", "theirs")
    assert sea.held("reefs.md").decode() == REEFS["body"] == (sea.at / "reefs.md").read_text()
    assert b"FOREIGN code" in sea.held("code.txt") and sorted(sea.signed("diff", "HEAD")) == sorted(set(sea.on_disk) - set(sea.staged))


@pytest.mark.live
def test_a_take_back_that_is_killed(box):
    sea = Sea(box)
    sea.add("reefs", REEFS["body"], REEFS["line"], REEFS["log"])
    sea.others()
    sea.kill_in_hook("reference-transaction", MOVED, "undo", "sea/reefs")
    assert sea.held("reefs.md") is None and (sea.at / "reefs.md").exists()
    assert "reefs.md" in str(sea.write("tides", "# Tides\n", log="- Tides.")["repaired"])
    assert not (sea.at / "reefs.md").exists() and REEFS["line"] not in (sea.at / "index.md").read_text()
    sea.intact()

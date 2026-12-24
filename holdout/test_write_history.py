"""Feature 11: how a page changed, and one change taken back."""
import datetime

import pytest

from refs import edit, only, put
from sea import FILES, REEFS, Sea, append, signed, solid


@pytest.mark.live
@pytest.mark.parametrize("layout", ["top", "below"])
def test_the_history_is_that_of_git(box, layout):
    sea = Sea(box, layout)
    sea.write("tides", "# Tides\n\nShort.\n", log="- Tides, shorter.")
    append(sea.at / "tides.md", "By hand.\n"), sea.git("commit", "-qam", 'odd | "subject"\tÜ \N{WATER WAVE}\n\nand a body')
    sea.write("currents", "# Currents\n", log="- Another page.")
    want = [x.split("\0") for x in sea.git("log", "--no-show-signature", "--format=%H%x00%aI%x00%an%x00%s", "--", "tides.md").splitlines()]
    got = sea.json("history", "sea/tides.md", cwd="/")
    assert len(want) == 3 and [x["commit"] for x in got] == [w[0] for w in want], "newest first, this page only"
    for x, (_, date, author, subject) in zip(got, want):
        assert (x["author"], x["subject"]) == (author, subject)
        assert datetime.datetime.fromisoformat(x["date"]) == datetime.datetime.fromisoformat(date)
    assert "tides.md" in got[1]["subject"], "kb names the page in its own commits"
    text = sea.kb("history", "tides")
    assert all(w[0][:7] in text for w in want) and 'odd | "subject"' in text
    put(sea.at / "loose.md", "# Loose\n")
    assert sea.json("history", "loose") == [], "nothing committed yet"
    sea.kb("history", "nowhere", code=2)


@pytest.mark.live
def test_the_diff_is_that_of_git(box):
    sea = Sea(box, "below")
    sea.write("tides", FILES["tides.md"].replace("twice", "two times"), "- [Tides](tides.md) new", "- Tides.")
    first = sea.head()
    sea.write("tides", FILES["tides.md"].replace("twice", "2 times") + "\n- one more line\n", log="- Tides again.")

    def git(*args):
        return signed(sea.git(*args, "--no-color", "--", "tides.md"))

    last = git("diff", "HEAD~", "HEAD")
    assert signed(sea.kb("diff", "tides")) == last != []
    assert signed(sea.kb("diff", "sea/tides.md", first[:9], cwd="/")) == git("diff", first + "~", first) == ["-The water rises twice a day.", "+The water rises two times a day."]
    assert signed(sea.kb("diff", "tides", sea.start)) == ["+# Tides", "+The water rises twice a day."], "the first commit of all"
    edit(sea.at / "tides.md", "2 times", "many times")
    assert signed(sea.kb("diff", "tides")) == git("diff", "HEAD") != last, "what is not committed comes first"
    sea.git("add", "-A", ".")
    assert signed(sea.kb("diff", "tides")) == git("diff", "HEAD"), "also when it is staged"
    assert signed(sea.kb("diff", "tides", "HEAD")) == last
    put(sea.at / "loose.md", "# Loose\n")
    assert signed(sea.kb("diff", "loose")) == ["+# Loose"]
    (sea.at / "currents.md").unlink()
    assert signed(sea.kb("diff", "sea/currents.md")) == ["-# Currents", "-## Deep", "-They go round."]
    for wrong in ("0123456789", "nonsense", "--stat", first + "x"):
        sea.kb("diff", "tides", wrong, code=2)


@pytest.mark.live
@pytest.mark.parametrize("layout", ["top", "below"])
def test_a_change_is_taken_back_after_later_writes(box, layout):
    sea = Sea(box, layout)
    first = sea.write("tides", "# Tides\n\nWrong.\n", "- [Tides](tides.md): wrong", "- Tides, a mistake.")["commit"]
    sea.add("reefs", REEFS["body"], REEFS["line"], REEFS["log"])
    sea.write("currents", "# Currents\n", "- [Currents](currents.md): later", "- Currents.")
    before, index, old = sea.head(), sea.lines("index.md"), sea.lines("log.md")
    got = sea.json("undo", "sea/tides.md", first[:10])
    assert got["page"] == "sea/tides.md" and got["commit"] == sea.head() and sea.git("rev-parse", "HEAD~").strip() == before
    assert sea.held("tides.md").decode() == FILES["tides.md"]
    assert sea.lines("index.md") == [x.replace("- [Tides](tides.md): wrong", "- [Tides](tides.md): how it moves") for x in index], "later lines stay"
    new = sea.lines("log.md")
    assert new[:len(old)] == old and len(new) == len(old) + 1 and "tides.md" in new[-1], "the log only grows, by a line of kb's own"
    assert only(box.check("sea"), "log-rewritten") == {}
    sea.intact()
    sea.json("undo", "tides")
    assert sea.held("tides.md") == b"# Tides\n\nWrong.\n" and sea.lines("index.md") == index, "taking back can be taken back"
    sea.intact()


@pytest.mark.live
def test_a_new_page_is_taken_back_beside_the_work_of_others(box):
    sea = Sea(box)
    sea.add("ice/reefs", REEFS["body"], "- [Reefs](ice/reefs.md)", REEFS["log"])
    sea.others()
    sea.json("undo", "ice/reefs")
    assert sea.held("ice/reefs.md") is None and not (sea.at / "ice/reefs.md").exists()
    assert sea.held("index.md").decode() == FILES["index.md"]
    assert REEFS["log"] in sea.lines("log.md") and "ice/reefs.md" in sea.lines("log.md")[-1]
    assert sea.changed() == {"ice/reefs.md", "index.md", "log.md"}
    sea.intact()
    sea.json("undo", "sea/ice/reefs.md")
    assert sea.held("ice/reefs.md").decode() == REEFS["body"] == (sea.at / "ice/reefs.md").read_text(), "and it comes back"
    assert "- [Reefs](ice/reefs.md)" in sea.lines("index.md")
    sea.intact()


@pytest.mark.live
def test_a_commit_of_a_person_is_taken_back_for_one_page(box):
    """Their commit touches many files. kb takes back what it did to this page and leaves the rest."""
    sea = Sea(box)
    edit(sea.at / "tides.md", "twice", "never"), edit(sea.at / "winds/trade.md", "Steady", "Gone"), put(sea.at / "code.txt", "new code\n")
    edit(sea.at / "index.md", "how it moves", "how it stands"), edit(sea.at / "index.md", "from the east", "from nowhere")
    sea.git("commit", "-qam", "by hand")
    sea.json("undo", "tides")
    assert sea.held("tides.md").decode() == FILES["tides.md"] and b"Gone" in sea.held("winds/trade.md") and sea.held("code.txt") == b"new code\n"
    assert sea.lines("index.md") == [x.replace("from the east", "from nowhere") for x in solid(FILES["index.md"])]
    # A page deleted by hand, and the deletion committed.
    line = "- [Currents](./currents.md#deep): where it goes"
    (sea.at / "currents.md").unlink(), edit(sea.at / "index.md", line + "\n", "")
    sea.git("commit", "-qam", "gone by hand")
    sea.json("undo", "sea/currents.md")
    assert (sea.at / "currents.md").read_text() == FILES["currents.md"] and sea.lines("index.md").count(line) == 1
    assert box.check("sea") == []
    sea.intact()


@pytest.mark.live
def test_when_a_change_cannot_be_taken_back(box):
    sea = Sea(box)
    first = sea.write("tides", "# Tides\n\nOne.\n", "- [Tides](tides.md): one", "- One.")["commit"]
    edit(sea.at / "tides.md", "One", "Unfinished")
    sea.refused("undo", "tides")
    sea.git("checkout", "-q", "--", "tides.md"), edit(sea.at / "index.md", ": one", ": by hand")
    sea.refused("undo", "tides")
    sea.git("commit", "-qam", "the index line, by hand")
    sea.refused("undo", "tides"), sea.refused("undo", "tides", first)
    edit(sea.at / "index.md", ": by hand", ": one"), sea.git("commit", "-qam", "and back")
    not_this_page = sea.head()
    second = sea.write("tides", "# Tides\n\nTwo.\n", log="- Two.")["commit"]
    sea.refused("undo", "tides", first)
    for wrong in ("nonsense", "0123456789", not_this_page):
        sea.refused("undo", "tides", wrong, code=2)
    sea.refused("undo", "nowhere", code=2)
    put(sea.at / "loose.md", "# Never committed\n")
    sea.refused("undo", "loose")
    (sea.at / "loose.md").unlink()
    sea.json("undo", "tides", second), sea.json("undo", "tides", first)
    assert sea.held("tides.md").decode() == FILES["tides.md"], "with the later change gone the earlier one can go too"
    sea.intact()

"""Feature 1 under a real SIGKILL: an import that is cut short and repeated ends in the same files as one that was not.

The moments are given by the clock and by git's own hooks, never by a name inside kb.
"""
import time

import pytest

from harbor import Notes, copy, fields, rows, sql
from refs import SLOW, put
from sea import MOVED, kill


def again(notes, profile):
    """The same command once more, as a person does it. A git that is killed while it moves the branch may leave the lock of HEAD
    or of the branch. kb names it and a person removes it."""
    common = notes.common()
    for lock in (common / "HEAD.lock", common / (notes.git("symbolic-ref", "HEAD").strip() + ".lock")):
        if lock.exists():
            assert lock.name in notes.box.kb_error("import", profile.data, notes.name, code=3)
            lock.unlink()
    return notes.take(profile)


def held(notes):
    """The files that HEAD holds, but kb.toml."""
    return {n for n in notes.git("ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0") if n} - {"kb.toml"}


def without_config(files):
    return {f: d for f, d in files.items() if f != "kb.toml"}


@pytest.fixture(scope="module")
def two_weeks(harbor, tmp_path_factory):
    """The filled profile, and the same one after a week that adds, changes, moves and removes notes."""
    later, ids = copy(harbor.still, tmp_path_factory.mktemp("later") / "p"), harbor.ids
    move = "update notes set parent_id=? where id=?"
    sql(later, ("update notes set body='changed', user_updated_time=1790000000000 where id=?", (ids["code"],)), ("update notes set title='', body='' where id=?", (ids["japanese"],)),
        (move, (harbor.books["Work"], ids["groceries"])), (move, (harbor.books["Home"], ids["big"])),
        *(("update notes set todo_completed=1790000000000 where id=?", (ids[f"bare {n}"],)) for n in (1, 2, 4, 5, 7)),
        *(("update notes set deleted_time=0, title=? where id=?", (f"new {k}", ids[k])) for k in ("bin", "locked", "conflict")),
        ("update notes set encryption_applied=0, is_conflict=0",))
    return harbor.still, later


@pytest.mark.live
@pytest.mark.parametrize("second", [False, True], ids=["first import", "second import"])
def test_killed_at_any_moment(box, two_weeks, second):
    early, late = two_weeks
    calm = Notes(box, "calm")
    before = held(calm)
    if second:
        calm.take(early)
        before = held(calm)
    branch, start = calm.common() / calm.git("symbolic-ref", "HEAD").strip(), time.time()
    tip = branch.read_bytes()
    p = calm.start_kb("import", (late if second else early).data, "calm")
    while p.poll() is None and branch.read_bytes() == tip:
        time.sleep(0.002)
    move = time.time() - start
    assert p.wait(SLOW) == 0
    end, want, goal = time.time() - start, without_config(calm.files()), held(calm)
    seen = []
    # Three kills before the branch moves, and two after it, where the files on disk follow.
    for n, moment in enumerate([move * 0.4, move * 0.7, move * 0.9, move + (end - move) * 0.2, move + (end - move) * 0.6]):
        notes = Notes(box, f"notes{n}")
        if second:
            notes.take(early)
        old = notes.head()
        put(notes.at / "FOREIGN page.md", "# FOREIGN\n")
        notes.loose = {"FOREIGN page.md"}
        p = notes.start_kb("import", (late if second else early).data, notes.name)
        time.sleep(moment)
        kill(p, group=True)
        first = held(notes)
        assert first in (before, goal) and (first == goal) == (notes.head() != old), "HEAD holds all of an import or nothing of it"
        got = again(notes, late if second else early)
        files = without_config(notes.files())
        assert files.pop("FOREIGN page.md") == b"# FOREIGN\n" and files == want, "the repeat ends where an import without a kill ends"
        assert notes.git("rev-list", "--count", f"{old}..HEAD").strip() == "1", "it landed once"
        got.each(), notes.intact()
        seen.append(first == goal)
    print("HEAD held the import at the kill:", seen)


@pytest.mark.live
def test_killed_right_after_the_branch_moved(box, harbor, two_weeks):
    """The commit is there and the files on disk do not know it. Somebody has a page half done, and it stays."""
    early, late = two_weeks
    notes = Notes(box)
    notes.take(early)
    calm = without_config(notes.files())
    path = {k: notes.pages()[harbor.ids[k]].path for k in ("table", "groceries")}
    with open(notes.at / path["table"], "ab") as f:
        f.write(b"FOREIGN words\n")
    notes.on_disk = ["+FOREIGN words"]
    notes.kill_in_hook("reference-transaction", MOVED, "import", late.data, "notes")
    landed = notes.head()
    assert landed != notes.git("rev-parse", "HEAD~").strip() and (notes.at / path["groceries"]).read_bytes() == calm[path["groceries"]], "the files are still the old ones"
    got = again(notes, late)
    assert notes.head() == landed and got.commit is None and not {"new", "changed", "both", "deleted"} & set(got.each()), "nothing is taken for a change of ours"
    pages, folders, now = notes.pages(), rows(late, "folders"), rows(late)
    wrong = [p.path for i, p in pages.items() if p.path != path["table"] and p.fields() != fields(now[i], folders) and not now[i]["deleted_time"]]
    assert not wrong and pages[harbor.ids["groceries"]].path == "work/groceries.md" and not (notes.at / path["groceries"]).exists()
    notes.intact()

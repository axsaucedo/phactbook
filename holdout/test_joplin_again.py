"""Feature 1, the second time: a week goes by, notes change in Joplin and pages change here, and nothing of either side is lost.

What Joplin holds after the week is read from the rows of the running profile. What has to become of it is the table of spike 02.
"""
import re, types

import pytest

from harbor import Notes, Page, copy, fields, rows, sql
from refs import Box, edit, put
from settle import settle

LATER = 1_790_000_000_321


def by_key(harbor, notes):
    got = notes.pages()
    return {k: got[i] for k, i in harbor.ids.items() if i in got}


@pytest.fixture(scope="module")
def week(harbor, tmp_path_factory):
    """One long story, told once and looked at by many checks: import, a week of work on both sides, import again."""
    box = Box(tmp_path_factory.mktemp("week").resolve())
    w = types.SimpleNamespace(box=box, notes=Notes(box))
    h, notes = harbor, w.notes
    here = ["quiet", "J edits", "J empties", "J renames", "J moves", "J touches", "J moves book", "J sets due", "we edit", "we rename", "we move", "we add a key", "we add a key, J edits", "we delete", "we delete, not committed",
            "we edit, then delete", "we move, then delete", "both edit", "both edit the same", "we move, J edits", "we move, J moves", "we edit, J moves", "we delete, J edits", "we delete, J trashes",
            "J trashes", "J wipes", "J marks conflict", "we edit, J trashes", "half done here", "half done, J edits"]
    for k in here:
        h.note(k, "Yard", body=f"{k}: first\n")
    for n in range(6):  # Bare to-dos, as they are ticked off one after the other.
        h.note(f"tick {n}", "Yard", f"tick {n}", "", is_todo=1)
    h.note("J reopens", "Yard", is_todo=1, todo_completed=LATER)
    h.note("in a book", "Yard/Shed"), h.note("in the old shed", "Yard/Old shed")
    settle(h)
    w.first = notes.take(h)
    w.was, w.start = by_key(h, notes), notes.head()
    at = {k: notes.at / p.path for k, p in w.was.items()}

    # In Joplin.
    h.change("J edits", body="second\n"), h.change("J empties", body=""), h.change("J renames", title="Another title: 2"), h.change("J moves", parent_id=h.book("Attic"))
    h.change("J touches", user_updated_time=LATER), h.change("J sets due", is_todo=1, todo_due=LATER), h.change("J reopens", todo_completed=0)
    for n in range(6):
        h.change(f"tick {n}", todo_completed=LATER + n)
    h.api("PUT", f"/folders/{h.book('Yard/Shed')}", {"title": "Workshop"})
    h.api("DELETE", f"/folders/{h.book('Yard/Old shed')}")
    h.change("both edit", body="theirs\n"), h.change("both edit the same", body="agreed\n")
    for k in ("we move, J edits", "we add a key, J edits", "we delete, J edits", "half done, J edits"):
        h.change(k, body="second\n")
    for k in ("we move, J moves", "we edit, J moves"):
        h.change(k, parent_id=h.book("Attic"))
    for k in ("J trashes", "we edit, J trashes", "we delete, J trashes"):
        h.trash(k)
    h.wipe("J wipes"), h.change("J marks conflict", is_conflict=1)
    h.note("J adds", "Attic", body="new\n")
    h.note("clash", "Yard", "QUIET", "an older note takes a name that is in use\n", user_created_time=1_000_000_000)
    settle(h)

    # Here. One commit in the middle, so that some deletions lie in the history and not in HEAD.
    for k in ("we edit", "both edit", "we edit, J moves", "we edit, J trashes", "we edit, then delete"):
        edit(at[k], "first", "ours")
    edit(at["both edit the same"], "both edit the same: first", "agreed")
    for k in ("we add a key", "we add a key, J edits"):
        edit(at[k], "\njoplin_id", '\ntags: ["x"]\njoplin_id')
    at["we rename"].rename(at["we rename"].with_name("a name of ours.md"))
    (notes.at / "mine").mkdir()
    for k in ("we move", "we move, J edits", "we move, J moves", "we move, then delete"):
        at[k] = at[k].rename(notes.at / "mine" / at[k].name)
    box.commit(notes.at, "a week")
    for k in ("we delete", "we delete, J edits", "we delete, J trashes", "we edit, then delete", "we move, then delete"):
        at[k].unlink()
    put(notes.at / "yard/our own.md", "# Our own\n")
    box.commit(notes.at, "more of it")
    at["we delete, not committed"].unlink()
    edit(at["half done here"], "first", "FOREIGN words"), edit(at["half done, J edits"], "first", "FOREIGN words")
    put(notes.at / "yard/FOREIGN.md", "not added\n")
    w.before, w.dirty = {f: d for f, d in notes.files().items()}, notes.git("status", "--porcelain")

    w.start, w.rows, w.folders = notes.head(), rows(h), rows(h, "folders")
    w.second = notes.take(h)
    w.now, w.files, w.beside, w.head, w.status = by_key(h, notes), notes.files(), notes.beside(), notes.head(), notes.git("status", "--porcelain")
    w.truth = lambda k: fields(w.rows[h.ids[k]], w.folders)
    return w


@pytest.mark.live
@pytest.mark.parametrize("key, path", [
    ("J edits", "yard/j-edits.md"), ("J empties", "yard/j-empties.md"), ("J renames", "yard/j-renames.md"), ("J moves", "attic/j-moves.md"), ("J touches", "yard/j-touches.md"),
    ("J sets due", "yard/j-sets-due.md"), ("tick 0", "archive/yard/tick-0.md"), ("tick 5", "archive/yard/tick-5.md"), ("J reopens", "yard/j-reopens.md"), ("in a book", "yard/workshop/in-a-book.md"),
    ("J adds", "attic/j-adds.md"), ("both edit the same", "yard/both-edit-the-same.md"), ("we add a key, J edits", "yard/we-add-a-key-j-edits.md"), ("we move, J edits", "mine/we-move-j-edits.md"), ("we move, J moves", "mine/we-move-j-moves.md")])
def test_what_changed_in_joplin_is_taken(week, key, path):
    page = week.now[key]
    assert page.fields() == week.truth(key), "the page holds what Joplin holds"
    assert page.path == path and page.head.pop("tags", None) == ('["x"]' if "add a key" in key else None), "a key of ours is kept"
    old = week.was.get(key)
    assert old is None or old.path == path or old.path not in week.files, "a page that moved leaves nothing behind"


@pytest.mark.live
def test_a_new_note_gives_way_to_a_name_in_use(week, harbor):
    assert week.now["quiet"].data == week.was["quiet"].data and week.now["quiet"].path == "yard/quiet.md"
    assert week.now["clash"].path == f"yard/quiet-{harbor.ids['clash'][:8]}.md" and week.now["clash"].fields() == week.truth("clash")


@pytest.mark.rule
def test_what_changed_here_stays(week, harbor):
    ours = {"we edit": "yard/we-edit.md", "we rename": "yard/a name of ours.md", "we move": "mine/we-move.md", "we add a key": "yard/we-add-a-key.md"}
    for k, path in ours.items():
        assert week.now[k].path == path and week.files[path] == week.before[path], k
        assert harbor.ids[k] not in week.beside
    assert week.files["yard/our own.md"] == b"# Our own\n"
    for k in ("we delete", "we delete, not committed", "we edit, then delete", "we move, then delete", "we delete, J trashes"):
        assert k not in week.now and harbor.ids[k] not in week.beside, (k, "a page deleted here does not come back")


@pytest.mark.live
@pytest.mark.parametrize("key", ["both edit", "we edit, J moves", "we delete, J edits"])
def test_a_change_on_both_sides_loses_neither(week, harbor, key):
    [other] = week.beside[harbor.ids[key]]
    assert other.fields() == week.truth(key), "Joplin's version lies beside it, whole"
    assert re.fullmatch(rf"(yard|attic)/{re.sub('[ ,]+', '-', key.lower())}\.joplin-[0-9a-f]{{8}}\.md", other.path)
    assert week.second.about(other.path), "and the report names it"
    if key == "we delete, J edits":
        assert key not in week.now
    else:
        now, was = week.now[key], Page("", week.before[week.was[key].path])
        assert now.path == week.was[key].path and now.body == was.body == f"{key}: ours\n", "our words stay where they are"
        assert {**now.head, "joplin_seen": ""} == {**was.head, "joplin_seen": ""} and now.seen == other.seen != was.seen


@pytest.mark.rule
def test_what_left_joplin_stays_here(week, harbor):
    for k in ("J trashes", "J wipes", "J marks conflict", "in the old shed", "we edit, J trashes"):
        path = week.now[k].path
        assert week.files[path] == week.before[path] and week.second.about(path), k
    assert not week.second.about("we-delete-j-trashes"), "gone on both sides is no news"


@pytest.mark.live
def test_a_page_with_uncommitted_words_is_left_alone(week, harbor):
    for k in ("half done here", "half done, J edits"):
        path = week.now[k].path
        assert week.files[path] == week.before[path] and week.second.about(path) and harbor.ids[k] not in week.beside, k
    assert sorted(week.status.splitlines()) == sorted(week.dirty.splitlines()), "what was half done is half done, and nothing else is"
    assert "FOREIGN" not in week.notes.git("log", "--all", "-p", "--no-color", "--format=")


@pytest.mark.rule
def test_the_counts_and_the_commit_of_the_week(week, harbor):
    each = week.second.each()
    assert sum(each.values()) == len(week.rows)
    want = {"new": 2, "changed": 18, "both": 3, "deleted": 4, "uncommitted": 2}
    assert {k: each.get(k, 0) for k in want} == want
    assert week.second.counts["gone"] == 5
    normal = len(week.rows) - each["trash"] - each["conflict"] - each["no_notebook"]
    # Of the filled profile two rows were made with SQL in a copy only, so here they are ordinary notes.
    assert (each["trash"], each["conflict"], each["no_notebook"]) == (3 + 4, 2 + 1, 1) and "encrypted" not in each
    assert each["ours"] and each["same"] + each["ours"] == normal - sum(want.values())
    assert week.notes.git("rev-parse", f"{week.head}~").strip() == week.start and week.second.commit == week.head
    touched = {p for p in {*week.before, *week.files} if week.before.get(p) != week.files.get(p)}
    assert week.notes.changed(week.head) == touched


@pytest.mark.live
def test_the_weeks_after(week, harbor):
    """Each version is reported once, a version thrown away stays away, and a note that comes out of the trash is the same page."""
    h, notes = harbor, week.notes
    quiet = notes.take(h)
    assert quiet.commit is None and notes.files() == week.files and notes.head() == week.head
    assert not {"new", "changed", "both"} & set(quiet.each()) and not quiet.about("both-edit")
    assert quiet.about(week.now["J wipes"].path), "a note that is gone is named until its page is deleted"
    # We read Joplin's versions, throw them away, commit what was half done, and delete the page of a note that is gone.
    for pages in notes.beside().values():
        for p in pages:
            (notes.at / p.path).unlink()
    (notes.at / week.now["J wipes"].path).unlink()
    week.box.commit(notes.at, "tidied")
    # Joplin takes a note out of the trash, and one that we threw away changes once more.
    h.change("J trashes", deleted_time=0), h.change("both edit", body="theirs again\n")
    settle(h)
    now, folders = rows(h), rows(h, "folders")
    got = notes.take(h)
    beside, pages = notes.beside(), by_key(h, notes)
    assert set(beside) == {h.ids["both edit"], h.ids["half done, J edits"]}, "only what is new"
    assert [p.fields() for p in beside[h.ids["both edit"]]] == [fields(now[h.ids["both edit"]], folders)] and pages["both edit"].body == "both edit: ours\n"
    assert pages["J trashes"].path == week.was["J trashes"].path and pages["J trashes"].fields() == fields(now[h.ids["J trashes"]], folders) and not got.about(pages["J trashes"].path)
    assert not got.about("j-wipes") and got.each()["both"] == 2 and "uncommitted" not in got.counts
    assert notes.take(h).commit is None


@pytest.mark.rule
def test_a_page_that_somebody_copied(box, harbor, still):
    """Two pages carry one id. The first by path is the note, and the other one is a person's, which nothing touches."""
    notes = Notes(box)
    notes.take(still)
    path = {k: notes.pages()[harbor.ids[k]].path for k in ("code", "table")}
    put(notes.at / "zz/copy.md", (notes.at / path["code"]).read_bytes() + b"more\n")  # After its original.
    put(notes.at / "aa/copy.md", (notes.at / path["table"]).read_bytes())  # Before it.
    box.commit(notes.at, "copies")
    first, others = {"code": path["code"], "table": "aa/copy.md"}, ["zz/copy.md", path["table"]]
    before = notes.files()
    got = notes.take(still)
    assert got.commit is None and notes.files() == before and all(got.about(o) for o in others)
    p = copy(still, box.root / "tmp/p")
    sql(p, *(("update notes set body='changed there' where id=?", (harbor.ids[k],)) for k in first))
    got = notes.take(p)
    after = notes.files()
    assert got.each()["changed"] == 2 and "new" not in got.counts and "both" not in got.counts and all(got.about(o) for o in others)
    assert {f for f in {*before, *after} if before.get(f) != after.get(f)} == set(first.values())
    assert all(Page(f, after[f]).body == "changed there" for f in first.values())

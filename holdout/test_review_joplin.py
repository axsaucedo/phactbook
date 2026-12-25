"""The faults that a second review found in the import from Joplin and the way back. The answers are in ADR-002, "Nothing is lost in silence".

Joplin's own client makes the notes. SQL makes only the rows that the client refuses to make, and each such place says so.
"""
import re
from pathlib import Path

import pytest

from harbor import DEAD, Got, Harbor, Notes, copy, fields, rows, sql
from joplin_ref import CLIENT, Profile
from refs import edit, put

BOOK = "Zebra & Play!"
NAMES = "zebra|жажда"  # One of them is in each title and each notebook, so an error that holds a title holds one of them.


@pytest.fixture(scope="module")
def shelf(tmp_path_factory):
    """A small profile at three moments. still: as it was. later: two notes went to the trash. deep: a note lies too deep for the path of a file."""
    if not CLIENT.exists():
        pytest.skip(f"not run: the reference {CLIENT} is not here")
    h = Harbor(Path(tmp_path_factory.mktemp("shelf")).resolve() / "live")
    notes = {"plain": {}, "folded": {}, "no title": {}, "people": {"author": "Ann"}, "web": {"source_url": "https://example.invalid/a", "markup_language": 2},
             "task": {"is_todo": 1, "todo_due": 1_700_000_000_789}, "task in quotes": {"is_todo": 1}, "task yes": {"is_todo": 1}, "book": {}, "went": {}, "went with words": {}}
    with h.server():
        for key, more in notes.items():
            h.note(key, BOOK, f"Zebra {key}", f"text of {key}\n", **more)
        h.note("russian", BOOK, "Жажда", "text\n")
        h.note("lost", BOOK, "Zebra lost"), h.change("lost", parent_id=DEAD)
        h.note("conflict", BOOK, "Zebra conflict"), h.change("conflict", is_conflict=1)
        h.note("lost in the bin", BOOK, "Zebra bin"), h.change("lost in the bin", parent_id=DEAD), h.trash("lost in the bin")
        h.attach("knot.png", b"x")
        h.book("Zebra shelf")
        h.still = h.copy(h.dir.parent / "still")
        h.trash("went"), h.trash("went with words"), h.book("Zebra cupboard")
        h.later = h.copy(h.dir.parent / "later")
        h.note("deep", "/".join(f"Zebra {n} " + "z" * 92 for n in range(12)), "Zebra deep")
        h.deep = h.copy(h.dir.parent / "deep")
        yield h


def paths(notes, shelf):
    return {k: p.path for k, i in shelf.ids.items() if (p := notes.pages().get(i))}


def form(notes, path, old, new):
    """The same front matter as another program writes it."""
    at = notes.at / path
    text, n = re.subn(old, lambda m: m.expand(new), at.read_text(), count=1, flags=re.M)
    assert n == 1, (path, old)
    at.write_text(text)


@pytest.mark.live
def test_front_matter_in_another_form_of_yaml_is_kept_or_named(box, shelf):
    """Other editors write YAML in other ways. What Joplin gets is read from its rows. A value arrives, or the export names the page and the key."""
    notes = Notes(box)
    notes.take(shelf.still)
    at = paths(notes, shelf)
    form(notes, at["folded"], r'^title: "(.*)"$', r"title: >-\n  \1")
    form(notes, at["no title"], r"^title: .*\n", "")
    form(notes, at["people"], r'^author: "Ann"$', r"author:\n  - Ann\n  - Bob")
    form(notes, at["web"], r'^source: "(.*)"$', r"source:\n  - \1")
    form(notes, at["web"], r"^markup: 2$", "markup: '2'")
    form(notes, at["task"], r"^todo: true$", "todo: True")
    form(notes, at["task"], r"^due: (.*)$", r'due: "\1"')
    form(notes, at["task in quotes"], r"^todo: true$", 'todo: "TRUE"')
    form(notes, at["task yes"], r"^todo: true$", "todo: yes")
    form(notes, at["book"], r'^notebook: \["(.*)"\]$', r"notebook:\n  - \1")
    put(notes.at / "winds/own.md", "---\ntitle: Own\nauthor:\n  - Ann\n---\nof our own\n")
    box.commit(notes.at)
    shown = {p["path"]: p["title"] for p in box.json("pages", "notes")}
    said = box.json("export", "notes", box.root / "out")
    p = Profile(box.root / "tmp/p")
    p.run("batch", next(f for f in (box.root / "out").glob("*.txt") if "mkbook" not in f.read_text()))
    folders = rows(p, "folders")
    got = {n["body"].strip(): fields(n, folders) for n in rows(p).values()}
    note = lambda key: got[f"text of {key}"]
    named = lambda path, key: any(r["page"] == f"notes/{path}" and re.search(rf"\b{key}\b", r["message"]) for r in said["reports"])
    fine = {
        "a folded title": note("folded")["title"] == shown[at["folded"]] == "Zebra folded",
        "a title that is gone": note("no title")["title"] == shown[at["no title"]] != "",
        "a list of authors": {"Ann", "Bob"} <= set(re.findall(r"\w+", note("people")["author"])) or named(at["people"], "author"),
        "a list of one source": note("web")["source"] == "https://example.invalid/a" or named(at["web"], "source"),
        "a markup in quotes": note("web")["markup"] == 2,
        "todo: True": note("task")["todo"],
        "a time in quotes": note("task")["due"] == 1_700_000_000_789,
        'todo: "TRUE"': note("task in quotes")["todo"],
        "todo: yes": note("task yes")["todo"] or named(at["task yes"], "todo"),
        "a list of notebooks": note("book")["notebook"][1:] == [BOOK] or named(at["book"], "notebook"),
        "an author of our own page": got["of our own"]["author"] == "Ann" or named("winds/own.md", "author"),
        "no word about a page as kb writes it": not [r for r in said["reports"] if r["page"] == f"notes/{at['plain']}"],
    }
    wrong = [k for k, v in fine.items() if not v]
    assert not wrong, "\n".join(wrong)


@pytest.mark.live
def test_quotes_around_an_id_make_no_second_page(box, shelf):
    """In YAML the quotes change nothing, so it is the page of the same note, with words that somebody added."""
    notes = Notes(box)
    first = notes.take(shelf.still).each()
    at = paths(notes, shelf)
    for key, quote in (("plain", '"'), ("people", "'")):
        form(notes, at[key], r"^joplin_id: (\w+)$", rf"joplin_id: {quote}\1{quote}")
        edit(notes.at / at[key], f"text of {key}\n", f"text of {key}\nand words of mine\n")
    form(notes, at["book"], r"^joplin_id: .*$", "joplin_id: [not, an, id]")
    box.commit(notes.at)
    files = notes.files()
    got = notes.take(shelf.still)
    assert got.about(at["book"]), "a page whose id cannot be read is named"
    assert not got.about(at["plain"]) and not got.about(at["people"]), got.reports
    assert (got.each().get("ours"), got.each()["same"]) == (2, first["new"] - 3), got.counts
    after = notes.files()
    assert {k: after[k] for k in files} == files and len(after) <= len(files) + 1, "only the note whose id cannot be read may come again"


@pytest.mark.live
def test_nobody_is_told_to_delete_a_page_with_words_of_their_own(box, shelf):
    """Two notes went to the trash of Joplin. One page is as it came, and the other holds the only copy of what was added here."""
    notes = Notes(box)
    notes.take(shelf.still)
    at = paths(notes, shelf)
    edit(notes.at / at["went with words"], "text of", "words of mine, and text of")
    box.commit(notes.at)
    got = notes.take(shelf.later)
    assert got.counts["gone"] == 2
    [mine], [other] = got.about(f"{at['went with words']}\""), got.about(f"{at['went']}\"")
    assert "Delete it" not in mine["message"] and mine["message"] != other["message"], mine
    assert "words of mine" in notes.files()[at["went with words"]].decode()


def quiet(said):
    """An error holds no title, no name made from one, not even in the code in which git writes it, and no SQL."""
    plain = re.sub(r"(?:\\[0-7]{3})+", lambda m: bytes(int(o, 8) for o in m[0].split("\\")[1:]).decode("utf-8", "replace"), said)
    assert not re.search(NAMES, plain, re.I) and not re.search(r"\bselect\b.*\bfrom\b", plain, re.I | re.S), plain


def stops(box, profile, ids, column=None):
    """The import ends before it writes, and says which row it is about."""
    notes = Notes(box, f"notes-{len(list(box.root.iterdir()))}")
    before = notes.files()
    r = box.run("import", profile.data, notes.name)
    said = r.stderr.decode()
    assert r.returncode in (2, 3) and not r.stdout, (column, r)
    assert notes.files() == before and notes.head() == notes.start and notes.clean()
    assert any(i in said for i in ids), ("no id in it", said)
    assert column is None or re.search(rf"\b{column}\b", said), (f"it does not name {column}", said)
    quiet(said)


def odd(box, shelf, statement, *values):
    p = copy(shelf.still, box.root / "tmp" / f"p{len(list(box.root.glob('tmp/*')))}")
    sql(p, (statement, values))
    return p


@pytest.mark.rule
def test_text_that_is_not_stored_as_text_stops_the_import(box, shelf):
    """An empty page in its place, and a comparison that says it is right, would be a loss that nobody sees. No client writes such a row, so SQL does."""
    note = shelf.ids["people"]
    for column in ("body", "title", "author"):
        stops(box, odd(box, shelf, f"update notes set {column}=? where id=?", b"Zebra in bytes", note), [note], column)
    book = shelf.books[BOOK]
    stops(box, odd(box, shelf, "update folders set title=? where id=?", b"Zebra in bytes", book), [book], "title")


@pytest.mark.rule
def test_bytes_that_are_not_utf_8_are_named_by_their_id(box, shelf):
    """With 800 notes nobody finds the one that stops the import otherwise. The client cannot write such bytes, so SQL does."""
    note = shelf.ids["people"]
    for column in ("body", "title"):
        stops(box, odd(box, shelf, f"update notes set {column}=cast(x'5a65627261ff41' as text) where id=?", note), [note], column)
    book = shelf.books[BOOK]
    stops(box, odd(box, shelf, "update folders set title=cast(x'5a65627261ff41' as text) where id=?", book), [book], "title")


@pytest.mark.live
def test_a_note_that_lies_too_deep_is_named_by_its_id(box, shelf):
    """Twelve notebooks of the client in each other, each with a name of 100 letters. No file system here takes that path."""
    stops(box, shelf.deep, [shelf.ids["deep"], *(i for path, i in shelf.books.items() if "zzz" in path)])


@pytest.mark.rule
def test_an_import_that_was_taken_back_says_how_the_notes_come_again(box, shelf):
    """The first evening: import, look, take it back with git, and import again."""
    notes = Notes(box)
    first = box.kb("import", shelf.still.data, "notes")
    assert "revert" not in first, "nothing was deleted yet"
    came = {p.path for p in notes.pages().values()}
    notes.git("revert", "--no-edit", "HEAD")
    removed = notes.head()
    again = box.kb("import", shelf.still.data, "notes")
    assert notes.pages() == {} and "revert" in again, again
    # What it says is true. The second import wrote only .gitattributes, and in the way that the revert wants it.
    notes.git("revert", "--no-commit", removed, ok=False), notes.git("add", "-A"), notes.git("commit", "-qm", "back")
    assert {p.path for p in notes.pages().values()} == came
    assert notes.take(shelf.still).each()["same"] == len(came)


@pytest.mark.rule
def test_no_error_of_an_import_holds_a_title(box, shelf):
    """Somebody may paste an error into a chat. Three ways in which one comes about while the names of pages are at hand."""
    said = {}

    def attempt(kind, notes):
        r = box.run("import", shelf.still.data, notes.name)
        said[kind] = r.stderr.decode()
        return r.returncode

    # The commit is made, and then a file has no place.
    notes = Notes(box, "one")
    folder = notes.at / "zebra-play"
    folder.mkdir(), folder.chmod(0o555)
    try:
        assert attempt("a folder that nobody may write to", notes) != 0
    finally:
        folder.chmod(0o755)
    # Git writes a name that is not ASCII in a code.
    notes = Notes(box, "two")
    hook = notes.at / ".git/hooks/pre-commit"
    put(hook, "#!/bin/sh\ngit diff --cached --name-only >&2\nexit 1\n"), hook.chmod(0o755)
    assert attempt("a hook that prints names", notes) == 3
    notes = Notes(box, "three")
    notes.take(shelf.still)
    page = notes.at / paths(notes, shelf)["plain"]
    page.chmod(0)
    try:
        attempt("a page that cannot be read", notes)
    finally:
        page.chmod(0o644)
    loud = []
    for kind, text in said.items():
        try:
            quiet(text)
        except AssertionError:
            loud.append(kind)
    assert not loud, (loud, said)


@pytest.mark.live
def test_each_live_note_that_is_left_out_is_named_by_its_id(box, shelf):
    """A note whose notebook is gone still shows in Joplin, and the text of a conflict may stand nowhere else. A count does not say which ones."""
    got = Notes(box).take(shelf.still)
    assert (got.each()["no_notebook"], got.each()["conflict"], got.each()["trash"]) == (1, 1, 1)
    assert {k: len(got.about(shelf.ids[k])) for k in ("lost", "conflict", "lost in the bin")} == {"lost": 1, "conflict": 1, "lost in the bin": 0}


@pytest.mark.live
def test_what_stays_in_joplin_is_said(box, shelf):
    """Notebooks without notes, the order of the notes, and the links to attachments."""
    def empty(p):
        used = {n["parent_id"] for n in rows(p).values()}
        return sum(1 for i, f in rows(p, "folders").items() if i not in used and not f["deleted_time"])

    known = {*Got.EACH, "notes", "gone", "attachments", "tags", "coordinates", "compared"}
    notes = Notes(box)
    said = [notes.take(p).said["counts"] for p in (shelf.still, shelf.later)]
    want = [empty(shelf.still), empty(shelf.later)]
    text = box.kb("import", shelf.still.data, Notes(box, "again").name)
    assert want[0] != want[1]
    # The ADR gives no name for this count.
    fine = {"a count of notebooks without notes": any([c.get(k) for c in said] == want for k in said[0] if k not in known),
            "the order of notes": re.search(r"\border\b", text), "kb check": "kb check" in text}
    wrong = [k for k, v in fine.items() if not v]
    assert not wrong, (wrong, want, said, text)


@pytest.mark.rule
def test_a_database_that_lacks_a_column_gives_no_sql(box, shelf):
    """An older client made it. No older client is here, so SQL takes the column away."""
    p = copy(shelf.still, box.root / "tmp/old")
    sql(p, ("drop view if exists tags_with_note_count",), ("alter table folders drop column deleted_time",))
    quiet(box.kb_error("import", p.data, Notes(box).name, code=2))


@pytest.mark.rule
def test_an_export_counts_what_it_leaves_behind(box):
    """Three of a kind are added to a base, and one number of the answer rises by three. The number of notes stays."""
    page, plain = "---\ntitle: T\nstatus: calm\n{}---\ntext\n", "# Plain\n\n<b>bold</b>\n"
    links = '<a href="c/d.md">d</a> <img src="pic.png"> <a href="gone.md">x</a> <a href="https://example.invalid/">w</a>\n'
    start = {"a.md": page.format(""), "b.md": plain, "c/d.md": "# D\n"}
    more = {"lines without a key": {"a.md": page.format("Remember the milk\nand the rope\nand the oars\n")}, "links in HTML": {"b.md": plain + links},
            "files that are no pages": {"x.txt": "text\n", "c/pic.png": b"\x89PNG", "c/list.csv": "a,b\n"}}

    def numbers(name, files):
        box.add(box.base(name, files))
        said = box.json("export", name, box.root / f"out-{name}")
        # The names are not in the ADR. A number may stand in counts or in a report.
        found = [("counts", k, v) for k, v in said["counts"].items() if k != "notes"]
        return said["counts"]["notes"], found + [("reports", "", int(x)) for r in said["reports"] for x in re.findall(r"\b\d+\b", r["message"])]

    notes, before = numbers("sea", start)
    silent = []
    for n, (kind, files) in enumerate(more.items()):
        now, after = numbers(f"sea-{'abc'[n]}", {**start, **files})
        assert now == notes
        if not any(x not in before and (x[2] == 3 or (*x[:2], x[2] - 3) in before) for x in after):
            silent.append(kind)
    assert not silent, silent

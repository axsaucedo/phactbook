"""Feature 2: the pages go back into Joplin through its own import, whole, and harm nothing that is there.

Joplin reads what kb wrote, on throwaway profiles, through the batch files that kb tells a person to use. Its rows are the truth.
"""
import re, types

import pytest

from harbor import DEAD, Notes, Page, copy, fields, ms, rows, sql
from joplin_ref import PRELOAD, Profile
from refs import Box, edit, put, tree

TABLES = ("notes", "folders", "tags", "note_tags", "resources")
LINK = re.compile(r":/([0-9a-f]{32})")
OWN = """# Trade winds

See [the pump](../work/restart-the-pump.md#top), [again](:/{code}) and [the web](https://example.invalid/work/restart-the-pump.md).

~~~
[no link](../work/restart-the-pump.md)
~~~

[lost](nowhere.md)
"""
# As kb note writes it.
THOUGHT = '---\ntitle: "Ask: who has the key?"\ncreated: 2026-12-20T07:08:09.123Z\nupdated: 2026-12-21T07:08:09.456Z\n---\nAsk: who has the key?\nToday.'


def batch(out, used):
    """The batch file for a profile in use makes a notebook first, the other one does not. Joplin takes only files that end in .md for notes."""
    files = {"mkbook" in f.read_text(): f for f in out.iterdir() if f.suffix != ".md"}
    assert len(files) == 2 and all(re.fullmatch(r"[0-9a-f]{32}\.md", f.name) for f in out.glob("*.md"))
    return files[used]


def into(profile, file):
    """What a person types. Returns what Joplin's status says after it."""
    return profile.run("batch", file)


def total(said):
    """The number of notes in the profile, by Joplin's status. Conflicts are not in it."""
    return int(re.search(r"^Note: \d+/(\d+)", said, re.M)[1])


@pytest.fixture(scope="module")
def trip(harbor, tmp_path_factory):
    """Notes that came from Joplin, some work on them here, and an export of all of it."""
    box = Box(tmp_path_factory.mktemp("trip").resolve())
    t = types.SimpleNamespace(box=box, notes=Notes(box), out=box.root / "Ana's way back")
    t.notes.take(harbor.still)
    t.path = {k: p.path for k, i in harbor.ids.items() if (p := t.notes.pages().get(i))}
    put(t.notes.at / "winds/own page.md", OWN.format(code=harbor.ids["code"]))
    put(t.notes.at / "winds/thought.md", THOUGHT)
    put(t.notes.at / ".gitignore", "secret*\n")
    t.notes.box.commit(t.notes.at, "ours")
    put(t.notes.at / "secret.md", "FOREIGN and ignored\n")
    edit(t.notes.at / t.path["code"], "Run this:", "Run that:")  # On disk, and not committed yet.
    # Pages that moved here lie in the notebooks that their folders name now. One was renamed only, and keeps its notebook with the exact name.
    t.moved = {}
    for k, to, book in (("groceries", "mine/ours here/list.md", ["mine", "ours here"]), ("hindi", "trip.md", []), ("slash book", "a-b-c/slash.md", ["a/b: C++"])):
        (t.notes.at / to).parent.mkdir(parents=True, exist_ok=True)
        (t.notes.at / t.path[k]).rename(t.notes.at / to)
        t.path[k], t.moved[to] = to, book
    put(t.notes.at / "top.md", "# At the top\n")
    # Joplin's version beside a page, as an import leaves it after a change on both sides.
    other = (t.notes.at / t.path["table"]).read_bytes().replace(b"joplin_id:", b"joplin_version_of:")
    put(t.notes.at / "work/tide-table.joplin-0a1b2c3d.md", other)
    for k in ("yes", "cafe 1"):
        edit(t.notes.at / t.path[k], "\njoplin_id", "\nmood: calm\njoplin_id")
    before = tree(t.notes.at)
    t.said = box.json("export", "notes", t.out.name, cwd=box.root)
    assert tree(t.notes.at) == before, "an export only reads the base"
    t.pages = [Page(f, d) for f, d in t.notes.files().items() if f.endswith(".md") and f != "secret.md" and ".joplin-" not in f]
    return t


def expected(trip, harbor):
    """Title -> the eleven fields as Joplin has to hold them, with each link as the title it leads to. Titles alone are not unique, so the time of creation goes with them."""
    title = {p.id: p.fields()["title"] for p in trip.pages if p.id}
    want = {}
    for p in trip.pages:
        if p.id:
            f = p.fields()
            want[f["title"], f["created"]] = {**f, "notebook": trip.moved.get(p.path, f["notebook"]), "body": LINK.sub(lambda m: f":/{title.get(m[1], '?')}", f["body"])}
    return want


def found(profile, new, folders):
    """The same from the rows of a profile, for these notes."""
    title = {i: n["title"] for i, n in new.items()}
    got = {}
    for n in new.values():
        f = fields(n, folders)
        got[f["title"], f["created"]] = {**f, "body": LINK.sub(lambda m: f":/{title.get(m[1], '?')}", f["body"])}
    assert len(got) == len(new)
    return got


def compare(trip, harbor, profile, new, flat=False):
    """Every page against the note it became. Returns the name of the new notebook."""
    folders = rows(profile, "folders")
    got = found(profile, new, folders)
    [root] = {f["notebook"][0] for f in got.values()}
    for f in got.values():
        del f["notebook"][0]
    want = expected(trip, harbor)
    own = {t: f for (t, _), f in got.items() if (t, f["created"]) not in want}
    wrong = {k[0][:40]: (name, v, got[k][name]) for k, w in want.items() for name, v in w.items() if (not flat or name != "notebook") and k in got and got[k][name] != v}
    assert not wrong and set(want) <= set(got), (wrong, set(want) - set(got))
    # The pages that never were in Joplin.
    assert set(own) == {"Trade winds", "Ask: who has the key?", "At the top"}
    thought = own["Ask: who has the key?"]
    assert (thought["body"], thought["created"], thought["updated"]) == ("Ask: who has the key?\nToday.", ms("2026-12-20T07:08:09.123Z"), ms("2026-12-21T07:08:09.456Z"))
    body = own["Trade winds"]["body"]
    pump = harbor.raw["note"][harbor.ids["code"]]["title"]
    assert f"[the pump](:/{pump}#top), [again](:/{pump}) and [the web](https://example.invalid/work/restart-the-pump.md)" in body, "links lead to the notes that the pages became"
    assert body.startswith("# Trade winds\n") and "[no link](../work/restart-the-pump.md)" in body, "code is no link"
    if not flat:
        assert own["Trade winds"]["notebook"] == thought["notebook"] == ["winds"] and own["At the top"]["notebook"] == []
    return root


def unharmed(before, profile):
    """Every column of every row that was there. Returns the rows of notes and notebooks that were not."""
    after = {t: rows(profile, t) for t in TABLES}
    for t in TABLES:
        assert {i: after[t].get(i) for i in before[t]} == before[t], (t, "something that was there has changed")
    return [{i: r for i, r in after[t].items() if i not in before[t]} for t in ("notes", "folders")]


@pytest.mark.live
def test_into_an_empty_profile_and_home_again(box, harbor, trip):
    """All fields, times to the millisecond, notebooks and links. The first real use: he goes back to Joplin."""
    p = Profile(box.root / "tmp/p")
    n = total(into(p, batch(trip.out, used=False)))
    assert n == trip.said["counts"]["notes"] == len(trip.pages) and trip.said["folder"] == str(trip.out)
    root = compare(trip, harbor, p, rows(p))
    folders = rows(p, "folders")
    assert [f["title"] for f in folders.values() if not f["parent_id"]] == [root], "all under one notebook, so that one deletion takes it back"
    assert re.search(r"\d\d.?\d\d", root), "with the time in its name"
    assert not any(n["deleted_time"] or n["is_conflict"] or n["encryption_applied"] for n in rows(p).values())
    # kb knows its own notes and leaves them out.
    got = Notes(box).take(p)
    assert got.each() == {"from_kb": n} and not got.reports


@pytest.mark.live
def test_a_profile_that_was_filled_from_kb_comes_in_when_asked(box, harbor, trip):
    """He went back to Joplin, works there, and leaves it once more. That profile is the only copy now."""
    p, notes = Profile(box.root / "tmp/p"), Notes(box)
    into(p, batch(trip.out, used=False))
    n = len(trip.pages)
    got = notes.take(p, "--with-exported")
    folders, now = rows(p, "folders"), rows(p)
    assert got.each() == {"new": n} and {i: x.fields() for i, x in notes.pages().items()} == {i: fields(r, folders) for i, r in now.items()}
    one = next(i for i, r in now.items() if r["title"] == "Restart the pump")
    sql(p, ("update notes set body='changed there' where id=?", (one,)))
    files, head = notes.files(), notes.head()
    plain = notes.take(p)
    assert plain.each() == {"from_kb": n} and plain.commit is None and not plain.reports and "gone" not in plain.counts, "not asked for, but still in Joplin"
    assert notes.files() == files and notes.head() == head
    assert notes.take(p, "--with-exported").each() == {"changed": 1, "same": n - 1} and notes.pages()[one].body == "changed there"


@pytest.mark.live
def test_into_the_profile_they_came_from(box, harbor, trip):
    """The command line client puts all notes into the one new notebook. The next import must not double the base."""
    p = copy(harbor.still, box.root / "tmp/p")
    before = {t: rows(p, t) for t in TABLES}
    said = into(p, batch(trip.out, used=True))
    new, books = unharmed(before, p)
    assert len(new) == len(trip.pages) == trip.said["counts"]["notes"]
    root = compare(trip, harbor, p, new, flat=True)
    assert f"{root}: {len(new)} notes" in said, "Joplin's own line with the number to compare"
    assert [f["title"] for f in books.values()] == [root] and {x["parent_id"] for x in new.values()} == set(books)
    pages, head = trip.notes.files(), trip.notes.head()
    got = trip.notes.take(p)
    assert got.each()["from_kb"] == len(trip.pages) and "new" not in got.counts and got.counts["notes"] == len(before["notes"]) + len(new)
    assert got.commit is None and trip.notes.files() == pages and trip.notes.head() == head


@pytest.mark.live
def test_as_the_desktop_app_takes_them(box, harbor, trip):
    """The app names no target notebook, and then the same library keeps the notebooks. The app itself is never started."""
    p = copy(harbor.still, box.root / "tmp/p")
    before, plain = {t: rows(p, t) for t in TABLES}, p.command
    p.command = lambda *a: [plain(*a)[0], "-r", str(PRELOAD.with_name("no-target.js")), *plain(*a)[1:]]
    into(p, batch(trip.out, used=False))
    p.command = plain
    new, books = unharmed(before, p)
    compare(trip, harbor, p, new)
    assert sum(not f["parent_id"] for f in books.values()) == 1


@pytest.mark.live
def test_only_what_changed_here(box, harbor, still):
    """Two notes and not eighty copies. A page that only moved holds what Joplin has."""
    notes = Notes(box)
    notes.take(still)
    path = {k: notes.pages()[i].path for k, i in harbor.ids.items() if i in notes.pages()}
    none = box.json("export", "notes", box.root / "none", "--changed")
    assert none["counts"]["notes"] == 0
    edit(notes.at / path["code"], "Run this:", "Run that:")
    (notes.at / "mine").mkdir(), (notes.at / path["table"]).rename(notes.at / "mine/tides.md")
    put(notes.at / "mine/new.md", f"# New\n\n[pump](../{path['code']}) and [rope](../{path['bare 1']})\n")
    box.commit(notes.at)
    said = box.json("export", "notes", box.root / "some", "--changed")
    assert said["counts"]["notes"] == 2
    [warned] = [r for r in said["reports"] if "mine/new.md" in str(r)]
    assert "buy-rope" in str(warned), "a link that leads out of the export is named"
    p = copy(still, box.root / "tmp/p")
    old = rows(p)
    into(p, batch(box.root / "some", used=True))
    assert sorted(n["title"] for i, n in rows(p).items() if i not in old) == ["New", "Restart the pump"]


@pytest.mark.rule
def test_what_does_not_survive_is_said(box, harbor, trip):
    """Joplin itself breaks a backslash before a line break in a title. All else that is lost is a link."""
    named = lambda reports, path: [str(r) for r in reports if path in str(r)]
    reports = trip.said["reports"]
    assert any(DEAD in r for r in named(reports, trip.path["links"])) and any(harbor.picture in r for r in named(reports, trip.path["picture"]))
    assert "nowhere.md" in "".join(named(reports, "winds/own page.md"))
    quiet = [trip.path[k] for k in ("code", "web", "windows path", "line break", "blank line", "quotes", "props", "groceries")]
    assert not any(named(reports, q) for q in quiet), "a warning about nothing hides the real ones"
    notes = Notes(box)
    p = copy(harbor.still, box.root / "tmp/p")
    sql(p, ("update notes set title=? where id=?", ("one\\\ntwo", harbor.ids["code"])))
    notes.take(p)
    assert len([r for r in reports if "mood" in str(r)]) == 1, "a key that Joplin has no place for is named once"
    path = notes.pages()[harbor.ids["code"]].path
    assert notes.pages()[harbor.ids["code"]].fields()["title"] == "one\\\ntwo"
    out = box.kb("export", "notes", box.root / "out")
    assert path in out
    for used in (False, True):
        assert str(batch(box.root / "out", used)) in out, "the command to type"
    book = re.search(r'mkbook "(.+)"', batch(box.root / "out", True).read_text())[1]
    assert str(len(notes.pages())) in out and book in out, "and the number to compare, with the notebook that Joplin's status gives it for"
    # Wikilinks stay as they are written, and that is said once.
    box.add(box.base("wiki", {"a.md": "# A\n\n[[b]] and [[b|again]]\n", "b.md": "# B\n\n[[a]]\n"}, 'links = "wiki"\n'))
    said = box.json("export", "wiki", box.root / "wikiout")
    assert len([r for r in said["reports"] if "wiki" in str(r).lower().replace("wiki/", "")]) == 1
    assert any("\n\n[[b]] and [[b|again]]\n" in f.read_text() for f in (box.root / "wikiout").glob("*.md"))


@pytest.mark.rule
def test_folders_that_take_no_export(box, trip):
    root = box.root
    put(root / "full/mine.md", "# Mine\n"), (root / "empty").mkdir(), put(root / "file", "x")
    (root / "link").symlink_to(root / "nowhere")
    trip.box.config.read_bytes()
    before = tree(root), tree(trip.notes.at)
    call = lambda *args, code: trip.box.kb_error("export", *args, code=code)
    for target in ("full", "empty", "file", "link"):
        call("notes", root / target, code=3)
    call("notes", root / 'a "good" name', code=3)
    call("notes", root / "two\nlines", code=3)
    call("notes", trip.notes.at / "out", code=3)
    for args in (["notes"], [], ["nobody", root / "x"], ["notes", root / "x", "more"], ["notes", root / "x", "--everything"], ["notes", ""], ["notes", root / "no such/x"]):
        call(*args, code=2)
    assert (tree(root), tree(trip.notes.at)) == before, "nothing is left of a refused export"

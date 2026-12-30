"""kb import and kb export against Joplin's own client, run live on throwaway profiles. Its raw export says what a profile holds,
and its import through a batch file says what an export of ours is worth. Spikes 01 to 03 say where the client itself is wrong."""
import hashlib
import json
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import unicodedata
from datetime import datetime, timedelta, timezone

import pytest
from conftest import KB, Kb, need, put
from joplin_ref import CLIENT, Profile, parse_raw
from settle import settle
from test_look import DEEP, NEON, cells, screen
from test_write import wait_for

live = pytest.mark.live  # Joplin's client says what is right
rule = pytest.mark.rule  # ADR-002
SUM = ("new", "same", "changed", "ours", "both", "deleted", "uncommitted", "trash", "conflict", "encrypted", "no_notebook", "from_kb")
E, E2 = chr(0xE9), "e" + chr(0x301)
SECRET = "Zebra"  # in the title and the text of each note, and never in an error message


def iso(ms):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


class Joplin:
    """A throwaway profile with its server running."""

    def __init__(self, profile):
        self.p, self.api, self.made = profile, profile.api, 0

    def book(self, title, parent=""):
        return self.api("POST", "/folders", {"title": title, "parent_id": parent})["id"]

    def note(self, title, body, parent, **more):
        self.made += 1
        times = {"user_created_time": 1600000000000 + self.made * 1001, "user_updated_time": 1650000000000 + self.made * 1001}
        return self.api("POST", "/notes", {"title": title, "body": body, "parent_id": parent, **times, **more})["id"]

    def change(self, note, **fields):
        self.api("PUT", f"/notes/{note}", fields)

    def copy(self, folder):
        """The same profile at rest, for the client's own commands and for SQL."""
        settle(self.p)
        # The server still writes a little, so SQLite copies the database and not the file system.
        shutil.copytree(self.p.dir, folder, ignore=shutil.ignore_patterns("database.sqlite*"))
        copy = Profile(folder, new=False)
        source, target = sqlite3.connect(f"file:{self.p.data}/database.sqlite?mode=ro", uri=True, timeout=10), sqlite3.connect(copy.data / "database.sqlite")
        source.backup(target)
        source.close()
        target.close()
        return copy


def sql(profile, *statements):
    con = sqlite3.connect(profile.data / "database.sqlite")
    for s in statements:
        con.execute(*s) if isinstance(s, tuple) else con.execute(s)
    con.commit()
    con.close()


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    need(CLIENT.exists() and shutil.which("node"), "joplin")
    p = Profile(tmp_path_factory.mktemp("joplin") / "a")
    with p.server():
        yield Joplin(p)


def notes(kb, name="notes", rules=""):
    root = kb.base(name, {}, rules=rules)
    kb("add", root, "--notes", "--name", name)
    return root


def take(kb, profile, *more, base="notes", **options):
    said = kb.json("import", profile.data, base, *more, **options)
    c = said["counts"]
    assert set(said) == {"commit", "counts", "reports"} and sum(c[k] for k in SUM) == c["notes"], said
    said["sum"] = {k: c[k] for k in SUM if c[k]}
    return said


def page(path):
    """A page by the rules of spike 02 and not by our code: JSON strings behind keys, and the body behind the first closing line."""
    head, _, body = path.read_bytes()[4:].partition(b"\n---\n")
    out = {"body": body.decode()}
    for line in head.decode().split("\n"):
        k, _, v = line.partition(": ")
        out[k] = json.loads(v) if v[:1] == '"' or k in ("notebook", "todo", "markup") else v
    return out


def pages(root):
    """Joplin's id to the path, and all other pages."""
    ids, rest = {}, []
    for f in sorted(root.rglob("*.md")):
        p = page(f) if f.read_bytes().startswith(b"---\n") else {}
        path = str(f.relative_to(root))
        ids.update({p["joplin_id"]: path}) if "joplin_id" in p else rest.append(path)
    return ids, rest


def tree(root):
    return {str(f.relative_to(root)): f.read_bytes() for f in root.rglob("*") if f.is_file() and ".git" not in f.relative_to(root).parts}


def state(folder):
    """Each name with its inode, size, times and hash."""
    out = {}
    for f in [folder, *sorted(folder.rglob("*"))]:
        s = f.lstat()
        out[str(f.relative_to(folder))] = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else "")
    return out


def notebook(raw, i):
    path = []
    while i:
        path.insert(0, raw["folder"][i]["title"])
        i = raw["folder"][i]["parent_id"]
    return path


def fields(p):
    """What a page holds, in the words of the raw export."""
    return {"title": p["title"], "body": p["body"], "is_todo": str(int(p.get("todo", False))), "author": p.get("author", ""), "source_url": p.get("source", ""),
            "todo_due": p.get("due", ""), "todo_completed": p.get("done", ""), "markup_language": str(p.get("markup", 1)),
            "user_created_time": p["created"], "user_updated_time": p["updated"]}


def exported(raw, note):
    out = {k: note[k] for k in ("title", "body", "is_todo", "author", "source_url", "markup_language", "user_created_time", "user_updated_time")}
    return {**out, **{k: iso(int(note[k])) if note[k] != "0" else "" for k in ("todo_due", "todo_completed")}}


def wide(j):
    """The made-up notes of spike 02: the texts and titles that break a round trip, and one of each kind that is left out."""
    book = j.book("Book")
    slash, lower, deep, twins = j.book("a/b: C++"), j.book("book"), j.book("Deep", j.book("Inner", book)), [j.book("Twin"), j.book("Twin")]
    gone = j.book("Gone")
    for body in ("", "\n", "\n\n text \n\n\n", "a\nb", "one\r\ntwo\r\n", "one\r\ntwo\nthree\rfour", "---\ntitle: other\njoplin_id: 0123\n---\ntext\n", "---\n", "---",
                 "text\n\nid: 0123456789abcdef0123456789abcdef\ntype_: 1", "  text \t ", chr(0xFEFF) + "text", "a" + chr(0) + "b", "a" + chr(1) + chr(27) + chr(0x2028) + chr(0x85) + "b",
                 E + E2, "<<<<<<< a\n=======\n>>>>>>> b\n", "$Id$", "0123456789abcde\n" * 65536):
        j.note("body", body, book)
    for title in ("Same name", "same NAME", "Same name", "caf" + E, "caf" + E2, "stra" + chr(0xDF) + "e", "strasse", "a/b\\c/../d", "..", "", "?!", "x" * 180, "x" * 179 + "y",
                  chr(0x1F600) * 180, chr(0x6F22) * 180, "say \"hi\" 'there' \\ # not: a comment", "yes", "0123", "one\ntwo", "x\n---\ny", "tab\tbed", "'single'",
                  "a" + chr(1) + chr(0x7F) + chr(0x85) + chr(0x2028) + chr(0xFEFF) + "b", "  t  ", "Index", "README", "Log", "CLAUDE", "Agents", "CON", "-rf", ".git"):
        j.note(title, "text", book)
    for at in (deep, slash, lower, *twins):
        j.note("Same name", "text", at)
    for more in ({}, {"todo_due": 1650000005678}, {"todo_completed": 1650000001234}, {"todo_completed": 1650000001234, "todo_due": 1650000001999}):
        j.note("Finished", "text", book, is_todo=1, **more)
    j.note("a note that was a to-do", "text", book, is_todo=0, todo_completed=1650000001234)
    j.note("html", "<p>x</p>", book, markup_language=2)
    j.note("author", "text", book, author="A: Writer \"x\"", source_url="https://example.invalid/a?b=c: d")
    j.note("author", "text", book, author="one\ntwo")
    j.note("zero", "text", book, user_created_time=0)
    j.note("late", "text", book, user_updated_time=4102444800123)
    placed = j.note("place", "text", book, latitude=52.12345678, longitude=13.5, altitude=3)
    j.note("link", f"[t](:/{placed}#part)", book)
    j.api("POST", f"/tags/{j.api('POST', '/tags', {'title': 'tag'})['id']}/notes", {"id": placed})
    j.p.attach("x.bin", b"x")
    trash = j.note("trash", "text", book)
    j.note("in the trash", "text", gone)
    j.api("DELETE", f"/folders/{gone}")
    j.api("DELETE", f"/notes/{trash}")
    j.change(j.note("conflict", "text", book), is_conflict=1)
    j.change(j.note("no notebook", "text", book), parent_id="0123456789abcdef0123456789abcdef")
    return j.note("encrypted", "text", book)


@live
def test_a_first_import_holds_what_joplins_own_export_holds(running, tmp_path):
    kb = Kb(tmp_path / "kb")
    root, encrypted = notes(kb), wide(running)
    at_rest = running.copy(tmp_path / "wide")
    # No sync is allowed here, so this row is made by hand, as Joplin's sync leaves it.
    sql(at_rest, ("update notes set encryption_applied=1, encryption_cipher_text='JED01', title='', body='' where id=?", (encrypted,)))
    before = state(at_rest.dir)
    said = take(kb, at_rest)
    assert state(at_rest.dir) == before  # not one byte, name or time of the profile moved
    at_rest.export("raw", tmp_path / "raw")
    raw = parse_raw(tmp_path / "raw")

    ids, rest = pages(root)
    assert set(ids) == set(raw["note"]) and rest == []
    wrong = []
    for i, path in ids.items():
        p, note = page(root / path), raw["note"][i]
        have, want = {**fields(p), "notebook": p["notebook"]}, {**exported(raw, note), "notebook": notebook(raw, note["parent_id"])}
        wrong += [(path, k, want[k][:60], have[k][:60]) for k in want if have[k] != want[k]]
    assert wrong == []
    assert said["sum"] == {"new": len(ids), "trash": 2, "conflict": 1, "encrypted": 1, "no_notebook": 1}
    assert (said["counts"]["compared"], said["counts"]["attachments"], said["counts"]["tags"], said["counts"]["coordinates"], said["counts"]["gone"]) == (len(ids), 1, 1, 1, 0)
    assert said["commit"] == kb.git(root, "rev-parse", "HEAD").strip() and kb.git(root, "rev-list", "--count", "HEAD") == "2\n" and kb.git(root, "status", "--porcelain") == ""

    # A name must hold on a disk that ignores letter case and Unicode form, and none may mean something else.
    keys = [unicodedata.normalize("NFD", unicodedata.normalize("NFD", p).casefold()) for p in ids.values()]
    assert len(keys) == len(set(keys)) and all(len(part.encode()) <= 140 for p in ids.values() for part in p.split("/"))
    assert not {p.rsplit("/")[-1] for p in ids.values()} & {"index.md", "log.md", "readme.md", "agents.md", "claude.md"}
    done = [p for p in ids.values() if "done" in page(root / p) and page(root / p).get("todo")]
    assert len(done) == 2 and all(p.startswith("archive/book/") for p in done) and sum(p.startswith("archive/") for p in ids.values()) == 2

    # What git keeps comes back whole, also for somebody whose git changes line ends.
    for autocrlf in ("true", "input"):
        kb.git(tmp_path, "-c", f"core.autocrlf={autocrlf}", "clone", "-q", root, tmp_path / autocrlf)
        assert tree(tmp_path / autocrlf) == tree(root)
    again = take(kb, at_rest)
    assert again["commit"] is None and again["counts"]["same"] == len(ids) and again["counts"]["new"] == 0 and len(again["reports"]) == 2 == sum("note" in r for r in again["reports"])

    # The next import does not write .gitattributes, and still keeps each byte where git is told to change line ends.
    kb.git(root, "config", "core.autocrlf", "true")
    sql(at_rest, "update notes set body = body || char(13, 10) || 'more' || char(13, 10) where encryption_applied = 0")
    more = take(kb, at_rest)
    assert more["counts"]["compared"] == more["counts"]["changed"] == len(ids) and kb.git(root, "status", "--porcelain") == ""


@pytest.fixture
def two(running, tmp_path):
    """A base after a first import, and the ids of its notes by title."""
    kb = Kb(tmp_path / "kb")
    root = notes(kb)
    work, home = running.book(f"Work {tmp_path.name}"), running.book(f"Home {tmp_path.name}")
    n = {}

    def add(*titles, **more):
        for t in titles:
            n[t] = running.note(t, f"first {SECRET}\n", work, **more)
    return kb, root, work, home, n, add


def body(path):
    return page(path)["body"]


def edit(path, old, new):
    data = path.read_bytes()
    assert old in data
    path.write_bytes(data.replace(old, new))


@live
def test_edits_on_both_sides_and_a_second_import(running, two):
    """The table of spike 02, on a profile whose server is running."""
    kb, root, work, home, n, add = two
    add("nothing", "J edits", "J renames", "J moves", "J deletes", "J deletes for good", "J only touches", "we edit", "we rename", "we move", "we delete", "we add a key",
        "both edit", "both edit the same", "we edit, J deletes", "we delete, J edits", "we move, J edits", "we move, J moves", "J marks conflict", "open here", "lost its mark")
    add("J finishes", is_todo=1)
    settle(running.p)
    first = take(kb, running.p)
    start = {t: root / pages(root)[0][i] for t, i in n.items()}
    w, h = start["nothing"].parent.name, f"home-{start['nothing'].parent.name[5:]}"
    assert first["counts"]["compared"] == first["sum"]["new"] >= len(n)

    running.change(n["J edits"], body="second\n")
    running.change(n["J renames"], title="another title")
    running.change(n["J moves"], parent_id=home)
    running.api("DELETE", f"/notes/{n['J deletes']}")
    running.api("DELETE", f"/notes/{n['J deletes for good']}", permanent=1)
    running.change(n["J finishes"], todo_completed=1650000001234)
    running.change(n["J only touches"], user_updated_time=1950000000000)
    running.change(n["both edit"], body="theirs\n")
    running.change(n["both edit the same"], body="agreed\n")
    running.api("DELETE", f"/notes/{n['we edit, J deletes']}")
    for t in ("we delete, J edits", "we move, J edits", "open here"):
        running.change(n[t], body="second\n")
    running.change(n["we move, J moves"], parent_id=home)
    running.change(n["J marks conflict"], is_conflict=1)
    added = running.note("J adds", "new", home)
    clash = running.note("NOTHING", "new", work, user_created_time=1000)  # an older note wants a name that is in use

    first_line = f"first {SECRET}".encode()
    for t, old, new in (("we edit", first_line, b"ours"), ("both edit", first_line, b"ours"), ("both edit the same", first_line, b"agreed"),
                        ("we edit, J deletes", first_line, b"ours"), ("we add a key", b"\njoplin_id", b"\ntags:\n  - x\njoplin_id"),
                        ("J moves", b"\njoplin_id", b"\nmood: good\njoplin_id"),
                        ("lost its mark", b'title: "lost its mark"', b"title: lost its mark")):
        edit(start[t], old, new)
    (root / "mine").mkdir()
    for t in ("we move", "we move, J edits", "we move, J moves"):
        start[t].rename(root / "mine" / start[t].name)
    start["we rename"].rename(root / w / "my-own-name.md")
    for t in ("we delete", "we delete, J edits"):
        start[t].unlink()
    put(root / w / "our-page.md", "no front matter\n")
    kb.commit(root)
    edit(start["open here"], first_line, b"open")

    settle(running.p)
    said = take(kb, running.p)
    at, rest = pages(root)
    P = lambda t: at.get(n[t])
    assert P("nothing") == f"{w}/nothing.md" and body(root / P("nothing")) == f"first {SECRET}\n"
    assert body(root / P("J edits")) == "second\n"
    assert P("J renames") == f"{w}/j-renames.md" and page(root / P("J renames"))["title"] == "another title"
    assert P("J moves") == f"{h}/j-moves.md" and not start["J moves"].exists() and b"\nmood: good\n" in (root / P("J moves")).read_bytes()
    for t in ("J deletes", "J deletes for good", "J marks conflict"):
        assert body(root / P(t)) == f"first {SECRET}\n"
    assert P("J finishes") == f"archive/{w}/j-finishes.md"
    assert page(root / P("J only touches"))["updated"] == iso(1950000000000)
    assert at[added] == f"{h}/j-adds.md" and at[clash] == f"{w}/nothing-{clash[:8]}.md"
    assert body(root / P("we edit")) == "ours\n" and P("we rename") == f"{w}/my-own-name.md" and P("we move") == "mine/we-move.md" and P("we delete") is None
    assert b"\ntags:\n  - x\n" in (root / P("we add a key")).read_bytes() and (root / w / "our-page.md").read_text() == "no front matter\n"
    assert body(root / P("both edit")) == "ours\n"
    beside = [r for r in rest if r.startswith(f"{w}/both-edit.joplin-")]
    assert [body(root / r) for r in beside] == ["theirs\n"]
    assert body(root / P("both edit the same")) == "agreed\n" and not [r for r in rest if "both-edit-the-same" in r]
    assert body(root / P("we edit, J deletes")) == "ours\n"
    late = [r for r in rest if r.startswith(f"{w}/we-delete-j-edits.joplin-")]
    assert [body(root / r) for r in late] == ["second\n"]
    assert P("we move, J edits") == "mine/we-move-j-edits.md" and body(root / P("we move, J edits")) == "second\n" and P("we move, J moves") == "mine/we-move-j-moves.md"
    assert body(root / P("open here")) == "open\n" and kb.git(root, "status", "--porcelain").split() == ["M", f"{w}/open-here.md"]
    s = said["sum"]
    assert (s["new"], s["changed"], s["ours"], s["both"], s["deleted"], s["uncommitted"], said["counts"]["gone"]) == (2, 8, 1, 2, 1, 1, 4)
    reported = {r["page"].removeprefix("notes/"): r["message"] for r in said["reports"] if "note" not in r}
    assert set(reported) == {P(t) for t in ("both edit", "J deletes", "J deletes for good", "J marks conflict", "we edit, J deletes", "open here")} | set(late)
    assert beside[0] in reported[P("both edit")]

    kb.git(root, "checkout", "-q", "--", P("open here"))
    third = take(kb, running.p)
    assert third["counts"]["changed"] == 1 and third["counts"]["both"] == 0
    fourth = take(kb, running.p)
    assert fourth["commit"] is None and fourth["counts"]["both"] == 0 and kb.git(root, "status", "--porcelain") == ""

    # What a person has dealt with does not come back, but a new version of it does.
    for r in beside + late:
        (root / r).unlink()
    kb.commit(root)
    assert take(kb, running.p)["commit"] is None
    running.change(n["both edit"], body="theirs again\n")
    running.change(n["we add a key"], body="second\n")
    settle(running.p)
    assert take(kb, running.p)["counts"]["both"] == 1
    at, rest = pages(root)
    assert [body(root / r) for r in rest if "both-edit.joplin-" in r] == ["theirs again\n"] and body(root / P("both edit")) == "ours\n"
    assert b"\ntags:\n  - x\n" in (root / P("we add a key")).read_bytes() and body(root / P("we add a key")) == "second\n"

    # Two pages with one id: the first by path is the note. A page that is deleted and not committed stays deleted.
    put(root / "zz" / "copy.md", (root / P("we edit")).read_bytes())
    start["nothing"].unlink()
    said = take(kb, running.p)
    assert [r["page"] for r in said["reports"] if "joplin_id" in r["message"]] == ["notes/zz/copy.md"] and not start["nothing"].exists() and said["counts"]["deleted"] == 3


@rule
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_an_import_keeps_words_that_git_was_told_to_look_away_from(running, two, flag):
    """Such a page is left alone, as any other that is not committed, and all else comes in."""
    kb, root, work, home, n, add = two
    add("hidden", "clean")
    settle(running.p)
    take(kb, running.p)
    at = pages(root)[0]
    hidden, clean = (root / at[n[t]] for t in ("hidden", "clean"))
    kb.git(root, "update-index", flag, hidden, clean)
    edit(hidden, f"first {SECRET}".encode(), b"ours, not committed")
    for t in ("hidden", "clean"):
        running.change(n[t], body="second\n")
    add("newcomer")
    settle(running.p)
    said = take(kb, running.p)
    assert "ours, not committed" not in kb.git(root, "show", f"HEAD:{at[n['hidden']]}")  # nobody asked for a commit of them
    assert body(hidden) == "ours, not committed\n" and body(clean) == "second\n" and n["newcomer"] in pages(root)[0]
    assert [said["sum"].get(k) for k in ("uncommitted", "changed", "new", "both")] == [1, 1, 1, None]
    assert [r["page"] for r in said["reports"] if "not committed" in r["message"]] == [f"notes/{at[n['hidden']]}"]


@rule
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_an_import_takes_line_ends_of_windows_for_no_uncommitted_change(running, two, flag):
    kb, root, work, home, n, add = two
    add("windows")
    settle(running.p)
    take(kb, running.p)
    path = root / pages(root)[0][n["windows"]]
    put(path.parent / ".gitattributes", "*.md text eol=crlf\n")
    kb.commit(root)
    path.unlink()
    kb.git(root, "checkout", "--", path)
    assert b"\r\n" in path.read_bytes() and kb.git(root, "status", "--porcelain") == ""
    kb.git(root, "update-index", flag, path)
    assert "uncommitted" not in take(kb, running.p)["sum"]


@rule
def test_an_import_deletes_no_page_that_a_sparse_checkout_left_out(running, two):
    kb, root, work, home, n, add = two
    add("left out")
    settle(running.p)
    take(kb, running.p)
    path = root / pages(root)[0][n["left out"]]
    kb.git(root, "update-index", "--skip-worktree", path)
    path.unlink()
    said = take(kb, running.p)
    assert said["commit"] is None and "uncommitted" not in said["sum"] and not path.exists()
    assert kb.git(root, "ls-files", "-v", "--", path).startswith("S ")


@live
def test_a_page_whose_id_was_rewritten_keeps_its_words(running, two):
    kb, root, work, home, n, add = two
    names = ("double", "single", "broken", "quoted key", "kept", "ours, then gone", "gone")
    add(*names)
    settle(running.p)
    take(kb, running.p)
    at = {t: root / pages(root)[0][i] for t, i in n.items()}
    start = tree(root)
    for t, old, new in (("double", "joplin_id: {}", 'joplin_id: "{}"'), ("single", "joplin_id: {}", "joplin_id: '{}'"), ("broken", "joplin_id: {}", "joplin_id:\n  - {}"),
                        ("quoted key", "joplin_id: {}", '"joplin_id": {}')):
        edit(at[t], old.format(n[t]).encode(), new.format(n[t]).encode())
    for t in ("double", "single", "ours, then gone"):
        edit(at[t], f"first {SECRET}".encode(), b"my own words")
    kb.commit(root)
    for t in ("ours, then gone", "gone"):
        running.api("DELETE", f"/notes/{n[t]}")
    settle(running.p)
    said = take(kb, running.p)
    reported = {r["page"]: r["message"] for r in said["reports"] if r["page"]}
    P = lambda t: "notes/" + str(at[t].relative_to(root))
    assert (said["sum"]["ours"], said["sum"]["new"], said["counts"]["gone"]) == (2, 2, 2) and set(reported) == {P(t) for t in names[2:4] + names[5:]}
    assert all("joplin_id" in reported[P(t)] for t in ("broken", "quoted key"))
    assert "elete it" in reported[P("gone")] and "elete it" not in reported[P("ours, then gone")] and "changed here" in reported[P("ours, then gone")]
    assert all((root / f).exists() for f in start)


@live
def test_the_way_back_after_an_import_was_reverted(running, two):
    kb, root, work, home, n, add = two
    add("one", "two")
    settle(running.p)
    take(kb, running.p)
    made = pages(root)[0].values()
    kb.git(root, "revert", "--no-edit", "HEAD")
    gone = kb.git(root, "rev-parse", "HEAD")
    text = kb("import", running.p.data, "notes").out
    assert pages(root) == ({}, []) and "deleted here" in text and "revert" in text
    [command] = [line.strip() for line in text.splitlines() if line.strip().startswith("git -C ")]
    out = subprocess.run(["sh", "-c", command], cwd=kb.folder, env=kb.env, capture_output=True, text=True, check=True).stdout
    commit = out.split()[0]
    assert gone.startswith(commit) and set(re.findall(r"^.+\.md$", out, re.M)) == set(made)
    kb.git(root, "revert", "--no-edit", commit)
    text = kb("import", running.p.data, "notes").out
    assert "deleted here" not in text and "revert" not in text and n["one"] in pages(root)[0]


@live
@pytest.mark.parametrize("at", ["before the hooks", "journal written", "branch moved", "page half written", "page written", "staging in place"])
def test_a_kill_in_the_middle_of_an_import(running, two, at):
    """It adds, changes and moves pages when it dies. A repeat ends in the same files as an import that nobody disturbed."""
    kb, root, work, home, n, add = two
    add("stays", "changes", "moves", "changes too")
    settle(running.p)
    take(kb, running.p)
    calm = notes(kb, "calm")
    take(kb, running.p, base="calm")
    running.change(n["changes"], body="second\n")
    running.change(n["changes too"], title="other")
    running.change(n["moves"], parent_id=home)
    running.note("added", "new\n", home)
    settle(running.p)
    flag = kb.folder / "paused"
    p = subprocess.Popen([KB, "import", running.p.data, "notes"], env={**kb.env, "KB_PAUSE": f"{at}={flag}"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    wait_for(flag, p)
    p.send_signal(signal.SIGKILL)
    p.communicate()
    flag.unlink()
    said, whole = take(kb, running.p), take(kb, running.p, base="calm")
    assert tree(root) == tree(calm) and kb.git(root, "rev-parse", "HEAD^{tree}") == kb.git(calm, "rev-parse", "HEAD^{tree}")
    assert whole["counts"]["new"] == 1 and whole["counts"]["changed"] == 3 and said["counts"]["new"] in (0, 1)
    assert kb.git(root, "status", "--porcelain") == "" and kb.git(root, "rev-list", "--count", "HEAD") == "3\n"
    assert [f.name for f in (root / ".git/kb").iterdir()] == ["lock"] and not list((root / ".git").glob("*.lock"))


@live
def test_an_import_while_the_server_writes(running, two):
    """Title and body of a note carry the same letter, so a read that mixes two moments shows."""
    kb, root, work, home, n, add = two
    ids = [running.note("a", "a" * 200_000, work) for _ in range(6)]
    settle(running.p)
    stop, wrote, failed = threading.Event(), [0], []

    def writer():
        while not stop.is_set():
            letter = chr(98 + wrote[0] % 25)
            try:
                running.change(ids[wrote[0] % 6], title=letter, body=letter * 200_000)
                wrote[0] += 1
            except OSError as e:
                failed.append(e)
    thread = threading.Thread(target=writer)
    thread.start()
    try:
        changed = 0
        for _ in range(8):
            said = take(kb, running.p)
            changed += said["counts"]["changed"]
            at = pages(root)[0]
            for i in ids:
                p = page(root / at[i])
                assert set(p["body"]) == {p["title"]} and len(p["body"]) == 200_000
    finally:
        stop.set()
        thread.join()
    assert failed == [] and wrote[0] > 8 and changed > 0
    settle(running.p)
    take(kb, running.p)
    rows = {r["id"]: r["title"] for r in running.copy(kb.folder / "tmp/after").rows("notes")}
    assert {i: page(root / p)["title"] for i, p in pages(root)[0].items() if i in ids} == {i: rows[i] for i in ids}


@rule
def test_what_an_import_refuses(running, two, tmp_path):
    kb, root, work, home, n, add = two
    add(f"{SECRET} one")
    p = running.copy(tmp_path / "rest")
    db = p.data / "database.sqlite"

    def refused(profile, base, code, *words):
        before, commit = state(p.dir), kb.git(root, "rev-parse", "HEAD")
        r = kb("import", profile, base, code=code)
        assert r.out == "" and all(w in r.err for w in words) and SECRET.lower() not in r.err.lower(), r.err
        assert state(p.dir) == before and kb.git(root, "rev-parse", "HEAD") == commit
    refused(tmp_path, "notes", 2, "database.sqlite")
    refused(p.data, "nowhere", 2)
    for name, rules in (("with-index", 'index = "a.md"\n'), ("with-log", 'log = "a.md"\n')):
        kb("add", kb.base(name, {"a.md": "x\n"}, rules=rules))
        refused(p.data, name, 3)
    kb("add", kb.base("theirs", {"a.md": "x\n"}), "--accept")
    refused(p.data, "theirs", 3)
    kb.git(root, "remote", "add", "origin", "https://example.invalid/x")
    refused(p.data, "notes", 3, "--allow-remote")
    assert take(kb, p, "--allow-remote")["commit"]
    kb.git(root, "remote", "remove", "origin")

    # A file that somebody left open stands in the way of the import: named without its title.
    sql(p, "update notes set title = title || ' two', body = 'changed'")
    hook = root / ".git/hooks/pre-commit"
    put(hook, "#!/bin/sh\ngit diff --cached --name-only >&2\nexit 1\n")
    hook.chmod(0o755)
    refused(p.data, "notes", 3, "hook")
    hook.unlink()

    # A program that dies while it writes leaves a journal beside the database.
    crash = ("import os,sqlite3,sys\nc=sqlite3.connect(sys.argv[1],isolation_level=None)\nc.execute('pragma cache_size=5')\nc.execute('pragma cache_spill=5')\nc.execute('begin')\n"
             "c.execute(\"update notes set body=body||hex(zeroblob(200000))\")\nos._exit(0)")
    subprocess.run([sys.executable, "-c", crash, db], check=True)
    assert (p.data / "database.sqlite-journal").exists()
    refused(p.data, "notes", 3, "Start Joplin")
    con = sqlite3.connect(db)
    con.execute("pragma journal_mode=wal")
    con.close()
    refused(p.data, "notes", 3, "WAL")


@rule
def test_text_that_is_no_utf8_and_a_path_that_is_too_long_name_the_note(running, two, tmp_path):
    kb, root, work, home, n, add = two
    add("one", "two")
    p = running.copy(tmp_path / "rest")
    # Written by SQL: no client that we know writes such text.
    for table, column, row in (("notes", "body", n["two"]), ("notes", "title", n["two"]), ("folders", "title", work)):
        was = next(r[column] for r in p.rows(table) if r["id"] == row)
        sql(p, (f"update {table} set {column} = cast(x'5a656272618081' as text) where id = ?", (row,)))
        err = kb("import", p.data, "notes", code=3).err
        assert row in err and column in err and "UTF-8" in err and SECRET.lower() not in err.lower(), err
        sql(p, (f"update {table} set {column} = ? where id = ?", (was, row)))
    deep = work
    for i in range(12):
        deep = running.book(f"{SECRET} {i} " + "x" * 90, deep)
    low = running.note("low", "text", deep)
    running.note("Note", "text", work), running.note("merge", "text", work)  # titles that are words of our messages too
    p = running.copy(tmp_path / "deep")
    err = kb("import", p.data, "notes", code=3).err
    assert low in err and "parent_id" in err and SECRET.lower() not in err.lower(), err
    assert not list(root.rglob("*.md")) and kb.git(root, "status", "--porcelain") == ""
    running.api("DELETE", f"/notes/{low}", permanent=1)
    p = running.copy(tmp_path / "rest again")
    assert take(kb, p)["counts"]["compared"] > 1
    put(root / ".git/MERGE_HEAD", kb.git(root, "rev-parse", "HEAD"))
    sql(p, "update notes set body = 'changed'")
    assert "a merge is in progress" in kb("import", p.data, "notes", code=3).err


@rule
def test_no_error_of_an_import_holds_a_title(running, two, tmp_path):
    kb, root, work, home, n, add = two
    book = running.book("Zebrabook")
    note = running.note(f"{SECRET} " + chr(0x416) * 3, f"first {SECRET}\n", book)
    p = running.copy(tmp_path / "rest")

    def stops(code, *words):
        r = kb("import", p.data, "notes", code=code)
        log = root / ".git/kb-import.log"
        assert r.out == "" and all(w in r.err for w in (*words, str(log))) and SECRET.lower() not in r.err.lower() and chr(0x416) not in r.err and "\\3" not in r.err, r.err
        assert log.read_text()
        return log.read_text()
    hook = root / ".git/hooks/pre-commit"
    put(hook, "#!/bin/sh\ngit diff --cached --name-only >&2\ngit diff --cached >&2\nexit 1\n")
    hook.chmod(0o755)
    assert f"first {SECRET}" in stops(3, "a hook said no")
    hook.unlink()
    folder = root / "zebrabook"
    folder.mkdir()
    folder.chmod(0o555)
    stops(2, "landed as", "next import", "Permission denied")
    stops(2, "Permission denied")  # the repair of that one
    folder.chmod(0o755)
    kb("import", p.data, "notes")
    page = root / pages(root)[0][note]
    assert SECRET in page.read_text() and not (root / ".git/kb-import.log").exists()
    page.chmod(0)
    stops(2, "git")
    page.chmod(0o644)
    assert take(kb, p)["commit"] is None

    # The same text as a note, when somebody else is faster.
    sql(p, "update notes set body = 'changed'")
    flag = kb.folder / "paused"
    run = subprocess.Popen([KB, "import", p.data, "notes"], env={**kb.env, "KB_PAUSE": f"branch moved={flag}"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    wait_for(flag, run)
    page.write_text("by somebody else\n")
    flag.unlink()
    err = run.communicate()[1].decode()
    assert "changed by somebody else" in err and SECRET.lower() not in err.lower() and page.read_text() == "by somebody else\n"


@rule
def test_an_import_names_the_lock_that_a_killed_git_left(running, two):
    kb, root, work, home, n, add = two
    add(f"{SECRET} one")
    settle(running.p)
    head, lock = kb.git(root, "rev-parse", "HEAD"), root / ".git/refs/heads/main.lock"
    lock.touch()
    for _ in range(2):
        r = kb("import", running.p.data, "notes", code=3)
        assert "The file .git/refs/heads/main.lock is in the way. If no git is running, a killed one left it, and you may delete it." in r.err, r.err
        assert SECRET.lower() not in r.err.lower() and "update-ref" not in r.err and kb.git(root, "rev-parse", "HEAD") == head
    lock.unlink()
    assert take(kb, running.p)["counts"]["new"] >= 1


@rule
@pytest.mark.parametrize("table, column, value", [
    ("notes", "body", b"Zebra"), ("notes", "title", b"Zebra"), ("notes", "author", b"Zebra"), ("folders", "title", b"Zebra"), ("notes", "user_updated_time", "Zebra"),
    ("notes", "todo_due", b"1")])
def test_a_row_that_kb_cannot_read_stops_the_import(running, two, tmp_path, table, column, value):
    """No client that we know writes such rows, so SQL does."""
    kb, root, work, home, n, add = two
    add("one")
    p = running.copy(tmp_path / "rest")
    row = work if table == "folders" else n["one"]
    sql(p, (f"update {table} set {column} = ? where id = ?", (value, row)))
    r = kb("import", p.data, "notes", code=3)
    assert row in r.err and column in r.err and SECRET.lower() not in r.err.lower() and r.out == ""
    assert ("notebook" if table == "folders" else "note") in r.err and not list(root.rglob("*.md")) and kb.git(root, "status", "--porcelain") == ""


@rule
@pytest.mark.parametrize("table", ["notes", "folders"])
def test_an_id_that_is_no_id_of_joplin_stops_the_import(running, two, tmp_path, table):
    """The id of a note becomes a part of the name of its page. No client that we know writes such an id, so SQL does."""
    kb, root, work, home, n, add = two
    first, second = (running.note("index", f"first {SECRET}\n", work) for _ in range(2))  # this title takes the id into the name
    p = running.copy(tmp_path / "rest")
    beside = tmp_path / "beside.md"
    beside.write_text("ORIGINAL")
    # Going up from the root of the disk stays there, so this id names the file from wherever the page is written.
    out = "/" + "../" * 40 + str(beside)[1:-3]
    if table == "notes":
        sql(p, ("update notes set id = ? where id = ?", (out[:8] + "x", first)), ("update notes set id = ? where id = ?", (out, second)))  # the first takes the short name
    else:
        sql(p, ("update folders set id = '../x' where id = ?", (work,)), ("update notes set parent_id = '../x' where parent_id = ?", (work,)))
    before, commit = state(p.dir), kb.git(root, "rev-parse", "HEAD", ok=False)
    r = kb("import", p.data, "notes", code=3)
    assert r.out == "" and SECRET.lower() not in r.err.lower(), r.err
    assert beside.read_text() == "ORIGINAL" and not list(tmp_path.rglob("..md")) and not list(root.rglob("*.md"))
    assert state(p.dir) == before and kb.git(root, "rev-parse", "HEAD", ok=False) == commit and kb.git(root, "status", "--porcelain") == ""
    assert not (root / ".git/kb/tree").exists()


@rule
def test_hundreds_of_pages_land_at_once(running, two, tmp_path):
    kb, root, work, home, n, add = two
    p = running.copy(tmp_path / "rest")
    con = sqlite3.connect(p.data / "database.sqlite")
    con.execute("delete from notes")
    columns = [r[1] for r in con.execute("pragma table_info(notes)") if r[1] not in ("id", "title", "body", "parent_id")]
    con.close()
    settled = running.note("row", "x", work)
    source = running.copy(tmp_path / "row")
    row = next(r for r in source.rows("notes") if r["id"] == settled)
    con = sqlite3.connect(p.data / "database.sqlite")
    con.execute("delete from notes")
    con.executemany(f"insert into notes (id, title, body, parent_id, {', '.join(f'[{c}]' for c in columns)}) values (?, ?, ?, ?{', ?' * len(columns)})",
                    [(f"{i:032x}", f"Note {i % 700}", f"text {i}\n" * 20, work, *(row[c] for c in columns)) for i in range(833)])
    con.commit()
    con.close()

    def calls(**want):
        trace = kb.folder / "trace"
        trace.unlink(missing_ok=True)
        said = take(kb, p, env={"GIT_TRACE2_EVENT": str(trace)})
        assert {k: said["counts"][k] for k in want} == want and kb.git(root, "status", "--porcelain") == ""
        return sum('"event":"start"' in line for line in trace.read_text().splitlines())
    counts = [calls(new=833, compared=833)]
    sql(p, "update notes set body = body || 'more' where rowid % 2", ("update notes set parent_id = ? where rowid % 5 = 0", (home,)))
    changed = next(iter(sqlite3.connect(p.data / "database.sqlite").execute("select count(*) from notes where rowid % 2 or rowid % 5 = 0")))[0]
    counts += [calls(changed=changed, same=833 - changed, compared=changed), calls(same=833)]
    assert changed > 400 and max(counts) <= 50, counts
    assert len(pages(root)[0]) == 833


def back(profile, folder, name):
    """Joplin's own import, and what its status then says."""
    said = profile.run("batch", folder / name)
    profile.export("raw", profile.dir / "raw")
    return parse_raw(profile.dir / "raw"), said


@live
def test_the_way_back_into_an_empty_profile_and_one_in_use(running, tmp_path):
    kb, j = Kb(tmp_path / "kb"), running
    root = notes(kb)
    book = j.book("Way back")
    deep = j.book("a/b: C++", book)
    target = j.note("target", "text\n", deep)
    for title in ("C:\\new\\readme", "one\ntwo", "a\rb", "  t  ", "", "say \"hi\""):
        j.note(title, "  body \r\n", book)
    j.note("to do", "text", book, is_todo=1, todo_due=1650000005678, todo_completed=1650000001234, author="A: W", source_url="https://example.invalid/a")
    j.note("html", f'<a href=":/{target}">t</a>', book, markup_language=2)
    j.note("code", f"~~~\n[t](:/{target})\n~~~\n", book)
    j.note("links", f"[t](:/{target}#part) and {target} as text [dead](:/{'0' * 32}) [web](https://example.invalid)\n", book)
    p = j.copy(tmp_path / "rest")
    sql(p, ("delete from notes where parent_id not in (?, ?)", (book, deep)))
    take(kb, p)
    put(root / "way-back/ours.md", "# Our own\n\n[t](a-b-c/target.md#part) [u](<a-b-c/target.md> \"x\") [r][d] `[t](a-b-c/target.md)` [out](../../x.md)\n\n[d]: a-b-c/target.md\n")
    put(root / "top.md", "---\ntitle: Top\ntags: [x]\n---\ntext\n")
    put(root / "archive/way-back/old.md", "old\n")
    edit(root / "way-back/to-do.md" if (root / "way-back/to-do.md").exists() else root / "archive/way-back/to-do.md", b"\n---\ntext", b"\nmood: good\n---\nedited")
    kb.commit(root)
    here = {f: page(root / f) for f in pages(root)[0].values()}

    before = tree(root)
    out, some = tmp_path / "Ana's way  back", tmp_path / "it's 'here'"  # Joplin reads both paths from a line of a batch file
    said = kb.json("export", "notes", out)
    assert set(said) == {"folder", "counts", "reports"} and said["folder"] == str(out) and said["counts"]["notes"] == len(here) + 3 and tree(root) == before
    reports = {r["page"]: r["message"] for r in said["reports"]}
    assert set(reports) == {"notes/way-back/links.md", "notes/way-back/ours.md", None} and "mood" in reports[None] and "0" * 32 in reports["notes/way-back/links.md"]
    empty = Profile(tmp_path / "empty")
    raw, told = back(empty, out, "into-empty.txt")
    stored = {r["id"]: r for r in empty.rows("notes")}  # the export cannot hold each title, and the rows can
    assert len(stored) == said["counts"]["notes"] and re.search(rf"\b{len(stored)}\b", told)
    by_title = {r["title"]: r for r in stored.values()}
    assert len(by_title) == len(stored) and {r["source_application"] for r in stored.values()} == {"kb"}
    top = next(f["title"] for f in raw["folder"].values() if not f["parent_id"])
    assert re.fullmatch(r"From kb \d{4}-\d\d-\d\d \d{6}", top)
    new = by_title["target"]["id"]
    for f, want in here.items():
        got = by_title[want["title"]]
        assert notebook(raw, got["parent_id"]) == [top, *want["notebook"]], f
        assert [iso(got["user_created_time"]), iso(got["user_updated_time"])] == [want["created"], want["updated"]], f
        assert [got["is_todo"], got["author"], got["source_url"], got["markup_language"]] == [int(want.get("todo", 0)), want.get("author", ""), want.get("source", ""), want.get("markup", 1)], f
        assert [iso(got[k]) if got[k] else None for k in ("todo_due", "todo_completed")] == [want.get("due"), want.get("done")], f
        if want["title"] not in ("links", "html", "code"):
            assert got["body"] == want["body"], f
    links = by_title["links"]["body"]
    assert f"[t](:/{new}#part) and {target} as text" in links and "[web](https://example.invalid)" in links
    assert new not in by_title["code"]["body"]  # ours leaves code alone, and Joplin's import then makes up an id there too
    assert by_title["html"]["body"] == f'<a href=":/{new}">t</a>'
    ours = by_title["Our own"]["body"]
    assert ours.startswith(f"# Our own\n\n[t](:/{new}#part) [u](<:/{new}> \"x\") [r][d] `[t](a-b-c/target.md)` [out](../../x.md)\n\n[d]: :/{new}\n"), ours
    assert by_title["Top"]["body"] == "text\n" and "tags" in reports[None] and notebook(raw, by_title["Top"]["parent_id"]) == [top]
    assert notebook(raw, by_title["old"]["parent_id"]) == [top, "Way back"]  # as the imported pages beside it

    # Into the profile they came from, only what is new or changed. The next import leaves the copies out, unless it is told.
    said = kb.json("export", "notes", some, "--changed")
    assert said["counts"]["notes"] == 4 and said["counts"]["unchanged"] == len(here) - 1
    old = {t: {r["id"]: r for r in p.rows(t)} for t in ("notes", "folders", "tags", "note_tags", "resources")}
    _, told = back(p, some, "into-used.txt")
    now = {t: {r["id"]: r for r in p.rows(t)} for t in old}
    assert all(now[t][i] == r for t in old for i, r in old[t].items()) and len(now["notes"]) == len(old["notes"]) + 4
    assert re.search(r"From kb \d{4}-\d\d-\d\d \d{6}: 4 notes", told), told
    said = take(kb, p)
    assert said["counts"]["from_kb"] == 4 and said["commit"] is None
    fresh = notes(kb, "fresh")
    said = take(kb, empty, "--with-exported", base="fresh")
    assert said["counts"]["new"] == len(stored) and take(kb, empty, "--with-exported", base="fresh")["counts"]["same"] == len(stored) and len(pages(fresh)[0]) == len(stored)

    # Without the word they are left out also when the base knows them, whatever has happened to them there or here.
    one, two, three = (by_title[t]["id"] for t in ("target", "to do", "links"))
    sql(empty, ("update notes set body = 'changed there' where id in (?, ?)", (one, two)), ("update notes set deleted_time = 1650000000000 where id = ?", (three,)))
    names = pages(fresh)[0]
    edit(fresh / names[two], b"edited", b"ours")
    (fresh / names[by_title["html"]["id"]]).unlink()
    kb.commit(fresh)
    before = tree(fresh)
    said = take(kb, empty, base="fresh")
    assert said["counts"]["from_kb"] == said["counts"]["notes"] == len(stored) and said["counts"]["gone"] == 0, said["counts"]
    assert said["commit"] is None and said["reports"] == [] and tree(fresh) == before
    line = next(x for x in kb("import", empty.data, "fresh").out.splitlines() if "kb exported" in x)
    assert "--with-exported" in line and str(len(stored)) in line
    said = take(kb, empty, "--with-exported", base="fresh")
    assert [said["counts"][k] for k in ("changed", "both", "deleted", "trash", "gone")] == [1, 1, 1, 1, 1]


@live
def test_the_front_matter_of_our_own_pages_never_stands_in_a_note(running, tmp_path):
    kb = Kb(tmp_path / "kb")
    root = kb.base("own", {
        "hand.md": chr(0xFEFF) + "---\ntitle: 'By hand'\ncreated: 2021-02-03\nupdated: 2022-02-03T04:05:06.789Z\nauthor: Ana\ncolour: red\ntags:\n  - x\n---\n\n# Below\n",
        "dots.md": "---\r\ntitle: Dots\r\n...\r\ntext\r\n",
        "rule.md": "---\n\nA line above is no front matter.\n\n---\n",
        "a-b/links.md": "---\ntitle: Links\nnotebook: [\"A & B\"]\n---\n[h](../hand.md)\n"})
    kb("add", root, "--accept", "--own", "--notes")
    text = "Buy rope\n\n---\nnot: front\n---\nend"
    said = kb.json("note", text)
    page = (root / said["page"][4:]).read_text()
    said = kb.json("export", "own", tmp_path / "out")
    [report] = said["reports"]
    assert report["page"] is None and report["message"].endswith(": colour, tags"), report
    empty = Profile(tmp_path / "empty")
    raw, _ = back(empty, tmp_path / "out", "into-empty.txt")
    rows = {r["title"]: r for r in empty.rows("notes")}
    assert set(rows) == {"By hand", "Dots", "rule", "Links", "Buy rope"}
    assert rows["Buy rope"]["body"] == text and iso(rows["Buy rope"]["user_created_time"]) == re.search(r"created: (\S+)", page)[1]
    assert rows["By hand"]["body"] == "\n# Below\n" and rows["By hand"]["author"] == "Ana" and rows["Dots"]["body"] == "text\r\n"
    assert [iso(rows["By hand"][k]) for k in ("user_created_time", "user_updated_time")] == ["2021-02-03T00:00:00.000Z", "2022-02-03T04:05:06.789Z"]
    assert rows["rule"]["body"].startswith("---\n\nA line above") and rows["Links"]["body"] == f"[h](:/{rows['By hand']['id']})\n"
    assert notebook(raw, rows["Links"]["parent_id"])[1:] == ["A & B"] and notebook(raw, rows["rule"]["parent_id"])[1:] == []


@rule
def test_what_an_export_refuses_and_leaves_out(kb, tmp_path):
    version = '---\ntitle: "T"\njoplin_version_of: 0123456789abcdef0123456789abcdef\njoplin_seen: 0123456789abcdef\n---\nx\n'
    root = kb.base("w", {"a.md": "# A\n", "a.joplin-01234567.md": version, ".gitignore": "secret.md\n", "bad.md": b"caf\xe9\n"})
    put(root / "secret.md", "x")
    kb("add", root, "--accept")
    (tmp_path / "there").mkdir()
    for to, code in ((tmp_path / "there", 3), (root / "in", 3), (tmp_path / "no/where", 2), (tmp_path / 'a "b"', 3), (tmp_path / "a\\b", 3), (tmp_path / "a\nb", 3)):
        assert kb("export", "w", to, code=code).out == ""
    assert not (root / "in").exists() and list((tmp_path / "there").iterdir()) == []
    said = kb.json("export", "w", "out")
    assert (said["counts"]["notes"], said["counts"]["versions"]) == (1, 1) and [r["page"] for r in said["reports"]] == ["w/bad.md"]
    assert sorted(f.suffix for f in (kb.folder / "out").iterdir()) == [".md", ".md", ".txt", ".txt"]


def marked(i, head, text="x\n"):
    return f"---\n{head}joplin_id: {i:032x}\njoplin_seen: 0123456789abcdef\n---\n{text}"


@rule
def test_the_export_says_which_keys_it_cannot_read(kb, tmp_path):
    files = {"work-play/list.md": marked(1, 'title: "List"\nauthor:\n  - Ann\nsource:\n- https://example.invalid/a\nnotebook:\n  - Work & Play!\n'),
             "work-play/fold.md": marked(2, "title: >-\n  Folded\n  title\ndue: soon\n"),
             "work-play/none.md": marked(3, "created: 2021-02-03 # about\n", "# A heading\n"),
             "work-play/todo.md": marked(4, 'title: "To do"\ntodo: True\ndue: "2021-02-03"\nmarkup: \'2\'\nauthor: \'It\'\'s "x"\'\n'),
             "work-play/yes.md": marked(5, 'title: "Yes"\ntodo: yes\nmarkup: html\nauthor: |\n  Ann\n  Bob\nupdated:\n  - 2021-02-03\n'),
             "work-play/kept.md": marked(6, 'title: "Kept"\nnotebook: ["Work & Play!"]\nauthor: ""\n'),
             "own.md": "---\ntitle: >-\n  Our\n  own\nauthor: [Ann, Bob]\n---\nx\n"}
    kb("add", kb.base("w", files), "--accept")
    said = kb.json("export", "w", tmp_path / "out")
    told = {r["page"]: re.findall(r"\b(?:title|created|updated|todo|due|done|author|source|markup|notebook)\b", r["message"].split(". ")[0]) for r in said["reports"]}
    assert told == {"w/work-play/list.md": ["author", "source", "notebook"], "w/work-play/fold.md": ["title", "due"], "w/own.md": ["author"],
                    "w/work-play/yes.md": ["updated", "todo", "author", "markup"]}
    raw = parse_raw(tmp_path / "out")
    by = {n["title"]: n for n in raw["note"].values()}
    shown = {r["path"]: r["title"] for r in kb.json("pages", "w")}
    assert set(by) == {"List", "Folded title", "A heading", "To do", "Yes", "Kept", "Our own"} == set(shown.values())
    assert {t: notebook(raw, n["parent_id"])[1:] for t, n in by.items()} == {**dict.fromkeys(by, ["Work & Play!"]), "Our own": []}
    todo = by["To do"]
    assert (todo["is_todo"], todo["todo_due"], todo["markup_language"], todo["author"]) == ("1", str(1612310400000), "2", 'It\'s "x"')
    assert by["A heading"]["created_time"] == "2021-02-03T00:00:00.000Z"


@rule
def test_an_export_counts_what_it_leaves_out(kb, tmp_path):
    files = {"milk.md": "---\nTime: 10:00\nRemember the milk\n  and the bread\n\n# a comment\ntags:\n  - x\n- y\n---\nrest\n",
             "html.md": "# H\n\n<a href=\"plan.md\">x</a> <img src='pic.png'> <a href=https://example.invalid>w</a> <a href=\"#h\">h</a> <a href=\"mailto:a@example.invalid\">m</a>\n\n"
                        "`<a href=\"code.md\">`\n\n<div>\n<A HREF = 'up.md'>u</A>\n</div>\n",
             "page.md": marked(1, 'title: "Html"\nmarkup: 2\n', f'<a href=":/{"0" * 31}1">self</a><img src="b.png">'),
             "list.txt": "x\n", "sub/more.markdown": "x\n", "UP.MD": "x\n", ".gitignore": "secret.txt\n", ".github/x.txt": "x\n"}
    root = kb.base("w", files)
    put(root / "secret.txt", "x")
    kb("add", root, "--accept", "--own")
    said = kb.json("export", "w", tmp_path / "out")
    counts = said["counts"]
    assert (counts["notes"], counts["front_lines"], counts["files"], counts["html_links"]) == (3, 2, 3, 4), said
    told = [r["message"] for r in said["reports"] if r["page"] is None]
    assert len(told) == 4 and sum("Time, tags" in t for t in told) == 1 and sum("w/milk.md" in t for t in told) == 1 and sum("list.txt" in t for t in told) == 1
    assert "Nothing needs you" not in kb("export", "w", tmp_path / "out2").out


@rule
def test_our_own_page_lies_in_the_notebook_of_the_imported_pages_beside_it(kb, tmp_path):
    def imported(*names):
        return f'---\ntitle: "T"\nnotebook: {json.dumps(names)}\njoplin_id: {len("".join(names)):032x}\n---\nx\n'
    files = {"home/a.md": imported("Home"), "home/ours.md": "# In home\n", "archive/home/old.md": "# Old\n", "home/sub/deep.md": "# Deep\n", "top.md": "# Top\n",
             "twin/a.md": imported("Twin"), "twin/b.md": imported("twin!"), "twin/ours.md": "# In twin\n",
             "moved/a.md": imported("Else where"), "moved/ours.md": "# In moved\n",
             "archive/kept.md": imported("Archive"), "archive/ours.md": "# In archive\n"}
    kb("add", kb.base("w", files), "--accept")
    kb("export", "w", tmp_path / "out")
    raw = parse_raw(tmp_path / "out")
    at = {n["title"]: notebook(raw, n["parent_id"])[1:] for n in raw["note"].values()}
    del at["T"]
    assert at == {"In home": ["Home"], "Old": ["Home"], "Deep": ["home", "sub"], "Top": [], "In twin": ["twin"], "In moved": ["moved"], "In archive": ["Archive"]}


@live
def test_each_live_note_that_is_left_out_is_named(running, two):
    kb, root, work, home, n, add = two
    add("a", "b", "loses its notebook", "conflict", *(f"lost {i}" for i in range(5)))
    before = {r["note"] for r in take(kb, running.p)["reports"] if "note" in r}  # what other checks left in this profile
    page_of = pages(root)[0]
    for t in ["loses its notebook", *(f"lost {i}" for i in range(5))]:
        running.change(n[t], parent_id="0123456789abcdef0123456789abcdef")
    running.change(n["conflict"], is_conflict=1)
    fresh = running.note(f"{SECRET} new", "text", "0123456789abcdef0123456789abcdef")
    settle(running.p)
    said = take(kb, running.p)
    named = {r["note"]: r for r in said["reports"] if "note" in r}
    assert set(named) - before == {fresh, *(n[t] for t in n if t not in "ab")} and len(named) == said["counts"]["no_notebook"] + said["counts"]["conflict"]
    assert all(i in r["message"] and SECRET not in json.dumps(r) for i, r in named.items())
    assert "notebook" in named[fresh]["message"] and named[fresh]["page"] is None and "conflict" in named[n["conflict"]]["message"]
    gone = [r["message"] for r in said["reports"] if "note" not in r and r["page"] == "notes/" + page_of[n["loses its notebook"]]]
    assert len(gone) == 1 and "notebook does not exist" in gone[0] and "Nothing needs you" not in kb("import", running.p.data, "notes").out
    text = kb("import", running.p.data, "notes").out
    assert re.search(r"[67]\d* notes|\d\d notes", text) and SECRET not in text


@live
def test_an_import_says_what_stays_in_joplin(running, two, tmp_path):
    kb, root, work, home, n, add = two
    add("one")
    p = running.copy(tmp_path / "before")
    was = take(kb, p)["counts"]["empty_notebooks"]
    marks = lambda p: sum(b["title"] == "mark" for b in p.rows("folders"))  # settle.py makes an empty one for each copy
    assert was >= 1 + marks(p)  # home
    was -= marks(p)
    outer = running.book("Outer")
    running.book("Inner", outer), running.note("in outer", "text", outer), running.book("Below", running.book("Bare"))
    gone = running.book("Trashed")
    running.api("DELETE", f"/folders/{gone}")
    p = running.copy(tmp_path / "after")
    sql(p, "delete from resources")
    said, now = take(kb, p), was + 3 + marks(p)  # Inner, Bare and Below
    assert said["counts"]["empty_notebooks"] == now
    text = kb("import", p.data, "notes").out
    assert f"{now} x notebook without notes" in text and "order of notes" in text and "kb check" not in text
    running.p.attach("y.bin", b"y")
    assert "'kb check notes'" in kb("import", running.copy(tmp_path / "attached").data, "notes").out


@rule
def test_a_database_of_another_age_is_named_without_its_sql(running, tmp_path, kb):
    notes(kb)
    p = running.copy(tmp_path / "rest")
    sql(p, "alter table notes rename column altitude to height")  # SQL stands in for an old client, which is not here
    err = kb("import", p.data, "notes", code=2).err
    assert "altitude" in err and "current Joplin" in err and "select" not in err.lower() and "markup_language" not in err


@rule
def test_many_reports_with_one_cause_are_one_line(running, two, tmp_path):
    kb, root, work, home, n, add = two
    add(*(f"t{i}" for i in range(7)))
    p = running.copy(tmp_path / "rest")
    take(kb, p)
    sql(p, "delete from notes")
    start = sorted("notes/" + f for f in pages(root)[0].values())
    text = kb("import", p.data, "notes").out
    assert len(start) >= 7 and text.count("▲") == 1 and f"{len(start)} pages" in text and [f in text for f in start] == [True] * 3 + [False] * (len(start) - 3)
    assert [r["page"] for r in take(kb, p)["reports"]] == start
    files = {f"p{i}.md": f"---\ntitle: x{i}\ndue: {'soon' if i < 5 else 'later' if i < 7 else '2021-02-03'}\n---\n" for i in range(8)}
    kb("add", kb.base("w", {**files, "z.md": "[x](gone.md)\n"}), "--accept")
    text = kb("export", "w", "out").out
    assert text.count("▲") == 2 and "7 pages" in text and "w/z.md" in text and "w/p3.md" not in text
    assert len(kb.json("export", "w", "out2")["reports"]) == 8


@rule
def test_what_they_print(running, two, tmp_path):
    kb, root, work, home, n, add = two
    add("one", "two")
    p = running.copy(tmp_path / "rest")
    text = kb("import", p.data, "notes").out
    assert "\x1b" not in text
    rows = [int(m) for m in re.findall(r"^ *(\d+)  ", text, re.M)]
    assert sum(rows[:-1]) == rows[-1] == len(p.rows("notes"))
    edit(root / pages(root)[0][n["one"]], b"first", b"ours")
    kb.commit(root)
    sql(p, ("update notes set body = 'theirs' where id = ?", (n["one"],)))
    lines = [cells(line)[0] for line in screen(kb, "import", p.data, "notes", env={"PH_PANE": "1"})]
    assert {c[3] for c in lines[0]} == {DEEP} and NEON in {c[2] for c in lines[0]} and any(c[0] == "▲" for line in lines for c in line)
    text = kb("export", "notes", "out").out
    assert "\x1b" not in text and f'joplin batch "{kb.folder}/out/into-empty.txt"' in text and "File > Import > RAW" in text
    lines = [cells(line)[0] for line in screen(kb, "export", "notes", "out2", env={"PH_PANE": "1"})]
    assert {c[3] for c in lines[0]} == {DEEP}
    # A command that somebody copies stands on a line of its own and whole, however narrow the window.
    said = ["".join(c[0] for c in line).strip() for line in lines]
    assert all(f'joplin batch "{kb.folder}/out2/{name}.txt"' in said for name in ("into-empty", "into-used")), said

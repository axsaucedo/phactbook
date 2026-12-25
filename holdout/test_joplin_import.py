"""Feature 1: the notes of a Joplin profile come in whole, and the profile stays as it is to the byte.

The truth is Joplin's own raw export of the same profile. What that export leaves out without a word is known from the rows.
"""
import json, os, shutil, sqlite3, subprocess, sys, threading, time

import pytest

from harbor import DEAD, E_ACUTE, HEAD_KEYS, Got, Harbor, Notes, copy, fields, rows, sql, stat
from refs import REPO, SLOW, put, tree
from settle import settle


@pytest.mark.live
def test_a_first_import_is_what_joplin_exports(box, harbor, still):
    """git init, kb add, kb import. Nothing on the PATH may be started but git."""
    for name in ("joplin", "node", "sqlite3"):
        put(box.root / "bin" / name, f"#!/bin/sh\ntouch '{box.root}/started'\n")
        (box.root / "bin" / name).chmod(0o755)
    notes = Notes(box)
    got = notes.take(still, env={"PATH": f"{box.root / 'bin'}:/usr/bin:/bin"})
    assert not (box.root / "started").exists(), "kb never starts the client"
    raw, all_rows, names = harbor.raw, rows(still), {i: k for k, i in harbor.ids.items()}
    want = {i: fields(n, raw["folder"]) for i, n in raw["note"].items()}
    # The raw file format cannot hold a title with an empty line (spike 01), so for that one the row is the truth.
    odd = harbor.ids["blank line"]
    want[odd] = fields(all_rows[odd], rows(still, "folders"))
    pages = notes.pages()
    assert {names[i] for i in pages} == {names[i] for i in want}, "the notes of the export and no others"
    wrong = {names[i]: (k, v, pages[i].fields()[k]) for i, w in want.items() for k, v in w.items() if pages[i].fields()[k] != v}
    assert not wrong
    # Every row of the profile is in one count.
    left = {why: list(harbor.left.values()).count(why) for why in set(harbor.left.values())}
    assert got.each() == {"new": len(want), **left} and got.counts["notes"] == len(all_rows) == len(want) + len(harbor.left)
    assert (got.counts["attachments"], got.counts["tags"], got.counts["coordinates"]) == (1, 1, 1), "what a page cannot hold is counted"
    assert "gone" not in got.counts and got.commit == notes.head()
    assert notes.git("rev-parse", "HEAD~").strip() == notes.start, "one import is one commit"
    assert notes.changed() == {".gitattributes", *(p.path for p in pages.values())} and notes.clean()


@pytest.mark.rule
def test_a_second_import_changes_nothing(box, harbor, still):
    notes = Notes(box)
    out = box.kb("import", still.data, "notes")
    head = notes.head()
    assert all(x in out for x in (str(notes.at), "main", head[:7], str(len(harbor.raw["note"])), str(len(rows(still))))), "it says where it landed, and counts to compare"
    before = tree(notes.at)
    # The base by its folder, the option in front, the profile from where one stands.
    got = Got(json.loads(box.kb("--json", "import", os.path.relpath(still.data, notes.at), ".", cwd=notes.at)))
    assert got.commit is None and got.each()["same"] == len(harbor.raw["note"])
    # ADR-002: each live note without a notebook and each conflict is a report of its own, and nothing else is one. A conflict in the trash may be either.
    named, live = {k for k in harbor.left if got.about(harbor.ids[k])}, {"lost", "orphan book", "conflict"}
    assert live <= named <= live | {"bin conflict"} and len(got.reports) == len(named), got.reports
    after = tree(notes.at)
    assert {k: v for k, v in after.items() if "/.git" not in k} == {k: v for k, v in before.items() if "/.git" not in k}, "no page is written again"
    assert notes.head() == head and notes.clean()


@pytest.mark.live
def test_the_other_commands_on_imported_notes(box, harbor, still):
    notes = Notes(box)
    notes.take(still)
    pages = notes.pages()
    listed = {p["path"]: p for p in box.json("pages", "notes")}
    assert set(listed) == {p.path for p in pages.values()}
    # A list shows a title on one line, and the file name for a note without a title. The page itself holds it to the letter.
    shown = {p.path: " ".join(harbor.raw["note"][i]["title"].split()) or p.path.split("/")[-1][:-3] for i, p in pages.items() if i != harbor.ids["blank line"]}
    assert {k: listed[k]["title"] for k in shown} == shown
    assert {p for p, v in listed.items() if v["archived"]} == {p.path for i, p in pages.items() if (n := harbor.raw["note"][i])["is_todo"] == "1" and n["todo_completed"] != "0" or i == harbor.ids["archive"]}, "a notebook named Archive is archived too"
    # Joplin's links lead to the pages of the notes. A link to a note that is not there, and one to an attachment, lead nowhere.
    show = box.json("show", "notes/" + pages[harbor.ids["links"]].path)
    assert [x["page"] for x in show["links"]] == ["notes/" + pages[harbor.ids["code"]].path, "notes/" + pages[harbor.ids["table"]].path, None]
    broken = [f for f in box.check("notes") if f["rule"] == "broken-link"]
    assert {f["file"] for f in broken if DEAD in json.dumps(f)} == {pages[harbor.ids["links"]].path}
    assert {f["file"] for f in broken} == {pages[harbor.ids[k]].path for k in ("links", "picture")}


@pytest.mark.rule
def test_file_names_and_the_page_format(box, harbor, still):
    notes = Notes(box)
    notes.take(still)
    at, ids = {k: p.path for k, i in harbor.ids.items() if (p := notes.pages().get(i))}, harbor.ids
    with_id = lambda stem, key: f"{stem}-{ids[key][:8]}.md"
    want = {"code": "work/restart-the-pump.md", "web": "clippings/boats/how-to-tie-a-knot-example.md", "japanese": "home/旅行の計画.md", "russian": "home/список-дел.md",
            "accents": f"home/r{E_ACUTE}sum{E_ACUTE}.md", "deep": "work/boats/engine/oil-change.md", "slash book": "a-b-c/in-a-notebook-with-a-slash.md",
            "bare 1": "errands/buy-rope.md", "bare 0": "archive/errands/call-the-plumber.md", "bare 6": "archive/errands/2-screws-4-mm.md", "todo due": "errands/renew-the-mooring.md",
            "todo done": "archive/errands/pay-the-harbor-fee.md", "archive": "archive/pay-the-harbor-fee.md", "was todo": "home/was-a-to-do.md",
            # The oldest note gets the plain name. A disk that ignores case and Unicode form would take the later ones for the same file.
            "same 1": "home/same-name.md", "same 2": with_id("home/same-name", "same 2"), "same 3": with_id("home/same-name", "same 3"), "case book": with_id("home/same-name", "case book"),
            "cafe 1": f"home/caf{E_ACUTE}.md", "cafe 2": with_id(f"home/caf{E_ACUTE}", "cafe 2"), "street 2": with_id("home/strasse", "street 2"),
            "twin 1": "twin/in-a-twin.md", "twin 2": with_id("twin/in-a-twin", "twin 2"),
            **{k: with_id(f"home/{k}", k) for k in ("index", "readme", "log", "claude")},
            "dots": "home/etc-passwd.md", "marks": "home/untitled.md", "no title": with_id("home/untitled", "no title"), "emoji": with_id("home/untitled", "emoji"),
            "long 1": f"home/{'x' * 100}.md", "long 2": with_id(f"home/{'x' * 100}", "long 2"), "wide": f"home/{'漢' * 33}.md", "windows path": "home/c-new-readme.md"}
    assert {k: at[k] for k in want} == want
    for p in notes.pages().values():
        keys = list(p.head)
        assert keys == [k for k in HEAD_KEYS if k in keys] and p.seen == p.hash(), (p.path, "the keys in their order, and the hash of the page as imported")
    head = notes.pages()[ids["web"]].data.decode().split("\n")[:11]
    n = harbor.raw["note"][ids["web"]]
    assert head == ["---", 'title: "How to tie a knot | Example"', f"created: {n['user_created_time']}", f"updated: {n['user_updated_time']}", 'author: "A. Writer"',
                    'source: "https://example.invalid/knots?a=1&b=c: d#top"', "markup: 2", 'notebook: ["Clippings", "Boats"]', f"joplin_id: {ids['web']}", f"joplin_seen: {notes.pages()[ids['web']].seen}", "---"]
    assert notes.held(".gitattributes") == b"* -text\n"


@pytest.mark.live
def test_a_clone_holds_the_same_notes(box, harbor, still):
    """git is told to change line ends, here and there. The pages say no."""
    notes = Notes(box)
    notes.git("config", "core.autocrlf", "input")
    notes.take(still)
    box.git(box.root, "-c", "core.autocrlf=true", "clone", "-q", notes.at, box.root / "clone")
    assert {p: (box.root / "clone" / p).read_bytes() for p in notes.files()} == notes.files() and notes.clean()


@pytest.mark.live
def test_an_import_while_joplin_writes(box, harbor):
    """Title and body carry the same letter, so a page from two moments shows. Joplin loses no write to us."""
    notes, keys = Notes(box), [f"writing {n}" for n in range(6)]
    for k in keys:
        harbor.note(k, "Writing", "a", "a" * 200_000)
    settle(harbor)
    stop, failed, wrote = threading.Event(), [], [0]

    def writer():
        while not stop.is_set():
            letter = chr(97 + wrote[0] % 26)
            try:
                harbor.change(keys[wrote[0] % 6], title=letter, body=letter * 200_000)
                wrote[0] += 1
            except OSError as e:
                failed.append(e)

    thread = threading.Thread(target=writer)
    thread.start()
    try:
        during = []
        for _ in range(4):
            first = wrote[0]
            got = notes.take(harbor)
            got.each()
            during.append(wrote[0] - first)
            for k in keys:
                p = notes.pages()[harbor.ids[k]].fields()
                assert p["body"] == p["title"] * 200_000, "a page holds two moments"
            assert notes.clean()
    finally:
        stop.set(), thread.join()
    assert not failed and sum(during) > 0, (failed, during, "Joplin wrote while we read")
    settle(harbor)
    notes.take(harbor)
    folders, now, pages = rows(harbor, "folders"), rows(harbor), notes.pages()
    assert all(pages[harbor.ids[k]].fields() == fields(now[harbor.ids[k]], folders) for k in keys)
    for k in keys:
        harbor.wipe(k)
    settle(harbor)


@pytest.mark.live
def test_an_import_waits_for_a_write_of_joplin(box, harbor, still):
    """Another program holds the database for two seconds, in the middle of a write. We get the state after it."""
    p, notes = copy(still, box.root / "tmp/p"), Notes(box)
    con = sqlite3.connect(p.data / "database.sqlite", isolation_level=None, check_same_thread=False)
    con.execute("begin exclusive")
    con.execute("update notes set body='after' where id=?", (harbor.ids["code"],))
    timer = threading.Timer(2, lambda: con.execute("commit"))
    timer.start()
    got = notes.take(p)
    timer.join(), con.close()
    assert got.each()["new"] == len(harbor.raw["note"]) and notes.pages()[harbor.ids["code"]].body == "after"


CRASH = """import os, sqlite3, sys
c = sqlite3.connect(sys.argv[1], isolation_level=None)
c.execute("pragma cache_size=5"), c.execute("pragma cache_spill=5"), c.execute("begin")
c.execute("update notes set body = body || 'half a write'")
os._exit(0)"""


@pytest.mark.rule
@pytest.mark.parametrize("state", ["crashed", "wal", "wal and open"])
def test_a_database_that_must_not_be_read(box, still, state):
    """Reading would show half a write, or would leave files beside the database. A refusal leaves both sides alone."""
    p, notes, con = copy(still, box.root / "tmp/p"), Notes(box), None
    db = p.data / "database.sqlite"
    if state == "crashed":  # A real program that dies in the middle of a write.
        subprocess.run([sys.executable, "-c", CRASH, db], check=True)
        assert (p.data / "database.sqlite-journal").stat().st_size > 0
    else:
        con = sqlite3.connect(db, isolation_level=None)
        assert con.execute("pragma journal_mode=wal").fetchone() == ("wal",)
        if state == "wal":
            con.close()
        else:
            con.execute("update notes set body='in the side file only'")
    before = stat(p.data)
    said = notes.refused("import", p.data, "notes")
    assert stat(p.data) == before, "names, sizes, times and hashes of the profile"
    assert state != "crashed" or "Joplin" in said and "start" in said.lower(), "it says what to do"
    if state != "wal":
        con and con.close()
    if state == "crashed":  # What the message asks for: the client opens the profile once, which rolls the half write back.
        p.run("status")
        assert notes.take(p).each() == Notes(box, "twin").take(still).each()


@pytest.mark.rule
def test_profiles_that_are_none(box, still):
    notes, root = Notes(box), box.root
    # There is no default. A profile where a real one would lie is not looked for.
    shutil.copytree(still.data, box.home / ".config/joplin")
    shutil.copytree(still.data, box.home / ".config/joplin-desktop")
    for f, data in {"text/database.sqlite": b"not a database, only some words in a file\n" * 9, "none/database.sqlite": b"", "empty/x": b""}.items():
        put(root / f, data)
    (root / "other").mkdir()
    con = sqlite3.connect(root / "other/database.sqlite")
    con.execute("create table songs (title)"), con.commit(), con.close()
    before = tree(root / "text", root / "none", root / "empty", root / "other", box.home)
    for args in (["notes"], [], ["", "notes"], [still.data], *([root / p, "notes"] for p in ("missing", "empty", "none", "text", "other")), [still.data / "database.sqlite", "notes"], [still.data, "nobody"], [still.data, "notes", "more"],
                 [still.data, "notes", "--everything"]):
        notes.refused("import", *args, code=2)
    assert tree(root / "text", root / "none", root / "empty", root / "other", box.home) == before
    assert str(root / "missing") in box.kb_error("import", root / "missing", "notes", code=2), "it names the path"


@pytest.mark.live
def test_a_profile_that_nobody_may_write_to(box, harbor, still):
    """A backup on a read-only disk, given with ~ in front, and a space in its path."""
    to = box.home / "old backup"
    to.mkdir()
    shutil.copyfile(still.data / "database.sqlite", to / "database.sqlite")
    (to / "database.sqlite").chmod(0o444), to.chmod(0o555)
    try:
        assert Notes(box).take("~/old backup/").each()["new"] == len(harbor.raw["note"])
    finally:
        to.chmod(0o755)


@pytest.mark.rule
def test_bases_that_take_no_import(box, still):
    notes = Notes(box)
    for name, rules in (("indexed", 'index = "index.md"\n'), ("logged", 'log = "log.md"\n')):
        box.add(box.base(name, {"index.md": "# I\n", "log.md": "# L\n"}, rules))
    theirs = box.base("theirs", {"a.md": "# A\n"}, None)
    box.kb("add", theirs, "--accept")
    loose = box.base("loose", {"a.md": "# A\n"}, git=False)
    box.add(loose)
    before = tree(box.root / "indexed", box.root / "logged", theirs, loose)
    for name in ("indexed", "logged", "theirs", "loose"):
        assert name in box.kb_error("import", still.data, name, code=3), "it names the base"
    assert tree(box.root / "indexed", box.root / "logged", theirs, loose) == before
    notes.git("checkout", "-q", "--detach")
    notes.refused("import", still.data, "notes")


@pytest.mark.live
def test_a_remote_is_never_given_the_notes(box, still):
    notes, away = Notes(box), box.root / "away.git"
    box.git(box.root, "init", "-q", "--bare", away)
    notes.git("remote", "add", "origin", away), notes.git("push", "-q", "-u", "origin", "HEAD")
    assert "--allow-remote" in notes.refused("import", still.data, "notes")
    pushed = box.git(away, "for-each-ref")
    assert notes.take(still, "--allow-remote").commit == notes.head()
    assert box.git(away, "for-each-ref") == pushed, "kb never pushes"
    assert "--allow-remote" in notes.refused("import", still.data, "notes"), "it is asked for each time"


@pytest.mark.live
def test_a_base_that_holds_other_pages(box, harbor, still):
    """Files that lie where a note would go: committed, half done, unknown to git, and ignored. None is touched, and none is committed."""
    notes = Notes(box)
    own = {"home/Groceries.md": "# Mine\n", "work/restart-the-pump.md": "# Pump\n", "errands/buy-rope.md/x.txt": "a folder\n"}
    for f, text in own.items():
        put(notes.at / f, text)
    put(notes.at / ".gitignore", "*.secret.md\nminutes*\n")
    box.commit(notes.at, "mine")
    put(notes.at / "work/restart-the-pump.md", "# Pump\n\nFOREIGN words\n")
    put(notes.at / "work/tide-table.md", "FOREIGN page\n")
    put(notes.at / "work/minutes-from-tuesday.md", "FOREIGN and ignored\n")
    put(notes.at / "code.txt", "FOREIGN code\n")
    notes.git("add", "code.txt")
    before, start = notes.files(), notes.head()
    got = notes.take(still)
    assert got.each()["new"] == len(harbor.raw["note"])
    after = notes.files()
    assert {f: after.get(f) for f in before} == before, "a file of ours was written over"
    pages = {k: notes.pages()[harbor.ids[k]] for k in ("groceries", "code", "bare 1", "table", "windows")}
    assert all(p.path.endswith(f"-{harbor.ids[k][:8]}.md") for k, p in pages.items()), "each of these gives way"
    assert b"FOREIGN" not in b"".join(p.data for p in notes.pages().values()) and "FOREIGN" not in notes.git("log", "-p", "--format=")
    assert notes.git("rev-parse", "HEAD~").strip() == start
    assert sorted(notes.git("status", "--porcelain").splitlines()) == [" M work/restart-the-pump.md", "?? work/tide-table.md", "A  code.txt"]


@pytest.mark.live
def test_a_base_without_a_commit(box, harbor, still):
    """kb.toml is written by hand and not committed. The import is the first commit, and kb.toml stays with its owner."""
    notes = Notes.__new__(Notes)
    notes.box, notes.name, notes.main, notes.layout = box, "young", None, "young"
    notes.top = notes.at = box.base("young", {}, "", git=False)
    box.git(notes.at, "init", "-q")
    box.kb("add", notes.at)
    assert notes.take(still).each()["new"] == len(harbor.raw["note"])
    assert notes.git("rev-list", "--count", "HEAD").strip() == "1" and notes.git("status", "--porcelain") == "?? kb.toml\n"

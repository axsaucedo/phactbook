"""Made-up notes from a profile to pages, through git and a clone, and back. Compared field by field with Joplin's raw export.

    python3 round_trip.py tmp/round            # uv run --with pyyaml python3 ... also reads the front matter with PyYAML
"""
import os, random, shutil, sqlite3, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "01-joplin-reference"))
from joplin_ref import Profile, parse_raw, throwaway
from pages import git, import_into, kind, parse, read_profile, time_out
from settle import settle

work = Path(sys.argv[1]).resolve()
throwaway(work / "a")
shutil.rmtree(work / "base", ignore_errors=True)
work.mkdir(parents=True, exist_ok=True)
(work / "no-config").write_text("")
# The owner's git settings must not decide the result.
os.environ.update(GIT_CONFIG_GLOBAL=str(work / "no-config"), GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                  GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
E_ACUTE, E_PLUS = chr(0xE9), "e" + chr(0x301)
names = {}

a = Profile(work / "a")
with a.server():
    def folder(title, parent=""):
        return a.api("POST", "/folders", {"title": title, "parent_id": parent})["id"]

    def note(case, title=None, body="text", parent=None, **more):
        n = len(names) + 1
        i = a.api("POST", "/notes", {"title": case if title is None else title, "body": body, "parent_id": parent or book,
                                     "user_created_time": 1600000000000 + n * 1001, "user_updated_time": 1650000000000 + n * 1001, **more})["id"]
        names[i] = case
        return i

    book = folder("Book")
    slash, lower = folder("a/b: C++"), folder("book")
    deep = folder("Deep", folder("Inner", book))
    twins = [folder("Twin"), folder("Twin")]
    gone, archive = folder("Gone"), folder("Archive")

    for case, body in {
        "body: empty": "", "body: one line break": "\n", "body: line breaks at both ends": "\n\n text \n\n\n", "body: no line break at the end": "a\nb",
        "body: Windows line ends": "one\r\ntwo\r\n", "body: mixed line ends": "one\r\ntwo\nthree\rfour", "body: lone carriage return": "a\rb",
        "body: starts with front matter": "---\ntitle: other\njoplin_id: 0123\n---\ntext\n", "body: only the closing line": "---\n", "body: three dashes": "---",
        "body: looks like Joplin's properties": "text\n\nid: 0123456789abcdef0123456789abcdef\ntype_: 1", "body: spaces at the ends": "  text \t ",
        "body: byte order mark": chr(0xFEFF) + "text", "body: zero byte": "a" + chr(0) + "b", "body: control characters": "a" + chr(1) + chr(27) + chr(0x2028) + chr(0x85) + "b",
        "body: both forms of a letter": E_ACUTE + E_PLUS, "body: git conflict marks": "<<<<<<< a\n=======\n>>>>>>> b\n", "body: $Id$": "$Id$",
        "body: one megabyte": "0123456789abcde\n" * 65536,
    }.items():
        note(case, body=body)
    for case, title in {
        "title: Case": "Same name", "title: case": "same NAME", "title: same again": "Same name", "title: composed": "caf" + E_ACUTE, "title: decomposed": "caf" + E_PLUS,
        "title: sharp s": "stra" + chr(0xDF) + "e", "title: double s": "strasse", "title: slashes": "a/b\\c/../d", "title: only dots": "..", "title: empty": "",
        "title: only marks": "?!", "title: 180 letters": "x" * 180, "title: 180 letters, other end": "x" * 179 + "y", "title: 180 emoji": chr(0x1F600) * 180,
        "title: 180 wide letters": chr(0x6F22) * 180, "title: quotes": "say \"hi\" 'there' \\ # not: a comment", "title: yes": "yes", "title: number": "0123",
        "title: line break": "one\ntwo", "title: blank line": "one\n\ntwo", "title: closing line": "x\n---\ny", "title: control characters": "a" + chr(1) + chr(0x7F) + chr(0x85) + chr(0x2028) + chr(0xFEFF) + "b",
        "title: spaces at the ends": "  t  ", "title: Index": "Index", "title: README": "README", "title: device": "CON", "title: starts with a dash": "-rf", "title: hidden": ".git",
    }.items():
        note(case, title)
    note("in a nested notebook", parent=deep)
    note("in a notebook with a slash", parent=slash)
    note("in a notebook that differs in case", "Same name", parent=lower)
    for n, t in enumerate(twins):
        note(f"in twin {n}", "Same name", parent=t)
    note("in a notebook called Archive", "Finished", parent=archive)
    note("to-do: open", is_todo=1)
    note("to-do: due", is_todo=1, todo_due=1650000005678)
    note("to-do: finished", "Finished", is_todo=1, todo_completed=1650000001234)
    note("to-do: finished, same name", "Finished", is_todo=1, todo_completed=1650000001234, todo_due=1650000001999)
    note("to-do: finished, now a note", is_todo=0, todo_completed=1650000001234)
    note("markup: HTML", body="<p>x</p>", markup_language=2)
    note("author and source", author="A: Writer \"x\"", source_url="https://example.invalid/a?b=c: d")
    note("author: line break", author="one\ntwo")
    note("time: zero", user_created_time=0)
    note("time: year 2100", user_updated_time=4102444800123)
    note("coordinates", latitude=52.12345678, longitude=13.5, altitude=3)
    target = note("link target")
    note("link to a note", body=f"[t](:/{target}#part)")
    a.api("POST", f"/tags/{a.api('POST', '/tags', {'title': 'tag'})['id']}/notes", {"id": target})
    a.attach("x.bin", b"x")

    a.api("DELETE", f"/notes/{note('LEFT OUT trash')}")
    note("LEFT OUT in a notebook in the trash", parent=gone)
    a.api("DELETE", f"/folders/{gone}")
    a.api("PUT", f"/notes/{note('LEFT OUT conflict')}", {"is_conflict": 1})
    a.api("PUT", f"/notes/{note('LEFT OUT conflict in the trash')}", {"is_conflict": 1})
    a.api("DELETE", f"/notes/{list(names)[-1]}")
    a.api("PUT", f"/notes/{note('LEFT OUT no notebook')}", {"parent_id": "0123456789abcdef0123456789abcdef"})
    locked = note("LEFT OUT encrypted")
    dangling = folder("Parent missing")
    note("in a notebook whose parent is missing", parent=dangling)
    settle(a)

con = sqlite3.connect(a.data / "database.sqlite")
# No sync is allowed here, so the row is made as BaseItem.serializeForSync and the sync leave it: ids and times stay, the rest is in the cipher text.
con.execute("update notes set encryption_applied=1, encryption_cipher_text='JED01...', title='', body='' where id=?", (locked,))
# The client's data API does not store a parent that is not there, so this row is made by hand too.
con.execute("update folders set parent_id='0123456789abcdef0123456789abcdef' where id=?", (dangling,))
con.commit()
con.close()

shutil.rmtree(work / "raw", ignore_errors=True)
print("export said:", a.export("raw", work / "raw").split("(node:")[0].strip().replace("\n", " | ")[:300] or "nothing")
raw = parse_raw(work / "raw")
items = read_profile(a.data / "database.sqlite")

print("\nWHICH NOTES")
ours = {n["id"]: kind(n, items["folders"]) for n in items["notes"]}
for i, k in ours.items():
    if k != "normal" or i not in raw["note"]:
        n = next(n for n in items["notes"] if n["id"] == i)
        f = items["folders"].get(n["parent_id"])
        print(f"  {names[i]}: we say {k}; in the raw export: {i in raw['note']}; deleted_time {bool(n['deleted_time'])}, is_conflict {n['is_conflict']}, "
              f"encryption_applied {n['encryption_applied']}, notebook {'missing' if f is None else 'in the trash' if f['deleted_time'] else 'there'}")
print("  normal by us and exported by Joplin are the same set:", {i for i, k in ours.items() if k == "normal"} == set(raw["note"]), len(raw["note"]))

base = work / "base"
subprocess.run(["git", "init", "-q", "-b", "main", str(base)], check=True)
count, lines = import_into(base, items)
print("\nIMPORT", dict(count), lines)


def commit(folder, *config):
    git(folder, *config, "add", "-A")
    git(folder, *config, "commit", "-q", "-m", "import")


def tree(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file() and ".git" not in f.relative_to(folder).parts}


def notebook(i):
    path = []
    while i:
        path.insert(0, raw["folder"][i]["title"])
        i = raw["folder"][i]["parent_id"]
    return path


def against_export(folder):
    """Every field the page holds, against the text of the export."""
    pages = {}
    for path, data in tree(folder).items():
        p, _ = parse(data) if path.endswith(".md") else (None, None)
        if p:
            assert p["joplin_id"] not in pages, "one id on two pages"
            pages[p["joplin_id"]] = p
    exact, wrong = 0, []
    for i, r in raw["note"].items():
        p = pages.get(i)
        if not p:
            wrong.append(f"{names[i]}: no page")
            continue
        when = lambda k: time_out(p[k]) if p.get(k) else ""
        have = {"title": p["title"], "body": p["body"], "is_todo": str(int(p.get("todo", False))), "todo_due": str(p.get("due", 0)),
                "todo_completed": str(p.get("done", 0)), "author": p.get("author", ""), "source_url": p.get("source", ""), "notebook": p["notebook"],
                "markup_language": str(p.get("markup", 1)), "user_created_time": when("created"), "user_updated_time": when("updated")}
        want = dict(r, notebook=notebook(r["parent_id"]))
        bad = [k for k in have if have[k] != want[k]]
        exact += not bad
        wrong += [f"{names[i]}: {k}: {want[k][:40]!r} -> {have[k][:40]!r}" for k in bad]
    return f"{exact} of {len(raw['note'])} exact in 11 fields, {len(pages)} pages", wrong


print("\nON DISK", *against_export(base))
print("\nTHROUGH GIT AND A CLONE")
for attributes in (True, False):
    for config in ("true", "input", "false"):
        here, there = work / "g", work / "clone"
        for d in (here, there):
            shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(base, here)
        if not attributes:
            (here / ".gitattributes").unlink()
        git(here, "config", "core.safecrlf", "false")
        commit(here, "-c", f"core.autocrlf={config}")
        subprocess.run(["git", "-c", f"core.autocrlf={config}", "clone", "-q", str(here), str(there)], check=True)
        said, wrong = against_export(there)
        print(f"  .gitattributes {attributes}, autocrlf {config}: {said}", wrong[:8])
        if attributes:
            # The export cannot hold a title with an empty line (spike 01), so title and body are also held against the rows.
            got = {p["joplin_id"]: (p["title"], p["body"]) for p in (parse(d)[0] for d in tree(there).values()) if p}
            print("    title and body equal the database:", sum(got.get(n["id"]) == (n["title"], n["body"]) for n in items["notes"]), "of", len(got))

print("\nNAMES")
by_id = {parse(d)[0]["joplin_id"]: p for p, d in tree(base).items() if p.endswith(".md")}
for i, p in by_id.items():
    if names[i].startswith(("title", "to-do", "in ")):
        print(f"  {names[i]}: {p}")
probe = work / "Probe"
probe.write_text("")
print("  this disk ignores case:", (work / "pROBE").exists())
lengths = {}
for what, c in (("letter of 1 byte", "x"), ("letter of 3 bytes", chr(0x6F22)), ("emoji of 4 bytes", chr(0x1F600))):
    n = 0
    try:
        for n in range(50, 300):
            f = work / (c * n)
            f.write_text("")
            f.unlink()
    except OSError as e:
        lengths[what] = n - 1
print("  longest name this disk takes, in characters:", lengths)

print("\nTHE SAME AGAIN")
first = tree(base)
print("  second import:", dict(import_into(base, items)[0]), "files changed:", sum(first.get(k) != v for k, v in tree(base).items()))
again = work / "again"
for n in range(20):
    shutil.rmtree(again, ignore_errors=True)
    again.mkdir()
    random.Random(n).shuffle(items["notes"])
    import_into(again, items)
    assert tree(again) == first, "another order of rows gave other files"
print("  20 imports into an empty folder, rows shuffled: the same files each time")

try:
    import yaml
except ImportError:
    print("  PyYAML is not here, front matter not read by it")
else:
    good, bad = 0, []
    for path, data in first.items():
        if path.endswith(".md"):
            p, y = parse(data)[0], yaml.safe_load(data[4:].partition(b"\n---\n")[0])
            fine = all(y.get(k) == p.get(k) for k in ("title", "author", "source", "notebook", "joplin_id", "todo", "markup")) and round(y["updated"].timestamp() * 1000) == p["updated"]
            good += fine
            bad += [] if fine else [path]
    print(f"\nPyYAML {yaml.__version__} reads the same values as we do from {good} front matters, not from {bad}")

start = time.time()
import_into(base, items)
print(f"\nan import with nothing to do takes {time.time() - start:.2f} s")

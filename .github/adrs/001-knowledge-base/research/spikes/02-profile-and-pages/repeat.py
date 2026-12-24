"""Import, change notes in the profile and pages on our side, import again. Reads while Joplin's server runs.

    python3 repeat.py tmp/repeat       # exit 0 if every case ends as the table says
"""
import os, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "01-joplin-reference"))
from joplin_ref import Profile, throwaway
from pages import git, import_into, parse, read_profile
from settle import settle

work = Path(sys.argv[1]).resolve()
throwaway(work / "a")
base = work / "base"
shutil.rmtree(base, ignore_errors=True)
base.mkdir(parents=True)
(work / "no-config").write_text("")
os.environ.update(GIT_CONFIG_GLOBAL=str(work / "no-config"), GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                  GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
git(base, "init", "-q", "-b", "main")
failed = 0


def expect(what, have, want):
    global failed
    failed += have != want
    print(f"  {'ok  ' if have == want else 'FAIL'} {what}" + ("" if have == want else f": wanted {want!r}, have {have!r}"))


def commit():
    git(base, "add", "-A")
    git(base, "commit", "-q", "--allow-empty", "-m", "x")


def pages():
    """Joplin id -> path, and every other Markdown file."""
    found, rest = {}, []
    for f in sorted(base.rglob("*.md")):
        p, _ = parse(f.read_bytes())
        path = str(f.relative_to(base))
        if p and "joplin_id" in p:
            found[p["joplin_id"]] = path
        else:
            rest.append(path)
    return found, rest


def show(title):
    count, lines = import_into(base, read_profile(a.data / "database.sqlite"))
    print(f"\n{title}: {dict(count)}")
    for line in lines:
        print("   >", line)
    return count, lines


def body(path):
    return parse((base / path).read_bytes())[0]["body"]


def edit(path, old, new):
    data = (base / path).read_bytes()
    assert old in data
    (base / path).write_bytes(data.replace(old, new))


a = Profile(work / "a")
with a.server():
    A, B = (a.api("POST", "/folders", {"title": t})["id"] for t in ("Work", "Home"))
    cases = ["nothing", "J edits", "J renames", "J moves", "J deletes", "J deletes for good", "J finishes", "J only touches", "we edit", "we rename", "we move", "we delete",
             "we add a key", "both edit", "both edit the same", "we edit, J deletes", "we delete, J edits", "we move, J edits", "we move, J moves", "J marks conflict"]
    n = {c: a.api("POST", "/notes", {"title": c, "body": "first\n", "parent_id": A, "is_todo": int(c == "J finishes")})["id"] for c in cases}
    fields = ("updated_time", "user_updated_time", "deleted_time", "parent_id", "title", "body", "todo_completed", "is_conflict")
    row = lambda: {r["id"]: r for r in read_profile(a.data / "database.sqlite")["notes"]}
    settle(a)
    show("FIRST IMPORT")
    commit()
    start, was = pages()[0], row()

    put = lambda c, **v: a.api("PUT", f"/notes/{n[c]}", v)
    put("J edits", body="second\n")
    put("J renames", title="another title")
    put("J moves", parent_id=B)
    a.api("DELETE", f"/notes/{n['J deletes']}")
    a.api("DELETE", f"/notes/{n['J deletes for good']}", permanent=1)
    put("J finishes", todo_completed=1650000001234)
    put("J only touches", user_updated_time=1950000000000)
    put("both edit", body="theirs\n")
    put("both edit the same", body="agreed\n")
    a.api("DELETE", f"/notes/{n['we edit, J deletes']}")
    put("we delete, J edits", body="second\n")
    put("we move, J edits", body="second\n")
    put("we move, J moves", parent_id=B)
    put("J marks conflict", is_conflict=1)
    added = a.api("POST", "/notes", {"title": "J adds", "body": "new", "parent_id": B})["id"]
    clash = a.api("POST", "/notes", {"title": "NOTHING", "body": "new", "parent_id": A, "user_created_time": 1000})["id"]  # an older note takes a name that is in use

    settle(a)
    now = row()
    print("\nWHICH FIELDS MOVE IN THE PROFILE")
    for c in cases:
        if c.startswith(("J", "nothing")):
            print(f"  {c}:", "no row left" if n[c] not in now else [f for f in fields if now[n[c]][f] != was[n[c]][f]] or "none")

    for c, old, new in (("we edit", b"first", b"ours"), ("both edit", b"first", b"ours"), ("both edit the same", b"first", b"agreed"),
                        ("we edit, J deletes", b"first", b"ours"), ("we add a key", b"\njoplin_id", b"\ntags: [x]\njoplin_id")):
        edit(start[n[c]], old, new)
    (base / "mine").mkdir()
    for c in ("we move", "we move, J edits", "we move, J moves"):
        (base / start[n[c]]).rename(base / "mine" / Path(start[n[c]]).name)
    (base / start[n["we rename"]]).rename(base / "work/my-own-name.md")
    for c in ("we delete", "we delete, J edits"):
        (base / start[n[c]]).unlink()
    (base / "work/our-page.md").write_text("no front matter\n")
    commit()

    count, lines = show("SECOND IMPORT")
    commit()
    at, rest = pages()
    P = lambda c: at.get(n[c])
    expect("nothing: same file", P("nothing"), start[n["nothing"]])
    expect("J edits: taken", body(P("J edits")), "second\n")
    expect("J renames: new title in the same file", (P("J renames"), parse((base / P("J renames")).read_bytes())[0]["title"]), ("work/j-renames.md", "another title"))
    expect("J moves: file moves", P("J moves"), "home/j-moves.md")
    expect("J deletes: kept", body(P("J deletes")), "first\n")
    expect("J deletes for good: kept", body(P("J deletes for good")), "first\n")
    expect("J marks conflict: kept", body(P("J marks conflict")), "first\n")
    expect("J finishes: goes to archive", P("J finishes"), "archive/work/j-finishes.md")
    expect("J only touches: new time", parse((base / P("J only touches")).read_bytes())[0]["updated"], 1950000000000)
    expect("J adds", at[added], "home/j-adds.md")
    expect("J adds a name in use: gets its id, the old file stays", at[clash], f"work/nothing-{clash[:8]}.md")
    expect("we edit: ours stays", body(P("we edit")), "ours\n")
    expect("we rename: stays", P("we rename"), "work/my-own-name.md")
    expect("we move: stays", P("we move"), "mine/we-move.md")
    expect("we delete: stays deleted", P("we delete"), None)
    expect("we add a key: stays", b"tags: [x]" in (base / P("we add a key")).read_bytes(), True)
    expect("we add a page: untouched", (base / "work/our-page.md").read_text(), "no front matter\n")
    expect("both edit: ours stays", body(P("both edit")), "ours\n")
    other = [r for r in rest if r.startswith("work/both-edit.joplin-")]
    expect("both edit: theirs is beside it", [body(r) for r in other], ["theirs\n"])
    expect("both edit the same: one file", (body(P("both edit the same")), [r for r in rest if "both-edit-the-same" in r]), ("agreed\n", []))
    expect("we edit, J deletes: ours stays", body(P("we edit, J deletes")), "ours\n")
    late = [r for r in rest if r.startswith("work/we-delete-j-edits.joplin-")]
    expect("we delete, J edits: theirs is there under a name of its own", [body(r) for r in late], ["second\n"])
    expect("we move, J edits: taken, in our place", (P("we move, J edits"), body(P("we move, J edits"))), ("mine/we-move-j-edits.md", "second\n"))
    expect("we move, J moves: our place wins", P("we move, J moves"), "mine/we-move-j-moves.md")

    show("THIRD IMPORT, nothing changed")
    expect("no file changes", git(base, "status", "--porcelain").decode(), "")

    (base / late[0]).unlink()
    (base / other[0]).unlink()
    commit()
    show("FOURTH IMPORT, after both files with Joplin's version were deleted")
    expect("they do not come back", git(base, "status", "--porcelain").decode(), "")

    put("both edit", body="theirs again\n")
    put("we add a key", body="second\n")
    settle(a)
    show("FIFTH IMPORT, Joplin changed two again")
    at, rest = pages()
    expect("both edit: one new file beside, ours stays", ([body(r) for r in rest if r.startswith("work/both-edit.joplin-")], body(P("both edit"))), (["theirs again\n"], "ours\n"))
    expect("a key of ours lives through a change from Joplin", (b"tags: [x]" in (base / P("we add a key")).read_bytes(), body(P("we add a key"))), (True, "second\n"))
    commit()

    (base / P("nothing")).unlink()
    show("SIXTH IMPORT, a page deleted and not committed")
    expect("it stays deleted", (base / start[n["nothing"]]).exists(), False)

    edit(P("J edits"), b'title: "J edits"', b"title: J edits")
    count, _ = show("SEVENTH IMPORT, a title written by hand without quotes")
    expect("that is no change", "changed here only" in count and count["changed here only"], 2)

print("\nfailed:", failed)
sys.exit(bool(failed))

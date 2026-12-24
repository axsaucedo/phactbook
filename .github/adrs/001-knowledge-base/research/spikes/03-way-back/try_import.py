"""Import what to_joplin.py writes into throwaway profiles and compare field by field, read back through the raw export.

    python3 ../02-profile-and-pages/round_trip.py tmp/round     # first: makes the notes and the base
    python3 try_import.py tmp/round tmp/back [part ...]
"""
import os, re, shutil, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "01-joplin-reference"), str(HERE.parent / "02-profile-and-pages")]
from joplin_ref import Profile, parse_raw, throwaway
from pages import import_into, read_profile, time_out
from to_joplin import NOTE, changed, item, new_id, read_base, write_jex, write_md, write_raw

source, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
wanted = sys.argv[3:]
work.mkdir(parents=True, exist_ok=True)
pages = read_base(source / "base")
ROOT, NOW = "From kb", "2020-02-02T03:04:05.006Z"
TABLES = ("notes", "folders", "tags", "note_tags", "resources")


def fresh(name):
    p = work / name
    if p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()
    return p


def said(text):
    return " | ".join(l for l in text.splitlines() if l.strip() and "Warning" not in l and "node --trace" not in l)[:300]


def notebook(raw, i):
    path = []
    while i in raw["folder"]:
        path.insert(0, raw["folder"][i]["title"])
        i = raw["folder"][i]["parent_id"]
    return path


def read(profile):
    out = fresh("read-back")
    profile.export("raw", out)
    return parse_raw(out)


def compare(raw, pages, root=None, old=(), flat=False):
    """Every field a page holds. Pages are matched by the time they were made, which differs for each, else by title."""
    notes = [n for i, n in raw["note"].items() if i not in old]
    by_time, by_title = {n["user_created_time"]: n for n in notes}, {n["title"]: n for n in notes}
    # Ids are new, so a link is compared by the title it leads to. A link that leads nowhere keeps its id.
    ours = {p["joplin_id"]: p["title"] for p in pages.values() if "joplin_id" in p}
    lead = lambda body, titles: re.sub(r":/([0-9a-f]{32})", lambda m: ":/" + titles.get(m[1], m[1]), body)
    wrong, exact, kept = Counter(), 0, 0
    samples = {}
    for path, p in pages.items():
        n = by_time.get(time_out(p["created"])) if "created" in p else by_title.get(p["title"])
        n = n or by_title.get(p["title"])
        if not n:
            wrong["lost"] += 1
            samples.setdefault("lost", []).append(path)
            continue
        when = lambda k: time_out(p[k]) if p.get(k) else ""
        want = {"title": p["title"], "body": lead(p["body"], ours), "is_todo": str(int(p.get("todo", False))), "todo_due": str(p.get("due", 0)),
                "todo_completed": str(p.get("done", 0)), "author": p.get("author", ""), "source_url": p.get("source", ""),
                "markup_language": str(p.get("markup", 1)), "user_created_time": when("created"), "user_updated_time": when("updated"),
                "notebook": ([root] if root else []) + ([] if flat else p["notebook"])}
        have = dict(n, body=lead(n["body"], {i: m["title"] for i, m in raw["note"].items()}), notebook=notebook(raw, n["parent_id"]))
        bad = [k for k in want if want[k] != have[k] and not (k.startswith("user_") and "created" not in p)]
        exact += not bad
        kept += n["id"] == p.get("joplin_id")
        for k in bad:
            wrong[k] += 1
            samples.setdefault(k, []).append(f"{path}: {str(want[k])[-45:]!r} -> {str(have[k])[-45:]!r}")
    print(f"  {len(notes)} notes that were not there, {exact} of {len(pages)} pages exact in 11 fields, ids kept {kept}, wrong: {dict(wrong)}")
    for k, lines in samples.items():
        for line in lines[:4]:
            print(f"    {k}: {line}")
    print("  notebooks:", sorted("/".join(notebook(raw, i)) for i in raw["folder"]))


def rows(profile):
    # A profile that Joplin has not opened yet has no database.
    return {t: {r["id"]: r for r in profile.rows(t)} if profile.data.exists() else {} for t in TABLES}


def harm(before, after):
    for t in TABLES:
        gone = [i for i in before[t] if i not in after[t]]
        diff = {i: [k for k in r if r[k] != after[t][i][k]] for i, r in before[t].items() if i in after[t] and r != after[t][i]}
        print(f"  {t}: {len(before[t])} were there, {len(gone)} gone, {len(diff)} changed, {len(after[t]) - len(before[t]) + len(gone)} new", list(diff.values())[:4])


def in_use(name):
    """A profile that has a notebook of its own, with a note, and one whose name is also in the export."""
    b = Profile(work / name)
    for args in (("mkbook", "Book"), ("mknote", "mine"), ("mkbook", "Mine"), ("mknote", "mine too")):
        b.run(*args)
    return b


def copy_of_source():
    shutil.copytree(source / "a", fresh("src"))
    return Profile(work / "src", new=False)


def into(b, form, out, *name):
    """Through a batch file with one more command after the import, because a client that ends right after an import can lose the last notes (part 8)."""
    lines = work / "import.txt"
    lines.write_text(f'import --format {form} "{out}" ' + " ".join(f'"{n}"' for n in name) + "\nstatus\n")
    return b.run("batch", lines).split("# Attachments")[0]


def write(form, pages, root=None):
    out = fresh("out." + form)
    fresh("out.jex.raw")
    warnings = {"raw": write_raw, "jex": write_jex}[form](pages, out, root) if form != "md_frontmatter" else write_md(pages, out)
    return out, warnings


def part(name):
    print(f"\n== {name}", flush=True)
    return not wanted or name.split(":")[0] in wanted


if part("1: into an empty profile"):
    for form in ("raw", "jex", "md_frontmatter"):
        out, warnings = write(form, pages)
        b = Profile(work / "b")
        print(f"{form}: said:", said(into(b, form, out)), "| our warnings:", warnings)
        compare(read(b), pages, root=out.name if form == "md_frontmatter" else None)

if part("2: into a profile in use"):
    for form, name in (("raw", None), ("raw", "new"), ("md_frontmatter", None), ("md_frontmatter", "new")):
        out, _ = write(form, pages)
        b = in_use("b")
        before = rows(b)
        if name:
            b.run("mkbook", name)
        print(f"{form}, notebook named: {name}: said:", said(into(b, form, out, *([name] if name else []))))
        compare(read(b), pages, root=name or "Mine", old=before["notes"], flat=form == "raw")
        harm(before, rows(b))

if part("3: with no target, as the desktop app does"):
    for root in (None, ROOT):
        out, _ = write("raw", pages, root)
        b = in_use("b")
        before, plain = rows(b), b.command
        b.command = lambda *a: [plain(*a)[0], "-r", str(HERE / "no-target.js"), *plain(*a)[1:]]
        print(f"root {root}: said:", said(into(b, "raw", out)))
        b.command = plain
        compare(read(b), pages, root=root, old=before["notes"])
        harm(before, rows(b))

if part("4: back into the profile the notes came from"):
    base = fresh("base")
    shutil.copytree(source / "base", base)
    edited = base / "book/to-do-open.md"
    edited.write_bytes(edited.read_bytes() + b"\nedited here")
    links = {p["title"]: p for p in pages.values()}
    target, attachment = links["link target"]["joplin_id"], next(iter({r["id"] for r in Profile(source / "a", new=False).rows("resources")}))
    (base / "book" / "ours.md").write_text(f"[t](link-target.md#part) and [again](:/{target}) and {target} as text, ![x](:/{attachment})\n")
    all_pages = read_base(base)
    some = {o: p for o, p in all_pages.items() if changed(p)}
    print("new or changed here:", sorted(some))
    for name, chosen in (("all", all_pages), ("only new or changed", some)):
        out, warnings = write("raw", chosen, ROOT)
        b = copy_of_source()
        before = rows(b)
        b.run("mkbook", ROOT)
        print(f"{name}: said:", said(into(b, "raw", out, ROOT)), "| our warnings:", warnings)
        raw = read(b)
        compare(raw, chosen, root=ROOT, old=before["notes"], flat=True)
        harm(before, rows(b))
        n = next(n for n in raw["note"].values() if n["title"] == "ours")
        by_id = {i: n["title"] for i, n in raw["note"].items()}
        print("  link in ours:", n["body"].strip().replace(target, "<old id>"), "->", by_id.get(n["body"].split(":/")[1][:32], "nothing"))
        again = fresh("base-again")
        shutil.copytree(base, again)
        items = read_profile(b.data / "database.sqlite")
        # The mark is what the next import can tell our copies by. Without it, each of them becomes a second page.
        for label, notes in (("as it is", items["notes"]), ("leaving out notes marked kb", [n for n in items["notes"] if n["source_application"] != "kb"])):
            shutil.rmtree(again)
            shutil.copytree(base, again)
            count, _ = import_into(again, dict(items, notes=notes))
            print(f"  kb import after that, {label}: new {count['new']}, same {count['same']}")

if part("5: which properties may be left out"):
    out = fresh("out.raw")
    out.mkdir()
    book = new_id("one")
    (out / f"{book}.md").write_bytes(item("One", "", id=book, updated_time=NOW, type_=2))

    def one(title, **props):
        i = new_id(title)
        (out / f"{i}.md").write_bytes(item(title, "text", **{k: v for k, v in dict({"id": i, "parent_id": book, "updated_time": "2020-02-02T03:04:05.006Z"}, **props).items() if v is not None}, type_=NOTE))
    WHEN = "2020-01-02T03:04:05.006Z"
    one("only id, parent_id, updated_time, type_")
    one("parent_id empty", parent_id="")
    one("created_time too", created_time=WHEN)
    one("the times the user sees too", user_created_time="2019-01-02T03:04:05.006Z", user_updated_time="2019-01-02T03:04:05.006Z")
    one("time zero", created_time="1970-01-01T00:00:00.000Z", updated_time="1970-01-01T00:00:00.000Z")
    one("before 1970", created_time="1969-12-31T00:00:00.000Z")
    one("marked", source_application="kb")
    b = Profile(work / "b")
    print("said:", said(into(b, "raw", out)))
    raw = read(b)
    for n in raw["note"].values():
        print(f"  {n['title']}: in {notebook(raw, n['parent_id'])};", {k: v for k, v in n.items() if v not in ("", "0", "0.00000000", "0.0000") and k not in ("id", "parent_id", "title", "body", "type_")})
    print("  notebook:", [f for f in raw["folder"].values()])

if part("6: files that go wrong"):
    def attempt(title, files, *prepare):
        out = fresh("out.raw")
        out.mkdir()
        for name, data in files.items():
            (out / name).write_bytes(data)
        b = Profile(work / "b")
        for args in prepare:
            b.run(*args)
        result = said(into(b, "raw", out)) if title.startswith("ok") else said(b.run("import", "--format", "raw", out, ok=False))
        print(f"{title}: said:", result.replace(str(work), "."))
        print("   there now:", [(n["title"], n["body"][:60], "in the trash" if n["deleted_time"] else "") for n in b.rows("notes")], [(f["title"], bool(f["deleted_time"])) for f in b.rows("folders")])
    A, B, F = "a" * 32, "b" * 32, "f" * 32
    good = lambda i, t, body="text": item(t, body, id=i, parent_id=F, updated_time=NOW, type_=NOTE)
    book = item("One", "", id=F, updated_time=NOW, type_=2)
    attempt("a README.md in the folder", {f"{A}.md": good(A, "first"), f"{F}.md": book, "z.md": b"# Read me\n\ntext here\n", "zz.md": good(B, "last")})
    attempt("a note without updated_time", {f"{A}.md": good(A, "first"), f"{B}.md": item("second", "", id=B, parent_id=F, type_=NOTE), f"{F}.md": book})
    attempt("a note without parent_id", {f"{A}.md": good(A, "first"), f"{B}.md": item("second", "", id=B, updated_time=NOW, type_=NOTE), f"{F}.md": book})
    attempt("two notes without id", {f"{n}.md": item(n, "", parent_id=F, updated_time=NOW, type_=NOTE) for n in ("one", "two")} | {f"{F}.md": book})
    attempt("the only notebook is in the trash", {f"{A}.md": good(A, "first"), f"{F}.md": book}, ("mkbook", "Old"), ("rmbook", "-f", "Old"))
    names = {"backslash-n": "C:\\new\\readme", "line break": "one\ntwo", "blank line": "one\n\ntwo", "carriage return": "a\rb", "two backslashes, n": "a\\\\n", "backslash, line break": "a\\\nb", "ends in a backslash": "a\\"}
    out = fresh("out.raw")
    out.mkdir()
    for k, t in names.items():
        (out / f"{new_id(k)}.md").write_bytes(item(t, "body of " + k, id=new_id(k), parent_id=F, updated_time=NOW, type_=NOTE))
    (out / f"{F}.md").write_bytes(item("C:\\new", "", id=F, updated_time=NOW, type_=2))
    b = Profile(work / "b")
    into(b, "raw", out)
    got = {n["body"]: n["title"] for n in b.rows("notes")}
    for k, t in names.items():
        print(f"  title with {k}: {'survives' if got.get('body of ' + k) == t else 'CHANGED'}: {t!r} -> {got.get('body of ' + k)!r}")
    print("  notebook title:", b.rows("folders")[0]["title"] == "C:\\new")

if part("7: Joplin's front matter with an id"):
    p = dict(next(p for p in pages.values() if p["title"] == "link target"), body="written by kb")
    for where in ("empty", "source"):
        out = fresh("out.md")
        write_md({"x.md": p}, out, with_id=True)
        b = Profile(work / "b") if where == "empty" else copy_of_source()
        before = rows(b)
        b.run("mkbook", ROOT)
        print(f"{where}: said:", said(into(b, "md_frontmatter", out, ROOT)))
        after = rows(b)
        harm(before, after)
        print("  new notes:", [(n["title"], n["body"][:80]) for i, n in after["notes"].items() if i not in before["notes"]])
        if where == "source":
            print("  the old note now:", after["notes"][p["joplin_id"]]["body"])

if part("8: does every note arrive"):
    plain = {f"{k:03}.md": {"title": f"n{k}", "notebook": ["One"], "body": "text", "created": 1600000000000 + k * 1001, "updated": 1600000000000} for k in range(66)}
    out = fresh("out with a space")
    write_raw(plain, out, ROOT)
    for name in ("into-empty.txt", "into-used.txt", None):
        got = Counter()
        for _ in range(int(os.environ.get("TIMES", 10))):
            b = Profile(work / "b")
            b.run("batch", out / name) if name else b.run("import", "--format", "raw", out)
            got[len(b.rows("notes"))] += 1
        print(f"  {name or 'import alone'}: notes that arrived of 66, and how often: {dict(got)}; notebooks: {sorted(f['title'] for f in b.rows('folders'))}", flush=True)

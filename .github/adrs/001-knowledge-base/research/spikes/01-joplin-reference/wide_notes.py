"""Where the raw export and import are exact, and where not. Made-up notes on throwaway profiles.

The export is compared with every column the client's own database holds, the import with the profile the export came from.
Usage: wide_notes.py WORKDIR   (a folder inside a folder named tmp)
"""
import shutil, sys, time, urllib.error
from pathlib import Path
from joplin_ref import Profile, parse_raw

work = Path(sys.argv[1])
TABLES = {"note": "notes", "folder": "folders", "resource": "resources", "tag": "tags", "note_tag": "note_tags"}
TIMES = {"created_time", "updated_time", "user_created_time", "user_updated_time"}
NUMBERS = {"latitude", "longitude", "altitude", "order"}
DEAD = "0123456789abcdef0123456789abcdef"
names = {}   # id -> the name of the case, for the report


def show(v):
    s = repr(v)
    return s if len(s) < 90 else s[:60] + f"... ({len(s)} characters)"


def iso(ms):
    if not ms:
        return ""
    s, rest = divmod(ms, 1000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(s)) + f".{rest:03d}Z"


def same(field, db, raw):
    if field in TIMES:
        return iso(db) == raw
    if field in NUMBERS:
        return float(db) == float(raw)
    return ("" if db is None else str(db)) == raw


a = Profile(work / "a")
with a.server():
    def folder(title, parent=""):
        i = a.api("POST", "/folders", {"title": title, "parent_id": parent})["id"]
        names[i] = "notebook " + title
        return i

    count = 0

    def note(name, title=None, body="text", parent=None, **more):
        global count
        count += 1
        made = {"title": name if title is None else title, "body": body, "parent_id": parent or book,
                "user_created_time": 1600000000000 + count * 1001, "user_updated_time": 1650000000000 + count * 1001, **more}
        try:
            i = a.api("POST", "/notes", made)["id"]
        except urllib.error.HTTPError as e:
            print(f"refused by the client: {name}: {e.read().decode()[:160]!r}")
            return None
        names[i] = name
        got = a.api("GET", f"/notes/{i}", fields=",".join(made))
        for k, v in made.items():
            if (float(got[k]) if k in NUMBERS else got[k]) != v:
                print(f"changed on the way in: {name}: {k}: {show(v)} -> {show(got[k])}")
        return i

    book = folder("Book")
    inner = folder("Inner", book)
    deep = folder("Deep", inner)
    folder("Empty")
    twins = [folder("Twin"), folder("Twin")]
    odd = folder("C:\\new")
    gone = folder("Gone")
    note("in a nested notebook", parent=deep)
    for n, t in enumerate(twins):
        note(f"in twin {n}", parent=t)
    note("in a notebook with a backslash-n name", parent=odd)
    note("in a notebook in the trash", parent=gone)

    note("title: backslash-n", "C:\\new\\readme")
    note("title: line break", "one\ntwo")
    note("title: blank line", "one\n\ntwo")
    note("title: empty", "")
    note("title: byte order mark", chr(0xFEFF) + "title")
    note("body: backslash-n", body="C:\\new and \\r")
    note("body: one line break", body="\n")
    note("body: spaces at the ends", body="  text \t ")
    note("body: byte order mark", body=chr(0xFEFF) + "text")
    note("body: control characters", body="a" + chr(1) + chr(11) + chr(12) + "b" + chr(0x2028) + "c" + chr(0x85) + "d")
    note("body: zero byte", body="a" + chr(0) + "b")
    note("body: lone carriage return", body="a\rb")
    note("body: decomposed letter", body="e" + chr(0x301) + " and " + chr(0xE9))
    note("body: one megabyte", body="0123456789abcde\n" * 65536)

    note("to-do: open", is_todo=1)
    note("to-do: finished", is_todo=1, todo_completed=1650000001234)
    note("to-do: due and finished", is_todo=1, todo_due=1650000005678, todo_completed=1650000001234)
    note("place: 8 digits", latitude=52.12345678, longitude=-13.40495399, altitude=34.1234)
    note("place: 12 digits", latitude=52.123456789012, longitude=13.404953991234, altitude=34.123456)
    note("markup: HTML", body="<p>one <b>two</b></p>", markup_language=2)
    note("author and address", author="A. Writer", source_url="https://example.invalid/a?b=c: d")
    note("author: spaces at the ends", author="  A. Writer ")
    note("author: line break", author="one\ntwo")
    note("author: backslash-n", author="C:\\new")
    note("author: backslash, line break", author="one\\\ntwo")
    note("time: before 1970", user_created_time=-86400123)
    note("time: zero", user_updated_time=0)
    note("time: year 2100", user_updated_time=4102444800123)

    picture = a.attach("picture.png", bytes(range(256)) * 4)["id"]
    plain = a.attach("no ending", b"text\r\n")["id"]
    alone = a.attach("not linked.bin", b"alone")["id"]
    lost = a.attach("lost.bin", b"lost")["id"]
    names.update({picture: "attachment picture.png", plain: "attachment without ending", alone: "attachment no note links to",
                  lost: "attachment whose file is lost"})
    target = note("link: target")
    note("link: picture", body=f"![p](:/{picture}) and [f](:/{plain}) and [l](:/{lost})")
    note("link: note", body=f"[t](:/{target})")
    note("link: note with anchor", body=f"[t](:/{target}#part)")
    note("link: in code", body=f"~~~\n[t](:/{target})\n~~~")
    note("link: the id as text, too", body=f"[t](:/{target}) is {target}")
    note("link: only the id as text", body=f"see {target} for more than that")
    note("link: dead", body=f"[t](:/{DEAD})")
    note("link: HTML", body=f'<a href=":/{target}">t</a><img src=":/{picture}"/>', markup_language=2)

    tagged = note("tags: two")
    for title in ("two words", "Mixed Case", "C:\\new"):
        t = a.api("POST", "/tags", {"title": title})
        names[t["id"]] = f"tag {title}"
        if t["title"] != title:
            print(f"changed on the way in: tag {title!r} -> {t['title']!r}")
        a.api("POST", f"/tags/{t['id']}/notes", {"id": tagged})
    names[a.api("POST", "/tags", {"title": "unused"})["id"]] = "tag on no note"

    conflict = note("conflict")
    a.api("PUT", f"/notes/{conflict}", {"is_conflict": 1})
    trashed = note("in the trash")
    a.api("DELETE", f"/notes/{trashed}")
    a.api("DELETE", f"/folders/{gone}")
    orphan = note("notebook missing")
    a.api("PUT", f"/notes/{orphan}", {"parent_id": DEAD})
    ordered = note("own order")
    a.api("PUT", f"/notes/{ordered}", {"order": 1234567.5})
(a.data / "resources" / (lost + ".bin")).unlink()

for old in ("raw", "raw-b"):
    shutil.rmtree(work / old, ignore_errors=True)
print("\nexport said:", a.export("raw", work / "raw").split("(node:")[0].strip() or "nothing")
raw = parse_raw(work / "raw")
before = {kind: {r["id"]: r for r in a.rows(table)} for kind, table in TABLES.items()}
print("\nTHE EXPORT, against every column of the database")
for kind, rows in before.items():
    exact = 0
    for i, row in rows.items():
        name = names.get(i, i if kind != "note_tag" else "tag link")
        if i not in raw[kind]:
            print(f"  not exported: {kind}: {name}")
            continue
        wrong = [f for f in row if not same(f, row[f], raw[kind][i].get(f, "(no such field)"))]
        exact += not wrong
        for f in wrong:
            print(f"  differs: {kind}: {name}: {f}: {show(row[f])} -> {show(raw[kind][i].get(f, '(no such field)'))}")
    print(f"  {kind}: {len(rows)} in the database, {len(raw[kind])} exported, {exact} exact in all {len(next(iter(rows.values())))} columns")
for i, r in raw["resource"].items():
    file = [f for f in (a.data / "resources").glob(i + "*")]
    print(f"  bytes of {names[i]}:", "same" if file and file[0].read_bytes() == r["content"] else f"in the export: {r['content']}")


def path(folders, i):
    parts = []
    while i in folders:
        parts.append(folders[i]["title"])
        i = folders[i]["parent_id"]
    return parts[::-1] + (["(missing)"] if i else [])


def tags(world, note_id):
    return sorted(world["tag"][l["tag_id"]]["title"] for l in world["note_tag"].values() if l["note_id"] == note_id)


def imported(title, prepare=None, *notebook):
    print(f"\nTHE IMPORT, {title}")
    b = Profile(work / "b")
    if prepare:
        b.run(*prepare)
    said = b.import_("raw", work / "raw", *notebook)
    print("  said:", said.split("(node:")[0].strip().replace("\n", " | "))
    after = {kind: {r["id"]: r for r in b.rows(table)} for kind, table in TABLES.items()}
    print("  counts, exported and now there:", {k: (len(raw[k]), len(after[k])) for k in TABLES})
    # New ids, so notes are matched by the time they were made, which is different for each.
    by_time = {n["user_created_time"]: n for n in after["note"].values()}
    pairs = {i: by_time.get(before["note"][i]["user_created_time"]) for i in raw["note"]}
    new = {i: n["id"] for i, n in pairs.items() if n}
    by_name = {r["title"]: r for r in after["resource"].values()}
    new.update({i: by_name[r["title"]]["id"] for i, r in raw["resource"].items() if r["title"] in by_name})
    exact, kept = 0, sum(i == j for i, j in new.items())
    changes = {}
    for i, n in pairs.items():
        old = before["note"][i]
        if not n:
            print("  lost:", names[i])
            continue
        want = dict(old, notebook=path(before["folder"], old["parent_id"]), tags=tags(before, i))
        have = dict(n, notebook=path(after["folder"], n["parent_id"]), tags=tags(after, n["id"]))
        for was, now in new.items():
            want["body"] = want["body"].replace(":/" + was, ":/" + now)
        wrong = [f for f in want if f not in ("id", "parent_id") and want[f] != have[f]]
        exact += not wrong
        for f in wrong:
            changes.setdefault(f, []).append(f"{names[i]}: {show(want[f])} -> {show(have[f])}")
    for f, lines in changes.items():
        print(f"  {f} changed in {len(lines)}:")
        for line in lines[:12]:
            print("    " + line)
    print(f"  notes exact in every column, notebook and tags (ids in links mapped): {exact} of {len(pairs)}; ids kept: {kept}")
    print("  notebooks:", sorted("/".join(path(after["folder"], i)) for i in after["folder"]))
    print("  tags:", sorted(t["title"] for t in after["tag"].values()))
    for i, r in raw["resource"].items():
        got = by_name.get(r["title"])
        if got:
            file = list((b.data / "resources").glob(got["id"] + "*"))
            wrong = [f for f in got if f != "id" and before["resource"][i][f] != got[f]]
            print(f"  {names[i]}: bytes", "same" if file and file[0].read_bytes() == r["content"] else "missing", "; columns changed:", wrong)
        else:
            print("  lost:", names[i])
    changed = {}
    for i in raw["folder"]:
        now = [f for f in after["folder"].values() if f["created_time"] == before["folder"][i]["created_time"]]
        for f in before["folder"][i] if now else []:
            if f not in ("id", "parent_id", "title") and now[0][f] != before["folder"][i][f]:
                changed.setdefault(f, []).append(names[i])
    print("  notebook columns changed:", changed)


imported("into an empty profile")
imported("into a profile that has one notebook", ("mkbook", "Mine"))

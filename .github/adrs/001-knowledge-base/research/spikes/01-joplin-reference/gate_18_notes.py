"""The gate: does the research page's table of 18 made-up notes hold? Exit 1 if not.

Usage: gate_18_notes.py WORKDIR   (a folder inside a folder named tmp)
"""
import json, shutil, sys, time
from pathlib import Path
from joplin_ref import Profile, parse_raw

work = Path(sys.argv[1])
NL, CR = "\n", "\r"
# The page's own notes, unchanged: the shapes that break a round trip.
CASES = [
    ("plain", "one line"),
    ("empty body", ""),
    ("a/b: slash and colon", "text"),
    ("same title", "first"),
    ("same title", "second"),
    ("Same Title", "third, other case"),
    ("trailing newlines", "text" + NL * 3),
    ("leading newlines", NL * 2 + "text"),
    ("front matter in the body", NL.join(["---", "title: not the title", "---", "", "text"])),
    ("looks like properties", NL.join(["text", "", "id: 123", "type_: 1"])),
    ("unicode " + chr(0xE9) + chr(0x1F642) + chr(0x4E2D), chr(0xFC) + chr(0x1F680)),
    ("crlf", "a" + CR + NL + "b" + CR + NL),
    ("x" * 180, "long title"),
    ("  spaces around  ", "text"),
    ("quote ' and \" and #tag", "text"),
    (".hidden", "text"),
    ("CON", "text"),
    ("table", NL.join(["| a | b |", "|---|---|", "| 1 | 2 |"])),
]
CREATED, UPDATED = 1600000000000, 1650000000000


def iso(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms // 1000)) + f".{ms % 1000:03d}Z"


def key(note):
    return tuple(str(note[f]) for f in ("title", "body", "is_todo", "user_created_time", "user_updated_time"))


a = Profile(work / "a")
version = a.run("version")
with a.server():
    book = a.api("POST", "/folders", {"title": "Book"})["id"]
    start = time.time()
    ids = [a.api("POST", "/notes", {"title": t, "body": b, "parent_id": book, "is_todo": i % 2,
                                    "user_created_time": CREATED + i * 1001, "user_updated_time": UPDATED + i * 1001})["id"]
           for i, (t, b) in enumerate(CASES)]
    per_note = (time.time() - start) / len(CASES)
    stored = {n["id"]: {**n, "user_created_time": iso(n["user_created_time"]), "user_updated_time": iso(n["user_updated_time"])}
              for n in a.all("/notes", fields="id,title,body,is_todo,user_created_time,user_updated_time")}
sent = {i: (t, b, str(n % 2), iso(CREATED + n * 1001), iso(UPDATED + n * 1001)) for n, (i, (t, b)) in enumerate(zip(ids, CASES))}


def by_id(notes):
    return [sum(sent[i][:3] == key(notes[i])[:3] for i in ids), sum(sent[i] == key(notes[i]) for i in ids), len(notes)]


got = {"stored through the data API": by_id(stored)}
for form, name in (("raw", "raw"), ("jex", "all.jex"), ("md_frontmatter", "md")):
    for old in (work / name, work / ("again-" + form)):
        shutil.rmtree(old, ignore_errors=True)
    a.export(form, work / name)
    if form == "raw":
        got["raw export, by id"] = by_id(parse_raw(work / name)["note"])
    b = Profile(work / ("back-" + form))
    b.import_(form, work / name)
    b.export("raw", work / ("again-" + form))
    # The import gives new ids, so the notes that come back are matched by what they hold.
    back = [key(n) for n in parse_raw(work / ("again-" + form))["note"].values()]
    got["out and in as " + form] = [sum(k[:3] in [x[:3] for x in back] for k in sent.values()),
                                    sum(k in back for k in sent.values()), len(back)]

want = {k: [18, 1 if "md_" in k else 18, 18] for k in got}
print(json.dumps({"version": version, "seconds per note": round(per_note, 4)}))
for k, v in got.items():
    print(f"{k:32} same without times {v[0]}, same with times {v[1]}, notes {v[2]}")
print("GATE HOLDS" if got == want else f"GATE FAILS, wanted {want}")
sys.exit(got != want)

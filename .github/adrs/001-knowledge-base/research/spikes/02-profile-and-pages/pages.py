"""Read a Joplin profile without changing it, write its notes as pages, and do so again later. The smallest code that shows it can be done.

    items = read_profile("tmp/x/profile/database.sqlite")
    count, lines = import_into("tmp/x/base", items)
"""
import hashlib, json, re, sqlite3, subprocess, unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

KEYS = ("title", "created", "updated", "todo", "due", "done", "author", "source", "markup", "notebook",
        "joplin_id", "joplin_version_of", "joplin_seen")
TIMES, TEXTS = ("created", "updated", "due", "done"), ("title", "author", "source")
RESERVED = {"index", "log", "readme", "agents", "claude"}  # names that mean something to a base or to agents
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
# What YAML forbids in a file, and what breaks a line in some editors.
UNSAFE = re.compile("[" + chr(0x7F) + "-" + chr(0x9F) + chr(0x2028) + chr(0x2029) + chr(0xFEFF) + chr(0xFFFE) + chr(0xFFFF) + "]")


# The profile

def read_profile(db):
    """Everything in one short read transaction, so that all rows belong together and the client is not kept waiting."""
    con = sqlite3.connect(f"file:{quote(str(db))}?mode=ro", uri=True, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("begin")
        read = lambda sql: [dict(r) for r in con.execute(sql)]
        return {"notes": read("select * from notes"), "folders": {f["id"]: f for f in read("select * from folders")},
                "attachments": con.execute("select count(*) from resources").fetchone()[0],
                "tag links": con.execute("select count(*) from note_tags").fetchone()[0]}
    finally:
        con.close()


def kind(note, folders):
    """Each note is counted once, under the first of these that holds."""
    if note["encryption_applied"]:
        return "encrypted"
    if note["is_conflict"]:
        return "conflict"
    if note["deleted_time"]:
        return "trash"
    at, seen = note["parent_id"], set()
    while at:
        if at not in folders or at in seen:
            return "no notebook"
        seen.add(at)
        if folders[at]["deleted_time"]:
            return "trash"
        if folders[at]["encryption_applied"]:
            return "encrypted"
        at = folders[at]["parent_id"]
    return "normal" if seen else "no notebook"


# One page

def time_out(ms):
    return (EPOCH + timedelta(milliseconds=ms)).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def time_in(text):
    return (datetime.fromisoformat(text) - EPOCH) // timedelta(milliseconds=1)


def quoted(text):
    """A JSON string, which YAML reads too."""
    return UNSAFE.sub(lambda m: chr(92) + "u%04x" % ord(m[0]), json.dumps(text, ensure_ascii=False))


def page_of(note, folders):
    path, at = [], note["parent_id"]
    while at:
        path.insert(0, folders[at]["title"])
        at = folders[at]["parent_id"]
    p = {"title": note["title"], "created": note["user_created_time"], "updated": note["user_updated_time"], "notebook": path,
         "joplin_id": note["id"], "body": note["body"]}
    if note["is_todo"]:
        p["todo"] = True
    for key, column in (("due", "todo_due"), ("done", "todo_completed"), ("author", "author"), ("source", "source_url")):
        if note[column]:
            p[key] = note[column]
    if note["markup_language"] != 1:
        p["markup"] = note["markup_language"]
    return p


def render(p, extra=()):
    lines = []
    for key in KEYS:
        if key in p:
            v = p[key]
            if key in TIMES:
                v = time_out(v)
            elif key == "notebook":
                v = "[" + ", ".join(map(quoted, v)) + "]"
            elif key in TEXTS:
                v = quoted(v)
            elif key == "todo":
                v = "true"
            lines.append(f"{key}: {v}")
    # The body starts right after the closing line and runs to the end of the file, so no byte of it needs a rule.
    return "\n".join(["---", *lines, *extra, "---", ""]).encode() + p["body"].encode()


def parse(data):
    """The page, and the front matter lines that are not ours. None if it did not come from Joplin."""
    if not data.startswith(b"---\n") or b"\n---\n" not in data:
        return None, []
    head, _, body = data[4:].partition(b"\n---\n")
    p, extra = {"body": body.decode()}, []
    for line in head.decode().split("\n"):
        key, _, v = line.partition(": ")
        if key not in KEYS:
            extra.append(line)
        elif key in TIMES:
            p[key] = time_in(v)
        elif key.startswith("joplin_"):
            p[key] = v
        else:
            try:
                p[key] = json.loads(v)
            except ValueError:
                p[key] = v.strip()  # a person wrote it by hand, without quotes
    return (p if "joplin_seen" in p else None), extra


def seen(p):
    """The hash of the page as the import writes it. Equal hashes mean that nothing the import cares for has changed."""
    return hashlib.sha256(render({k: v for k, v in p.items() if k != "joplin_seen"})).hexdigest()[:16]


def same_but_time(a, b):
    return seen(dict(a, updated=0)) == seen(dict(b, updated=0))


# Where a page goes

def slug(title):
    s = "".join(c if c.isalnum() else "-" for c in unicodedata.normalize("NFC", title).lower())
    s = re.sub("-+", "-", s).strip("-")
    while len(s.encode()) > 100:  # room for an id, and for file systems that count bytes
        s = s[:-1]
    return s.strip("-") or "untitled"


def key(name):
    """Two names with one key are one file on a disk that ignores case and Unicode form."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", name).casefold())


def folder_of(p):
    return "/".join((["archive"] if p.get("todo") and p.get("done") else []) + [slug(t) for t in p["notebook"]])


def name_in(folder, p, taken):
    """The title. If that is taken, the title and the start of the id, which does not depend on what else is there."""
    s, i = slug(p["title"]), p["joplin_id"]
    for name in ([] if s in RESERVED else [s]) + [f"{s}-{i[:8]}", f"{s}-{i}"]:
        path = f"{folder}/{name}.md"
        if key(path) not in taken:
            taken.add(key(path))
            return path
    raise ValueError(f"no free name for {i}")


# The import

def git(base, *args, data=None):
    return subprocess.run(["git", "-C", str(base), *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def deleted_here(base, on_disk):
    """Joplin id -> the hashes seen of it, for pages that git knows and the disk no longer has. So no list of deletions is kept."""
    if subprocess.run(["git", "-C", str(base), "rev-parse", "-q", "--verify", "HEAD"], stdout=subprocess.PIPE).returncode:
        return {}
    blobs = [line.split()[2] for line in git(base, "ls-tree", "-r", "HEAD").decode().splitlines()]
    raw = git(base, "log", "-m", "--no-renames", "--diff-filter=D", "--raw", "--no-abbrev", "--format=").decode()
    blobs += [line.split()[2] for line in raw.splitlines()]
    out, gone, at = git(base, "cat-file", "--batch", data="\n".join(blobs).encode()), {}, 0
    while at < len(out):
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        try:
            p, _ = parse(out[end + 1:end + 1 + size])
        except ValueError:
            p = None
        if p:
            i = p.get("joplin_id") or p.get("joplin_version_of")
            if i not in on_disk:
                gone.setdefault(i, set()).add(p["joplin_seen"])
        at = end + 1 + size + 1
    return gone


def put(base, path, data):
    f = Path(base, path)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)


def beside(base, stem, p):
    """Joplin's version under a name of its own. It has no joplin_id, so it is never taken for the page itself."""
    path = f"{stem}.joplin-{p['joplin_seen'][:8]}.md"
    q = dict(p, joplin_version_of=p["joplin_id"])
    del q["joplin_id"]
    put(base, path, render(q))
    return path


def import_into(base, items):
    base = Path(base)
    files = [str(f.relative_to(base)) for f in base.rglob("*") if f.is_file() and ".git" not in f.relative_to(base).parts]
    taken, ours = {key(f) for f in files}, {}
    for f in files:
        if f.endswith(".md"):
            p, extra = parse((base / f).read_bytes())
            if p and "joplin_id" in p:
                ours[p["joplin_id"]] = (f, p, extra)
    if not (base / ".gitattributes").exists():
        put(base, ".gitattributes", b"* -text\n")  # else git may change line ends, by the settings of whoever clones
    gone = deleted_here(base, ours)
    count, lines = Counter(), []
    kinds = {n["id"]: kind(n, items["folders"]) for n in items["notes"]}
    # A fixed order, so that a first import gives the same names every time.
    for note in sorted(items["notes"], key=lambda n: (n["user_created_time"], n["id"])):
        i = note["id"]
        if kinds[i] != "normal":
            count["left out: " + kinds[i]] += 1
            continue
        theirs = page_of(note, items["folders"])
        theirs["joplin_seen"] = now = seen(theirs)
        count["coordinates left out"] += any(float(note[k]) for k in ("latitude", "longitude", "altitude"))
        if i not in ours:
            if i not in gone:
                put(base, name_in(folder_of(theirs), theirs, taken), render(theirs))
                count["new"] += 1
            elif now in gone[i]:
                count["deleted here, stays deleted"] += 1
            else:
                stem = folder_of(theirs) + "/" + slug(theirs["title"])
                if not (base / f"{stem}.joplin-{now[:8]}.md").exists():
                    lines.append(f"{beside(base, stem, theirs)}: deleted here, changed in Joplin: this is Joplin's version")
                    count["deleted here, changed in Joplin"] += 1
                else:
                    count["deleted here, stays deleted"] += 1
            continue
        path, mine, extra = ours[i]
        old, here = mine["joplin_seen"], seen(mine)
        if now == old:
            count["same" if here == old else "changed here only"] += 1
        elif here == old or same_but_time(mine, theirs):
            if str(Path(path).parent) == folder_of(mine) != folder_of(theirs):  # moved in Joplin, not moved here
                target = name_in(folder_of(theirs), theirs, taken)
                (base / target).parent.mkdir(parents=True, exist_ok=True)
                (base / path).rename(base / target)
                path = target
                count["moved"] += 1
            put(base, path, render(theirs, extra))
            count["changed in Joplin only" if here == old else "same change on both sides"] += 1
        else:
            other = beside(base, path[:-3], theirs)
            put(base, path, render(dict(mine, joplin_seen=now), extra))  # so that this version is reported once
            count["changed on both sides"] += 1
            lines.append(f"{path}: changed here and in Joplin: ours is kept, Joplin's version is {other}")
    for i, (path, _, _) in ours.items():
        if kinds.get(i) != "normal":
            count["gone from Joplin, kept here"] += 1
            lines.append(f"{path}: {'not' if i not in kinds else kinds[i]} in Joplin, kept here")
    for k in ("attachments", "tag links"):
        count[k + " left out"] = items[k]
    return +count, lines

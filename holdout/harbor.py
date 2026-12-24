"""Joplin's own client beside kb. A harbor is a throwaway profile full of made-up notes, and Notes is the base they are imported into.

Joplin runs only through joplin_ref.py, whose guard refuses every profile outside a folder named tmp.
The names of the counts that the ADRs leave open are read in Got, and nowhere else.
"""
import datetime, hashlib, json, re, shutil, sqlite3, time
from pathlib import Path
from urllib.parse import quote

from joplin_ref import Profile, parse_raw
from sea import Sea
from settle import settle

DEAD = "0123456789abcdef0123456789abcdef"  # An id that no item has.
E_ACUTE, E_PLUS, SHARP_S = "\xe9", "e\N{COMBINING ACUTE ACCENT}", "\xdf"
LINE, MARK = "\N{LINE SEPARATOR}", "\N{ZERO WIDTH NO-BREAK SPACE}"
# The order of the keys in a page.
HEAD_KEYS = ("title", "created", "updated", "todo", "due", "done", "author", "source", "markup", "notebook", "joplin_id", "joplin_version_of", "joplin_seen")
FIRST, SECOND = 1_600_000_000_123, 1_650_000_000_456

# What a person has in ordinary use: (book, title, body, more). The key is only a name for the checks.
ORDINARY = {
    "groceries": ("Home", "Groceries", "".join(f"- [{'x' if n % 3 else ' '}] thing {n}\n" for n in range(300)), {}),
    "code": ("Work", "Restart the pump", "Run this:\n\n~~~sh\nfor i in 1 2; do\n\techo \"$i\"  \ndone\n~~~\n\n    indented\n\nand `a | b`.", {}),
    "web": ("Clippings/Boats", "How to tie a knot | Example", "<div class=\"post\">\r\n<p>First a <b>loop</b> &amp; then&nbsp;a turn.</p>\r\n<!-- x --><br/></div>",
            {"markup_language": 2, "author": "A. Writer", "source_url": "https://example.invalid/knots?a=1&b=c: d#top"}),
    "japanese": ("Home", "旅行の計画", "駅で会う。\n\n- 切符\n- 傘\n", {}),
    "arabic": ("Home", "قائمة الكتب", "كتاب عن البحر\n", {}),
    "hindi": ("Home", "यात्रा सूची", "टिकट और छाता\n", {}),
    "russian": ("Home", "Список дел", "Купить верёвку.\n", {}),
    "empty": ("Home", "Ideas for the boat", "", {}),
    "table": ("Work", "Tide table", "| day | high |\n|---|---|\n| Mon | 04:10 |\n\n\n\n", {}),
    "windows": ("Work", "Minutes from Tuesday", "One\r\nTwo\r\n\r\nThree\r\n", {}),
    "front": ("Work", "A draft with front matter", "---\ntitle: not this one\njoplin_id: 0123\n---\n\ntext\n", {}),
    "props": ("Work", "Looks like an export", f"text\n\nid: {DEAD}\nparent_id: \ntype_: 1", {}),
    "accents": ("Home", "R" + E_ACUTE + "sum" + E_ACUTE, E_ACUTE + " and " + E_PLUS + "\n", {}),
    "todo due": ("Errands", "Renew the mooring", "Bring the papers.\n", {"is_todo": 1, "todo_due": 1_700_000_000_789}),
    "todo done": ("Errands", "Pay the harbor fee", "Paid.\n", {"is_todo": 1, "todo_due": 1_700_000_000_111, "todo_completed": 1_699_000_000_222}),
    "deep": ("Work/Boats/Engine", "Oil change", "Every 100 hours.\n", {}),
    "slash book": ("a/b: C++", "In a notebook with a slash", "x", {}),
    "place": ("Home", "Where the wreck lies", "Deep.\n", {"latitude": 52.5, "longitude": 13.25, "altitude": 3}),
}
# Most to-dos are a title and nothing else.
ORDINARY.update({f"bare {n}": ("Errands", t, "", {"is_todo": 1, **({"todo_completed": 1_680_000_000_000 + n} if n % 3 == 0 else {})})
                 for n, t in enumerate(["call the plumber", "buy rope", "rope", "return the book to Ana", "tyres?", "ask about the key", "2 screws, 4 mm", "email Bo"])})
# The odd cases of the spikes.
ODD = {
    "same 1": ("Home", "Same name", "first", {}), "same 2": ("Home", "same NAME", "second", {}), "same 3": ("Home", "Same name!", "third", {}),
    "cafe 1": ("Home", "caf" + E_ACUTE, "composed", {}), "cafe 2": ("Home", "caf" + E_PLUS, "decomposed", {}),
    "street 1": ("Home", "stra" + SHARP_S + "e", "sharp", {}), "street 2": ("Home", "strasse", "double", {}),
    "index": ("Home", "Index", "x", {}), "readme": ("Home", "README", "x", {}), "log": ("Home", "log", "x", {}), "claude": ("Home", "Claude", "x", {}),
    "dots": ("Home", "../../etc/passwd", "x", {}), "marks": ("Home", "?!", "x", {}), "no title": ("Home", "", "a body without a title", {}),
    "long 1": ("Home", "x" * 180, "a", {}), "long 2": ("Home", "x" * 179 + "y", "b", {}), "wide": ("Home", "漢" * 180, "c", {}),
    "emoji": ("Home", "\N{WATER WAVE}" * 5, "only emoji in the title", {}),
    "windows path": ("Home", "C:\\new\\readme", "C:\\new and \\r", {}), "quotes": ("Home", "say \"hi\" 'there' # no: comment", "x", {}),
    "line break": ("Home", "one\ntwo", "x", {}), "blank line": ("Home", "one\n\ntwo", "x", {}), "closing": ("Home", "x\n---\ny", "x", {}),
    "codes": ("Home", "a\x01\x7f\x85" + LINE + MARK + "b", "a\x01\x1b[31m" + LINE + "\x85b", {}), "yes": ("Home", "yes", "x", {}), "spaces": ("Home", "  t  ", "  text \t ", {}),
    "zero byte": ("Home", "Zero byte", "a\x00b", {}), "cr": ("Home", "Lone return", "a\rb\n\n\n", {}), "bom": ("Home", "Mark", MARK + "text", {}),
    "only dashes": ("Home", "Dashes", "---", {}), "breaks": ("Home", "Breaks", "\n\n text \n\n", {}), "big": ("Work", "A long log", "0123456789abcde\n" * 16384, {}),
    "twin 1": ("Twin", "In a twin", "one", {}), "twin 2": ("Twin#2", "In a twin", "two", {}), "case book": ("home", "Same name", "other book", {}),
    "archive": ("Archive", "Pay the harbor fee", "not a to-do", {}), "was todo": ("Home", "Was a to-do", "x", {"todo_completed": 1_650_000_001_234}),
    "2100": ("Home", "Far away", "x", {"user_updated_time": 4_102_444_800_123}), "1971": ("Home", "Long ago", "x", {"user_created_time": 31_536_000_007}),
    "author": ("Home", "Odd author", "x", {"author": "A: Writer \"x\" \\ y"}),
}


class Harbor(Profile):
    """A profile whose server runs. ids: the name of a note in the checks -> its id in Joplin."""

    def __init__(self, path):
        super().__init__(path)
        self.ids, self.books, self.left, self.count = {}, {}, {}, 0

    def book(self, path):
        """The id of a notebook, made with its parents if it is new. Twin#2 is a second one named Twin."""
        if path not in self.books:
            above, _, name = ("", "", path) if path.startswith("a/b") else path.rpartition("/")
            parent = self.book(above) if above else ""
            self.books[path] = self.api("POST", "/folders", {"title": name.split("#")[0], "parent_id": parent})["id"]
        return self.books[path]

    def note(self, key, book, title=None, body="first\n", **more):
        self.count += 1
        made = {"title": key if title is None else title, "body": body, "parent_id": self.book(book),
                "user_created_time": FIRST + self.count * 1001, "user_updated_time": SECOND + self.count * 1001, **more}
        self.ids[key] = self.api("POST", "/notes", made)["id"]
        return self.ids[key]

    def change(self, key, **fields):
        self.api("PUT", f"/notes/{self.ids[key]}", fields)

    def trash(self, key):
        self.api("DELETE", f"/notes/{self.ids[key]}")

    def wipe(self, key):
        self.api("DELETE", f"/notes/{self.ids[key]}", permanent=1)

    def copy(self, path):
        """The profile as it is now, for a client of its own."""
        settle(self)
        return copy(self, path)


def copy(profile, path):
    """SQLite's own backup, so all of the copy belongs to one moment."""
    to = Profile(path)
    shutil.copytree(profile.data, to.data, ignore=shutil.ignore_patterns("database.sqlite*", "log*", "tmp"))
    source, target = connect(profile.data), sqlite3.connect(to.data / "database.sqlite")
    source.backup(target)
    source.close(), target.close()
    return to


def connect(data):
    return sqlite3.connect(f"file:{quote(str(data / 'database.sqlite'))}?mode=ro", uri=True, timeout=20)


def sql(profile, *statements):
    """Rows that the client cannot be asked for, since no sync is allowed here."""
    con = sqlite3.connect(profile.data / "database.sqlite")
    for s in statements:
        con.execute(*s)
    con.commit(), con.close()


def rows(profile, table="notes"):
    con = connect(profile.data)
    con.row_factory = sqlite3.Row
    got = {r["id"]: dict(r) for r in con.execute(f"select * from {table}")}
    con.close()
    return got


def raw_export(profile, to):
    shutil.rmtree(to, ignore_errors=True)
    profile.export("raw", to)
    return parse_raw(to)


# One note in the eleven fields that a page holds, from each of the places it can be read from.

def ms(text):
    if not text:
        return 0
    at = datetime.datetime.fromisoformat(text) - datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
    return at // datetime.timedelta(milliseconds=1)


def books_above(folders, at):
    path = []
    while at in folders:
        path.insert(0, folders[at]["title"])
        at = folders[at]["parent_id"]
    return path


def fields(n, folders):
    """From a row of the profile, or from an item of the raw export, where all values are text and times are ISO."""
    when = lambda v: ms(v) if isinstance(v, str) else v
    return {"title": n["title"], "body": n["body"], "created": when(n["user_created_time"]), "updated": when(n["user_updated_time"]), "todo": int(n["is_todo"]) == 1,
            "due": int(n["todo_due"]), "done": int(n["todo_completed"]), "author": n["author"], "source": n["source_url"], "markup": int(n["markup_language"]),
            "notebook": books_above(folders, n["parent_id"])}


class Page:
    """A page in the format of ADR-002 and spike 02."""

    def __init__(self, path, data):
        self.path, self.data, self.head, self.body = path, data, {}, None
        if data.startswith(b"---\n"):
            head, _, body = data[4:].partition(b"\n---\n")
            self.head, self.body = dict(x.partition(": ")[::2] for x in head.decode().split("\n")), body.decode()
        self.id, self.version_of, self.seen = (self.head.get(k) for k in ("joplin_id", "joplin_version_of", "joplin_seen"))

    def fields(self):
        text = lambda k: json.loads(self.head.get(k, '""'))
        assert self.head.get("todo", "true") == "true", (self.path, self.head)
        return {"title": text("title"), "body": self.body, "created": ms(self.head["created"]), "updated": ms(self.head["updated"]), "todo": "todo" in self.head,
                "due": ms(self.head.get("due")), "done": ms(self.head.get("done")), "author": text("author"), "source": text("source"),
                "markup": int(self.head.get("markup", 1)), "notebook": json.loads(self.head["notebook"])}

    def hash(self):
        """The first 16 hex digits of the SHA-256 of the page without its line joplin_seen."""
        return hashlib.sha256(re.sub(rb"joplin_seen: [0-9a-f]{16}\n", b"", self.data, count=1)).hexdigest()[:16]


class Got:
    """What kb import --json says. Each note of the profile is in one of EACH. The others count things that are not notes."""
    EACH = ("new", "same", "changed", "ours", "both", "deleted", "uncommitted", "trash", "conflict", "encrypted", "no_notebook", "from_kb")

    def __init__(self, said):
        self.said, self.commit, self.reports = said, said["commit"], said["reports"]
        self.counts = {k: v for k, v in said["counts"].items() if v}

    def each(self):
        """How many notes went which way, without the zeros. They have to add up to the notes of the profile."""
        got = {k: v for k, v in self.counts.items() if k in self.EACH}
        assert sum(got.values()) == self.counts.get("notes", 0), ("the counts do not add up", self.said["counts"])
        return got

    def about(self, name):
        """The reports that name this page."""
        return [r for r in self.reports if name in json.dumps(r, ensure_ascii=False)]


class Notes(Sea):
    """The base that notes are imported into, made as a person makes it: git init, then kb add."""

    def __init__(self, box, name="notes"):
        self.box, self.layout, self.main, self.name = box, "top", None, name
        self.on_disk, self.staged, self.loose = [], [], set()
        self.top = self.at = box.root / name
        box.git(box.root, "init", "-q", self.at)
        box.kb("add", self.at, "--accept", "--own")
        self.start = self.head()

    def take(self, profile, *more, **how):
        """kb import, from a Profile or a path."""
        return Got(self.box.json("import", getattr(profile, "data", profile), self.name, *more, **how))

    def files(self):
        """Every file of the folder but git's."""
        return {str(f.relative_to(self.at)): f.read_bytes() for f in sorted(self.at.rglob("*")) if f.is_file() and ".git" not in f.relative_to(self.at).parts}

    def every(self):
        return [Page(name, data) for name, data in self.files().items() if name.endswith(".md")]

    def pages(self):
        """Joplin's id -> page. An id on two pages is an error."""
        got = {}
        for p in self.every():
            assert p.id is None or p.id not in got, ("one note on two pages", got[p.id].path, p.path)
            if p.id:
                got[p.id] = p
        return got

    def beside(self):
        """Joplin's versions that lie beside a page: its id -> pages."""
        got = {}
        for p in self.every():
            if p.version_of:
                got.setdefault(p.version_of, []).append(p)
        return got

    def clean(self):
        return self.git("status", "--porcelain", "-uall") == "" and self.locks() == []


def stat(folder):
    """Names, inodes, sizes, times and hashes of a whole profile. The time of the last read is no change."""
    seen = {}
    for f in [folder, *sorted(folder.rglob("*"))]:
        s = f.lstat()
        seen[str(f.relative_to(folder))] = (s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns, hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else "")
    return seen


def fill(h):
    """A profile that somebody has used for years. h.left names the notes that an import leaves out, and why."""
    for key, (book, title, body, more) in {**ORDINARY, **ODD}.items():
        h.note(key, book, title, body, **more)
    h.note("links", "Work", "Reading list", f"See [the pump](:/{h.ids['code']}) and [tides](:/{h.ids['table']}#high).\n\n[gone](:/{DEAD})\n")
    h.picture = h.attach("knot.png", bytes(range(256)))["id"]
    h.note("picture", "Clippings", "A picture", f"![knot](:/{h.picture})\n")
    tag = h.api("POST", "/tags", {"title": "boats"})["id"]
    h.api("POST", f"/tags/{tag}/notes", {"id": h.ids["code"]})
    h.book("Nothing in it")
    h.left = {"bin": "trash", "bin conflict": "conflict", "conflict": "conflict", "lost": "no_notebook", "in old book": "trash", "in old inner book": "trash",
              "locked": "encrypted", "orphan book": "no_notebook"}
    h.note("bin", "Home"), h.trash("bin")
    h.note("conflict", "Home"), h.change("conflict", is_conflict=1)
    h.note("bin conflict", "Home"), h.change("bin conflict", is_conflict=1), h.trash("bin conflict")
    h.note("lost", "Home"), h.change("lost", parent_id=DEAD)
    h.note("in old book", "Old"), h.note("in old inner book", "Old/Inner"), h.api("DELETE", f"/folders/{h.book('Old')}")
    h.note("locked", "Home"), h.note("orphan book", "Orphan")


def stopped(h, to):
    """A copy that no client has open, with two rows that only a sync could make."""
    p = h.copy(to)
    sql(p, ("update notes set encryption_applied=1, encryption_cipher_text='JED01', title='', body='' where id=?", (h.ids["locked"],)),
        ("update folders set parent_id=? where id=?", (DEAD, h.books["Orphan"])))
    return p

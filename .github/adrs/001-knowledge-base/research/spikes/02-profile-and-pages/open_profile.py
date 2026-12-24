"""Ways to open a Joplin database while the client is stopped, idle or writing: is what we read right, and does the profile stay the same?

    python3 open_profile.py tmp/open
"""
import hashlib, os, shutil, sqlite3, subprocess, sys, threading, time, urllib.error
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "01-joplin-reference"))
from joplin_ref import Profile, throwaway
from settle import settle

work = Path(sys.argv[1]).resolve()
throwaway(work / "a")
SIDE = ("-journal", "-wal", "-shm")


def connect(db, extra=""):
    return sqlite3.connect(f"file:{quote(str(db))}?mode=ro{extra}", uri=True, timeout=10, isolation_level=None)


def rows(con, check=True):
    try:
        con.execute("begin")
        got = con.execute("select id, title, body from notes order by id").fetchall()
        return got, con.execute("pragma integrity_check").fetchone()[0] if check else "ok"
    finally:
        con.close()


def by_ro(db, check=True):
    return rows(connect(db), check)


def by_immutable(db, check=True):
    return rows(connect(db, "&immutable=1"), check)


def by_copy(db, check=True):
    to = work / "copy"
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    for end in ("", *SIDE):
        if Path(str(db) + end).exists():
            shutil.copyfile(str(db) + end, to / ("database.sqlite" + end))
    return rows(sqlite3.connect(to / "database.sqlite", isolation_level=None), check)


MODES = {"mode=ro": by_ro, "mode=ro&immutable=1": by_immutable, "copy with side files": by_copy}


def snapshot(folder):
    seen = {}
    for f in [folder, *sorted(folder.rglob("*"))]:
        s = f.lstat()
        seen[str(f.relative_to(folder))] = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns,
                                            hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else "")
    return seen


def changed(a, b):
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k)) or "nothing"


def outcome(read, db):
    try:
        got, check = read(db)
        return f"{len(got)} notes, integrity {check}"
    except sqlite3.Error as e:
        return f"{getattr(e, 'sqlite_errorname', '')}: {e}"


def compare(title, folder, want=None):
    print(f"\n{title}")
    for name, read in MODES.items():
        before = snapshot(folder)
        said = outcome(read, folder / "database.sqlite")
        print(f"  {name}: {said}; changed in the profile: {changed(before, snapshot(folder))}")


a = Profile(work / "a")
db = a.data / "database.sqlite"
with a.server():
    book = a.api("POST", "/folders", {"title": "Book"})["id"]
    # Title and body carry the same letter, so a read that mixes two states shows it.
    ids = [a.api("POST", "/notes", {"title": "a", "body": "a" * 400_000, "parent_id": book})["id"] for _ in range(12)]
    settle(a)
con = connect(db)
print("SQLite here", sqlite3.sqlite_version, "journal mode", con.execute("pragma journal_mode").fetchone()[0],
      "user_version", con.execute("pragma user_version").fetchone()[0], "page size", con.execute("pragma page_size").fetchone()[0])
con.close()
compare("CLIENT STOPPED", a.data)

with a.server():
    time.sleep(12)  # the client still writes for a moment after it has started
    before = snapshot(a.data)
    time.sleep(5)
    print("\nSERVER IDLE\n  nobody reads, 5 s:", changed(before, snapshot(a.data)))
    for name, read in MODES.items():
        before = snapshot(a.data)
        said = outcome(read, db)
        print(f"  {name}: {said}; changed in the profile: {changed(before, snapshot(a.data))}")

    print("\nSERVER WRITING")
    stop, wrote, failed = threading.Event(), [0], []

    def writer():
        n = 0
        while not stop.is_set():
            n += 1
            letter = chr(97 + n % 26)
            try:
                a.api("PUT", f"/notes/{ids[n % len(ids)]}", {"title": letter, "body": letter * 400_000})
                wrote[0] += 1
            except urllib.error.HTTPError as e:
                failed.append(e.read().decode()[:80].replace("\n", " "))

    thread = threading.Thread(target=writer)
    thread.start()
    for name, read in MODES.items():
        good, wrong, refused, start, first, longest = 0, 0, {}, time.time(), wrote[0], 0
        for _ in range(150):
            t = time.time()
            try:
                got, check = read(db)
                fine = check == "ok" and len(got) == 12 and all(len(body) == 400_000 and set(body) == {title} for _, title, body in got)
                good, wrong = good + fine, wrong + (not fine)
            except (sqlite3.Error, FileNotFoundError) as e:  # a side file can vanish between the look and the copy
                k = getattr(e, "sqlite_errorname", type(e).__name__)
                refused[k] = refused.get(k, 0) + 1
            longest = max(longest, time.time() - t)
        print(f"  {name}: 150 reads, {good} right, {wrong} wrong, errors {refused or 'none'}, longest {longest:.2f} s, "
              f"{wrote[0] - first} writes landed in {time.time() - start:.0f} s")
    stop.set()
    thread.join()
    print("  writes that failed in the client:", len(failed), sorted(set(failed)))

    print("\nA READ THAT STAYS OPEN, while the client writes")
    for hold, letter in ((0.3, "y"), (3, "z")):
        con = connect(db)
        con.execute("begin")
        con.execute("select count(*) from notes").fetchone()
        result = []

        def put():
            t = time.time()
            try:
                a.api("PUT", f"/notes/{ids[0]}", {"title": letter, "body": letter * 400_000})
                result.append(f"landed after {time.time() - t:.2f} s")
            except urllib.error.HTTPError as e:
                result.append(f"FAILED after {time.time() - t:.2f} s: {e.code} {e.read().decode()[:90]!r}")

        t = threading.Thread(target=put)
        t.start()
        time.sleep(hold)
        con.execute("commit")
        con.close()
        t.join()
        settle(a)
        con = connect(db)
        stored = con.execute("select title from notes where id=?", (ids[0],)).fetchone()[0] == letter
        con.close()
        print(f"  read open for {hold} s: the write {result[0]}; it is in the database: {stored}")

# A database that was being written when its program died. A child does it on a copy, because the moment cannot be hit on purpose with the client.
print("\nLEFT BY A PROGRAM THAT DIED WHILE WRITING")
dead = work / "dead"
shutil.rmtree(dead, ignore_errors=True)
shutil.copytree(a.data, dead)
subprocess.run([sys.executable, "-c", "import os,sqlite3,sys\nc=sqlite3.connect(sys.argv[1],isolation_level=None)\nc.execute('pragma cache_size=5')\nc.execute('pragma cache_spill=5')\n"
                "c.execute('begin')\nc.execute(\"update notes set title='X', body=replace(body,'a','X')||'more'\")\nos._exit(0)", str(dead / "database.sqlite")])
truth, _ = by_ro(db)
for name, read in MODES.items():
    before = snapshot(dead)
    try:
        got, check = read(dead / "database.sqlite")
        said = f"{'right' if got == truth else 'WRONG rows'}, integrity {check[:40]!r}"
    except sqlite3.Error as e:
        said = f"{getattr(e, 'sqlite_errorname', '')}: {e}"
    print(f"  side files {[f.name for f in dead.glob('*sqlite-*')]}; {name}: {said}; changed: {changed(before, snapshot(dead))}")

# Joplin does not use WAL. If a later version did, this is what each way would do.
print("\nTHE SAME DATABASE IN WAL MODE, closed")
wal = work / "wal"
shutil.rmtree(wal, ignore_errors=True)
shutil.copytree(a.data, wal)
con = sqlite3.connect(wal / "database.sqlite")
con.execute("pragma journal_mode=wal")
con.close()
for name, read in MODES.items():
    before = snapshot(wal)
    said = outcome(read, wal / "database.sqlite")
    print(f"  {name}: {said}; changed: {changed(before, snapshot(wal))}")

live = sqlite3.connect(wal / "database.sqlite", isolation_level=None)
live.execute("create table more (x)")  # not yet moved from the side file into the database
print("  now with a program that has it open and has written:")
for name, read in MODES.items():
    before = snapshot(wal)
    got = outcome(read, wal / "database.sqlite")
    print(f"  {name}: {got}; changed: {changed(before, snapshot(wal))}")
live.close()

print("\nA FOLDER WHERE NOTHING CAN BE WRITTEN, client stopped")
locked = work / "locked"
if locked.exists():
    locked.chmod(0o755)
    shutil.rmtree(locked)
locked.mkdir()
shutil.copyfile(db, locked / "database.sqlite")
(locked / "database.sqlite").chmod(0o444)
locked.chmod(0o555)
print("  mode=ro:", outcome(by_ro, locked / "database.sqlite"))
locked.chmod(0o755)

s = os.stat(db).st_atime_ns
by_ro(db)
print("\naccess time of the database moved by a read:", os.stat(db).st_atime_ns != s)

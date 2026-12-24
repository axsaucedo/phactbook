"""Spike 05: does a log only grow? Plants faults in throwaway repositories and compares three checks.

python3 log_grows.py cases WORKDIR      the table of planted faults (WORKDIR is made anew)
python3 log_grows.py check REPO PATH    our rule on a real log, read-only
"""
import os, shutil, subprocess, sys
from pathlib import Path

# No settings of the person who runs this, and no write to the index of a repository that is only read.
ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
for who in ("AUTHOR", "COMMITTER"):
    ENV[f"GIT_{who}_NAME"], ENV[f"GIT_{who}_EMAIL"] = "spike", "spike@example.invalid"


def git(repo, *args, ok=True, data=None):
    r = subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, env=ENV)
    if ok and r.returncode:
        raise RuntimeError((args, r.stderr))
    return r.stdout


def lines(blob, entries_only=False):
    """Lines without space at their ends, without empty ones. Entries start at the first second-level heading."""
    out = [x.strip() for x in blob.split(b"\n")]
    if entries_only:
        first = next((i for i, x in enumerate(out) if x.startswith(b"## ")), 0)
        out = out[first:]
    return [x for x in out if x]


def missing(old, new):
    """Lines of old that are not in new in the same order. Empty exactly when old is a subsequence of new."""
    out, at = [], 0
    for x in old:
        try:
            at = new.index(x, at) + 1
        except ValueError:
            out.append(x)
    return out


def needed(repo, path, tip="HEAD", since=None):
    """The versions of the log that must still be there at tip, as {commit: lines}, and the commits that lost a line.

    A commit whose log holds everything its parents needed takes their place. One that lost something does not count:
    what its parents needed stays needed, so putting the old lines back clears the finding.
    """
    walk = [tip] + (["^" + since] if since else [])
    rows = [r.split() for r in git(repo, "rev-list", "--full-history", "--parents", "--topo-order", "--reverse",
                                   *walk, "--", ":(top)" + path).decode().splitlines()]
    ask = [f"{r[0]}:{path}" for r in rows] + ([f"{since}:{path}"] if since else [])
    raw, blobs, at = git(repo, "cat-file", "--batch", data="\n".join(ask).encode()) if ask else b"", [], 0
    for _ in ask:
        end = raw.index(b"\n", at)
        head, at = raw[at:end], end + 1
        if head.endswith(b" missing"):
            blobs.append(None)
        else:
            size = int(head.split()[-1])
            blobs.append(raw[at:at + size])
            at += size + 1
    start = {since: lines(blobs[-1] or b"", True)} if since else {}
    need, exists, gone, broke = {}, {}, {}, {}
    for (c, *parents), blob in zip(rows, blobs):
        old = {}
        for p in parents:
            old.update(need.get(p, start))
        if not parents:
            old.update(start)
        if blob is not None and len(parents) < 2 and not any(exists.get(p) for p in parents) \
                and git(repo, "rev-parse", "-q", "--verify", c + "^", ok=False):
            moved = git(repo, "diff-tree", "-r", "-z", "-M", "--diff-filter=R", "--name-status", c + "^", c).split(b"\0")
            for a, b in zip(moved[1::3], moved[2::3]):
                if b.decode() == path:
                    earlier, more = needed(repo, a.decode(), c + "^", since)
                    old.update(earlier)
                    broke.update(more)
        exists[c] = blob is not None
        new = lines(blob or b"")
        lost = [x for want in old.values() for x in missing(want, new)]
        gone[c] = set(lost)
        if fresh := gone[c].difference(*(gone.get(p, ()) for p in parents)):
            broke[c] = fresh  # name the commit that did it, not the ones that came after
        need[c] = old if lost else {c: lines(blob or b"", True)}
    return (need[rows[-1][0]] if rows else start), broke


def ours(repo, path, since=None):
    now = Path(repo, path)
    new = lines(now.read_bytes()) if now.exists() else []
    need, broke = needed(repo, path, since=since)
    return {x: c for c, want in need.items() for x in missing(want, new)}, broke


def removed(out):
    return any(r.split(b"\t")[1] not in (b"0", b"-") for r in out.splitlines() if r.count(b"\t") >= 2)


def plain(repo, path):
    return removed(git(repo, "log", "--numstat", "--format=", "--", path))


def full(repo, path):
    """numstat with every option that helps, and the uncommitted edits."""
    n = ["--numstat", "--text", "--ignore-space-at-eol", "--ignore-blank-lines"]
    return (removed(git(repo, "log", "--follow", *n, "--format=", "--", path))
            or removed(git(repo, "log", "--full-history", "-m", *n, "--format=", "--", path))
            or removed(git(repo, "diff", *n, "HEAD", "--", path)))


BASE = "# Log\n\nNewest last.\n\n## 2026-01-01\n\n- one\n- two\n- same\n\n## 2026-01-02\n\n- three\n- same\n"


class Repo:
    def __init__(self, folder, first=BASE):
        folder.mkdir(parents=True)
        self.dir, self.name = folder, "log.md"
        git(folder, "init", "-q", "-b", "main")
        self.put(first)

    def write(self, text):
        Path(self.dir, self.name).write_bytes(text if isinstance(text, bytes) else text.encode())

    def put(self, text):
        self.write(text)
        self.commit()

    def commit(self, *more):
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-qm", "x", *more)

    def g(self, *args, ok=True):
        return git(self.dir, *args, ok=ok)

    def text(self):
        return Path(self.dir, self.name).read_text()


def branches(r, left, right, merged, strategy=()):
    """Two branches write the log, and the merge commit holds what 'merged' says."""
    base = r.text()
    r.g("switch", "-qc", "side")
    r.put(base + right)
    r.g("switch", "-q", "main")
    r.put(base + left)
    r.g("merge", "-q", "--no-ff", "--no-commit", *strategy, "side", ok=False)
    if merged is not None:
        r.write(merged(base))
    r.commit()


def rename(r, text, new="history.md"):
    r.g("mv", r.name, new)
    r.name = new
    r.put(text)


def attr(r):
    Path(r.dir, ".gitattributes").write_text("log.md -diff\n")
    r.put(BASE.replace("- one", "- won"))


def assume(r):
    r.g("update-index", "--assume-unchanged", "log.md")
    r.write(BASE.replace("- one", "- won"))


def anew(r):
    r.g("rm", "-q", "log.md")
    r.g("commit", "-qm", "x")
    r.put("# Log\n\n## 2026-02-01\n\n- fresh\n")


def side_edit(r):
    r.g("switch", "-qc", "side")
    r.put(BASE.replace("- one", "- won"))
    r.g("switch", "-q", "main")
    Path(r.dir, "page.md").write_text("x\n")
    r.commit()
    r.g("merge", "-q", "--no-ff", "-m", "x", "side")


def rotated(r):
    rename(r, BASE, "log-2025.md")
    r.name = "log.md"
    r.put("# Log\n\n## 2026-02-01\n\n- fresh\n")


def amended(r):
    r.put(BASE + "- four\n")
    r.write(BASE + "- five\n")
    r.commit("--amend")


TOP = "# Log\n\n## 2026-01-02\n\n- three\n\n## 2026-01-01\n\n- one\n"
NONL = BASE.rstrip("\n")
E = BASE.replace("- one", "- won")
# (what happens, how, is it a fault, the log before). The answers are our own rule, written before the checks ran.
CASES = [
    ("an entry is added at the end", lambda r: r.put(BASE + "- four\n"), False),
    ("the same, uncommitted", lambda r: r.write(BASE + "- four\n"), False),
    ("a new line is written and its typo fixed before the commit", lambda r: (r.write(BASE + "- fuor\n"), r.put(BASE + "- four\n")), False),
    ("newest first: a day is added at the top", lambda r: r.put(TOP.replace("# Log\n\n", "# Log\n\n## 2026-01-03\n\n- four\n\n", 1)), False, TOP),
    ("newest first: an entry is added to the top day", lambda r: r.put(TOP.replace("- three\n", "- four\n- three\n")), False, TOP),
    ("append to a log without a final newline", lambda r: r.put(NONL + "\n- four\n"), False, NONL),
    ("only the final newline is added", lambda r: r.put(BASE), False, NONL),
    ("Unix line ends become Windows ones", lambda r: r.put(BASE.replace("\n", "\r\n")), False),
    ("empty lines are tidied", lambda r: r.put(BASE.replace("\n\n", "\n")), False),
    ("the text above the first entry is reworded", lambda r: r.put(BASE.replace("Newest last.", "Add at the end.")), False),
    ("two branches add, the merge keeps both", lambda r: branches(r, "- l\n", "- r\n", lambda b: b + "- l\n- r\n"), False),
    ("the log is renamed", lambda r: rename(r, BASE), False),
    ("the log is renamed and grows in one commit", lambda r: rename(r, BASE + "- four\n"), False),
    ("an old entry is changed, and put back later", lambda r: (r.put(E), r.put(BASE)), False),
    ("the same, and entries were added in between", lambda r: (r.put(E), r.put(E + "- four\n"), r.put(BASE + "- four\n")), False),
    ("the same, and an entry added in between is lost", lambda r: (r.put(E), r.put(E + "- four\n"), r.put(BASE)), True),
    ("an old entry is changed", lambda r: r.put(E), True),
    ("a typo is fixed the same day, after the commit", lambda r: (r.put(BASE + "- fuor\n"), r.put(BASE + "- four\n")), True),
    ("words are added to an old line", lambda r: r.put(BASE.replace("- one", "- one and more")), True),
    ("an old entry is removed", lambda r: r.put(BASE.replace("- one\n", "")), True),
    ("one of two equal lines is removed", lambda r: r.put(BASE.replace("- same\n", "", 1)), True),
    ("two entries change places", lambda r: r.put(BASE.replace("- one\n- two\n", "- two\n- one\n")), True),
    ("the last commit to the log is reverted", lambda r: (r.put(BASE + "- four\n"), r.g("revert", "--no-edit", "HEAD")), True),
    ("new text is glued to a last line without newline", lambda r: r.put(NONL + "- four\n"), True, NONL),
    ("an old entry is changed, uncommitted", lambda r: r.write(E), True),
    ("the same, staged", lambda r: (r.write(E), r.g("add", "log.md")), True),
    ("the same, and git is told to look away (assume-unchanged)", assume, True),
    ("the log is deleted, uncommitted", lambda r: Path(r.dir, "log.md").unlink(), True),
    ("the log is deleted and begun anew", anew, True),
    ("an old entry is changed on a branch, then merged", side_edit, True),
    ("the merge commit itself changes an old entry", lambda r: branches(r, "- l\n", "- r\n", lambda b: b.replace("- one", "- won") + "- l\n- r\n"), True),
    ("the merge drops the other branch's entry by hand", lambda r: branches(r, "- l\n", "- r\n", lambda b: b + "- l\n"), True),
    ("the merge drops the other branch (-s ours)", lambda r: branches(r, "- l\n", "- r\n", None, ("-s", "ours")), True),
    ("the log is renamed and an old entry changed", lambda r: rename(r, E), True),
    ("changed before a rename", lambda r: (r.put(E), rename(r, E)), True),
    ("the log is marked -diff, and an old entry changed", attr, True),
    ("a NUL byte is added, and an old entry changed", lambda r: r.put(E.encode() + b"- \0\n"), True),
    ("the log is renamed and mostly rewritten", lambda r: rename(r, "# Log\n\n## 2026-01-01\n\n- all is well\n- nothing else\n"), True),
    ("the old log is moved to an archive page, a new one begun", rotated, True),
    ("an entry is slipped into an old day", lambda r: r.put(BASE.replace("- two\n", "- two\n- late\n")), True),
    ("the commit is amended, so history never shows the old line", amended, True),
]


def cases(work):
    shutil.rmtree(work, ignore_errors=True)
    print("| What happens | Right answer | plain numstat | numstat, all options | our rule |\n|---|---|---|---|---|")
    wrong = [0, 0, 0]
    for i, (what, do, fault, *first) in enumerate(CASES):
        r = Repo(work / str(i), *first)
        do(r)
        got = [plain(r.dir, r.name), full(r.dir, r.name), bool(ours(r.dir, r.name)[0])]
        for j, g in enumerate(got):
            wrong[j] += g != fault
        cells = [("finding" if g else "ok") if g == fault else ("**false alarm**" if g else "**missed**") for g in got]
        print("|", " | ".join([what, "finding" if fault else "ok", *cells]), "|")
    print(f"\nwrong of {len(CASES)}: plain {wrong[0]}, all options {wrong[1]}, our rule {wrong[2]}")


if sys.argv[1] == "cases":
    work = Path(sys.argv[2]).resolve()
    cases(work)
    # The way to accept a past that cannot be put right: start at a commit.
    r = Repo(work / "since")
    r.put(E)
    here = r.g("rev-parse", "HEAD").decode().strip()
    before, after = bool(ours(r.dir, r.name)[0]), bool(ours(r.dir, r.name, here)[0])
    r.put(E.replace("- two", "- too"))
    print(f"since: finding {before}, accepted from that commit {after}, a later change {bool(ours(r.dir, r.name, here)[0])}")
else:
    repo, path = sys.argv[2:]
    lost, broke = ours(repo, path)
    count = len(git(repo, "rev-list", "--full-history", "HEAD", "--", ":(top)" + path).split())
    print(f"{count} commits, {len(lost)} lines lost; numstat plain {plain(repo, path)}, all options {full(repo, path)}")
    print("commits that lost lines:", {c[:7]: len(x) for c, x in broke.items()})

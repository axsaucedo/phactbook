"""A base that several people and agents use at once, and what git has to say about it after a write. Every check of phase 2 starts here."""
import datetime, os, signal, subprocess, time
from pathlib import Path

from refs import KB, SLOW, edit, put

RULES = 'index = "index.md"\ncomplete = "listed"\nlog = "log.md"\n'
FILES = {
    "index.md": "# Sea\n\n## Water\n\n- [Tides](tides.md): how it moves\n- [Currents](./currents.md#deep): where it goes\n\n"
                "## Winds\n\n- [Trade winds](winds/trade.md): from the east\n",
    "log.md": "# Log\n\nAppend-only. Newest last.\n\n## 2026-01-05\n\n- Began with the tides.\n",
    "tides.md": "# Tides\n\nThe water rises twice a day.\n",
    "currents.md": "# Currents\n\n## Deep\n\nThey go round.\n",
    "winds/trade.md": "# Trade winds\n\nSteady.\n",
}
REEFS = {"page": "reefs.md", "body": "# Reefs\n\nCoral grows slowly.\n", "line": "- [Reefs](reefs.md): what grows", "log": "- Added [reefs](reefs.md)."}
LAYOUTS = ("top", "below", "worktree")


class Sea:
    """top: the base is the repository. below: a subfolder of one, with a space in its path. worktree: a linked checkout of that,
    while the main checkout is the registered one. young: no commit yet, and no index and no log."""

    def __init__(self, box, layout="top", files=FILES, rules=RULES):
        self.box, self.layout, self.main = box, layout, None
        self.on_disk, self.staged, self.loose = [], [], set()  # What others have not committed, as lines of git diff.
        if layout in ("top", "young"):
            self.top = self.at = box.base("sea", files if layout == "top" else {}, rules if layout == "top" else "", git=False)
        else:
            self.top = box.root / "repo"
            self.at = self.top / "docs/deep sea"
            for name, text in {**files, "kb.toml": rules}.items():
                put(self.at / name, text)
        box.git(self.top, "init", "-q")
        if layout == "young":
            self.loose = {"kb.toml"}
        else:
            put(self.top / "code.txt", "code\n")
            box.commit(self.top, "start")
        box.kb("add", self.at, "--name", "sea")
        if layout == "worktree":
            self.main, self.top = self.top, box.root / "agent"
            box.git(self.main, "worktree", "add", "-q", self.top, "-b", "agent")
            self.at = self.top / "docs/deep sea"
        self.start = None if layout == "young" else self.head()

    # Calls, all from inside the base.

    def kb(self, *args, **more):
        return self.box.kb(*args, **{"cwd": self.at, **more})

    def json(self, *args, **more):
        return self.box.json(*args, **{"cwd": self.at, **more})

    def git(self, *args, **more):
        return self.box.git(self.at, *args, **more)

    def head(self):
        return self.git("rev-parse", "HEAD").strip()

    def version(self, page):
        return self.json("show", page)["version"]

    def write(self, page, body, line=None, log=None, new=False, read=None, **more):
        """kb write with the version read just now, unless one is given."""
        how = ["--new"] if new else ["--read", read or self.version(page)]
        return self.json("write", page, *how, *(["--index", line] if line else []), *(["--log", log] if log else []),
                         data=body if isinstance(body, bytes) else body.encode(), **more)

    def add(self, page, body, line, log, **more):
        return self.write(page, body, line, log, new=True, **more)

    # What git holds.

    def held(self, name, at="HEAD"):
        """The bytes of a file in a commit. None if it is not there."""
        r = subprocess.run(["git", "-C", self.at, "cat-file", "blob", f"{at}:./{name}"], env=self.box.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
        return None if r.returncode else r.stdout

    def lines(self, name):
        """The lines in HEAD that are not blank."""
        return solid((self.held(name) or b"").decode())

    def changed(self, commit="HEAD"):
        """The files that a commit touched, by their path inside the base."""
        names = self.box.git(self.top, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", commit).split("\0")
        inside = str(self.at.relative_to(self.top)).removeprefix(".")
        return {n.removeprefix(inside + "/") for n in names if n}

    def signed(self, *args):
        """The lines that a git diff takes out and puts in."""
        return signed(self.box.git(self.top, *args, "--no-color", "--no-ext-diff", "-U0"))

    # Other people.

    def others(self):
        """Somebody edits the index, somebody has staged a log line and typed one more, and unrelated files are half done."""
        if self.layout != "young":
            edit(self.at / "index.md", "where it goes\n", "where it goes\n- FOREIGN: reefs, or a page on corals?\n")
            append(self.at / "log.md", "- FOREIGN staged in the log\n")
            put(self.top / "code.txt", "code\nFOREIGN code\n")
            self.git("add", self.at / "log.md", self.top / "code.txt")
            append(self.at / "log.md", "- FOREIGN typed in the log\n")
            append(self.at / "currents.md", "FOREIGN words on a page\n")
            self.staged += ["+- FOREIGN staged in the log", "+FOREIGN code"]
            self.on_disk += [*self.staged, "+- FOREIGN: reefs, or a page on corals?", "+- FOREIGN typed in the log", "+FOREIGN words on a page"]
        put(self.at / "FOREIGN page.md", "# FOREIGN\n")
        self.loose |= {str((self.at / "FOREIGN page.md").relative_to(self.top))}

    def intact(self):
        """Nothing of others is committed or lost, and nothing of ours is left over. git is the judge."""
        assert sorted(self.signed("diff", "HEAD")) == sorted(self.on_disk), "on disk only the work of others differs from HEAD"
        assert sorted(self.signed("diff", "--cached")) == sorted(self.staged), "staged is only what others staged"
        state = self.box.git(self.top, "status", "--porcelain", "-uall", "--ignored", "-z").split("\0")
        assert {s[3:] for s in state if s[:2] in ("??", "!!")} == self.loose, "no new file that nobody asked for"
        assert "FOREIGN" not in self.git("log", "--all", "-p", "--no-color", "--format="), "text of others was committed"
        assert self.locks() == []
        self.git("fsck", "--no-dangling")
        if self.main:
            assert self.box.git(self.main, "status", "--porcelain") == "", "the main checkout is not touched"
            assert self.box.git(self.main, "rev-parse", "HEAD").strip() == self.start
        r = self.box.run("pages", cwd=self.at)
        assert (r.returncode, r.stderr) == (0, b""), "nothing is left to report"

    def common(self):
        """The git folder that all checkouts share."""
        return Path(self.git("rev-parse", "--path-format=absolute", "--git-common-dir").strip())

    def locks(self):
        """Locks of git. What kb keeps in its own state folder is its own matter."""
        return [p for p in self.common().rglob("*.lock") if "kb" not in p.relative_to(self.common()).parts]

    def snap(self):
        """All that a refused call must leave as it was: files, folders, the staging area and every branch."""
        files = {str(p.relative_to(self.top)): p.read_bytes() if p.is_file() else None
                 for p in sorted(self.top.rglob("*")) if ".git" not in p.relative_to(self.top).parts}
        return files, self.git("ls-files", "-s", ":/"), self.git("for-each-ref"), self.git("rev-parse", "HEAD", ok=False)

    def refused(self, *args, code=3, **more):
        """A call that has to change nothing. Returns the reason it gives."""
        before = self.snap()
        said = self.box.kb_error(*args, code=code, **{"cwd": self.at, **more})
        assert self.snap() == before, (args, "a refused call changes nothing")
        return said

    # A write that can be killed.

    def start_kb(self, *args, data=""):
        """Runs in a process group of its own. Output goes to a file, since a pipe would keep a killed program half alive."""
        put(self.box.root / "stdin", data)
        with open(self.box.root / "stdin", "rb") as i, open(self.box.root / "out", "wb") as o:
            return subprocess.Popen([KB, *map(str, args)], cwd=self.at, env=self.box.env, stdin=i, stdout=o, stderr=o, start_new_session=True)

    def hook(self, name, script):
        """A hook of the repository. Hooks lie in the common folder, also for a linked worktree."""
        at = self.common() / "hooks" / name
        put(at, "#!/bin/sh\n" + script)
        at.chmod(0o755)
        return at

    def kill_in_hook(self, name, test, *args, data="", group=True):
        """Start kb, wait until git runs the hook, and kill. So the moment is git's own and needs no word from kb."""
        flag = self.box.root / "flag"
        at = self.hook(name, f'{test}\necho > "{flag}"\nsleep 4\n')
        p = self.start_kb(*args, data=data)
        end = time.time() + SLOW
        while not flag.exists():
            assert p.poll() is None and time.time() < end, ("git never ran the hook", name, (self.box.root / "out").read_text())
            time.sleep(0.01)
        kill(p, group)
        at.unlink(), flag.unlink()


# git calls this hook right after a branch has moved, before the program that moved it goes on.
MOVED = '[ "$1" = committed ] && grep -q refs/heads/ || exit 0'


def kill(p, group=True):
    """A real SIGKILL, for kb and its git children, or for kb alone while they run on."""
    try:
        (os.killpg if group else os.kill)(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # It has ended already.
        pass
    return p.wait(SLOW)


def solid(text):
    return [x for x in text.splitlines() if x.strip()]


def signed(diff):
    """Lines taken out and put in, without the heads of the files and without blank ones."""
    return [x for x in diff.splitlines() if x[:1] in ("+", "-") and x[1:].strip() and not x.startswith(("+++ ", "--- "))]


def append(path, text):
    with open(path, "ab") as f:
        f.write(text.encode())


def today():
    return datetime.date.today()


def logged(old, *lines, since):
    """The log as it has to be, without blank lines: today's heading once, and our lines at the end. since is the day the check began, for midnight."""
    return [[*solid(old), f"## {day}", *lines] for day in (since, today())]

"""One write is one commit, or nothing. git says what landed, and every kill is a real SIGKILL. The cases are those of spike 06."""
import json
import os
import random
import shutil
import signal
import subprocess
import time
from datetime import datetime

import pytest
from conftest import KB, put

INDEX = "# Index\n\n- [A](a.md) first\n- [B](b.md) second\n"
LOG = "# Log\n\n- 2026-12-01 start\n"
RULES = 'index = "index.md"\ncomplete = "listed"\nlog = "log.md"\n'
FILES = {"index.md": INDEX, "log.md": LOG, "other.md": "# other\n", "a.md": "# a\n\ntext\n", "b.md": "# b\n\ntext\n"}
BODY, LINE, SAID = "# New\n\nOURS\n", "- [New](new.md) OURS", "- wrote new.md OURS"
NEW = ("write", "w/new.md", "--new", "--index", LINE, "--log", SAID)
live = pytest.mark.live  # git says what landed
rule = pytest.mark.rule  # ADR-002


class Base:
    """A base with somebody else at work in it."""

    def __init__(self, kb, root, top=None, rules=RULES):
        self.kb, self.root, self.top = kb, root, top or root
        self.dir = self.top / self.git("rev-parse", "--git-dir").strip()
        self.prefix = "" if self.top == root else str(root.relative_to(self.top)) + "/"

    def git(self, *args, ok=True):
        return self.kb.git(self.top, *args, ok=ok)

    def start(self, *args, body=BODY, pause=None, env=None, group=False):
        flag = self.kb.folder / "paused"
        more = {"KB_PAUSE": f"{pause}={flag}"} if pause else {}
        p = subprocess.Popen([KB, *map(str, args), "--json"], cwd=self.root, env={**self.kb.env, **more, **(env or {})}, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=group)
        try:
            p.stdin.write(body.encode() if isinstance(body, str) else body)
            p.stdin.close()
        except BrokenPipeError:
            pass  # a call that is refused at once ends before it reads the page
        p.stdin = None
        if pause:
            wait_for(flag, p)
        return p

    def run(self, *args, code=0, **more):
        p = self.start(*args, **more)
        out, err = p.communicate(timeout=120)
        assert p.returncode == code, (args, p.returncode, out, err)
        assert code == 0 or out == b""
        return json.loads(out) if code == 0 else err.decode()

    def kill(self, *args, at, **more):
        p = self.start(*args, pause=at, **more)
        p.send_signal(signal.SIGKILL)
        p.communicate(timeout=60)
        (self.kb.folder / "paused").unlink()

    def version(self, page):
        return self.kb.json("show", f"w/{page}", at=self.root)["version"]

    def head(self, page="", ref="HEAD"):
        return self.git("show", f"{ref}:{self.prefix}{page}", ok=False)

    def commits(self):
        return int(self.git("rev-list", "--count", "HEAD", ok=False) or 0)

    def landed(self, page="new.md", body=BODY, line=LINE, said=SAID):
        have = [self.head(page) == body, line in self.head("index.md").splitlines(), said in self.head("log.md").splitlines()]
        return "all" if all(have) else "none" if not any(have) else f"PART {have}"

    def sound(self, foreign=()):
        """Nothing of ours is left over, and nothing of theirs is committed or lost."""
        assert "FOREIGN" not in self.git("log", "--all", "-p", "--format=")
        for where, name in foreign:
            assert "FOREIGN" in ((self.root / name).read_text() if where == "disk" else self.git("show", f":{self.prefix}{name}")), (where, name)
        for args in (["diff", "HEAD"], ["diff", "--cached"]):
            for row in self.git(*args, "-U0").splitlines():
                assert row[:1] not in "+-" or row[:3] in ("+++", "---") or "FOREIGN" in row, (args, row)
        assert [r for r in self.git("status", "--porcelain", "-uall").splitlines() if r.startswith("??") and "FOREIGN" not in r] == []
        assert [p.name for p in self.dir.rglob("*.lock")] == [] and [p.name for p in (self.dir / "kb").iterdir()] == ["lock"]
        self.git("fsck", "--no-dangling")


def wait_for(flag, p):
    end = time.time() + 90
    while not flag.exists():
        assert p.poll() is None and time.time() < end, (p.returncode, p.stderr.read())
        time.sleep(0.02)


def make(kb, files=FILES, rules=RULES, sub=""):
    top = kb.base("w" if not sub else "repo", {sub + n: t for n, t in {**files, "kb.toml": rules}.items()} | ({"out.md": "x\n"} if sub else {}))
    root = top / sub if sub else top
    kb("add", root, "--name", "w")
    return Base(kb, root, top)


@pytest.fixture(scope="module")
def finished(shared_kb):
    """The repository that most checks begin with. It is made once, and each check gets a copy of its own."""
    return make(shared_kb).root


@pytest.fixture
def w(kb, finished):
    root = shutil.copytree(finished, kb.folder / "w", symlinks=True)
    kb.git(root, "update-index", "--refresh")  # the staging area knows files by more than their time, and a copy has new ones
    kb("add", root, "--name", "w")
    return Base(kb, root)


def foreigners(w):
    """Uncommitted text of somebody else in the index, the log and an unrelated file, and staged text as well."""
    for name in ("other.md", "index.md", "log.md"):
        with open(w.root / name, "a") as f:
            f.write(f"- FOREIGN {name}\n")
    w.git("add", w.root / "log.md")
    return [("disk", "other.md"), ("disk", "index.md"), ("disk", "log.md"), ("staged", "log.md")]


# Real kills right after the branch has moved, in the three places spike 06 did not try.

@live
def test_killed_in_a_base_in_a_subfolder(kb):
    w = make(kb, sub="docs/kb/")
    put(w.top / "docs/FOREIGN.md", "- [New](new.md)\n")
    foreign = foreigners(w)
    w.kill(*NEW, at="branch moved")
    assert w.landed() == "all" and not (w.root / "new.md").exists()
    said = w.run("write", "w/two.md", "--new", "--index", "- [Two](two.md)", "--log", "- two", body="two\n")
    assert said["repaired"] == "w/new.md" and said["folder"] == str(w.root)
    assert (w.root / "new.md").read_text() == BODY and LINE in (w.root / "index.md").read_text()
    assert w.landed() == "all" and w.landed("two.md", "two\n", "- [Two](two.md)", "- two") == "all"
    assert w.git("show", "--name-only", "--format=", "HEAD").split() == [f"docs/kb/{n}" for n in ("index.md", "log.md", "two.md")]
    w.sound(foreign)


@live
def test_killed_in_a_linked_worktree(kb):
    main = make(kb)
    tree = kb.folder / "tree"
    main.git("worktree", "add", "-q", "-b", "side", tree)
    w = Base(kb, tree)
    foreign = foreigners(w)
    w.kill(*NEW, at="branch moved")
    assert (w.dir / "kb/journal").exists() and not (main.dir / "kb").exists()
    said = main.run("write", "w/two.md", "--new", "--index", "- [Two](two.md)", "--log", "- two", body="two\n")
    assert said["repaired"] is None and said["branch"] == "main"  # the other checkout has its own state
    said = w.run("write", "w/three.md", "--new", "--index", "- [T](three.md)", "--log", "- three", body="three\n")
    assert (said["repaired"], said["branch"], said["folder"]) == ("w/new.md", "side", str(tree))
    assert w.landed() == "all" and main.landed() == "none" and (tree / "new.md").read_text() == BODY and not (main.root / "new.md").exists()
    w.sound(foreign)
    main.sound()


@live
def test_killed_in_a_repository_without_a_commit(kb):
    root = kb.base("w", {}, rules=None)
    put(root / "kb.toml", "")
    kb("add", root)
    w = Base(kb, root)
    w.kill("write", "w/new.md", "--new", at="branch moved")
    assert w.head("new.md") == BODY and w.commits() == 1 and not (root / "new.md").exists()
    said = w.run("write", "two.md", "--new", body="two\n")
    assert said["repaired"] == "w/new.md" and (root / "new.md").read_text() == BODY and w.commits() == 2
    assert w.git("status", "--porcelain").split() == ["??", "kb.toml"] and w.head("two.md") == "two\n"
    # Killed before the branch moves there is still no commit, and nothing is left.
    (kb.folder / "other").mkdir()
    fresh = kb.folder / "other/f"
    fresh.mkdir()
    kb.git(fresh, "init", "-q")
    put(fresh / "kb.toml", "")
    f = Base(kb, fresh)
    f.kill("write", "new.md", "--new", at="before the branch moves")
    assert f.commits() == 0
    assert f.run("write", "new.md", "--new")["repaired"] == "f/new.md" and f.commits() == 1 and f.head("new.md") == BODY


@live
def test_a_new_page_and_a_changed_one(w):
    said = w.run(*NEW)
    assert said == {"page": "w/new.md", "commit": w.git("rev-parse", "HEAD").strip(), "branch": "main", "folder": str(w.root), "repaired": None}
    assert w.landed() == "all" and w.git("show", "--name-status", "--format=", "HEAD").split() == ["M", "index.md", "M", "log.md", "A", "new.md"]
    assert w.head("index.md") == INDEX + LINE + "\n" and w.head("log.md") == LOG + SAID + "\n"
    assert "new.md" in w.git("log", "-1", "--format=%s") and w.git("log", "-1", "--format=%an").strip() == "check"
    w.run("write", "w/a", "--read", w.version("a"), "--index", "- [A](a.md) OURS", "--log", "- a", body="a2\n")
    assert w.landed("a.md", "a2\n", "- [A](a.md) OURS", "- a") == "all"
    assert w.head("index.md") == INDEX.replace("first", "OURS") + LINE + "\n"
    before = w.git("rev-parse", "HEAD")
    assert w.run("write", "w/a", "--read", w.version("a"), "--log", "- again", body="a2\n")["commit"] is None
    assert w.git("rev-parse", "HEAD") == before
    w.sound()


POINTS = ["lock taken", "before the hooks", "commit built", "staging prepared", "journal written", "staging locked", "before the branch moves",
          "branch moved", "page half written", "page written", "index half written", "index written", "log written", "staging in place", "journal removed"]


@live
@pytest.mark.parametrize("at", POINTS)
def test_killed_at(w, at):
    foreign = foreigners(w)
    w.kill(*NEW, at=at)
    want = "all" if POINTS.index(at) >= POINTS.index("branch moved") else "none"
    assert w.landed() == want
    journal = (w.dir / "kb/journal").exists()
    assert journal == ("journal written" in POINTS[:POINTS.index(at) + 1] and at != "journal removed")
    read = w.kb("pages", "w")  # a command that only reads says so, and changes nothing
    assert ("w/new.md" in read.err) == journal == (w.dir / "kb/journal").exists()
    if want == "all":  # a blind retry is refused, and repairs all the same
        err = w.run(*NEW, code=3)
        assert ("landed" in err) == journal
    else:
        assert w.run(*NEW)["repaired"] == ("w/new.md" if journal else None)
    assert w.landed() == "all" and w.commits() == 2
    w.sound(foreign)


@live
@pytest.mark.timed  # it kills by the time that one write took
def test_killed_at_any_moment_with_its_git(w):
    dice, seen = random.Random(6), set()
    t = time.time()
    w.run(*NEW)
    took = time.time() - t
    for i in range(16):
        what = {"page": f"r{i}.md", "body": f"r{i}\n", "line": f"- [R](r{i}.md)", "said": f"- r{i}"}
        p = w.start("write", f"w/r{i}.md", "--new", "--index", what["line"], "--log", what["said"], body=what["body"], group=True)
        time.sleep(dice.uniform(0.1, 1.1) * took)
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.communicate()
        err = w.run("write", "w/a.md", "--read", "0" * 40, "--log", "- x", code=3)  # refused, and repairs first
        for lock in (w.dir / "HEAD.lock", w.dir / "refs/heads/main.lock"):
            if lock.exists():  # ADR-002: git was killed too and left it empty, so it is named and a person deletes it
                assert str(lock) in err and lock.read_bytes() == b""
                lock.unlink()
        seen.add(w.landed(**what))
        w.sound()
    assert seen <= {"all", "none"}


@rule
@pytest.mark.parametrize("name", ["HEAD.lock", "refs/heads/main.lock"])
def test_an_empty_lock_of_a_killed_git_is_named_and_not_deleted(w, name):
    """The check above meets this moment by chance only, so here it is made by hand."""
    w.kill(*NEW, at="before the branch moves")
    put(w.dir / name, "")
    err = w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", "- x", code=3)
    assert str(w.dir / name) in err and "you may delete it" in err and (w.dir / name).exists() and w.commits() == 1
    (w.dir / name).unlink()
    w.run(*NEW)
    assert w.landed() == "all"
    w.sound()


@live
@pytest.mark.parametrize("which", ["pre-commit", "reference-transaction"])
@pytest.mark.parametrize("group", [True, False], ids=["with its git", "without its git"])
def test_killed_inside_git(w, which, group):
    flag = w.kb.folder / "flag"
    only = '[ "$1" = prepared ] && grep -q refs/heads/main || exit 0\n' if which == "reference-transaction" else ""
    hook(w, which, f'{only}echo > "{flag}"\nsleep 2\n')
    p = w.start(*NEW, group=True)
    wait_for(flag, p)
    (os.killpg if group else os.kill)(p.pid, signal.SIGKILL)
    p.wait()
    (w.dir / "hooks" / which).unlink()
    if (w.dir / "HEAD.lock").exists() and group:  # empty, so nobody can say whose it is: it is named, and a person removes it
        assert "HEAD.lock" in w.run("write", "w/z.md", "--new", "--index", "- [Z](z.md)", "--log", "- z", code=3)
        assert not (w.dir / "refs/heads/main.lock").exists()
        (w.dir / "HEAD.lock").unlink()
    w.run("write", "w/a.md", "--read", w.version("a"), "--log", "- a", body="a2\n")
    assert w.landed() == ("all" if which == "reference-transaction" and not group else "none")
    w.sound()


@live
def test_a_person_comes_between_a_kill_and_the_repair(w):
    w.kill(*NEW, at="branch moved")
    assert "index.lock" in w.kb.git(w.top, "commit", "-qm", "x", "--allow-empty", ok=False) or w.commits() == 2
    (w.dir / "index.lock").unlink()  # as the message of git advises
    assert w.run("write", "w/a.md", "--read", w.version("a"), "--log", "- a", body="a2\n")["repaired"] == "w/new.md"
    assert w.landed() == "all"
    w.sound()


@live
def test_a_person_writes_the_page_between_a_kill_and_the_repair(w):
    w.kill("write", "w/a.md", "--read", w.version("a.md"), "--log", "- a", body="landed\n", at="branch moved")
    put(w.root / "a.md", "FOREIGN words\n")  # the write is in no file yet, so the page looked as it was
    p = w.start("write", "w/b.md", "--read", w.version("b.md"), "--log", "- b", body="b2\n")
    err = p.communicate(timeout=120)[1].decode()
    assert p.returncode == 0 and "a.md on disk was changed by somebody else" in err, err
    assert (w.root / "a.md").read_text() == "FOREIGN words\n" and w.head("a.md") == "landed\n" and w.head("b.md") == "b2\n"
    assert w.git("status", "--porcelain") == " M a.md\n"


@live
def test_files_that_cannot_be_put_in_place_are_named_and_the_next_write_ends_it(w):
    try:
        code, err = while_held(w, "branch moved", lambda: w.root.chmod(0o555), *NEW)
    finally:
        w.root.chmod(0o755)
    assert code == 2 and "not in place yet" in err and w.git("rev-parse", "HEAD").strip() in err, err
    assert w.landed() == "all" and not (w.root / "new.md").exists()
    assert w.run("write", "w/a.md", "--read", w.version("a"), "--log", "- a", body="a2\n")["repaired"] == "w/new.md"
    assert (w.root / "new.md").read_text() == BODY and w.landed() == "all" and w.commits() == 3
    w.sound()


@live
def test_a_full_disk_lands_nothing_and_the_same_write_works_later(w):
    """No file may grow beyond a limit, which gives a write the same end as a full disk: a part of it, and then an error."""
    foreign, body = foreigners(w), "".join(f"line {i}\n" for i in range(40_000))
    full = ["sh", "-c", "trap '' XFSZ; ulimit -f 128; exec \"$@\"", "sh", KB]
    r = subprocess.run([*full, *NEW], cwd=w.root, env=w.kb.env, input=body.encode(), capture_output=True, timeout=120)
    assert r.returncode == 2 and r.stdout == b"" and "new.md" in r.stderr.decode(), r
    assert w.landed(body=body) == "none" and w.commits() == 1 and not (w.root / "new.md").exists()
    w.sound(foreign)
    w.run(*NEW, body=body)
    assert w.landed(body=body) == "all" and (w.root / "new.md").read_text() == body
    w.sound(foreign)


@live
def test_a_person_takes_a_killed_write_out_again(w):
    put(w.root / "other.md", "a person's line\n")
    w.git("add", "other.md")
    w.kill(*NEW, at="branch moved")
    (w.dir / "index.lock").unlink()
    w.git("commit", "-qm", "a person")
    err = w.run("write", "w/a.md", "--read", "0" * 40, "--log", "- a", code=3)
    assert "took it out" in err and w.landed() == "none"
    w.sound()


@live
@pytest.mark.parametrize("staged", [False, True], ids=["on disk", "staged"])
@pytest.mark.parametrize("name", ["other.md", "index.md", "log.md", "a.md"])
def test_uncommitted_text_of_others(w, name, staged):
    version = w.version("a.md")
    with open(w.root / name, "a") as f:
        f.write("- FOREIGN\n")
    if staged:
        w.git("add", name)
    foreign = [("staged" if staged else "disk", name)]
    call = ("write", "w/a.md", "--read", version, "--index", "- [A](a.md) OURS", "--log", SAID)
    if name == "a.md":  # neither the old version nor the uncommitted one may be written over
        w.run(*call, code=3)
        w.run(*call[:3], w.version("a.md"), *call[4:], code=3)
        assert w.commits() == 1
    else:
        w.run(*call)
        assert w.landed("a.md", line="- [A](a.md) OURS") == "all"
    w.sound(foreign)


@live
def test_a_change_of_the_same_length_in_the_same_second_stays_visible(w):
    """git tells by the time of its index whether it must look again, so a copy of the index has to keep that time."""
    for i in range(4):
        w.git("commit", "-qm", "x", "--allow-empty")
        put(w.root / "b.md", f"# b\n\nold{i}\n")
        w.git("commit", "-qam", "b")
        (w.root / "b.md").write_text(f"# b\n\nnew{i}\n")
        w.run("write", f"w/n{i}.md", "--new", "--index", f"- [N](n{i}.md)", "--log", f"- {i}")
        assert "b.md" in w.git("status", "--porcelain")
        w.git("checkout", "--", "b.md")


@live
def test_the_page_changed_since_it_was_read(w):
    version = w.version("a.md")
    put(w.root / "a.md", "newer\n")
    w.git("commit", "-qam", "somebody else")
    call = ("write", "w/a.md", "--read", version, "--log", SAID)
    assert "changed" in w.run(*call, code=3)
    (w.root / "a.md").unlink()
    w.run(*call, code=3)
    w.run(*NEW[:1], "w/a.md", *NEW[2:3], "--index", "- [A](a.md)", "--log", SAID, code=3)  # deleted, and that is not committed
    assert w.commits() == 2 and w.git("status", "--porcelain") == " D a.md\n"


def hook(w, name, text):
    put(w.dir / "hooks" / name, "#!/bin/sh\n" + text)
    (w.dir / "hooks" / name).chmod(0o755)


@live
@pytest.mark.parametrize("name", ["pre-commit", "commit-msg"])
def test_a_hook_that_fails(w, name):
    foreign = foreigners(w)
    hook(w, name, "echo not today >&2\nexit 1\n")
    assert "not today" in w.run(*NEW, code=3)
    assert w.landed() == "none" and w.commits() == 1
    w.sound(foreign)


@live
def test_a_hook_sees_only_our_change_and_may_word_the_message(w):
    foreigners(w)
    hook(w, "pre-commit", f"git diff --cached > '{w.kb.folder}/seen'\n")
    hook(w, "commit-msg", 'echo "Seen-by: hook" >> "$1"\n')
    w.run(*NEW)
    seen = (w.kb.folder / "seen").read_text()
    assert "FOREIGN" not in seen and "+OURS" in seen and "Seen-by: hook" in w.git("log", "-1", "--format=%B")
    hook(w, "pre-commit", 'echo x > x && git add x\n')
    w.run("write", "w/z.md", "--new", "--index", "- [Z](z.md)", "--log", "- z", code=3)
    assert w.commits() == 2


@live
def test_two_writers_at_once(w):
    ps = [w.start("write", f"w/n{i}.md", "--new", "--index", f"- [N](n{i}.md)", "--log", f"- n{i}", body=f"n{i}\n") for i in range(2)]
    assert [(p.communicate(timeout=120), p.returncode)[1] for p in ps] == [0, 0]
    assert all(w.landed(f"n{i}.md", f"n{i}\n", f"- [N](n{i}.md)", f"- n{i}") == "all" for i in range(2)) and w.commits() == 3
    version = w.version("a.md")
    ps = [w.start("write", "w/a.md", "--read", version, "--log", f"- by {i}", body=f"by {i}\n") for i in range(2)]
    codes = [(p.communicate(timeout=120), p.returncode)[1] for p in ps]
    assert sorted(codes) == [0, 3] and w.head("a.md") == f"by {codes.index(0)}\n" and w.commits() == 4
    w.sound()


def while_held(w, at, act, *call):
    flag = w.kb.folder / "paused"
    p = w.start(*(call or NEW), pause=at)
    act()
    flag.unlink()
    while p.poll() is None:  # a second try stops at the same place
        flag.unlink(missing_ok=True)
        time.sleep(0.02)
    out, err = p.communicate()
    return p.returncode, err.decode()


@live
@pytest.mark.parametrize("at", ["commit built", "before the branch moves"])
def test_the_branch_moves_meanwhile(w, at):
    def act():
        tree = w.git("rev-parse", "HEAD^{tree}").strip()
        w.git("update-ref", "refs/heads/main", w.git("commit-tree", tree, "-p", "HEAD", "-m", "somebody else").strip())
    assert while_held(w, at, act)[0] == 0
    assert w.landed() == "all" and w.git("log", "--format=%s", "-1", "HEAD^").strip() == "somebody else"
    w.sound()


@live
def test_somebody_commits_while_we_build(w):
    def act():
        put(w.root / "other.md", "theirs\n")
        w.git("commit", "-qam", "theirs")
    assert while_held(w, "commit built", act)[0] == 0
    assert w.landed() == "all" and w.head("other.md") == "theirs\n" and w.commits() == 3
    w.sound()


@live
def test_somebody_stages_a_file_while_we_build(w):
    def act():
        put(w.root / "other.md", "# other\nFOREIGN\n")
        w.git("add", "other.md")
        put(w.root / "other.md", "# other\n")  # so the staging area alone holds it
    assert while_held(w, "journal written", act)[0] == 0
    assert w.landed() == "all"
    w.sound([("staged", "other.md")])


@live
@pytest.mark.parametrize("at", ["before the branch moves", "branch moved", "index half written"])
def test_somebody_edits_the_index_and_the_log_meanwhile(w, at):
    def act():
        for name in ("index.md", "log.md"):
            with open(w.root / name, "a") as f:
                f.write(f"- FOREIGN {name}\n")
    act()  # with a line behind ours the index is replaced, and not only written at its end
    assert while_held(w, at, act)[0] == 0
    assert w.landed() == "all" and LINE in (w.root / "index.md").read_text() and SAID in (w.root / "log.md").read_text()
    w.sound([("disk", "index.md"), ("disk", "log.md")])


@live
def test_somebody_makes_the_same_page_meanwhile(w):
    code, err = while_held(w, "page half written", lambda: put(w.root / "new.md", "FOREIGN page\n"))
    assert code == 0 and "new.md" in err and (w.root / "new.md").read_text() == "FOREIGN page\n" and w.landed() == "all"


@live
def test_somebody_saves_the_page_between_the_editor_and_the_commit(w):
    """The browser asks for a line for the log in between, and that question can stand for hours."""
    w.kb.env["VISUAL"] = "sh -c 'echo mine >> \"$1\"' x"
    code, err = while_held(w, "lock taken", lambda: put(w.root / "a.md", "FOREIGN page\n"), "edit", "w/a.md", "--log", SAID)
    assert code == 0, err
    assert w.head("a.md") == FILES["a.md"] + "mine\n" and SAID in w.head("log.md")
    assert (w.root / "a.md").read_text() == "FOREIGN page\n" and w.git("status", "--porcelain") == " M a.md\n"


@live
def test_a_merge_is_in_progress(w):
    w.git("checkout", "-qb", "side")
    put(w.root / "a.md", "side\n")
    w.git("commit", "-qam", "side")
    w.git("checkout", "-q", "main")
    w.git("merge", "-q", "--no-ff", "--no-commit", "side")
    assert "a merge" in w.run(*NEW, code=3)
    assert (w.dir / "MERGE_HEAD").exists()
    w.git("merge", "--abort")
    put(w.root / "a.md", "main\n")
    w.git("commit", "-qam", "main")
    for what, *more in (["rebase"], ["cherry-pick"], ["revert", "HEAD~1"]):
        if what == "revert":
            put(w.root / "a.md", "more\n")
            w.git("commit", "-qam", "more")
        w.git(what, *(more or ["side"]), ok=False)
        assert f"a {what}" in w.run(*NEW, code=3)
        w.git(what, "--abort")
    w.git("checkout", "-q", "--detach")
    assert "detached" in w.run(*NEW, code=3)
    assert w.landed() == "none"


@live
def test_line_ends_are_those_that_git_add_would_store(w):
    w.git("config", "core.autocrlf", "true")
    for name in FILES:
        (w.root / name).unlink()
    w.git("checkout", "--", ".")
    w.run(*NEW)
    assert w.landed() == "all" and (w.root / "new.md").read_bytes() == BODY.replace("\n", "\r\n").encode()
    w.run("write", "w/new.md", "--read", w.version("new.md"), "--log", "- crlf", body="x\r\ny\r\n")
    assert w.kb.git(w.root, "cat-file", "-s", "HEAD:new.md").strip() == "4" and w.git("status", "--porcelain") == ""
    put(w.root / ".gitattributes", "* -text\n")
    w.git("add", "--renormalize", ".")
    w.git("add", "-A")
    w.git("commit", "-qm", "as it is")
    w.run("write", "w/raw.md", "--new", "--index", "- [R](raw.md)", "--log", "- r", body="x\r\n")
    assert w.kb.git(w.root, "cat-file", "-s", "HEAD:raw.md").strip() == "3"
    w.sound()


@live
def test_a_log_without_a_final_newline(w):
    with open(w.root / "log.md", "a") as f:
        f.write("- no end")
    w.git("commit", "-qam", "log")
    w.run(*NEW)
    assert w.head("log.md") == LOG + "- no end\n" + SAID + "\n"
    assert "log-rewritten" not in w.kb("check", "w").out


@rule
def test_the_day_in_the_log(kb):
    w = make(kb, {**FILES, "log.md": "# Log\n\n## 2020-01-02\n\n- old\n"})
    today = f"## {datetime.now():%Y-%m-%d}"
    w.run(*NEW)
    assert w.head("log.md") == f"# Log\n\n## 2020-01-02\n\n- old\n\n{today}\n\n{SAID}\n"
    w.run("write", "w/a", "--read", w.version("a"), "--log", "- again")
    assert w.head("log.md").endswith(f"\n{today}\n\n{SAID}\n- again\n") and w.head("log.md").count(today) == 1


@rule
def test_where_the_index_line_goes(kb):
    index = ("# Index\n\nBegin with [A](a.md).\n\n- [A](a.md) first\n- [B](b.md)\n  goes on\n\n## More\n\n| page | what |\n|---|---|\n"
             "| [X](more/x.md) | x |\n\nThe end.\n")
    w = make(kb, {**FILES, "index.md": index, "more/x.md": "x\n"})
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--index", "- [A](a.md) new", "--log", "- a")
    index = index.replace("- [A](a.md) first", "- [A](a.md) new")
    assert w.head("index.md") == index
    w.run("write", "w/more/y", "--new", "--index", "| [Y](more/y.md) | y |", "--log", "- y")
    index = index.replace("| x |\n", "| x |\n| [Y](more/y.md) | y |\n")
    assert w.head("index.md") == index
    w.run("write", "w/c", "--new", "--index", "- [C](c.md)", "--log", "- c")
    index = index.replace("  goes on\n", "  goes on\n- [C](c.md)\n")
    assert w.head("index.md") == index
    w.run("write", "w/far/z", "--new", "--index", "- [Z](far/z.md)", "--log", "- z")
    assert w.head("index.md") == index + "- [Z](far/z.md)\n"


@rule
@pytest.mark.parametrize("links, line", [("wiki", "- [[new]]"), ("no-extension", "- [New](new)")])
def test_an_index_in_another_style(kb, links, line):
    w = make(kb, rules=f'links = "{links}"\n{RULES}')
    w.run("write", "new", "--new", "--index", line, "--log", "- n")
    assert line in w.head("index.md").splitlines() and w.kb("check", "w").returncode == 0
    w.run("undo", "w/new.md")
    assert w.head("index.md") == INDEX


@rule
def test_what_is_refused(w):
    v = w.version("a.md")
    put(w.root / ".gitignore", "ignored*\n")
    put(w.root / "ignored.md", "x")
    put(w.root / "untracked.md", "x\n")
    more = ("--log", "- x")
    for call in (["w/new.md", "--new", *more], ["w/new.md", "--new", "--index", LINE], ["w/a.md", "--read", v],
                 ["w/new.md", "--new", "--index", "- [Other](other.md)", *more], ["w/new.md", "--new", "--index", "no link", *more],
                 ["w/a.md", "--new", "--index", "- [A](a.md)", *more], ["w/A.md", "--new", "--index", "- [A](A.md)", *more],
                 ["w/ignored.md", "--new", "--index", "- [I](ignored.md)", *more], ["w/ignored2.md", "--new", "--index", "- [I](ignored2.md)", *more],
                 ["w/untracked.md", "--new", "--index", "- [U](untracked.md)", *more], ["w/untracked.md", "--read", w.version("untracked.md"), *more],
                 ["w/log.md", "--read", w.version("log.md"), *more], ["w/a.md", "--read", "0" * 40, *more],
                 ["w/a.md", "--read", v[:12], *more], ["w/a.md", "--read", "x", *more]):
        w.run("write", *call, code=3)
    index = (w.root / "index.md").read_text()
    put(w.root / "index.md", index.replace("first", "FOREIGN"))
    said = w.run("write", "w/a.md", "--read", v, "--index", "- [A](a.md) x", *more, code=3)
    assert "index line" in said and "index.md" in said
    w.run("write", "w/a.md", "--read", v, *more)  # without --index that line is no matter
    assert w.commits() == 2


@rule
def test_a_wrong_call(w):
    v = w.version("a.md")
    for call in (["w/new.md"], ["w/a.md", "--new", "--read", v], ["w/nowhere.md", "--read", v],
                 ["w/../out.md", "--new"], ["w/.hidden.md", "--new"], ["w/a.md", "--read", v, "--log", " "], ["w/a.md", "--read", v, "--log", "a\nb"],
                 ["w/new.md", "--new", "--index", ""], []):
        w.run("write", *call, code=2)
    for body in (b"", b"caf\xe9\n"):
        w.run(*NEW, body=body, code=2)
    assert w.commits() == 1 and w.git("status", "--porcelain") == ""


@rule
def test_a_base_that_is_not_ours_or_has_no_index(kb):
    kb("add", kb.base("theirs", {"a.md": "a\n"}), "--accept")
    v = kb.json("show", "theirs/a")["version"]
    w = make(kb, {"a.md": "a\n"}, rules="")
    w.run("write", "theirs/a", "--read", v, code=3)
    w.run("write", "w/n.md", "--new", "--index", "- [N](n.md)", code=3)
    w.run("write", "w/n.md", "--new", "--log", "- n", code=3)
    assert w.run("write", "n", "--new")["page"] == "w/n.md"
    (w.root / "sub").mkdir()
    r = subprocess.run([KB, "write", "deep", "--new"], input=b"x\n", cwd=w.root / "sub", env=kb.env, capture_output=True)
    assert r.returncode == 0 and "main" in r.stdout.decode() and str(w.root) in r.stdout.decode() and w.head("sub/deep.md") == "x\n"


@live
def test_history_and_diff(w):
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", "- one", body="one\n")
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", "- two", body="two\n")
    rows = w.run("history", "w/a.md")
    assert [f"{r['commit']} {r['date']} {r['author']} {r['subject']}" for r in rows] == w.git("log", "--format=%H %aI %an %s", "--", "a.md").splitlines()
    assert len(rows) == 3
    last = w.run("diff", "a")
    assert last["commit"] == rows[0]["commit"] and "-one\n+two\n" in last["diff"] and "log.md" not in last["diff"]
    assert "+one" in w.run("diff", "a", rows[1]["commit"][:12])["diff"]
    with open(w.root / "a.md", "a") as f:
        f.write("mine\n")
    assert w.run("diff", "a")["commit"] is None and w.run("diff", "a")["diff"] == w.git("diff", "HEAD", "--", "a.md")
    put(w.root / "fresh.md", "fresh\n")
    assert w.run("history", "fresh") == [] and "+fresh" in w.run("diff", "fresh")["diff"]
    w.run("diff", "b", rows[0]["commit"], code=2)
    w.run("diff", "b", "nonsense", code=2)
    w.run("history", "w/never.md", code=2)
    w.git("checkout", "--", "a.md")
    w.git("rm", "-q", "a.md")
    w.git("commit", "-qm", "gone")
    assert len(w.run("history", "w/a.md")) == 4 and "-two" in w.run("diff", "w/a.md")["diff"]


@live
def test_undo_after_later_writes(w):
    first = w.run("write", "w/a.md", "--read", w.version("a.md"), "--index", "- [A](a.md) OURS", "--log", SAID)["commit"]
    w.run("write", "w/later.md", "--new", "--index", "- [L](later.md)", "--log", "- later")
    w.run("write", "w/b.md", "--read", w.version("b.md"), "--index", "- [B](b.md) later", "--log", "- b")
    with open(w.root / "index.md", "a") as f:
        f.write("- FOREIGN\n")
    w.run("undo", "w/b.md", first, code=2)  # that commit did not touch it
    w.run("undo", "w/a.md", first)
    assert w.head("a.md") == FILES["a.md"]
    assert w.head("index.md") == INDEX.replace("second", "later") + "- [L](later.md)\n"
    log = w.head("log.md").splitlines()
    assert SAID in log and "a.md" in log[-1] and log[-1].startswith("- ")
    assert "log-rewritten" not in w.kb("check", "w").out
    w.sound([("disk", "index.md")])
    w.run("undo", "w/a.md")  # the last commit is now the undo itself
    assert w.landed("a.md", line="- [A](a.md) OURS") == "all"


@live
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_undo_keeps_words_that_git_was_told_to_look_away_from(w, flag):
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", SAID)
    w.git("update-index", flag, "a.md")
    put(w.root / "a.md", BODY + "not committed\n")
    commits = w.commits()
    assert "not committed" in w.run("undo", "w/a.md", code=3)
    assert (w.root / "a.md").read_text() == BODY + "not committed\n" and w.commits() == commits


@live
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_write_keeps_words_that_git_was_told_to_look_away_from(w, flag):
    w.git("update-index", flag, "a.md")
    put(w.root / "a.md", FILES["a.md"] + "not committed\n")
    commits = w.commits()
    assert "not committed" in w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", SAID, code=3)
    assert (w.root / "a.md").read_text() == FILES["a.md"] + "not committed\n" and w.commits() == commits
    w.sound()


@live
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_page_that_git_looks_away_from_can_be_written_when_it_has_no_changes(w, flag):
    w.git("update-index", flag, "a.md")
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", SAID)
    assert w.head("a.md") == BODY == (w.root / "a.md").read_text()
    w.sound()


@live
@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_page_that_git_looks_away_from_may_have_line_ends_of_windows(w, flag):
    """Its bytes are not those that git holds, and still nobody has changed it."""
    w.git("config", "core.autocrlf", "true")
    (w.root / "a.md").unlink()
    w.git("checkout", "--", "a.md")
    assert b"\r\n" in (w.root / "a.md").read_bytes()
    w.git("update-index", flag, "a.md")
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", SAID)
    assert w.head("a.md") == BODY


@live
def test_a_clean_page_with_line_ends_of_windows_is_written_and_taken_back(w):
    """git keeps them in a page that was committed with them, whatever core.autocrlf says, and git add of its text alone would not."""
    for text in (b"x\r\n", b"x\r\ny\r\n"):
        (w.root / "a.md").write_bytes(text)
        w.git("commit", "-qam", "as Windows writes it")
    w.git("config", "core.autocrlf", "true")
    assert w.git("status", "--porcelain") == ""
    w.run("undo", "w/a.md")
    assert (w.root / "a.md").read_bytes() == b"x\r\n"
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", SAID)
    assert w.head("a.md") == BODY


@live
def test_undo_of_an_addition_and_of_a_removal(w):
    first = w.run("write", "w/deep/new.md", "--new", "--index", "- [New](deep/new.md)", "--log", SAID)["commit"]
    w.run("undo", "w/deep/new.md")
    assert not (w.root / "deep").exists() and w.head("index.md") == INDEX and w.head("deep/new.md") == ""
    w.run("undo", "w/deep/new.md")
    assert (w.root / "deep/new.md").read_text() == BODY and "- [New](deep/new.md)" in w.head("index.md")
    w.run("write", "w/deep/new.md", "--read", w.version("deep/new.md"), "--log", "- newer", body="newer\n")
    w.run("undo", "w/deep/new.md", first, code=3)
    assert w.head("deep/new.md") == "newer\n"
    w.sound()


@live
def test_undo_is_refused_when_the_index_line_changed_since(w):
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--index", "- [A](a.md) OURS", "--log", SAID)
    put(w.root / "index.md", w.head("index.md").replace("OURS", "theirs"))
    w.git("commit", "-qam", "line")
    said = w.run("undo", "w/a.md", code=3)
    assert "index line" in said and "index.md" in said
    put(w.root / "never.md", "x\n")
    assert "never.md" in w.run("undo", "w/never.md", code=3)
    w.run("undo", "w/log.md", code=3)


@live
def test_a_write_costs_the_same_number_of_git_calls_beside_many_pages(kb):
    """Phase 3 lands hundreds of pages in one commit through the same function, so its calls must not grow with their number."""
    w = make(kb, {**FILES, **{f"m/{i}.md": f"{i}\n" for i in range(300)}})
    trace = kb.folder / "trace"
    w.run(*NEW, env={"GIT_TRACE2_EVENT": str(trace)})
    calls = sum('"event":"start"' in row for row in trace.read_text().splitlines())
    assert calls <= 40, calls


def modes(w, *names):
    """What the commit, the staging area and the disk say. git's mode has the executable bit and no other."""
    rows = [dict(reversed(r.split("\t")) for r in w.git(*call).splitlines()) for call in (["ls-tree", "-r", "HEAD"], ["ls-files", "-s"])]
    return {n: (*(r[w.prefix + n][:6] for r in rows), oct((w.root / n).stat().st_mode & 0o777)) for n in names}


@live
@pytest.mark.parametrize("sub", ["", "docs/kb/"])
def test_a_write_keeps_the_mode_of_every_file(kb, sub):
    w, names = make(kb, sub=sub), ("a.md", "index.md", "log.md")
    for n in names:
        (w.root / n).chmod(0o755)
    (w.root / "b.md").chmod(0o700)
    w.git("commit", "-qam", "modes")
    keeps = {n: ("100755", "100755", "0o755") for n in names} | {"b.md": ("100755", "100755", "0o700")}
    for n in range(2):  # the second write was refused, since the first had left a change behind
        w.run("write", "w/a.md", "--read", w.version("a.md"), "--index", f"- [A](a.md) {n}", "--log", f"- {n}", body=f"{n}\n")
        assert modes(w, *keeps) == keeps and w.git("status", "--porcelain") == ""
    w.run("edit", "w/b.md", "--log", "- by hand", env={"VISUAL": "sh -c 'echo more >> \"$1\"' x"})
    w.run("undo", "w/a.md")
    assert modes(w, *keeps) == keeps and w.git("status", "--porcelain") == ""
    w.git("rm", "-q", w.root / "a.md")
    w.git("commit", "-qm", "gone")
    w.run("undo", "w/a.md")
    assert modes(w, *keeps) == keeps and w.git("status", "--porcelain") == ""  # it comes back as it was
    w.run(*NEW)
    assert modes(w, "new.md") == {"new.md": ("100644", "100644", "0o644")}
    w.sound()


@live
def test_a_mode_that_somebody_changed_and_did_not_commit_stays_theirs(w):
    (w.root / "index.md").chmod(0o755)
    w.run(*NEW)
    assert modes(w, "index.md") == {"index.md": ("100644", "100644", "0o755")} and w.git("status", "--porcelain") == " M index.md\n"


@live
def test_a_killed_write_keeps_the_mode_too(w):
    (w.root / "a.md").chmod(0o755)
    w.git("commit", "-qam", "modes")
    w.kill("write", "w/a.md", "--read", w.version("a.md"), "--log", "- x", at="branch moved")
    w.run("write", "w/b.md", "--read", w.version("b.md"), "--log", "- y")
    assert modes(w, "a.md") == {"a.md": ("100755", "100755", "0o755")} and w.git("status", "--porcelain") == ""


@live
def test_a_name_that_git_could_read_as_a_stage(w):
    line = "- [One](1:x.md)"
    w.run("write", "w/1:x.md", "--new", "--index", line, "--log", "- one", body="one\n")
    w.run("write", "w/1:x.md", "--read", w.version("1:x.md"), "--log", "- two", body="two\n")
    assert w.head("1:x.md") == "two\n" and line in w.head("index.md")
    w.run("edit", "w/1:x.md", "--log", "- three", env={"VISUAL": "sh -c 'echo three >> \"$1\"' x"})
    w.run("undo", "w/1:x.md")
    assert w.head("1:x.md") == "two\n" and "+three" in w.run("diff", "w/1:x.md", w.git("rev-parse", "HEAD~1").strip())["diff"]
    w.sound()


@live
def test_a_link_beside_a_page_is_not_followed(w):
    """A clone can bring a link under the very name that a write uses for the half-written file."""
    out = w.kb.folder / "outside.txt"
    out.write_text("mine\n")
    out.chmod(0o600)
    for name in ("index.md", "a.md"):
        (w.root / f".{name}.kb-tmp").symlink_to(out)
    w.git("add", "-A")
    w.git("commit", "-qm", "links")
    w.run(*NEW)
    w.run("write", "w/a.md", "--read", w.version("a.md"), "--log", "- a")
    assert out.read_text() == "mine\n" and out.stat().st_mode & 0o777 == 0o600
    assert not (w.root / "index.md").is_symlink() and LINE in (w.root / "index.md").read_text()


@live
def test_a_page_behind_a_linked_folder_is_no_page(kb):
    w = make(kb, files={**FILES, "d/p.md": "# In\n", "e/q.md": "# Inside\n", "f/q.md": "# Inside\n"})
    out = kb.folder / "out"
    put(out / "p.md", "# Outside moonstone\n\n[x](gone.md)\n")
    put(out / "log.md", "- start\n")
    for name, to in (("d", out), ("f", "e")):
        (w.root / name / ("p.md" if name == "d" else "q.md")).unlink()
        (w.root / name).rmdir()
        (w.root / name).symlink_to(to)
    pages = [p["path"] for p in kb.json("pages", "w")]
    assert "d/p.md" not in pages and "f/q.md" in pages  # the second link stays in the base
    assert kb("find", "moonstone", code=1).out == "" and [f for f in kb.json("check", "w", code=None) if f["file"].startswith("d/")] == []
    before, was = w.head(ref="HEAD", page="d/p.md"), (out / "p.md").read_text()
    version = kb.git(out.parent, "hash-object", out / "p.md").strip()
    for call in (["show"], ["edit", "--log", "- x"], ["history"], ["diff"], ["undo"], ["write", "--read", version, "--log", "- x"], ["open"]):
        r = kb(call[0], "w/d/p", *call[1:], code=None, env={"VISUAL": "sh -c 'echo EDITED >> \"$1\"' x"})
        assert r.returncode in (2, 3) and r.out == "", (call, r.returncode, r.out)
        assert w.run("write", "w/d/new.md", "--new", "--index", "- [N](d/new.md)", "--log", "- n", code=3)
    assert (out / "p.md").read_text() == was and sorted(os.listdir(out)) == ["log.md", "p.md"] and w.head("d/p.md") == before
    put(w.root / "kb.toml", 'log = "d/log.md"\n')
    assert "d/log.md" in kb("check", "w", code=2).err

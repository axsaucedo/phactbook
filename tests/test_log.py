"""The log only grows. Each case plants one event in a throwaway repository: spike 05."""
from pathlib import Path

import pytest

BASE = "# Log\n\nNewest last.\n\n## 2026-01-01\n\n- one\n- two\n- same\n\n## 2026-01-02\n\n- three\n- same\n"


class Repo:
    def __init__(self, kb, first=BASE):
        self.kb, self.name = kb, "log.md"
        self.dir = kb.base("logs", {"log.md": first})

    def write(self, text):
        Path(self.dir, self.name).write_bytes(text if isinstance(text, bytes) else text.encode())

    def put(self, text):
        self.write(text)
        self.commit()

    def commit(self, *more):
        self.g("add", "-A")
        self.g("commit", "-qm", "x", *more)

    def g(self, *args, ok=True):
        return self.kb.git(self.dir, *args, ok=ok)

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
# What happens, how, whether it is a fault, and the log before. The answers were written in spike 05 before the checks ran.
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
# Known limits of our rule. Spike 05 accepts them and says why, and they stand here so that a change of them is seen.
NOT_SEEN = {"the same, and an entry added in between is lost", "the log is renamed and mostly rewritten", "an entry is slipped into an old day",
            "the commit is amended, so history never shows the old line"}
# Where git's own count of removed lines is right too: simple changes in one commit or in a row, without renames and merges.
NUMSTAT = {"an entry is added at the end", "newest first: a day is added at the top", "newest first: an entry is added to the top day",
           "two branches add, the merge keeps both", "an old entry is changed", "a typo is fixed the same day, after the commit",
           "words are added to an old line", "an old entry is removed", "one of two equal lines is removed", "two entries change places",
           "the last commit to the log is reverted", "new text is glued to a last line without newline", "an old entry is changed on a branch, then merged"}


@pytest.mark.parametrize("what, do, fault, first", [
    pytest.param(what, do, fault, *(first or [BASE]), marks=pytest.mark.live if what in NUMSTAT else pytest.mark.rule, id=what)
    for what, do, fault, *first in CASES])
def test_the_log_only_grows(kb, what, do, fault, first):
    r = Repo(kb, first)
    do(r)
    (r.dir / "kb.toml").write_text(f'log = "{r.name}"\n')
    kb("add", r.dir)
    seen = fault and what not in NOT_SEEN
    found = kb.json("check", code=1 if seen else 0)
    assert [(f["file"], f["line"], f["rule"], f["severity"]) for f in found] == ([(r.name, 1, "log-rewritten", "error")] if seen else [])
    if what in NUMSTAT:
        removed = any(row.split("\t")[1] != "0" for row in r.g("log", "--numstat", "--format=", "--", r.name).splitlines() if row)
        assert removed == bool(found)


@pytest.fixture
def broken(kb):
    r = Repo(kb)
    r.put(E)
    r.bad = r.g("rev-parse", "HEAD").strip()
    (r.dir / "kb.toml").write_text('log = "log.md"\n')
    kb("add", r.dir)
    return r


@pytest.mark.rule
def test_the_finding_names_the_commit_and_the_line(kb, broken):
    broken.put(E + "- four\n")
    [finding] = kb.json("check", code=1)
    assert broken.bad[:7] in finding["message"] and "- one" in finding["message"]


@pytest.mark.rule
def test_log_since_accepts_the_past_and_not_the_future(kb, broken):
    (broken.dir / "kb.toml").write_text(f'log = "log.md"\nlog_since = "{broken.bad[:9]}"\n')
    assert kb.json("check") == []
    broken.put(E.replace("- two", "- too"))
    assert "- two" in kb.json("check", code=1)[0]["message"]


@pytest.mark.rule
def test_without_git_or_with_a_cut_history_the_check_says_so(kb, broken):
    bare = kb.base("bare", {"log.md": BASE}, git=False, rules='log = "log.md"\n')
    kb("add", bare)
    assert [(f["file"], f["rule"], f["severity"]) for f in kb.json("check", "bare")] == [("log.md", "not-checked", "note")]
    broken.put(E + "- four\n")
    cut = kb.folder / "cut"
    kb.git(kb.folder, "clone", "-q", "--depth", "1", f"file://{broken.dir}", cut)
    for rules in ('log = "log.md"\n', f'log = "log.md"\nlog_since = "{broken.bad}"\n'):
        (cut / "kb.toml").write_text(rules)
        assert [f["rule"] for f in kb.json("check", cut)] == ["not-checked"]


@pytest.mark.rule
def test_a_repository_without_a_commit(kb):
    root = kb.base("new", {})
    (root / "log.md").write_text(BASE)
    (root / "kb.toml").write_text('log = "log.md"\n')
    kb("add", root)
    assert kb.json("check") == []


@pytest.mark.rule
def test_a_log_in_a_subfolder_with_an_awkward_name(kb):
    log = "[log] \xe9.md"
    root = kb.base("r", {f"my docs/{log}": BASE, "my docs/kb.toml": f'log = "{log}"\n'})
    kb("add", root / "my docs")
    kb("check")
    (root / "my docs" / log).write_text(E)
    kb.commit(root)
    kb("check", code=1)

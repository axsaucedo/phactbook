"""The faults that a review of the built program found, each as the person or the agent meets it. The answers are in the ADRs."""
import json, os, pty, re, stat, subprocess

import pytest

from browse import ENTER, program
from refs import KB, SLOW, edit, only, put
from sea import FILES, Sea

BY_HAND = 'for f; do :; done; echo "By hand." >> "$f"'


def sh(script, cwd, env):
    """Runs what a message gives, letter for letter, as somebody who pastes it into a shell."""
    r = subprocess.run(["/bin/sh", "-e", "-c", script], cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
    assert r.returncode == 0, (script, r)


def commands(said, *starts):
    """The commands in a message. Each begins with one of these and goes to the end of its line. A quoted word is a mention and no command."""
    found = re.findall(rf"(?m)(?<![\w'\"`-])((?:{'|'.join(starts)})\b.*)$", said)
    assert found, f"the message gives no command to copy: {said}"
    return "\n".join(found)


class Fleet:
    """One repository with two registered bases, sea and thoughts, and a worktree of it on the branch agent. A third base, late, came
    to main after that, so the branch does not have it. The page sea/tides says in which checkout it lies."""

    def __init__(self, box):
        self.box, self.main, self.tree = box, box.root / "repo", box.root / "agent"
        for name, text in {"docs/sea/tides.md": "# Tides\n\nmain\n", "docs/sea/winds/trade.md": "# Trade winds\n", "docs/sea/kb.toml": "",
                           "docs/thoughts/rope.md": "# Rope\n", "docs/thoughts/kb.toml": "", "code/x.txt": "x\n"}.items():
            put(self.main / name, text)
        box.git(box.root, "init", "-q", self.main)
        box.commit(self.main, "start")
        box.add(self.main / "docs/sea")
        box.add(self.main / "docs/thoughts", "--notes")
        box.git(self.main, "worktree", "add", "-q", self.tree, "-b", "agent")
        edit(self.tree / "docs/sea/tides.md", "main", "agent, see [x](gone.md)")
        box.commit(self.tree, "by the agent")
        put(self.main / "docs/late/squid.md", "# Squid\n"), put(self.main / "docs/late/kb.toml", "")
        box.commit(self.main, "one more base")
        box.add(self.main / "docs/late")
        self.start = self.on("main")

    def on(self, branch):
        """The commits of a branch, by git."""
        return self.box.git(self.main, "rev-list", branch).split()

    def untouched(self):
        assert self.on("main") == self.start, "nothing lands on main"
        assert self.box.git(self.main, "status", "--porcelain") == "", "the files of the main checkout are as they were"


@pytest.mark.live
@pytest.mark.parametrize("stand", [".", "code", "docs", "docs/sea", "docs/sea/winds", "docs/thoughts"])
def test_in_a_worktree_a_name_means_the_folder_of_this_checkout(box, stand):
    """An agent stands anywhere in its worktree. git says on which branch each write lands."""
    fleet = Fleet(box)
    cwd = fleet.tree / stand
    # The thoughts come first: standing in docs/sea, a program that knows only the base around it is right about sea.
    writes = [box.json("note", "a thought", cwd=cwd)]
    fleet.untouched()
    assert "agent" in box.json("show", "sea/tides", cwd=cwd)["text"]
    assert box.find("agent", cwd=cwd) == box.find("agent", "--base", "sea", cwd=cwd) == ["sea/tides.md"]
    assert only(box.check(cwd=cwd), "broken-link") == only(box.check("sea", cwd=cwd), "broken-link") == {"tides.md": 1}
    writes.append(box.json("write", "sea/new", "--new", cwd=cwd, data=b"# New\n"))
    assert set(box.pages("sea", cwd=cwd)) == {"tides.md", "winds/trade.md", "new.md"} and "new.md" in box.pages(cwd=cwd)
    writes.append(box.json("write", "sea/tides", "--read", box.json("show", "sea/tides", cwd=cwd)["version"], cwd=cwd, data=b"# Tides\n\nagain\n"))
    assert [v["commit"] for v in box.json("history", "sea/tides", cwd=cwd)][0] == writes[-1]["commit"]
    writes.append(box.json("undo", "sea/tides", cwd=cwd))
    writes.append(box.json("edit", "sea/tides", cwd=cwd, env={"EDITOR": str(program(box.root / "ed", BY_HAND))}))
    fleet.untouched()
    assert fleet.on("agent")[:5] == [w["commit"] for w in reversed(writes)], "five writes, five commits on the branch of the worktree"
    assert {w["branch"] for w in writes} == {"agent"}
    assert [w["folder"] for w in writes] == [str(fleet.tree / "docs" / n) for n in ("thoughts", "sea", "sea", "sea", "sea")]
    assert (fleet.tree / "docs/sea/tides.md").read_text() == "# Tides\n\nagent, see [x](gone.md)\nBy hand.\n"
    assert box.git(fleet.tree, "status", "--porcelain") == ""
    for other in ("/", fleet.main, fleet.main / "docs/sea"):
        assert box.json("show", "sea/tides", cwd=other)["text"] == "# Tides\n\nmain\n", "for everybody else the name means what it meant"


@pytest.mark.live
def test_in_a_worktree_whose_branch_does_not_have_the_base(box):
    """Two of three bases are here. The third is still the registered folder for reading. A write there would land on another branch than the one you stand on, so it is refused."""
    fleet = Fleet(box)
    top = fleet.tree
    assert "agent" in box.json("show", "sea/tides", cwd=top)["text"]
    assert set(box.pages(cwd=top)) == {"tides.md", "winds/trade.md", "rope.md", "squid.md"}, "no base is lost, and none is an error"
    assert box.json("show", "late/squid", cwd=top)["text"] == "# Squid\n" and box.check("late", cwd=top) == []
    assert "late" in box.kb_error("write", "late/new", "--new", cwd=top, data=b"# New\n", code=3)
    fleet.untouched()
    assert box.json("write", "late/new", "--new", cwd="/", data=b"# New\n")["branch"] == "main", "from outside the worktree nothing is in the way"
    assert not (top / "docs/late").exists() and box.git(top, "status", "--porcelain") == "", "and it does not begin to be here"


@pytest.mark.live
def test_the_browser_at_the_top_of_a_worktree(box, sit):
    fleet = Fleet(box)
    before = fleet.on("agent")
    t = sit(cwd=fleet.tree, EDITOR=str(program(box.root / "ed", BY_HAND)))
    t.go("sea", "Tides")
    assert "agent, see" in t.text(), "the page of this checkout"
    t.send("e")
    t.until(lambda: fleet.on("agent") != before or fleet.on("main") != fleet.start, "a commit")
    t.quiet()
    fleet.untouched()
    assert "By hand." in t.text()
    t.press("a")
    t.type("eels")
    t.send(ENTER)
    t.until(lambda: len(fleet.on("agent")) == len(before) + 2 or fleet.on("main") != fleet.start, "the note")
    fleet.untouched()
    assert box.git(fleet.tree, "show", "HEAD~:docs/sea/tides.md").endswith("By hand.\n") and (fleet.tree / "docs/thoughts/eels.md").exists()


@pytest.mark.live
def test_two_bases_with_the_name_of_one_folder(box, sit):
    """The base you stand in is not registered, and a registered one has its name. A name never means two pages."""
    one, two, three = (box.base(f"{n}/research", {"x.md": f"# Page of {n}\n"}) for n in ("one", "two", "three"))
    box.add(one)
    ed = str(program(box.root / "ed", BY_HAND))
    before = [box.git(b, "rev-parse", "HEAD") for b in (one, two)]
    (listed,) = box.json("pages", ".", cwd=two)
    assert box.json("show", listed["page"], cwd=two)["text"] == "# Page of two\n", "the name in a list leads to the page in that list"
    assert (listed["page"], listed["base"]) == ("research-2/x.md", "research-2")
    assert box.json("show", "x", cwd=two)["page"] == "research-2/x.md"
    assert box.json("show", "research/x", cwd=two)["text"] == "# Page of one\n", "a registered name stays what it is"
    got = box.json("edit", "research-2/x", cwd=two, env={"EDITOR": ed})
    assert got["commit"] == box.git(two, "rev-parse", "HEAD").strip() and box.git(one, "rev-parse", "HEAD") == before[0]
    # The same with e in the browser, where the names stand below each other.
    t = sit(cwd=two, EDITOR=ed)
    t.go("research-2", "Page of two")
    t.send("e")
    t.until(lambda: box.git(two, "rev-list", "--count", "HEAD").strip() == "3" or box.git(one, "rev-parse", "HEAD") != before[0], "a commit")
    assert box.git(one, "rev-parse", "HEAD") == before[0] and (one / "x.md").read_text() == "# Page of one\n"
    assert box.git(two, "show", "HEAD:x.md") == "# Page of two\nBy hand.\nBy hand.\n"
    box.kb("add", three, "--name", "research-2")
    assert box.json("show", "x", cwd=two)["page"] == "research-3/x.md", "and so on"
    assert box.json("show", "research-2/x", cwd=two)["text"] == "# Page of three\n"


@pytest.mark.live
@pytest.mark.parametrize("layout", ["top", "below", "worktree"])
def test_the_way_out_of_an_edit_without_a_log_line(box, layout):
    """The message holds a git command. It commits this page and nothing of others, and then kb writes the page again."""
    page = "low tide's.md"  # A shell reads this name wrongly unless it is quoted.
    sea = Sea(box, layout, files={**FILES, page: "# Low tide\n"})
    sea.others()
    env = {"EDITOR": str(program(box.root / "ed", BY_HAND))}
    for name, log, cwd in ((page, [], sea.at), (page, ["--log", "- x"], sea.at), ("tides.md", [], sea.top)):
        start = sea.head()
        said = box.kb("edit", f"sea/{name}", *log, env=env, cwd=cwd)
        assert "not committed" in said and sea.head() == start
        way = commands(said, "git")
        if (name, log) == (page, []):
            continue  # Without the way out taken, the next edit is refused for its own reason, and names the way too.
        sh(way, cwd, box.env)
        assert sea.git("rev-parse", "HEAD~").strip() == start and sea.changed() == {name}, "one commit with this page alone"
        assert sea.held(name) == (sea.at / name).read_bytes()
        sea.intact()
        got = sea.write(name, "# Again\n", log="- Again.")
        assert got["commit"] == sea.head() and sea.held(name) == b"# Again\n"
        sea.intact()


@pytest.mark.live
def test_undo_says_what_it_did(box):
    """An added page goes, comes back and goes back in time. git says which commit was the last."""
    sea = Sea(box)

    def undo(page):
        said = " ".join(sea.kb("undo", page).split())
        assert "is committed" not in said.split("commit " + sea.head()[:7])[0], f"that is no news about the page: {said}"
        assert re.search(r"kb undo", said), f"a second undo takes this back, and it says so: {said}"
        return said

    sea.add("reefs", "# Reefs\n", "- [Reefs](reefs.md)", "- Added reefs.")
    assert re.search(r"\bis removed\b", undo("sea/reefs")) and sea.held("reefs.md") is None and not (sea.at / "reefs.md").exists()
    assert re.search(r"\bis back\b", undo("sea/reefs")) and (sea.at / "reefs.md").read_text() == "# Reefs\n"
    sea.write("sea/reefs", "# Reefs\n\nMore.\n", log="- More.")
    for text in ("# Reefs\n", "# Reefs\n\nMore.\n"):  # The second one takes the first one back.
        last = sea.head()
        said = undo("sea/reefs")
        assert (m := re.search(r"as it was before (?:commit )?([0-9a-f]{7,40})\b", said)) and last.startswith(m[1]), said
        assert (sea.at / "reefs.md").read_text() == text
    sea.git("rm", "-q", "tides.md"), sea.git("commit", "-qm", "by hand, without a word")
    assert re.search(r"\bis back\b", undo("sea/tides.md")) and (sea.at / "tides.md").read_text() == FILES["tides.md"]
    sea.intact()


@pytest.mark.rule
def test_from_nothing_to_the_first_note(box):
    """A home that holds a git identity and nothing else. The message of the first try is all that the person knows."""
    home, bin = box.root / "new home", box.root / "bin"
    put(home / ".gitconfig", "[user]\n name = Holdout\n email = holdout@example.invalid\n")
    bin.mkdir()
    (bin / "kb").symlink_to(KB)
    env = {**{k: v for k, v in box.env.items() if k != "KB_CONFIG"}, "HOME": str(home), "PATH": f"{bin}:{box.env['PATH']}"}
    first = subprocess.run(["kb", "note", "buy", "milk"], cwd=home, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
    assert first.returncode == 3 and not first.stdout, first
    way = commands(first.stderr.decode(), "mkdir", "git", "kb add")
    assert "PATH" not in way, f"a word to fill in is no command that works as it stands: {way}"
    sh(way, home, env)
    sh("kb note buy milk", home, env)
    found = subprocess.run(["kb", "find", "milk", "--json"], cwd="/", env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
    assert [p["path"] for p in json.loads(found.stdout)] == ["buy-milk.md"]


@pytest.mark.live
def test_a_write_keeps_the_mode_of_the_file(box):
    """A page and the log can be programs for git. It says so in the commit and compares the disk."""
    sea = Sea(box)
    names = {"tides.md": "100755", "log.md": "100755", "index.md": "100644", "currents.md": "100644"}
    for name in ("tides.md", "log.md"):
        (sea.at / name).chmod(0o755)
    sea.git("commit", "-qam", "modes")

    def kept():
        modes = {n: m.split()[0] for m, n in (row.split("\t") for row in sea.git("ls-tree", "HEAD").splitlines())}
        assert {n: modes[n] for n in names} == names, "in the commit"
        assert {n for n in names if stat.S_IMODE((sea.at / n).stat().st_mode) & 0o100} == {"tides.md", "log.md"}, "on disk"
        sea.intact()

    for n in range(2):
        sea.write("tides", f"# Tides {n}\n", "- [Tides](tides.md): again" if n else None, f"- Tides {n}.")
        kept()
    sea.json("undo", "tides")
    kept()
    sea.json("edit", "tides", "--log", "- By hand.", env={"EDITOR": str(program(box.root / "ed", BY_HAND))})
    kept()
    sea.write("currents", "# Currents\n", log="- Currents.")
    kept()


@pytest.mark.rule
def test_a_folder_that_became_a_link_out_of_the_base(box, sit):
    """git still lists the page below it. What lies there now is somebody else's."""
    sea = Sea(box)
    away = box.root / "away"
    put(away / "trade.md", "# Private letters\n\nNobody's business.\n")
    (sea.at / "winds/trade.md").unlink(), (sea.at / "winds").rmdir()
    (sea.at / "winds").symlink_to(away)
    box.git(sea.at, "ls-files", "--error-unmatch", "winds/trade.md")
    assert "winds/trade.md" not in box.pages("sea"), "it is no page"
    assert box.find("Private") == [] and "sea/winds/trade.md" not in box.find("trade")
    ed = program(box.root / "ed", f'echo opened > "{box.root}/opened"\n' + BY_HAND)
    version = box.git(away, "hash-object", away / "trade.md").strip()
    for call in (["show", "sea/winds/trade"], ["edit", "sea/winds/trade", "--log", "- x"], ["write", "sea/winds/trade", "--read", version, "--log", "- x"],
                 ["write", "sea/winds/trade", "--new", "--log", "- x"], ["undo", "sea/winds/trade"]):
        r = box.run(*call, env={"EDITOR": str(ed)}, data=b"# Mine now\n")
        assert r.returncode in (2, 3) and not r.stdout and r.stderr.strip(), (call, r)
    for call in (["diff", "sea/winds/trade"], ["history", "sea/winds/trade"], ["check", "sea"], ["pages"]):
        assert b"rivate" not in (r := box.run(*call)).stdout + r.stderr, call
    assert not (box.root / "opened").exists() and (away / "trade.md").read_text() == "# Private letters\n\nNobody's business.\n"
    assert sea.head() == sea.start
    t = sit()
    t.go("sea", "Tides")
    assert "rivate" not in t.raw.decode(errors="replace")
    # A base that is itself reached through a link is as good as before.
    (box.root / "short").symlink_to(sea.at)
    assert "tides.md" in box.pages(".", cwd=box.root / "short") and box.json("show", "tides", cwd=box.root / "short")["page"] == "sea/tides.md"


@pytest.mark.spec
def test_a_ticked_item_is_no_link(box, sit):
    """GitHub Flavored Markdown 0.29, 5.3: [x] at the start of an item is a checkbox, also where the page explains x further down."""
    at = box.base("sea", {"a.md": "# Anemone\n", "b.md": "# Barnacle\n", "wrong.md": "# Wrong page\n",
                          "list.md": "# List\n\n- [x] first [the one](a.md)\n- [ ] second [the other](b.md)\n\n[x]: wrong.md\n"})
    box.add(at)
    t = sit("open", "sea/list")
    for title in ("Anemone", "Barnacle"):
        t.press("n", ENTER)
        assert title in t.text() and "Wrong page" not in t.last_row(), f"the link that is chosen is the one that Enter follows:\n{t.text()}"
        t.press("\x0f")
    shown = box.json("show", "sea/list")["links"]
    assert [(link["target"], link["line"]) for link in shown] == [("a.md", 3), ("b.md", 4)]
    assert box.json("show", "sea/wrong")["backlinks"] == []


def at_terminal(box, *args):
    """Standard output is a terminal and standard error a pipe, so that each can be read alone."""
    master, slave = pty.openpty()
    p = subprocess.Popen([KB, *args], cwd=box.root, env=box.env, stdin=slave, stdout=slave, stderr=subprocess.PIPE)
    err = p.communicate(timeout=SLOW)[1]
    os.set_blocking(master, False)
    try:
        out = os.read(master, 65536)
    except BlockingIOError:
        out = b""
    os.close(slave), os.close(master)
    return p.returncode, out, err


@pytest.mark.rule
def test_small_answers(box, sit):
    """Every one is tried, so that the first that is wrong does not hide the others."""
    wrong = []

    def right(what, true):
        wrong.extend([] if true else [what])

    def silent(what, code, *args):
        r = box.run(*args)
        right(f"{what}, in a pipe", (r.returncode, r.stdout) == (code, b"") and r.stderr.strip())
        got, out, err = at_terminal(box, *args)
        right(f"{what}, at a terminal", (got, out) == (code, b"") and err.strip())

    silent("no base", 0, "bases")
    # Marks that turn the direction of writing, one in each place that is drawn: a name, a title, a line that is found.
    turn = {n: chr(n) for n in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))}
    at = box.base("sea", {"tides.md": "# Tides\n", "1:x.md": "# One\n", "turn.md": f"# Turned {turn[0x202E]}title\n\n" + "".join(f"word {c}end\n\n" for c in turn.values()),
                          f"name {turn[0x2066]}x.md": "# Name\n"})
    box.add(at)
    silent("no hit", 1, "find", "nowhere-at-all")
    right("no hit as JSON is an empty list", json.loads(box.run("find", "nowhere-at-all", "--json").stdout) == [])

    put(at / "tides.md", "# Tides\n\nmore\n"), put(at / "young.md", "# Young\n")
    box.git(at, "config", "color.diff", "always")
    for page in ("tides", "young", "turn"):  # Changed, never committed, and committed.
        for more in ([], ["--json"]):
            r = box.run("diff", f"sea/{page}", *more)
            right(f"diff of {page} {more} without colour codes", r.returncode == 0 and b"@@" in r.stdout and b"\x1b" not in r.stdout and b"u001b" not in r.stdout)

    # git reads a number and a colon at the start of a name as a place in the staging area.
    r = box.run("write", "sea/1:x", "--read", box.json("show", "sea/1:x")["version"], data=b"# Two\n")
    right(f"a page named 1:x.md can be written: {r.stderr.decode()}", r.returncode == 0 and box.git(at, "show", "HEAD:1:x.md") == "# Two\n")

    # Without colours, since a code between two letters would hide a word from the check.
    drawn = {" ".join(a): box.tty(*a, NO_COLOR="1").decode() for a in (["find", "end"], ["show", "sea/turn"], ["pages"], ["find", "turned"])}
    t = sit("open", "sea/turn")
    drawn["the browser"] = t.raw.decode(errors="replace")
    for where, text in drawn.items():
        right(f"{where} turns nothing", not any(c in text for c in turn.values()))
    right("each mark of a page is shown escaped", all(f"{n:x}" in drawn["show sea/turn"].lower() and f"{n:x}" in t.text().lower() for n in turn))
    right("and those of a title and of a name", "202e" in drawn["pages"].lower() and "2066" in drawn["pages"].lower())
    assert not wrong, "\n".join(wrong)

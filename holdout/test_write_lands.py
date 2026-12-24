"""Feature 10: a page, its index line and its log line land together, beside whatever others are doing."""
import codecs, json, os, pty, subprocess, time

import pytest

from refs import KB, SLOW, edit, only, put
from sea import FILES, LAYOUTS, REEFS, RULES, Sea, append, logged, solid, today

NEW = ("reefs", REEFS["body"], REEFS["line"], REEFS["log"])


def pair(sea, page):
    """Two agents write at the same moment, each with input of its own. page gives the arguments for one of them."""
    both = {who: subprocess.Popen([KB, *page(who), "--json"], cwd=sea.at, env=sea.box.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for who in ("crab", "eel")}
    for who, p in both.items():
        p.stdin.write(f"# By {who}\n".encode()), p.stdin.close()
    return {who: (p.stdout.read(), p.stderr.read(), p.wait(SLOW)) for who, p in both.items()}


@pytest.mark.live
def test_an_agent_reads_a_page_and_writes_it_back(box):
    sea, day = Sea(box), today()
    page = sea.json("show", "sea/tides.md")
    body = page["text"].replace("twice a day", "every twelve hours")
    line, log = "- [Tides](tides.md): twelve hours apart", "- Tides: gave the [hours](tides.md)."
    got = sea.write("sea/tides.md", body, line, log, read=page["version"], cwd="/")
    assert not got.pop("repaired")
    assert got == {"page": "sea/tides.md", "commit": sea.head(), "branch": "main", "folder": str(sea.at)}
    assert sea.git("rev-parse", "HEAD~").strip() == sea.start, "one commit on top"
    assert sea.changed() == {"tides.md", "index.md", "log.md"}
    assert sea.held("tides.md") == body.encode()
    assert sea.held("index.md").decode() == FILES["index.md"].replace("- [Tides](tides.md): how it moves", line)
    assert sea.lines("log.md") in logged(FILES["log.md"], log, since=day)
    assert sea.git("log", "-1", "--no-show-signature", "--format=%an %ae").strip() == "Holdout holdout@example.invalid"
    sea.intact()
    now = sea.json("show", "sea/tides.md")
    assert now["text"] == body and now["version"] == sea.git("rev-parse", "HEAD:./tides.md").strip()
    assert box.find("every twelve hours") == ["sea/tides.md"] and box.check() == []
    said = sea.kb("write", "tides", "--read", now["version"], "--log", "- Again.", data=b"# Tides\n\nShort.\n")
    assert all(x in said for x in (str(sea.at), "main", sea.head()[:7])), "it says where the write landed"
    assert sea.changed() == {"tides.md", "log.md"}, "without --index the index stays"


@pytest.mark.live
@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_new_page_beside_the_work_of_others(box, layout):
    """Between the read and the write somebody edits the index and the log, stages some of it, and commits nothing."""
    sea, day = Sea(box, layout), today()
    away = box.root / "away.git"
    box.git(box.root, "init", "-q", "--bare", away)
    sea.git("remote", "add", "origin", away), sea.git("push", "-q", "-u", "origin", "HEAD")
    pushed = box.git(away, "for-each-ref")
    sea.others()
    got = sea.add(*NEW)
    assert (got["page"], got["folder"], got["branch"]) == ("sea/reefs.md", str(sea.at), "agent" if layout == "worktree" else "main")
    assert sea.git("rev-parse", "HEAD~").strip() == sea.start and got["commit"] == sea.head()
    assert sea.changed() == {"reefs.md", "index.md", "log.md"}
    assert sea.held("reefs.md").decode() == REEFS["body"] == (sea.at / "reefs.md").read_text()
    assert sea.held("index.md").decode() == FILES["index.md"].replace("where it goes\n", f"where it goes\n{REEFS['line']}\n")
    assert sea.lines("log.md") in logged(FILES["log.md"], REEFS["log"], since=day)
    sea.intact()
    assert box.git(away, "for-each-ref") == pushed, "kb never pushes"
    # The others go on, and their commit holds their own work only.
    sea.git("commit", "-qm", "theirs")
    assert sorted(sea.signed("diff", "HEAD~", "HEAD")) == sorted(sea.staged)


@pytest.mark.rule
def test_where_the_index_line_goes(box):
    sea = Sea(box)
    want = solid(FILES["index.md"])

    def after(neighbour, line):
        want.insert(want.index(neighbour) + 1, line)
        assert sea.lines("index.md") == want == solid((sea.at / "index.md").read_text())

    sea.add(*NEW)
    after("- [Currents](./currents.md#deep): where it goes", REEFS["line"])
    sea.add("sea/winds/polar.md", "# Polar\n", "- [Polar winds](winds/polar.md): cold", "- Polar.")
    after("- [Trade winds](winds/trade.md): from the east", "- [Polar winds](winds/polar.md): cold")
    sea.add("sea/ice/floes.md", "# Floes\n", "- [Floes](ice/floes.md)", "- Floes.")
    after(want[-1], "- [Floes](ice/floes.md)")
    sea.write("currents", "# Currents\n", "- [Currents](currents.md): shorter now", "- Currents.")
    want[want.index("- [Currents](./currents.md#deep): where it goes")] = "- [Currents](currents.md): shorter now"
    assert sea.lines("index.md") == want, "the line that leads to the page is replaced, however its link is spelled"
    assert box.check("sea") == []
    sea.intact()


@pytest.mark.rule
def test_an_index_in_the_other_two_link_styles(box):
    for style, link in (("wiki", "[[{0}|the {0}]]"), ("no-extension", "[the {0}]({0})")):
        old = "- " + link.format("a")
        at = box.base(style, {"index.md": f"# I\n\n{old}\n\nThe end.", "a.md": "# A\n"}, f'links = "{style}"\nindex = "index.md"\ncomplete = "listed"\n')
        box.add(at)
        line = "- " + link.format("b")
        box.json("write", f"{style}/b", "--new", "--index", line, data=b"# B\n")
        assert (at / "index.md").read_text() == f"# I\n\n{old}\n{line}\n\nThe end.", "nothing else on the page moves"
        box.json("write", f"{style}/b", "--read", box.json("show", f"{style}/b")["version"], "--index", line + " again", data=b"# B2\n")
        assert (at / "index.md").read_text() == f"# I\n\n{old}\n{line} again\n\nThe end."
        assert box.check(style) == [] and box.git(at, "status", "--porcelain") == ""


@pytest.mark.rule
@pytest.mark.parametrize("old, dated", [(FILES["log.md"], True), ("# Log\n\n- One.\n- Two.\n", False), ("# Log\n\n## 2026-01-05\n\n- No line end", True), ("", False)],
                         ids=["dated", "no dates", "no line end", "empty"])
def test_where_the_log_line_goes(box, old, dated):
    sea, day = Sea(box, files={**FILES, "log.md": old}), today()
    sea.add(*NEW)
    want = logged(old, REEFS["log"], since=day) if dated else [[*solid(old), REEFS["log"]]]
    assert sea.lines("log.md") in want
    sea.write("tides", "# Tides\n", log="- Tides, later the same day.")
    assert sea.lines("log.md") in [[*w, "- Tides, later the same day."] for w in want] or today() != day, "one heading for one day"
    assert sea.held("log.md").decode().startswith(old) and sea.held("log.md").endswith(b"day.\n")
    assert only(box.check("sea"), "log-rewritten") == {}
    sea.intact()


@pytest.mark.live
def test_somebody_has_begun_the_same_day_in_the_log(box):
    """Their heading for today is not committed. HEAD needs its own, and the file on disk must not get a second one."""
    sea, day = Sea(box), today()
    append(sea.at / "log.md", f"\n## {day}\n\n- FOREIGN this morning\n")
    sea.on_disk += ["+- FOREIGN this morning"]
    sea.add(*NEW)
    if today() != day:
        pytest.skip("not run: midnight passed")
    assert sea.lines("log.md") in logged(FILES["log.md"], REEFS["log"], since=day)
    assert solid((sea.at / "log.md").read_text()) == [*solid(FILES["log.md"]), f"## {day}", "- FOREIGN this morning", REEFS["log"]]
    sea.intact()


@pytest.mark.live
def test_two_agents_at_once_on_two_pages(box):
    sea = Sea(box)
    sea.others()
    for n in range(3):
        for who, (out, err, code) in pair(sea, lambda who: ["write", f"sea/{who}{n}", "--new", f"--index=- [{who}]({who}{n}.md)", f"--log=- {who} {n}."]).items():
            assert code == 0, err
            assert sea.changed(json.loads(out)["commit"]) == {f"{who}{n}.md", "index.md", "log.md"}, "each answer names its own commit"
    for n in range(3):
        for who in ("crab", "eel"):
            assert sea.held(f"{who}{n}.md") == f"# By {who}\n".encode()
            assert sea.lines("index.md").count(f"- [{who}]({who}{n}.md)") == 1 == sea.lines("log.md").count(f"- {who} {n}.")
    assert sea.git("rev-list", "--count", f"{sea.start}..HEAD").strip() == "6"
    sea.intact()


@pytest.mark.live
def test_two_agents_at_once_on_one_page(box):
    sea = Sea(box)
    read = sea.version("tides")
    codes = {who: code for who, (_, _, code) in pair(sea, lambda who: ["write", "sea/tides", "--read", read, "--log", f"- {who} was here."]).items()}
    assert sorted(codes.values()) == [0, 3], "the second one has read an old page"
    winner = min(codes, key=codes.get)
    assert sea.held("tides.md") == f"# By {winner}\n".encode()
    assert [x for x in sea.lines("log.md") if "was here" in x] == [f"- {winner} was here."]
    assert sea.git("rev-list", "--count", f"{sea.start}..HEAD").strip() == "1"
    sea.intact()


@pytest.mark.live
def test_a_person_commits_while_an_agent_writes(box):
    """Their git and ours want the same branch and the same staging area. Nobody's commit may take the other's out."""
    sea = Sea(box)
    for n in range(3):
        p = sea.start_kb("write", f"sea/eel{n}", "--new", "--index", f"- [Eel](eel{n}.md)", "--log", f"- Eel {n}.", data=f"# Eel {n}\n")
        theirs = 0
        while p.poll() is None and theirs < 5 or not theirs:
            put(sea.top / "code.txt", f"round {n}, {theirs}\n")
            r = subprocess.run(["git", "-C", sea.top, "commit", "-qm", "a person", "code.txt"], env=box.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
            assert r.returncode == 0 or b"lock" in r.stderr, r.stderr  # git's own word when another program is at it.
            theirs += r.returncode == 0
            time.sleep(0.7)  # A busy person, and no flood of commits, which would set off git's own housekeeping.
        assert p.wait(SLOW) in (0, 3), (box.root / "out").read_text()
        if p.returncode:  # A branch that moves all the time may be a reason to refuse, but then nothing of the write is there.
            assert sea.held(f"eel{n}.md") is None
            sea.add(f"sea/eel{n}", f"# Eel {n}\n", f"- [Eel](eel{n}.md)", f"- Eel {n}.")
    if sea.git("status", "--porcelain"):
        sea.git("commit", "-qm", "a person", "code.txt")
    for commit in sea.git("rev-list", f"{sea.start}..HEAD").split():
        assert sea.changed(commit) in ({"code.txt"}, *({f"eel{n}.md", "index.md", "log.md"} for n in range(3))), "each commit holds its own"
    assert [x for x in sea.lines("log.md") if "Eel" in x] == [f"- Eel {n}." for n in range(3)]
    assert all(sea.held(f"eel{n}.md") for n in range(3))
    sea.intact()


@pytest.mark.live
def test_a_page_that_a_person_changed_since_it_was_read(box):
    sea = Sea(box)
    page = sea.json("show", "tides")
    edit(sea.at / "tides.md", "twice", "at least twice")
    call = ["write", "tides", "--read", page["version"], "--log", "- Tides."]
    assert "tides.md" in sea.refused(*call, data=b"# Mine\n"), "not committed yet"
    sea.git("commit", "-qam", "by hand")
    sea.refused(*call, data=b"# Mine\n")
    text = sea.json("show", "tides")["text"]
    assert "at least twice" in text
    sea.write("tides", text + "\nAnd mine.\n", log="- Tides.")
    assert sea.held("tides.md").decode() == text + "\nAnd mine.\n"
    sea.intact()


@pytest.mark.live
def test_a_page_with_text_that_nobody_committed(box):
    """An agent reads the page as it is on disk, with a person's unfinished words in it. Writing it back would commit them."""
    sea = Sea(box)
    edit(sea.at / "tides.md", "twice", "FOREIGN twice")
    put(sea.at / "loose.md", "# FOREIGN\n")
    for _ in range(2):
        for page in ("tides", "loose"):
            now = sea.json("show", page)
            sea.refused("write", page, "--read", now["version"], "--log", "- x", "--index", f"- [x]({page}.md)", data=(now["text"] + "mine\n").encode())
        sea.refused("write", "loose", "--new", "--log", "- x", "--index", "- [x](loose.md)", data=b"# Mine\n")
        sea.git("add", "-A")  # The same again when it is staged.
    edit(sea.at / "tides.md", "FOREIGN twice", "twice")  # Staged, and taken back on disk only.
    sea.refused("write", "tides", "--read", sea.version("tides"), "--log", "- x", data=b"# Mine\n")


@pytest.mark.live
def test_an_index_line_that_somebody_is_changing(box):
    sea = Sea(box)
    edit(sea.at / "index.md", "how it moves", "FOREIGN moves")
    said = sea.refused("write", "tides", "--read", sea.version("tides"), "--index", "- [Tides](tides.md) mine", "--log", "- x", data=b"# Mine\n")
    assert "index.md" in said
    sea.write("currents", "# Currents\n", "- [Currents](currents.md) mine", "- Currents.")
    sea.on_disk += ["-- [Tides](tides.md): how it moves", "+- [Tides](tides.md): FOREIGN moves"]
    sea.intact()


@pytest.mark.live
def test_a_page_deleted_by_hand(box):
    sea = Sea(box)
    read = sea.version("currents")
    (sea.at / "currents.md").unlink()
    assert "currents.md" not in box.pages("sea")
    for how in (["--read", read], ["--new"]):
        sea.refused("write", "sea/currents.md", *how, "--index", "- [c](currents.md)", "--log", "- x", data=b"# Mine\n")
    sea.add(*NEW)
    sea.on_disk = ["-# Currents", "-## Deep", "-They go round."]
    sea.intact()
    sea.git("commit", "-qam", "gone")
    sea.refused("write", "sea/currents.md", "--read", read, "--log", "- x", data=b"# Mine\n")
    sea.add("sea/currents.md", "# Currents again\n", "- [Currents](currents.md): back", "- Currents came back.")
    assert [x for x in sea.lines("index.md") if "currents.md" in x] == ["- [Currents](currents.md): back"], "the old line is still the page's line"
    sea.on_disk = []
    sea.intact()


@pytest.mark.live
def test_the_bytes_of_a_page_are_kept(box):
    sea = Sea(box)
    for n, body in enumerate((b"# A\r\n\r\nWindows, no line end", codecs.BOM_UTF8 + "# Ü \N{WATER WAVE}\n\n\n".encode(), b"\n", b"---\ntitle: x\n---\n\ttab \x1b[31m \0 end\n")):
        sea.add(f"odd{n}", body, f"- [Odd](odd{n}.md)", f"- Odd {n}.")
        assert sea.held(f"odd{n}.md") == body == (sea.at / f"odd{n}.md").read_bytes()
        assert sea.json("show", f"odd{n}")["text"].encode() == body
    sea.intact()


@pytest.mark.live
def test_a_repository_that_changes_line_ends(box):
    """git keeps LF and the files on disk have CR LF. The version is that of the bytes on disk, and git must see no change afterwards."""
    sea = Sea(box, files={**{n: t.replace("\n", "\r\n") for n, t in FILES.items()}, ".gitattributes": "*.md text eol=crlf\n"})
    assert b"\r" not in sea.held("tides.md") and sea.git("status", "--porcelain") == ""
    page = sea.json("show", "tides")
    body = page["text"].replace("twice", "two times")
    assert "\r\n" in body
    sea.write("tides", body, "- [Tides](tides.md) new", "- Tides.", read=page["version"])
    assert sea.held("tides.md") == body.replace("\r", "").encode()
    for name in ("tides.md", "index.md", "log.md"):
        disk = (sea.at / name).read_bytes()
        assert disk.count(b"\n") == disk.count(b"\r\n") and b"\r" not in sea.held(name), name
    sea.intact()


@pytest.mark.live
def test_a_repository_without_a_commit(box):
    sea = Sea(box, "young")
    put(sea.at / "FOREIGN page.md", "# FOREIGN\n")
    sea.loose |= {"FOREIGN page.md"}
    got = sea.write("reefs", REEFS["body"], new=True)
    assert got["commit"] == sea.head() and got["branch"] == "main"
    assert sea.git("rev-list", "--count", "HEAD").strip() == "1" and sea.changed() == {"reefs.md"}
    sea.intact()
    sea.write("reefs", "# Reefs\n")
    assert sea.git("rev-list", "--count", "HEAD").strip() == "2"
    # With an index that was never committed there is no text in HEAD to add a line to.
    lake = box.base("lake", FILES, RULES, git=False)
    box.git(lake, "init", "-q"), box.add(lake)
    said = box.kb_error("write", "lake/reefs", "--new", "--index", REEFS["line"], "--log", REEFS["log"], code=3, data=b"# Reefs\n")
    assert "index.md" in said and not (lake / "reefs.md").exists()
    assert (lake / "index.md").read_text() == FILES["index.md"] and (lake / "log.md").read_text() == FILES["log.md"]


@pytest.mark.live
@pytest.mark.parametrize("state", ["detached", "merge", "rebase"])
def test_a_repository_in_the_middle_of_something(box, state):
    sea = Sea(box)
    if state == "detached":
        sea.git("checkout", "-q", "--detach")
    else:
        sea.git("switch", "-qc", "side"), edit(sea.at / "tides.md", "twice", "2 times"), sea.git("commit", "-qam", "side")
        sea.git("switch", "-q", "main"), edit(sea.at / "tides.md", "twice", "two times"), sea.git("commit", "-qam", "main")
        sea.git(state, "side", ok=False)
        assert "UU tides.md" in sea.git("status", "--porcelain")
    said = sea.refused("write", "reefs", "--new", "--index", REEFS["line"], "--log", REEFS["log"], data=b"# Reefs\n")
    assert state in said.lower(), "it says what is in the way"
    sea.git(*{"detached": ["switch", "-q", "main"], "merge": ["merge", "--abort"], "rebase": ["rebase", "--abort"]}[state])
    sea.add(*NEW)
    assert sea.held("reefs.md").decode() == REEFS["body"]
    sea.intact()


@pytest.mark.live
@pytest.mark.parametrize("layout", ["top", "worktree"])
def test_the_hooks_of_the_repository(box, layout):
    sea = Sea(box, layout)
    sea.others()
    for name in ("pre-commit", "commit-msg"):
        hook = sea.hook(name, "echo words of the hook; exit 1\n")
        assert "words of the hook" in sea.refused("write", "reefs", "--new", "--index", REEFS["line"], "--log", REEFS["log"], data=b"# Reefs\n")
        hook.unlink()
    # The last word is git's: a hook that stops the branch itself, when all else is ready.
    hook = sea.hook("reference-transaction", '[ "$1" = prepared ] && grep -q refs/heads/ && exit 1; exit 0\n')
    sea.refused("write", "reefs", "--new", "--index", REEFS["line"], "--log", REEFS["log"], data=b"# Reefs\n")
    hook.unlink()
    # A hook that agrees sees what is to be committed, and what it prints does not end up in our answer.
    names, message = box.root / "names", box.root / "message"
    sea.hook("pre-commit", f'echo noise; git diff --cached --name-only --no-color > "{names}"\n')
    sea.hook("commit-msg", f'echo noise; cat "$1" > "{message}"\n')
    sea.add(*NEW)
    assert sorted(n.rsplit("/", 1)[-1] for n in names.read_text().splitlines()) == ["index.md", "log.md", "reefs.md"]
    assert "reefs.md" in message.read_text() and sea.git("log", "-1", "--no-show-signature", "--format=%B").strip() == message.read_text().strip()
    sea.intact()


@pytest.mark.live
def test_the_branch_moves_while_a_slow_hook_runs(box):
    """Somebody else's commit lands after kb has read HEAD, and touches no file that would warn it."""
    sea, once = Sea(box), box.root / "once"
    sea.hook("pre-commit", f'[ -e "{once}" ] && exit 0\necho > "{once}"\ngit update-ref refs/heads/main $(git commit-tree -p HEAD -m theirs "HEAD^{{tree}}")\n')
    sea.add(*NEW)
    assert sea.git("log", "--no-show-signature", "--format=%s", f"{sea.start}..HEAD").splitlines()[1:] == ["theirs"], "ours goes on top of theirs"
    assert sea.held("reefs.md").decode() == REEFS["body"] and sea.changed() == {"reefs.md", "index.md", "log.md"}
    sea.intact()


@pytest.mark.rule
def test_a_base_that_is_not_ours(box):
    theirs, plain = box.base("theirs", FILES, None), box.base("plain", {"a.md": "# A\n"}, git=False)
    box.add(theirs, "--accept"), box.add(plain)

    def files():
        return {p: p.read_bytes() for at in (theirs, plain) for p in at.rglob("*") if p.is_file()}

    before = files()
    read = box.json("show", "theirs/tides.md")["version"]
    for args in (["write", "theirs/tides", "--read", read, "--log", "- x"], ["write", "theirs/reefs", "--new", "--index", REEFS["line"], "--log", "- x"], ["undo", "theirs/tides"]):
        for cwd in ("/", theirs):
            assert "theirs" in box.kb_error(*args, code=3, cwd=cwd, data=b"# Mine\n")
            assert files() == before, args
    assert "git init" in box.kb_error("write", "plain/b", "--new", code=3, data=b"# B\n"), "without git nothing can land"
    assert files() == before


@pytest.mark.rule
def test_the_forms_of_the_options(box):
    sea = Sea(box)
    read = sea.version("tides")
    out = sea.kb("-j", "write", f"--read={read}", "--log=- a=b --new", "tides.md", "--index=- [Tides](tides.md) = --json", data=b"# One\n")
    assert json.loads(out)["page"] == "sea/tides.md"
    assert "- a=b --new" in sea.lines("log.md") and "- [Tides](tides.md) = --json" in sea.lines("index.md")
    out = sea.kb("write", "--log", "- two", "-j", "--read", sea.version("tides"), "--", "tides", data=b"# Two\n")
    assert json.loads(out)["commit"] == sea.head()
    read = sea.version("tides")
    for wrong in ([], ["tides"], ["tides", "--log", "- x"], ["tides", "--read", read, "--new", "--log", "- x"], ["tides", "--log", "- x", "--read"], ["tides", "--raed", read, "--log", "- x"],
                  ["tides", "winds/trade", "--read", read, "--log", "- x"], ["tides", "--read", read, "--log", "- x\n- y"], ["tides", "--read", read, "--log", ""],
                  ["tides", "--read", read, "--log", "- x", "--index", "- [Tides](tides.md)\n- y"], ["nowhere", "--read", read, "--log", "- x"]):
        sea.refused("write", *wrong, code=2, data=b"# Three\n")


@pytest.mark.rule
def test_input_that_is_no_page(box):
    sea = Sea(box)
    call = ["write", "tides", "--read", sea.version("tides"), "--log", "- x"]
    for data in (None, b"", b"caf\xe9\n", "# Tides\n".encode("utf-16")):
        sea.refused(*call, code=2, data=data)
    # A person who forgets the input must not sit before a program that waits.
    master, slave = pty.openpty()
    before = sea.snap()
    r = subprocess.run([KB, *call], cwd=sea.at, env=box.env, stdin=slave, capture_output=True, timeout=SLOW)
    os.close(slave), os.close(master)
    assert r.returncode == 2 and r.stderr.strip() and sea.snap() == before


@pytest.mark.rule
def test_new_means_new(box):
    sea = Sea(box, files={**FILES, ".gitignore": "drafts/\n"})
    for page, code in (("tides", 3), ("sea/winds/trade.md", 3), ("sea/Tides.md", 3), ("sea/WINDS/trade", 3), ("sea/drafts/a.md", 3), ("sea/.hidden.md", 2), ("sea/.git/a.md", 2), ("sea/../out.md", 2), ("", 2)):
        name = page.removeprefix("sea/").removesuffix(".md")
        sea.refused("write", page, "--new", "--index", f"- [x]({name}.md)", "--log", "- x", code=code, data=b"# Mine\n")
    sea.refused("write", "nowhere/a.md", "--new", "--index", "- [x](a.md)", "--log", "- x", code=2, cwd="/", data=b"# Mine\n")
    old = sea.version("tides")
    sea.write("tides", "# Tides\n", log="- Shorter.")
    for read in (old, "0" * 40, sea.version("tides")[:7], "x"):
        sea.refused("write", "tides", "--read", read, "--log", "- x", data=b"# Mine\n")
    # Where you stand counts for a new page too.
    got = sea.add("polar", "# Polar\n", "- [Polar](winds/polar.md)", "- Polar.", cwd=sea.at / "winds")
    assert got["page"] == "sea/winds/polar.md" and (sea.at / "winds/polar.md").is_file()


@pytest.mark.rule
def test_a_write_without_its_lines_is_refused(box):
    sea = Sea(box)
    read = sea.version("tides")
    assert "--index" in sea.refused("write", "reefs", "--new", "--log", "- x", data=b"# Reefs\n")
    assert "--log" in sea.refused("write", "reefs", "--new", "--index", REEFS["line"], data=b"# Reefs\n")
    assert "--log" in sea.refused("write", "tides", "--read", read, data=b"# Tides\n")
    for line in ("- Reefs, without a link", "- [Reefs](tides.md)", "- [Reefs](reefs.markdown)", "- ~[Reefs](reefs.md)~".replace("~", chr(96))):
        sea.refused("write", "reefs", "--new", "--index", line, "--log", "- x", data=b"# Reefs\n")
    loose = box.base("loose", {"a.md": "# A\n"})
    box.add(loose)
    for extra in (["--index", "- [b](b.md)"], ["--log", "- x"]):
        box.kb("write", "loose/b", "--new", *extra, code=3, data=b"# B\n")
        assert not (loose / "b.md").exists(), "a line that has no place is not dropped in silence"
    box.kb("write", "loose/b", "--new", data=b"# B\n")
    assert box.git(loose, "status", "--porcelain") == ""
    edit(sea.at / "kb.toml", 'complete = "listed"\n', ""), sea.git("commit", "-qam", "rules")
    sea.write("reefs", "# Reefs\n", log="- Reefs.", new=True)
    assert sea.changed() == {"reefs.md", "log.md"}, "without the rule the index line is a choice"


@pytest.mark.live
def test_writing_the_same_page_again_makes_no_empty_commit(box):
    loose = box.base("loose", {"a.md": "# A\n"})
    box.add(loose)
    head = box.git(loose, "rev-parse", "HEAD")
    got = box.json("write", "loose/a", "--read", box.json("show", "loose/a")["version"], data=b"# A\n")
    assert got["commit"] is None and box.git(loose, "rev-parse", "HEAD") == head

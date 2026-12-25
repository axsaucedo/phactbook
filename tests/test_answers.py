"""What kb says when a person has to go on from there: the commands in its messages are run as they stand. ADR-002 and ADR-003."""
import json
import os
import re
import subprocess

import pytest
from conftest import KB, put
from test_look import cells, screen
from test_note_edit import w


@pytest.mark.live  # git runs the command and says what it did
@pytest.mark.parametrize("at", [".", "it's here", "it's here/my sub"])
@pytest.mark.parametrize("page, why", [("my sub/Ana's [a] page.md", "log"), ("my sub/Ana's [a] page.md", "before"), ("my sub/new one.md", "before")])
def test_the_command_that_commits_an_edit_that_stayed(kb, w, at, page, why):
    root = kb.base("it's here", {"my sub/Ana's [a] page.md": "one\n", "my sub/Ana's a page.md": "x\n", "log.md": "- start\n", "o.md": "o\n"}, rules='log = "log.md"\n')
    kb("add", root, "--name", "b")
    for other in ("o.md", "my sub/Ana's a page.md"):
        put(root / other, "FOREIGN\n")
    put(root / "staged.md", "FOREIGN\n")
    kb.git(root, "add", "staged.md")
    if why == "before":
        put(root / page, "one\nbefore\n")
    r = kb("edit", f"b/{page}", *(["--log", "- x"] if why == "before" else []), at=kb.folder / at)
    lines = r.out.splitlines()
    [command] = [line for line in lines if line.startswith("git ")]
    assert "not committed" in lines[1] and lines.index(command) == 2, r.out
    before = kb.git(root, "status", "--porcelain", "-z")
    subprocess.run(["sh", "-c", command], cwd=kb.folder / at, env=kb.env, check=True, capture_output=True)
    assert kb.git(root, "show", "--name-only", "--format=", "-z", "HEAD") == page + "\0"
    assert sorted(kb.git(root, "status", "--porcelain", "-z").split("\0")) == sorted(row for row in before.split("\0") if page not in row)
    version = kb.json("show", f"b/{page}")["version"]
    done = subprocess.run([KB, "write", f"b/{page}", "--read", version, "--log", "- y"], input=b"new\n", env=kb.env, capture_output=True)
    assert done.returncode == 0, done.stderr


@pytest.mark.rule
def test_the_command_goes_to_standard_error_beside_json_and_stays_whole_on_a_terminal(kb, w):
    [command] = [line.strip() for line in kb("edit", "w/a", "--json").err.splitlines() if "git " in line]
    assert command.startswith("git -C ") and command.endswith(" -- a.md")
    rows = ["".join(c[0] for c in cells(line)[0]).rstrip() for line in screen(kb, "edit", "w/a", cols=60)]
    assert command in rows


def commands(text):
    """The lines of an answer that a person would copy."""
    return [line.strip() for line in text.splitlines() if re.match(r" *(git|kb) ", line)]


def run(kb, command, at=None, **env):
    """In a shell that finds kb under its name, as a person's would."""
    tools = kb.folder / "tools"
    if not tools.exists():
        tools.mkdir()
        (tools / "kb").symlink_to(KB)
    env = {**kb.env, "PATH": f"{tools}:{kb.env['PATH']}", **env}
    r = subprocess.run(["sh", "-c", command], cwd=at or kb.folder, env={k: v for k, v in env.items() if v is not None}, capture_output=True, text=True)
    assert r.returncode == 0, (command, r.stderr)
    return r.stdout


@pytest.mark.live
def test_undo_says_what_became_of_the_page_and_how_to_take_that_back(kb, w):
    page, head = "b/Ana's page.md", lambda: kb.git(w, "log", "-1", "--format=%h", "--abbrev=12").strip()
    kb("add", root := kb.base("b", {"Ana's page.md": "one\n"}, rules=""))
    first = kb.git(root, "rev-parse", "HEAD")[:12]
    out = kb("undo", page).out
    assert out.startswith(f"{page}  is removed\n") and not (root / "Ana's page.md").exists()
    [again] = commands(out)
    gone = kb.git(root, "rev-parse", "HEAD")[:12]
    out = run(kb, again)
    assert out.startswith(f"{page}  is back\n") and (root / "Ana's page.md").read_text() == "one\n" and commands(out) == [again]
    version = kb.json("show", page)["version"]
    subprocess.run([KB, "write", page, "--read", version], input=b"two\n", env=kb.env, check=True, capture_output=True)
    second = kb.git(root, "rev-parse", "HEAD")[:12]
    out = kb("undo", page).out
    assert out.startswith(f"{page}  is as it was before {second}\n") and (root / "Ana's page.md").read_text() == "one\n"
    run(kb, again)
    assert (root / "Ana's page.md").read_text() == "two\n" and first != gone
    assert set(kb.json("undo", page)) == {"page", "commit", "branch", "folder", "repaired"}


@pytest.mark.live
@pytest.mark.parametrize("there", [False, True])
def test_from_an_empty_home_to_the_first_note(kb, there):
    home = kb.folder / "my home"
    home.mkdir()
    if there:
        put(home / "notes/mine.txt", "something else\n")
    bare = {"HOME": str(home), "KB_CONFIG": None}
    r = subprocess.run([KB, "note", "Buy milk"], cwd=home, env={k: v for k, v in {**kb.env, **bare}.items() if v is not None}, capture_output=True, text=True)
    assert r.returncode == 3 and r.stdout == "" and commands(r.stderr)
    for command in commands(r.stderr):
        run(kb, command, at=home, **bare)
    said = json.loads(run(kb, "kb note Buy milk --json", at=home, **bare))
    assert said["commit"] and "Buy milk" in (home / said["folder"] / said["page"].split("/")[1]).read_text()
    assert sorted(os.listdir(home / "notes")) == ["mine.txt"] if there else True


@pytest.mark.live
def test_diff_has_no_colours_from_the_settings_of_git(kb, w):
    for name in ("color.diff", "color.ui"):
        kb.git(w, "config", name, "always")
    assert "\x1b" not in kb("diff", "w/a").out
    put(w / "a.md", "two\n")
    put(w / "new.md", "new\n")
    for page in ("a", "new"):
        assert "\x1b" not in kb("diff", f"w/{page}").out and "\x1b" not in kb.json("diff", f"w/{page}")["diff"]


@pytest.mark.rule
def test_an_empty_answer_says_so_on_standard_error(kb):
    r = kb("bases")
    assert r.out == "" and "no base" in r.err and kb("bases", "--json").out == "[]\n"
    kb("add", kb.base("b", {"a.md": "moon\n"}, rules=""))
    r = kb("find", "sun", code=1)
    assert r.out == "" and "sun" in r.err and kb("find", "sun", "--json", code=1).out == "[]\n"
    assert kb("find", "moon").err == "" == kb("bases").err


@pytest.mark.rule
@pytest.mark.parametrize("call", [["bases"], ["find", "sun"]])
def test_an_empty_answer_at_a_terminal_leaves_standard_output_empty(kb, call):
    main, side = os.openpty()
    r = subprocess.run([KB, *call], stdin=side, stdout=side, stderr=subprocess.PIPE, env=kb.env)
    os.set_blocking(main, False)
    with pytest.raises(BlockingIOError):
        os.read(main, 1)
    os.close(main), os.close(side)
    assert b"no " in r.stderr


COMMANDS = "add|remove|bases|pages|show|find|links|check|write|edit|undo|note|history|diff|open|import|export|skill"


@pytest.mark.rule
def test_a_command_in_a_message_stands_alone_or_in_quotes(kb):
    """Else a person copies the wrong words. A line of a message may be a command as a whole."""
    kb("add", kb.base("read", {"a.md": "x\n"}), "--accept")
    own = kb.base("own", {"a.md": "x\n", "log.md": "- x\n"}, rules='log = "log.md"\n')
    calls = [["note", "x"], ["show", "nowhere/a.md"], ["pages", "nowhere"], ["write", "own/a.md"], ["write", "own/a.md", "--read", "x"], 
             ["import", "x", "own"], ["undo", "read/a.md"], [], ["note", "x"]]
    said = kb("bases").err + kb("add", own).err
    for call in calls:
        said += kb(*call, code=None).err
        kb("add", own, "--notes", code=None) if call == [] else None
    named = re.findall(rf"^(.*?)\bkb ({COMMANDS})\b", said, re.M)
    assert len(named) >= 6
    assert [m for m in named if m[0].strip() and not m[0].endswith("'")] == [], said


MARKS = [chr(n) for n in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))]


@pytest.mark.rule
def test_marks_that_turn_the_writing_are_shown_as_their_code(kb):
    odd = "".join(f"{m}{n}" for n, m in enumerate(MARKS))
    shown = "".join(f"\\u{{{ord(m):x}}}{n}" for n, m in enumerate(MARKS))
    kb("add", root := kb.base("b", {"a.md": f"# T{odd}\n\nmoon {odd}\n[x](gone{odd}.md)\n"}, rules=""))
    for call in (["pages"], ["find", "moon"], ["check"]):
        out = kb(*call, code=None).out
        assert shown in out and not set(MARKS) & set(out), call
    for call in (["show", "b/a"], ["diff", "b/a"]):
        out = "\n".join(screen(kb, *call, env={"NO_COLOR": "1"}))  # else each letter may have a colour of its own
        assert shown in out and not set(MARKS) & set(out), call
    assert kb("show", "b/a").out.endswith(f"[x](gone{odd}.md)\n") or odd in kb("show", "b/a").out  # a pipe gets the exact text
    assert odd in kb.json("show", "b/a")["text"]

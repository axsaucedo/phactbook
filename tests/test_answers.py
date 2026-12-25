"""What kb says when a person has to go on from there: the commands in its messages are run as they stand. ADR-002 and ADR-003."""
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

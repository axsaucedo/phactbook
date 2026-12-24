"""Feature 10 for a person: the page in an editor, then a commit. The editors here are small scripts."""
import pytest

from refs import KB
from sea import FILES, Sea, logged, today


def editor(box, script, name="my editor"):
    """An editor that notes which file it was given, and then does what script says with it as $file."""
    at = box.root / name
    at.write_text(f'#!/bin/sh\nfor file; do :; done\necho "$file" >> "{box.root}/opened"\n{script}\n')
    at.chmod(0o755)
    return f"'{at}'"


def opened(box):
    at = box.root / "opened"
    names = at.read_text().splitlines() if at.exists() else []
    at.unlink(missing_ok=True)
    return names


ADD = 'printf "By hand.\\n" >> "$file"'
HAND = FILES["tides.md"] + "By hand.\n"


@pytest.mark.live
def test_a_person_edits_a_page_and_it_is_committed(box):
    sea, day = Sea(box), today()
    sea.others()
    mine, never = editor(box, ADD), editor(box, "exit 9", "never")
    for env, page, cwd in (({"EDITOR": mine}, "sea/tides.md", "/"), ({"VISUAL": mine + " --wait", "EDITOR": never}, "tides", sea.at), ({"VISUAL": "", "EDITOR": mine}, "tides", sea.at)):
        before, text = sea.head(), sea.held("tides.md").decode()
        got = sea.json("edit", page, "--log", "- Tides, by hand.", env=env, cwd=cwd)
        assert opened(box) == [str(sea.at / "tides.md")], "the real file"
        assert got["page"] == "sea/tides.md" and got["commit"] == sea.head() and sea.git("rev-parse", "HEAD~").strip() == before
        assert sea.held("tides.md").decode() == text + "By hand.\n" and sea.changed() == {"tides.md", "log.md"}
        sea.intact()
    assert sea.lines("log.md") in logged(FILES["log.md"], *["- Tides, by hand."] * 3, since=day)


@pytest.mark.live
def test_an_editor_that_changes_nothing_or_fails(box):
    sea = Sea(box)
    before = sea.snap()
    for script in ("exit 0", 'touch "$file"', 'cp "$file" "$file.new"; mv "$file.new" "$file"'):
        assert sea.json("edit", "tides", "--log", "- x", env={"EDITOR": editor(box, script)})["commit"] is None
        assert sea.snap() == before, script
    sea.refused("edit", "tides", "--log", "- x", code=2, env={"EDITOR": editor(box, "exit 1")})
    sea.refused("edit", "tides", "--log", "- x", code=2, env={"EDITOR": f"'{box.root}/no such editor'"})
    opened(box)
    sea.refused("edit", "nowhere", "--log", "- x", code=2, env={"EDITOR": editor(box, ADD)})
    assert opened(box) == []
    # The editor saves and then fails. The words are kept and not committed.
    said = box.kb_error("edit", "tides", "--log", "- x", code=2, cwd=sea.at, env={"EDITOR": editor(box, ADD + "\nexit 1")})
    assert "tides.md" in said and sea.head() == sea.start and (sea.at / "tides.md").read_text() == HAND
    assert sea.git("status", "--porcelain") == " M tides.md\n"


@pytest.mark.live
def test_an_edit_that_stays_uncommitted(box):
    sea = Sea(box)
    env = {"EDITOR": editor(box, ADD)}
    said = sea.kb("edit", "tides", env=env)
    assert "--log" in said and "not committed" in said, "without its log line it stays on disk, and kb says so"
    assert sea.head() == sea.start and (sea.at / "tides.md").read_text() == HAND
    # Now the page has uncommitted text, and whose it is nobody can say.
    assert sea.json("edit", "tides", "--log", "- x", env=env)["commit"] is None and sea.head() == sea.start
    assert (sea.at / "tides.md").read_text() == HAND + "By hand.\n" and sea.git("status", "--porcelain") == " M tides.md\n"
    loose = box.base("loose", {"a.md": "# A\n"})
    box.add(loose)
    box.kb("edit", "loose/a", env=env)
    assert box.git(loose, "show", "HEAD:a.md") == "# A\nBy hand.\n", "a base without a log needs no log line"


@pytest.mark.rule
def test_editing_in_a_base_that_is_not_ours(box):
    theirs = box.base("theirs", FILES, None)
    box.add(theirs, "--accept")
    head = box.git(theirs, "rev-parse", "HEAD")
    box.kb("edit", "theirs/tides", "--log", "- x", env={"EDITOR": editor(box, ADD)})
    assert opened(box) == [str(theirs / "tides.md")]
    assert box.git(theirs, "rev-parse", "HEAD") == head and box.git(theirs, "status", "--porcelain") == " M tides.md\n"


@pytest.mark.live
def test_agents_write_while_the_editor_is_open(box):
    """A person has a page open for an hour. Nobody waits for them, and their save does not take an agent's work out again."""
    sea = Sea(box)

    def agent(page):
        return f'printf "# By an agent\\n" | "{KB}" write sea/{page} --read {sea.version(page)} --log "- Agent, {page}." || exit 7'

    got = sea.kb("edit", "tides", "--log", "- By hand.", env={"EDITOR": editor(box, agent("currents") + " >&2\n" + ADD)})
    assert sea.head()[:7] in got and sea.held("currents.md") == b"# By an agent\n" and sea.held("tides.md").decode() == HAND
    assert sea.lines("log.md")[-2:] == ["- Agent, currents.", "- By hand."]
    sea.intact()
    # The same page this time. The editor still holds the old text and saves it.
    old = 'cp "$file" "$file.old"\n' + agent("tides") + '\nmv "$file.old" "$file"\n' + ADD
    assert "not committed" in sea.kb("edit", "tides", "--log", "- By hand again.", env={"EDITOR": editor(box, old)})
    assert sea.held("tides.md") == b"# By an agent\n" and "- By hand again." not in sea.lines("log.md")
    assert (sea.at / "tides.md").read_text() == HAND + "By hand.\n", "both texts are there, and a person decides"

"""The proposal of rules, and what --accept and --own do with it."""
import resource
import subprocess

import pytest
from conftest import KB

pytestmark = pytest.mark.rule  # spike 04 and ADR-001

names = ["tides", "winds", "currents", "charts", "knots"]
before = lambda i: names[i - 1]
BASES = {  # the four made-up bases of spike 04, and the rules that were written by hand for them
    "wiki": ({
        "index.md": "# Sea\n\nConfidence: every claim is **verified** or a **guess**.\n\n" + "".join(f"- [[{n}]]\n" for n in names),
        "log.md": "# Log\n\n## 2026-01-02\n\n- Began.\n\n## 2026-01-05\n\n- Added [[knots]].\n",
        **{f"notes/{n}.md": f"# {n}\n\nThere are {i} kinds. **{'verified' if i % 2 else 'guess'}**\n\nSee [[{before(i)}]].\n" for i, n in enumerate(names)},
    }, {"links": "wiki", "index": "index.md", "complete": "reached", "log": "log.md", "grades": ["verified", "guess"]}),
    "noext": ({
        "README.md": "# Sea\n\n" + "".join(f"- [{n}](docs/{n})\n" for n in names),
        **{f"docs/{n}.md": f"# {n}\n\nSee [the one before]({before(i)}).\n" for i, n in enumerate(names)},
    }, {"links": "no-extension", "index": "README.md", "complete": "reached"}),
    "notes": ({f"{n}.md": f"# {n}\n\nBuy rope, {i} metres.\n" for i, n in enumerate(names)}, {"links": "markdown"}),
    "decoy": ({
        "README.md": "# About this repository\n\nStart at [the index](index.md).\n",
        "index.md": "# Index\n\n" + "".join(f"- [{n}](pages/{n}.md)\n" for n in names),
        "journal.md": "# Journal\n\n## 2026-02-01\n\nBegan.\n\n## 2026-02-03\n\nMore.\n",
        "CHANGELOG.md": "# Changelog\n\n## 1.1.0 - 2026-02-03\n\n- More.\n\n## 1.0.0 - 2026-02-01\n\n- First.\n",
        **{f"pages/{n}.md": f"# {n}\n\n**note** wear a hat. **warning** it is wet. See [the one before]({before(i)}.md).\n" for i, n in enumerate(names)},
    }, {"links": "markdown", "index": "index.md", "complete": "reached", "log": "journal.md"}),
    "empty": ({}, {"links": "markdown"}),
}


@pytest.mark.parametrize("name", BASES)
def test_a_proposal_changes_nothing_until_it_is_accepted(kb, name):
    files, rules = BASES[name]
    root = kb.base(name, files)
    said = kb.json("add", root)
    assert said["rules"] == rules and said["accepted"] is False and said["counts"]["pages"] == len(files)
    assert "--accept" in kb("add", root).out and kb.json("bases") == []
    assert kb.json("add", root, "--accept")["accepted"] is True
    assert kb.json("bases") == [{"name": name, "path": str(root), "own": False, "notes": False, "rules": rules}]
    assert not (root / "kb.toml").exists() and kb.git(root, "status", "--porcelain") == ""
    kb("check", name)
    config = kb.config.read_bytes()
    assert kb.json("add", root)["accepted"] is True and kb.config.read_bytes() == config


def test_a_second_base_leaves_what_is_written_in_the_config(kb):
    kb("add", kb.base("one", {"a.md": "# a\n"}), "--accept")
    mine = "# my bases\n" + kb.config.read_text() + "# the next one is for work\n"
    kb.config.write_text(mine)
    kb("add", kb.base("two", {"b.md": "# b\n"}), "--accept")
    assert kb.config.read_text().startswith(mine)
    assert [b["name"] for b in kb.json("bases")] == ["one", "two"]


def test_a_base_that_changes_or_goes_leaves_the_rest_of_the_config(kb):
    one, two = kb.base("one", {"a.md": "# a\n"}), kb.base("two", {"b.md": "# b\n"})
    text = f"""# my bases

[[base]]
path = "{one}"  # at home
# the name I like
name = "one"
notes = true

[base.rules]
links = "wiki"  # by me

# for work
[[base]]
name = "two" # the second
path = "{two}"
rules = {{ links = "wiki" }}

# the end
"""
    kb.config.write_text(text)
    kb("add", one, "--name", "first")
    text = text.replace('name = "one"\n', 'name = "first"\n')
    assert kb.config.read_text() == text
    kb("add", two, "--notes")
    text = text.replace('name = "first"\nnotes = true\n', 'name = "first"\nnotes = false\n').replace('rules = { links = "wiki" }\n', 'rules = { links = "wiki" }\nnotes = true\n')
    assert kb.config.read_text() == text
    kb("remove", "first")
    assert kb.config.read_text() == "# my bases\n\n# for work\n" + text.partition("# for work\n")[2], "what stands right above and beside may go"
    kb("remove", "two")
    assert kb.config.read_text() == "# my bases\n\n# the end\n"


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_a_comment_that_a_blank_line_parts_from_a_base_stays(kb, end):
    """The bases stand close together, the blank lines hold spaces, and the comment above notes is not about notes."""
    one, two, three = (kb.base(n, {"a.md": "# a\n"}) for n in ("one", "two", "three"))
    top, middle = "# my bases\n  \n", "\n# the ones below are old\n\t\n"
    first, second = (f'[[base]]\nname = "{n}"\n\n# about all of it\n\nnotes = {y} # here\npath = "{p}"\nrules = {{ links = "wiki" }}\n' for n, y, p in (("one", "true", one), ("two", "false", two)))
    third = f'# goes with three\n[[base]]\nname = "three"\npath = "{three}"\n'
    def now(text):
        assert kb.config.read_bytes().decode() == text.replace("\n", end)
    kb.config.write_bytes((top + first + second + middle + third).replace("\n", end).encode())
    kb("add", two, "--notes")
    second = second.replace("notes = false", "notes = true")
    now(top + first.replace("notes = true", "notes = false") + second + middle + third)
    kb("remove", "one")
    now(top + second + middle + third)
    kb("remove", "three")
    now(top + second + middle)
    kb("remove", "two")
    now(top + middle.removeprefix("\n"))


def test_a_config_that_kb_cannot_change_in_place_stays_as_it_is(kb):
    one = kb.base("one", {"a.md": "# a\n"})
    text = f'base = [{{ name = "one", path = "{one}", rules = {{ links = "wiki" }} }}]  # by me\n'
    kb.config.write_text(text)
    for call in (["add", one, "--name", "first"], ["add", one, "--notes"], ["remove", "one"], ["add", kb.base("two", {"b.md": "# b\n"}), "--accept"]):
        assert "The config was not changed" in kb(*call, code=2).err and kb.config.read_text() == text
    own = kb.base("own", {"a.md": "# a\n"})
    head = kb.git(own, "rev-parse", "HEAD")
    kb("add", own, "--accept", "--own", code=2)
    assert kb.git(own, "rev-parse", "HEAD") == head and not (own / "kb.toml").exists(), "no rules are committed for a base that is not added"


def test_the_counts_for_both_kinds_of_complete(kb):
    files = {"index.md": "[a](a.md)", "a.md": "[b](b.md)", "b.md": "", "c.md": "[gone](gone.md)"}
    counts = kb.json("add", kb.base("w", files))["counts"]
    assert (counts["not_listed"], counts["not_reached"], counts["broken_links"], counts["links"]["markdown"]) == (2, 1, 1, 2)


@pytest.mark.parametrize("name", ["wiki", "empty"])
def test_own_writes_the_rules_into_the_folder_and_commits_only_them(kb, name):
    files, rules = BASES[name]
    root = kb.base(name, files)
    if files:  # somebody else is at work here, with one change staged and one not
        (root / "log.md").write_text(files["log.md"] + "\n- staged\n")
        kb.git(root, "add", "log.md")
        (root / "index.md").write_text(files["index.md"] + "\nnot staged\n")
    dirty = kb.git(root, "status", "--porcelain")
    assert kb.json("add", root, "--accept", "--own")["rules"] == rules
    assert kb.git(root, "show", "--name-status", "--format=", "HEAD").split() == ["A", "kb.toml"]
    assert kb.git(root, "status", "--porcelain") == dirty
    assert kb.json("bases")[0]["own"] is True and kb.json("bases")[0]["rules"] == rules
    kb("remove", name)
    assert kb.json("add", root)["accepted"] is True


def test_own_in_a_subfolder_later_on(kb):
    root = kb.base("repo", {"docs/a.md": "", "b.md": ""})
    kb("add", root / "docs", "--accept")
    assert kb.json("bases")[0]["own"] is False
    r = kb("add", root / "docs", "--accept", "--own")
    assert kb.git(root, "rev-parse", "HEAD")[:12] in r.out and "main" in r.out
    assert kb.git(root, "show", "--name-only", "--format=", "HEAD").split() == ["docs/kb.toml"]
    assert kb.json("bases")[0]["own"] is True


def test_own_is_refused_where_it_cannot_commit(kb):
    bare = kb.base("bare", {"a.md": ""}, git=False)
    assert "git init" in kb("add", bare, "--accept", "--own", code=3).err
    loose = kb.base("loose", {"a.md": ""})
    kb.git(loose, "checkout", "-q", "--detach")
    kb("add", loose, "--accept", "--own", code=3)
    hooked = kb.base("hooked", {"a.md": ""})
    hook = hooked / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\necho no commits today >&2\nexit 1\n")
    hook.chmod(0o755)
    assert "no commits today" in kb("add", hooked, "--accept", "--own", code=3).err  # ADR-002: refused, and nothing changed
    assert kb.git(hooked, "status", "--porcelain") == ""
    assert not any((r / "kb.toml").exists() for r in (bare, loose, hooked)) and kb.json("bases") == []
    kb("add", loose, "--own", code=2)


def test_a_clone_starts_no_program(kb):
    """A folder in a clone can look like a repository of its own, whose settings name a program for git to run."""
    mark = kb.folder / "MARK"
    root = kb.base("made", {"notes/a.md": "# A\n", "notes/HEAD": "ref: refs/heads/main\n", "notes/objects/.keep": "", "notes/refs/.keep": "",
                            "notes/config": f'[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = .\n\tfsmonitor = "touch {mark}; false"\n'}, rules="")
    clone = kb.folder / "clone"
    kb.git(kb.folder, "clone", "-q", root, clone)
    kb("add", clone / "notes", "--accept", code=None)
    assert [p["path"] for p in kb.json("pages", "notes")] == ["a.md"] and not mark.exists()
    # A real bare repository is a folder without git too, and a worktree of one is a checkout like any other.
    kb.git(kb.folder, "clone", "-q", "--bare", root, kb.folder / "bare.git")
    assert [b["name"] for b in kb.json("bases", at=kb.folder / "bare.git")] == ["notes"]
    kb.git(kb.folder / "bare.git", "worktree", "add", "-q", kb.folder / "tree")
    kb("add", kb.folder / "tree", "--accept")
    assert "notes/a.md" in [p["path"] for p in kb.json("pages", "tree")]


def test_rules_that_never_end_are_an_error(kb):
    root = kb.base("w", {"a.md": ""})
    (root / "kb.toml").symlink_to("/dev/zero")
    second = lambda: resource.setrlimit(resource.RLIMIT_CPU, (1, 1))  # or a fault here would fill the memory
    assert "kb.toml" in subprocess.run([KB, "add", root], env=kb.env, capture_output=True, text=True, timeout=30, preexec_fn=second).stderr


def test_rules_longer_than_a_megabyte_are_an_error_and_not_cut(kb):
    root = kb.base("w", {"a.md": ""}, rules="# " + "x" * (1 << 20))  # what is cut off can be a rule
    assert "kb.toml: larger than one megabyte" in kb("add", root, code=2).err


def test_a_name_that_is_taken_is_refused_before_anything_is_written(kb):
    kb("add", kb.base("one/w", {}, rules=""))
    other = kb.base("two/w", {"a.md": ""})
    head = kb.git(other, "rev-parse", "HEAD")
    kb("add", other, "--accept", "--own", code=3)
    assert kb.git(other, "rev-parse", "HEAD") == head and not (other / "kb.toml").exists()


LOG = "# Log\n\n## 2026-01-01\n\n- one\n\n## 2026-01-02\n\n- two\n"


def test_a_log_with_a_past_gets_a_commit_to_start_from(kb):
    root = kb.base("w", {"log.md": LOG})
    (root / "log.md").write_text(LOG.replace("- one", "- won"))
    kb.commit(root)
    bad = kb.git(root, "rev-parse", "HEAD")
    (root / "log.md").write_text(LOG.replace("- one", "- won") + "- three\n")
    kb.commit(root)
    said = kb.json("add", root, "--accept")
    assert bad.startswith(said["rules"]["log_since"]) and said["counts"]["log_lost"] == 0
    assert kb.json("check") == []
    (root / "log.md").write_text(LOG.replace("- one", "- won"))
    assert [f["rule"] for f in kb.json("check", code=1)] == ["log-rewritten"]


def test_a_loss_that_is_not_committed_is_not_accepted_quietly(kb):
    root = kb.base("w", {"log.md": LOG})
    (root / "log.md").write_text(LOG.replace("- one", "- won"))
    said = kb.json("add", root, "--accept")
    assert "log_since" not in said["rules"] and said["counts"]["log_lost"] == 1
    kb("check", code=1)


def test_a_broken_kb_toml_is_not_registered(kb):
    root = kb.base("w", {}, rules="linsk = 1\n")
    assert str(root / "kb.toml") in kb("add", root, code=2).err
    assert kb.json("bases") == []

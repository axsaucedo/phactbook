"""Bases, pages and one page: what is listed, how it is named, and which checkout is meant."""
import json
import os
import pty
import re
import subprocess
import unicodedata

import pytest
from conftest import KB, put

pytestmark = pytest.mark.rule  # ADR-001 and ADR-003


def test_a_base_is_registered_listed_and_forgotten(kb):
    root = kb.base("wiki", {"a.md": "# A"}, rules='links = "wiki"\n')
    assert kb.json("bases") == []
    said = kb.json("add", root)
    assert (said["name"], said["path"], said["rules"], said["accepted"]) == ("wiki", str(root), {"links": "wiki"}, True) and said["counts"]["pages"] == 1
    before = kb.config.read_bytes()
    kb("add", root)
    assert kb.config.read_bytes() == before
    assert kb.json("bases") == [{"name": "wiki", "path": str(root), "own": True, "notes": False, "rules": {"links": "wiki"}}]
    kb("remove", "wiki")
    assert kb.json("bases") == [] and (root / "a.md").exists() and kb.git(root, "status", "--porcelain") == ""


def test_a_name_belongs_to_one_folder(kb):
    kb("add", kb.base("one/wiki", {}, rules=""))
    other = kb.base("two/wiki", {}, rules="")
    assert "--name" in kb("add", other, code=3).err
    assert len(kb.json("bases")) == 1
    kb("add", other, "--name", "second", "--notes")
    kb("add", other, "--name", "third")
    kb("add", other, "--name", "wiki", code=3)
    kb("add", other, "--name", "a/b", code=2)
    assert [(b["name"], b["notes"]) for b in kb.json("bases")] == [("wiki", False), ("third", True)]


def test_a_base_whose_folder_is_gone_can_be_forgotten(kb):
    root = kb.base("w", {}, rules="")
    kb("add", root)
    root.rename(kb.folder / "moved")
    r = kb("bases", "--json")
    assert '"rules": null' in r.out and str(root) in r.err
    kb("remove", root)
    assert kb.json("bases") == []


def test_notes_move_to_the_last_base_that_asked(kb):
    for name in "ab":
        kb("add", kb.base(name, {}, rules=""), "--notes")
    assert [b["notes"] for b in kb.json("bases")] == [False, True]
    kb("add", kb.folder / "a", "--notes")
    assert [b["notes"] for b in kb.json("bases")] == [True, False]


def test_the_config_lies_in_home_and_knows_the_tilde(kb):
    root = kb.base("home/notes", {"a.md": ""}, rules="")
    at_home = {"env": {"KB_CONFIG": ""}}
    kb("add", "~/notes", **at_home)
    config = kb.folder / "home/.config/kb/config.toml"
    config.write_text(config.read_text().replace(str(root), "~/notes"))
    assert kb.json("bases", **at_home)[0]["path"] == str(root)
    assert [p["page"] for p in kb.json("pages", **at_home)] == ["notes/a.md"]


def test_what_is_a_page(kb):
    names = ["a.md", "b.txt", "C.MD", ".hidden.md", ".folder/d.md", "sub/e.md", "ignored.md", "tracked.md", "gone.md", "with space \xe9.md"]
    files = dict.fromkeys(names, "")
    root = kb.base("b", files, rules="")
    put(root / ".gitignore", "ignored.md\ntracked.md\nnew-ignored.md\n")
    kb.git(root, "rm", "-q", "--cached", "ignored.md")
    for name in ("new.md", "new-ignored.md"):
        put(root / name, "")
    (root / "gone.md").unlink()
    (root / "link.md").symlink_to("a.md")
    kb("add", root)
    assert [p["path"] for p in kb.json("pages")] == ["a.md", "new.md", "sub/e.md", "tracked.md", names[-1]]
    bare = kb.base("bare", files, git=False, rules="")
    (bare / "loop").symlink_to(bare)
    kb("add", bare)
    assert [p["path"] for p in kb.json("pages", "bare")] == ["a.md", "gone.md", "ignored.md", "sub/e.md", "tracked.md", names[-1]]


def test_a_folder_that_its_repository_ignores_is_read_from_disk(kb):
    repo = kb.base("repo", {".gitignore": "tmp/\n"})
    put(repo / "tmp/notes/a.md", "")
    put(repo / "tmp/notes/kb.toml", "")
    kb("add", repo / "tmp/notes")
    assert [p["page"] for p in kb.json("pages")] == ["notes/a.md"]


@pytest.mark.parametrize("text, title", [
    ("---\ntitle: From the front\n---\n# Heading\n", "From the front"), ('---\ntitle: "A \\"quote\\""\n---\n', 'A "quote"'),
    ("---\ntitle: 'It''s'\n---\n", "It's"), ("---\ntitle: ''\n---\n# Heading\n", "Heading"), ("---\ntitle:\nother: x\n---\n# Heading\n", "Heading"),
    ("Text\n\n# A `code` and *more* [link](x)\n\n# Second\n", "A code and more link"), ("Setext\n===\n", "Setext"), ("## Only a second\n", "file name"),
    ("```\n# code\n```\n", "file name"), ("", "file name"), (b"\xef\xbb\xbf---\ntitle: x\n---\n", "x"), ("---\r\ntitle: win\r\n---\r\n", "win"),
])
def test_the_title(kb, text, title):
    kb("add", kb.base("b", {"file name.md": text}, rules=""))
    assert kb.json("pages")[0]["title"] == title


def test_a_title_in_a_list_stands_on_one_line_and_the_page_keeps_it(kb):
    title = f"a{chr(0x85)}b{chr(0x2028)}c {chr(0x2029)} d\te{chr(0xA0)}f"
    kb("add", kb.base("b", {"a.md": f"---\ntitle: {json.dumps(title)}\n---\nmoon\n"}, rules=""))
    one = "a b c d e f"
    assert [kb.json(*call)[0]["title"] for call in (["pages"], ["find", "moon"])] == [one, one] and len(kb("pages").out.splitlines()) == 1
    assert kb.json("show", "b/a")["title"] == title and kb("show", "b/a").out.split("\n")[0].endswith(one)


def test_archived_pages_are_marked_and_left_out_of_the_text(kb):
    kb("add", kb.base("b", {"a.md": "# A", "archive/old.md": "# Old", "sub/archive/c.md": "# C"}, rules=""))
    assert {p["page"]: p["archived"] for p in kb.json("pages", "b")} == {"b/a.md": False, "b/archive/old.md": True, "b/sub/archive/c.md": False}
    out = kb("pages").out
    assert "old" not in out and "1 archived" in out and "b/sub/archive/c.md  C" in out
    assert "b/archive/old.md" in kb("pages", "--all").out


def test_show_gives_the_page_its_links_and_backlinks(kb):
    text = "# A\n\n[b](sub/b.md) and [web](https://example.com)\n"
    root = kb.base("w", {"a.md": text, "sub/b.md": "# B\n\n[a](../a.md#x)\n[a](../a.md)\n"}, rules="")
    kb("add", root)
    said = kb.json("show", "w/a.md")
    assert said == {"page": "w/a.md", "base": "w", "path": "a.md", "title": "A", "archived": False, "text": text,
                    "version": kb.git(root, "rev-parse", "HEAD:a.md").strip(),
                    "links": [{"target": "sub/b.md", "page": "w/sub/b.md", "line": 3}, {"target": "https://example.com", "page": None, "line": 3}],
                    "backlinks": [{"page": "w/sub/b.md", "line": 3}, {"page": "w/sub/b.md", "line": 4}]}
    assert text in kb("show", "w/a").out
    (root / "a.md").write_text("changed")
    assert kb.json("show", "w/a")["version"] == kb.git(root, "hash-object", "a.md").strip() != said["version"]


def test_the_version_is_that_of_the_bytes_on_disk_without_filters(kb):
    root = kb.base("w", {".gitattributes": "* text=auto eol=crlf\n", "a.md": b"one\r\ntwo\r\n"}, rules="")
    kb("add", root)
    assert kb.json("show", "w/a")["version"] == kb.git(root, "hash-object", "--no-filters", "a.md").strip()


def test_how_a_page_is_named(kb):
    kb("add", kb.base("a", {"x.md": "", "Case.md": ""}, rules=""))
    b = kb.base("b", {"x.md": "", "z.md": "", "sub/x.md": "", "a/x.md": "", "a/y.md": ""}, rules="")
    kb("add", b)
    page = lambda *call, **more: kb.json("show", *call, **more)["page"]
    assert page("a/x") == page("a/x.md") == "a/x.md"
    assert page("x", at=b) == page("./x.md", at=b) == page("../x", at=b / "sub") == page(b / "x.md", at=b) == "b/x.md"
    assert page("sub/x", at=b) == "b/sub/x.md" and page("a/y", at=b) == "b/a/y.md"
    assert page("x", at=b / "sub") == "b/sub/x.md" and page("z", at=b / "sub") == "b/z.md"  # from this folder, else from the top
    both = kb("show", "a/x", at=b, code=2).err
    assert "a/x.md" in both and "b/a/x.md" in both
    assert page("a/x.md", at=b) == "a/x.md" and page("b/a/x.md", at=b) == "b/a/x.md"  # what a list prints always works
    for wrong in ("a/case", "a/X", "x", "a/", "a", "nowhere/x"):
        assert kb("show", wrong, code=2).out == ""


def test_a_registered_name_wins_over_a_folder_of_that_name(kb):
    kb("add", kb.base("one/w", {"a.md": "# Registered"}, rules=""))
    other = kb.base("two/w", {"a.md": "# Other", "b.md": ""}, rules="")
    titles = lambda *call, **more: [p["title"] for p in kb.json("pages", *call, **more)]
    assert titles("w", at=other.parent) == titles("w", at=other) == ["Registered"]
    assert titles("./w", at=other.parent) == ["Other", "b"]


def test_where_you_stand(kb):
    root = kb.base("w", {"docs/kb.toml": "", "docs/sub/a.md": "", "other/b.md": ""})
    assert [p["page"] for p in kb.json("pages", ".", at=root / "docs/sub")] == ["docs/sub/a.md"]  # not registered, and still a base
    assert kb.json("show", "sub/a", at=root / "docs/sub")["page"] == "docs/sub/a.md"
    kb("pages", ".", at=root / "other", code=2)
    assert kb.json("pages", at=root / "docs") == []  # without a base, only the registered ones
    kb("add", root / "docs", "--name", "w")
    assert [p["page"] for p in kb.json("pages", at=root / "docs")] == ["w/sub/a.md"]


@pytest.mark.parametrize("own", [True, False])
def test_in_another_worktree_the_name_means_the_checkout_you_stand_in(kb, own):
    root = kb.base("repo", {"docs/a.md": "# Main\n", **({"docs/kb.toml": ""} if own else {})})
    kb("add", root / "docs", "--name", "w", "--accept")
    kb.git(root, "worktree", "add", "-q", root / ".trees/side", "-b", "side")
    side = root / ".trees/side/docs"
    (side / "a.md").write_text("# Side\n[x](gone.md)\n")
    title = lambda at: [p["title"] for p in kb.json("pages", at=at)]
    assert title(root / "docs") == title(kb.folder) == ["Main"] and title(side) == ["Side"]
    assert kb.json("show", "w/a", at=side)["title"] == "Side" and kb.json("show", "w/a", at=root)["title"] == "Main"
    kb("check", "w", at=side, code=1)
    kb("check", "w")
    kb("check", root / "docs", at=side)  # a folder is that folder
    assert kb.json("bases", at=side)[0]["path"] == str(side) and kb.json("bases")[0]["path"] == str(root / "docs")


def test_a_hook_of_git_that_calls_kb_does_not_lead_it_astray(kb):
    root, other = kb.base("w", {"a.md": ""}, rules=""), kb.base("other", {"z.md": ""})
    put(root / ".gitignore", "a.md\n")  # still a page, but only by the index of its own repository
    kb("add", root)
    astray = {"GIT_DIR": str(other / ".git"), "GIT_INDEX_FILE": str(other / ".git/index")}
    assert [p["page"] for p in kb.json("pages", env=astray)] == ["w/a.md"]


def test_every_control_character_is_escaped_in_json(kb):
    odd = "".join(map(chr, [*range(1, 9), 11, 12, *range(14, 32), *range(127, 160)]))
    kb("add", kb.base("w", {"a.md": f"---\ntitle: 'T{chr(0x9B)}31m'\n---\n\nmoon {odd}\n"}, rules=""))
    for call in (["pages"], ["show", "w/a"], ["find", "moon"]):
        out = kb(*call, "--json").out
        assert not [c for c in out if c != "\n" and unicodedata.category(c) == "Cc"]
        assert "\\" "u009b" in out
    assert kb.json("show", "w/a")["title"] == f"T{chr(0x9B)}31m" and odd in kb.json("show", "w/a")["text"]


def test_text_from_pages_is_shown_and_not_obeyed_on_a_terminal(kb):
    kb("add", kb.base("w", {"a.md": "# T\x1b[31m\n\nbell \x07 and \x9b1m\n"}, rules=""))
    assert "\x1b" in kb.json("show", "w/a")["text"] and "\x1b[31m" in kb("show", "w/a").out
    def on_a_terminal(env):
        main, side = pty.openpty()
        subprocess.run([KB, "show", "w/a"], stdin=side, stdout=side, stderr=side, env={**kb.env, **env}, check=True, timeout=60)
        seen = os.read(main, 65536)
        os.close(side)
        os.close(main)
        return seen
    seen = on_a_terminal({"NO_COLOR": "1"})
    # With colours it is the same text, and the only codes in it are kb's own: a 24-bit colour or the reset.
    assert re.sub(rb"\x1b\[(0|[34]8;2;\d+;\d+;\d+)m", b"", on_a_terminal({})) == seen
    assert b"T\xe2\x90\x9b[31m" in seen and not set(seen) & {0x1B, 0x07} and b"\xc2\x9b" not in seen


def test_a_reader_that_stops_early_is_no_error(kb):
    kb("add", kb.base("w", {"big.md": "x\n" * 200_000}, rules=""))
    with subprocess.Popen([KB, "show", "w/big"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=kb.env) as p:
        p.stdout.read(10)
        p.stdout.close()
        assert p.stderr.read() == b"" and p.wait(60) == 0


@pytest.mark.live
def test_a_full_disk_leaves_the_list_of_bases_as_it_was(kb):
    kb("add", kb.base("one", {"a.md": "a\n"}), "--accept")
    before, two = kb.config.read_bytes(), kb.base("two", {"b.md": "b\n"})
    full = ["sh", "-c", "trap '' XFSZ; ulimit -f 0; exec \"$@\"", "sh", KB]
    r = subprocess.run([*full, "add", two, "--accept"], cwd=kb.folder, env=kb.env, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    assert r.returncode == 2 and str(kb.config) in r.stderr.decode() and kb.config.read_bytes() == before, r
    kb("add", two, "--accept")
    assert [b["name"] for b in kb.json("bases")] == ["one", "two"]


def test_two_who_register_at_once_both_succeed(kb):
    roots = [kb.base(f"b{i}", {}, rules="") for i in range(6)]
    for pair in zip(roots[::2], roots[1::2], strict=True):
        running = [subprocess.Popen([KB, "add", r], env=kb.env, stdout=subprocess.DEVNULL) for r in pair]
        assert [p.wait(60) for p in running] == [0, 0]
    assert len(kb.json("bases")) == 6

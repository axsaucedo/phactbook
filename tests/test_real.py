"""A real base first: the folder that KB_REAL_BASE names. It is read where it lies, and registered in a throwaway config only."""
import subprocess
from collections import defaultdict

import pytest
from conftest import REAL, lychee, need


@pytest.fixture
def real(kb):
    need(REAL, "a real base, named by KB_REAL_BASE,")
    rules = REAL / "kb.toml"
    before = rules.exists()
    kb("add", REAL, "--name", "real", "--accept")
    assert rules.exists() == before
    return kb


@pytest.mark.live
def test_broken_links_are_those_of_lychee(real):
    pages = {p["path"] for p in real.json("pages", "real")}
    theirs = {p: lines for p, lines in lychee(REAL).items() if p in pages}
    ours = defaultdict(list)
    for f in real.json("check", "real", code=1 if theirs else 0):
        if f["rule"] == "broken-link":
            ours[f["file"]].append(f["line"])
    assert {p: sorted(lines) for p, lines in ours.items()} == theirs


@pytest.mark.live
def test_pages_and_version_are_those_of_git(real):
    pages = real.json("pages")
    assert pages
    shown = real.json("show", pages[0]["page"])
    file = REAL / pages[0]["path"]
    git = subprocess.run(["git", "hash-object", "--no-filters", file], capture_output=True, text=True, check=True)
    assert shown["version"] == git.stdout.strip() and shown["text"].encode() == file.read_bytes()
    listed = subprocess.run(["git", "-C", REAL, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
    assert {p["path"] for p in pages} == {p for p in listed if p.endswith(".md") and not any(x.startswith(".") for x in p.split("/"))}

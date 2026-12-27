"""Real bases first: the software-factories wiki and phactory's kb/. They are read where they lie, and registered in a throwaway config only."""
import subprocess
from collections import Counter, defaultdict

import pytest
from conftest import PHACTORY, WIKI, lychee, need


@pytest.fixture
def real(kb):
    def register(path, name):
        need(path.is_dir(), name)
        kb("add", path, "--name", name, "--accept")
        assert not (path / "kb.toml").exists()
        return kb
    return register


@pytest.mark.live
@pytest.mark.parametrize("path, name", [(WIKI, "wiki"), (PHACTORY, "phactory")])
def test_broken_links_are_those_of_lychee(real, path, name):
    kb = real(path, name)
    pages = {p["path"] for p in kb.json("pages", name)}
    theirs = {p: lines for p, lines in lychee(path).items() if p in pages}
    ours = defaultdict(list)
    for f in kb.json("check", name, code=1 if theirs else 0):
        if f["rule"] == "broken-link":
            ours[f["file"]].append(f["line"])
    assert {p: sorted(lines) for p, lines in ours.items()} == theirs


@pytest.mark.live
@pytest.mark.parametrize("path, name", [(WIKI, "wiki"), (PHACTORY, "phactory")])
def test_pages_and_version_are_those_of_git(real, path, name):
    kb = real(path, name)
    pages = kb.json("pages")
    assert len(pages) > 10
    shown = kb.json("show", pages[0]["page"])
    file = path / pages[0]["path"]
    git = subprocess.run(["git", "hash-object", "--no-filters", file], capture_output=True, text=True, check=True)
    assert shown["version"] == git.stdout.strip() and shown["text"].encode() == file.read_bytes()
    listed = subprocess.run(["git", "-C", path, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, check=True).stdout.split("\n")
    assert {p["path"] for p in pages} == {p for p in listed if p.endswith(".md") and not any(x.startswith(".") for x in p.split("/"))}


@pytest.mark.rule  # rules-by-hand.md of spike 04, written from each index before any proposal ran
@pytest.mark.parametrize("path, rules", [
    (WIKI, {"links": "markdown", "index": "README.md", "complete": "reached", "log": "log.md", "grades": ["measured", "read", "reported"]}),
    (PHACTORY, {"links": "markdown", "index": "index.md", "complete": "reached", "grades": ["src", "issue", "study", "run"]}),
])
def test_the_proposal_is_what_a_person_wrote(kb, path, rules):
    need(path.is_dir(), str(path))
    said = kb.json("add", path)
    assert said["rules"] == rules and said["accepted"] is False
    assert kb.json("bases") == []


@pytest.fixture(scope="module")
def past(shared_kb):
    """The two bases as they were when spike 04 counted them."""
    def at(path, commit):
        need(path.is_dir(), str(path))
        top = shared_kb.git(path, "rev-parse", "--show-toplevel").strip()
        copy = shared_kb.folder / commit[:7]
        if not copy.exists():
            shared_kb.git(shared_kb.folder, "clone", "-q", "--no-checkout", top, copy)
            shared_kb.git(copy, "checkout", "-q", commit)
        return copy / path.relative_to(top)
    return at


def counted(kb, base, name, rules):
    """The findings by rule, with the rules of the folder set by hand."""
    (base / "kb.toml").write_text(rules)
    kb("add", base, "--name", name)
    found = kb.json("check", name, code=1 if name == "wiki" else 0)
    kb("remove", name)
    return Counter(f["rule"] for f in found)


HAND = 'index = "README.md"\nlog = "log.md"\ngrades = ["measured", "read", "reported"]\n'


@pytest.mark.recorded  # lychee found the 100 broken links, and the wiki's own base_check.py the 46 pages
def test_the_wiki_as_it_was_gives_the_recorded_counts(shared_kb, past):
    wiki = past(WIKI, "5e5c654456318b7b55e555f2f544ed557c086220")
    found = counted(shared_kb, wiki, "wiki", HAND + 'complete = "listed"\n')
    assert found["broken-link"] == 100 and found["not-listed"] == 46 and found["log-rewritten"] == 0


@pytest.mark.rule  # counted in spike 04 and with another program of ours; a grade in a heading counts, so 33 and not the 37 of the spike
def test_the_wiki_as_it_was_gives_the_counts_of_our_own_rules(shared_kb, past):
    wiki = past(WIKI, "5e5c654456318b7b55e555f2f544ed557c086220")
    found = counted(shared_kb, wiki, "wiki", HAND + 'complete = "reached"\n')
    assert found["not-reached"] == 11 and found["no-links-to"] == 10 and found["ungraded"] == 33


@pytest.mark.rule
def test_phactorys_kb_as_it_was(shared_kb, past):
    kb = past(PHACTORY, "7f631bcf215b42798e859f74613633bfb52054ea")
    found = counted(shared_kb, kb, "phactory", 'index = "index.md"\ncomplete = "listed"\ngrades = ["src", "issue", "study", "run"]\n')
    assert found == {"ungraded": 1}

"""How the program is called: options, help, wrong calls, and the targets of the Makefile."""
import subprocess

import pytest
from conftest import ROOT

pytestmark = pytest.mark.rule  # ADR-003 is the only source


def test_without_a_command_it_prints_help_and_ends_with_2(kb):
    r = kb(code=2)
    assert "kb bases" in r.out + r.err


@pytest.mark.parametrize("call", [["help"], ["--help"], ["-h"], ["check", "--help"], ["check", "-h"]])
def test_help_is_a_good_answer(kb, call):
    assert "check" in kb(*call).out


@pytest.mark.parametrize("call", [
    ["nope"], ["bases", "--nope"], ["bases", "-x"], ["--nope", "bases"], ["bases", "more"], ["show"], ["add"], ["remove"],
    ["add", ".", "--name"], ["add", ".", "--accept=yes"], ["bases", "--", "--json"], ["pages", "nowhere"], ["check", "nowhere"], ["remove", "nowhere"],
])
@pytest.mark.parametrize("form", [[], ["--json"]])
def test_a_wrong_call_ends_with_2_and_leaves_standard_output_empty(kb, call, form):
    r = kb(*form, *call, code=2)
    assert r.out == "" and r.err.strip()


def test_options_stand_anywhere_and_in_both_forms(kb):
    root = kb.base("a", {"one.md": "# One"}, rules="")
    assert kb.json("add", "--name", "x", root)["name"] == "x"
    kb("remove", "x")
    assert kb.json("add", root, "--name=y")["name"] == "y"
    for call in (["--json", "bases"], ["-j", "bases"], ["bases", "--json"], ["bases", "-j"]):
        assert kb(*call).out == kb("bases", "--json").out


@pytest.mark.parametrize("lock, source, bad", [
    ('name = "regex"', 'Command::new("git")', False),
    ('name = "tantivy"', "", True),
    ("", 'Command::new("rg")', True),
    ("", 'Command::new("/opt/bin/lychee")', True),
])
def test_the_forbidden_list_fires(tmp_path, lock, source, bad):
    (tmp_path / "Cargo.lock").write_text(lock + "\n")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/main.rs").write_text(source + "\n")
    r = subprocess.run(["make", "-s", "-C", ROOT, "forbidden", f"LOCK={tmp_path}/Cargo.lock", f"SRC={tmp_path}/src"], capture_output=True, text=True)
    assert (r.returncode != 0) == bad, r.stdout + r.stderr

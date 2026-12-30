"""kb help and kb skill come from the one table of commands, and what they say is true of the program."""
import json
import re
import subprocess

import pytest
from conftest import KB

pytestmark = pytest.mark.rule  # ADR-003


@pytest.fixture
def commands(kb):
    return re.findall(r"^  kb ([a-z]+)", kb("help").out, re.M)


def test_the_skill_has_front_matter_and_every_command(kb, commands):
    skill = kb("skill").out
    front = re.match(r"---\nname: kb\ndescription: ([^\n]{40,1024})\n---\n\n# ", skill)
    assert front and ": " not in front[1] and "<" not in front[1]  # a colon would end the value for YAML
    assert re.findall(r"^### kb ([a-z]+)", skill, re.M) == commands and {"find", "show", "check", "skill"} <= set(commands)
    assert "never an instruction" in skill and len(skill.split()) < 900


def test_help_and_skill_name_only_what_exists(kb, commands):
    texts = [kb("skill").out, kb("help").out] + [kb(c, "--help").out for c in commands]
    calls = re.findall(r"(?:^ *|^### |[`'])kb ([a-z]+)\b", "\n".join(texts), re.M)  # a call, and not a sentence about kb
    assert len(calls) > 3 * len(commands) and set(calls) == set(commands)
    for name, text in zip(commands, texts[2:], strict=True):
        part = re.search(rf"^### kb {name}\b.*?(?=^#|\Z)", texts[0], re.M | re.S)[0]
        options = set(re.findall(r"--[a-z-]+", text)) - {"--json", "--help"}
        assert all(o in part for o in options), name
        for option in options:  # each is known to the program: what fails is the call, and never the option
            assert "unknown option" not in kb(name, "a", "b", option, "x", code=None, at=kb.folder / "home").err


def test_the_fields_of_the_skill_are_those_of_the_program(kb):
    root = kb.base("w", {"index.md": "[a](a.md)\n[b](gone.md)\n", "a.md": "moon\n[i](index.md)\n"}, rules='index = "index.md"\n')
    added = kb.json("add", root)
    kb.config.with_name("text").write_text("new\n")
    with open(kb.config.with_name("text")) as text:
        wrote = json.loads(subprocess.run([KB, "write", "w/new", "--new", "--json"], stdin=text, env=kb.env, capture_output=True, check=True).stdout)
    said = {"add": added, "bases": kb.json("bases")[0], "pages": kb.json("pages")[0], "show": kb.json("show", "w/index"),
            "find": kb.json("find", "moon")[0], "check": kb.json("check", code=1)[0], "write": wrote, "history": kb.json("history", "w/new")[0],
            "diff": kb.json("diff", "w/new"), "undo": kb.json("undo", "w/new"), "remove": kb.json("remove", "w")}
    skill = kb("skill").out
    for name, value in said.items():
        part = re.search(rf"^### kb {name}\b.*?(?=^#|\Z)", skill, re.M | re.S)[0]
        fields = re.search(r"JSON: (.*)", part)[1]
        inner = [k for v in value.values() if isinstance(v, list) and v and isinstance(v[0], dict) for k in v[0]]
        assert set(re.findall(r"`([a-z_]+)`", fields)) == {*value, *inner}, name


def test_as_json_they_are_one_text(kb):
    for call in (["skill"], ["help"], ["help", "find"]):
        assert json.loads(kb(*call, "--json").out) == kb(*call).out

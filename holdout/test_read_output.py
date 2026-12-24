"""What every command that reads has in common: plain pipes, JSON, colours on a terminal, help, and wrong calls."""
import json, re, subprocess

import pytest

from refs import CONTROL, KB, put

READS = (["bases"], ["pages"], ["pages", "sea"], ["show", "sea/tides.md"], ["find", "water"], ["check"], ["check", "sea"])
NEON, PURPLE = b"184;44;255", b"168;112;255"


@pytest.fixture
def sea(box):
    base = box.base("sea", {"index.md": "# Sea\n\n- [Tides](tides.md)\n", "tides.md": "# Tides\n\nWater. [gone](gone.md)\n", "lone.md": "# Lone water\n"},
                    'index = "index.md"\ncomplete = "listed"\n')
    box.add(base)
    return base


def args_code(args):
    return 1 if args[0] == "check" else 0


@pytest.mark.rule
def test_a_pipe_gets_no_colour_and_no_control_code(box, sea):
    """Box.kb looks for control codes in every call. Here the pages themselves try to send some, and a terminal must not obey them."""
    for args in READS:
        for env in ({"PH_PANE": "p1"}, {"CLICOLOR_FORCE": "1", "FORCE_COLOR": "1"}):
            box.kb(*args, code=args_code(args), env=env)
    nasty = "\x1b[31mred\x1b[2J \x07bell \x9b1m"
    put(sea / "nasty.md", f"# {nasty}\n\nwater {nasty} [x](<gone {nasty}.md>)\n")
    put(sea / "named \x1b[31m.md", "# Water\n")
    for args in (*READS, ["show", "sea/nasty.md"]):
        plain = box.kb(*args, code=args_code(args), own_codes=True)
        for env in ({"PH_PANE": "p1"}, {"CLICOLOR_FORCE": "1", "FORCE_COLOR": "1"}):
            assert box.kb(*args, code=args_code(args), own_codes=True, env=env) == plain, (args, env)
        assert b"38;2;" not in plain.encode()
        box.json(*args, code=args_code(args))
    assert box.json("show", "sea/nasty.md")["text"].startswith(f"# {nasty}"), "JSON keeps the page as it is, escaped"
    for args in (["pages"], ["show", "sea/nasty.md"], ["check"]):
        raw = box.tty(*args)
        assert b"bell" in raw and not any(code in raw for code in (b"\x1b[2J", b"\x1b[31m", b"\x07")), args


@pytest.mark.rule
def test_the_colours_on_a_terminal(box, sea):
    for args in READS:
        pane, plain = box.tty(*args, PH_PANE="p1"), box.tty(*args)
        assert NEON in pane, (args, "in ph the neon colour, which its shader lights")
        assert NEON not in plain and b"55;13;77" not in plain, (args, "elsewhere never the signal colours")
        assert PURPLE in plain, (args, "elsewhere the turn begins in purple")
        for raw in (pane, plain):
            assert not re.search(rb"\x1b\[(?:[\d;]*;)?(?:3[0-7]|4[0-7]|9[0-7]|10[0-7]|[34]8;5;\d+)m", re.sub(rb"[34]8;2;\d+;\d+;\d+", b"", raw)), (args, "24-bit colours only")
            assert raw.rstrip().endswith((b"\x1b[0m", b"\x1b[m")) or raw.rfind(b"\x1b[0m") > raw.rfind(b"38;2;") or raw.rfind(b"\x1b[39m") > raw.rfind(b"38;2;"), (args, "leaves the terminal as it was")
        out = box.tty(*args, "--json", PH_PANE="p1").decode()
        assert not CONTROL.search(out)
        json.loads(out)


@pytest.mark.spec
def test_no_color(box, sea):
    """no-color.org: set and not empty means no colour, whatever the value. Empty means nothing."""
    for args in READS:
        for value in ("1", "0"):
            assert not CONTROL.search(box.tty(*args, NO_COLOR=value, PH_PANE="p1").decode()), (args, value)
    assert NEON in box.tty("pages", NO_COLOR="", PH_PANE="p1")


@pytest.mark.rule
def test_json_before_and_after_also_when_there_is_nothing(box):
    for args, code in ((["bases"], 0), (["pages"], 0), (["find", "water"], 1)):
        assert box.json(*args, code=code) == [], args
    box.add(box.base("void", {}))
    for args, code in ((["pages", "void"], 0), (["check", "void"], 0), (["check"], 0), (["find", "--base=void", "water"], 1)):
        assert box.json(*args, code=code) == [], args
    sea = box.base("sea", {"tides.md": "# Tides\n\nWater. [gone](gone.md)\n"})
    box.add(sea)
    for args in READS:
        first, *rest = args
        after = box.kb(first, *rest, "--json", code=args_code(args))
        assert json.loads(after), args
        for same in ([first, "--json", *rest], ["--json", *args], ["-j", *args], [*args, "-j"]):
            assert box.kb(*same, code=args_code(args)) == after, same


@pytest.mark.rule
def test_help_and_skill_come_from_the_same_commands(box):
    commands = {"add", "remove", "bases", "pages", "show", "find", "check", "skill"}
    skill = box.kb("skill")
    assert not [c for c in commands if f"kb {c}" not in skill], "the skill teaches every command"
    help_ = box.kb("help")
    assert not [c for c in commands if not re.search(rf"\b{c}\b", help_)]
    assert box.kb("--help") == box.kb("-h") == help_
    for c in commands:
        assert box.kb(c, "--help") == box.kb(c, "-h") != "", c
    alone = box.run()
    assert alone.returncode == 2 and b"check" in alone.stdout + alone.stderr, "without a terminal kb shows its help and ends"
    assert b"--jsno" in box.run("bases", "--jsno").stderr, "the wrong option is named"
    assert box.bases() == [], "asking for help does nothing"
    for wrong in (["chekc"], ["--chekc"], ["bases", "extra"], ["pages", "nowhere"], ["pages", "--nope"], ["show"], ["add"], ["remove"], ["remove", "nowhere"], ["check", "nowhere"]):
        box.kb(*wrong, code=2)


@pytest.mark.rule
def test_a_reader_that_stops_early(box):
    """kb pages | head -1"""
    box.add(box.base("many", {f"{'water-' * 20}{n:04}.md": "x\n" for n in range(1200)}))
    for args in (["pages"], ["pages", "--json"], ["find", "water"]):
        p = subprocess.Popen([KB, *args], cwd=box.root, env=box.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert len(p.stdout.read(100)) == 100
        p.stdout.close()
        err = p.stderr.read().decode()
        p.stderr.close()
        assert p.wait(120) != 101 and "panick" not in err, (args, err[:500])

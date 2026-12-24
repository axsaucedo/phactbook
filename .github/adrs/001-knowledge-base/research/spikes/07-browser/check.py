"""Drive one of the two programs through every case: check.py PROGRAM BASE HOME"""
import os, pathlib, re, shutil, signal, sys, time, traceback
from term import Term

prog, base, home = (os.path.abspath(a) for a in sys.argv[1:4])
NVIM = shutil.which("nvim")
PLAIN = {"PATH": "/usr/bin:/bin", "HOME": home, "TERM": "xterm-256color", "LANG": "en_US.UTF-8"}
results = []


def start(editor=f"{NVIM} --clean"):
    t = Term([prog, base], env={**PLAIN, "KB_EDITOR": editor})
    t.see("50 pages")
    return t


def case(f):
    t = None
    began = time.monotonic()
    try:
        t = start()
        note = f(t)
        results.append(True)
        print(f"ok   {f.__name__} {time.monotonic() - began:.2f} s {note or ''}")
    except Exception:
        results.append(False)
        print(f"FAIL {f.__name__}\n{traceback.format_exc(limit=-2)}")
    finally:
        if t:
            t.close()


def status(t):
    return t.screen.display[-1]


@case
def list_and_page(t):
    assert "Long page" in t.screen.display[0]
    t.press("\r")
    assert "Line 2 of the long page." in t.screen.display[1]


@case
def list_scrolls_to_the_end(t):
    t.press(*"j" * 60)
    assert "Filler 39" in t.text() and "Long page" not in t.text()


@case
def wide_titles_keep_the_columns(t):
    bars = {n + 1: [x for x in range(100) if t.screen.buffer[n][x].data == "│"] for n in range(29)}
    off = {n: x for n, x in bars.items() if x != [30]}
    assert not off, f"rows whose line is not in column 30, in pyte: {off}"


@case
def wide_text_on_the_page(t):
    for n in range(1, 8):
        t.press("j", "\r")
        assert "END" in t.screen.display[2], t.screen.display[2]
        t.press("h")


@case
def escape_codes_stay_text(t):
    t.press(*"jjjjjjj", "\r")
    assert b"\x1b[31m" not in t.raw and "after END" in t.text()


@case
def a_page_of_5000_lines(t):
    t.press("\r")
    began = time.monotonic()
    t.press("G")
    assert "Line 5000 of" in t.text()
    jump = time.monotonic() - began
    began, sent = time.monotonic(), len(t.raw)
    t.press("g", *" " * 100)
    assert "line 2901/5000" in status(t), status(t)
    return f"to the end {jump * 1000:.1f} ms, a screen {(time.monotonic() - began) * 1000 / 101:.1f} ms and {(len(t.raw) - sent) // 101} bytes"


@case
def follow_a_link_and_go_back(t):
    t.press("\r", "\t")
    before = t.text()
    assert "Line 2500 leads to" in before and "link 1" in status(t)
    t.press("\r")
    assert "You have arrived" in t.text() and "back 1" in status(t)
    t.press("\x7f")
    assert t.text() == before
    t.press("\t", "\r")
    assert "no page gone.md" in status(t)


@case
def resize_keeps_the_place(t):
    t.press(*"jjjjjjjj", "\r")
    assert "WRAPEND" in t.text()
    for cols, rows in ((60, 40), (200, 50), (100, 30)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n and "WRAPEND" in t.text() and "Wrap line" in status(t))
    t.press("h", *"kkkkkkkk", "\r", "\t")
    first = t.screen.display[0][31:].strip()
    n = t.resize(60, 15)
    t.wait(lambda: t.frames() > n and first[:25] in t.screen.display[0], f"{first!r} on top")
    for cols, rows in ((5, 2), (1, 1), (100, 30)):
        n = t.resize(cols, rows)
        t.wait(lambda: t.frames() > n)
    t.see(first)


@case
def neovim_and_back(t):
    t.press("\r", "\t")
    before = t.text()
    t.send("e")
    # Not text that our own page shows too: keys typed before Neovim reads them go to our program.
    t.see("01-long.md")
    # In the status line and not with :echo, which a later redraw of Neovim's start wipes.
    t.send(":set ls=2 stl=at-%l-%{$HOME==#'" + home + "'}-end\r")
    t.wait(lambda: re.search(r"at-\d+-[01]-end", t.text()), "the answer from Neovim")
    line, own_home = re.search(r"at-(\d+)-([01])-end", t.text()).groups()
    assert (line, own_home) == (re.search(r"line (\d+)/", before)[1], "1"), t.text()
    n = t.frames()
    t.send(":q\r")
    t.wait(lambda: t.frames() > n and "Long page line" in status(t))
    assert t.text() == before, t.text()


@case
def neovim_edits_and_resizes(t):
    page = pathlib.Path(base, "x00.md")
    old = page.read_text()
    try:
        t.press(*"j" * 10, "\r")
        t.see("Nothing here.")
        t.send("e")
        t.see("x00.md")
        t.resize(80, 24)
        t.send(":%s/Nothing here/Edited now/ | %s/Filler 00/New title/ | wq\r")
        t.wait(lambda: "Edited now." in t.screen.display[2] and "New title line" in t.screen.display[23])
        assert "New title" in "".join(l[:30] for l in t.screen.display)
    finally:
        page.write_text(old)


@case
def neovim_five_times(t):
    t.press("\r", "\t")
    before = t.text()
    for _ in range(5):
        n = t.frames()
        t.send("e")
        t.see("01-long.md")
        t.send(":q\r")
        t.wait(lambda: t.frames() > n and "Long page line" in status(t))
        assert t.text() == before


@case
def a_missing_editor(_):
    t = start("/no/such/editor")
    try:
        t.press("\r")
        t.send("e")
        t.see("editor: No such file")
        t.press("j")
    finally:
        t.close()


@case
def ph_view_outside_ph(t):
    t.press("\r", "v")
    assert "not in ph" in status(t)


@case
def ph_view_in_ph(_):
    # A stand-in for ph: the real `ph view --tab` takes the owner's focus. It answers with what it was asked.
    fake = pathlib.Path(home, "bin", "ph")
    fake.parent.mkdir(exist_ok=True)
    fake.write_text('#!/bin/sh\necho "p99 $1 $2 ${3##*/}"\n')
    fake.chmod(0o755)
    t = Term([prog, base], env={**PLAIN, "PATH": f"{fake.parent}:/usr/bin:/bin", "PH_PANE": "p1"})
    try:
        t.see("50 pages")
        t.press("\r", "v")
        assert "ph view: p99 view --tab 01-long.md" in status(t), status(t)
        t.press("j")
    finally:
        t.close()


@case
def quit_restores(t):
    assert not any(t.restored().values()), t.restored()
    t.send("q")
    assert t.end() == 0 and all(t.restored().values()), t.restored()


@case
def crash_restores(t):
    t.press("\r")
    t.send("X")
    assert t.end() == 101 and all(t.restored().values()), t.restored()
    after = t.raw[t.raw.rfind(b"\x1b[?1049l"):]
    assert b"asked to crash" in after, "the message is lost with the alternate screen"


def killed(sig):
    t = start()
    os.kill(t.p.pid, sig)
    code = t.end()
    print(f"note {signal.Signals(sig).name}: exit {code}, restored {t.restored()}")
    t.close()


for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGKILL):
    killed(s)
print(f"{sum(results)} of {len(results)} cases pass")
sys.exit(not all(results))

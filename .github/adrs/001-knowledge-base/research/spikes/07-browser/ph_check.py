"""The same program in a ph pane, read with ph only: ph_check.py PROGRAM BASE HOME NVIM

It opens panes with ph new, closes each by its name and asks after each step whether the owner's focus moved."""
import json, os, subprocess, sys, time
from term import Term

prog, base, home, nvim = (os.path.abspath(a) for a in sys.argv[1:5])
opened, failed = [], []


def ph(*args):
    r = subprocess.run(["ph", *args], capture_output=True, text=True, timeout=90)
    if r.returncode:
        raise RuntimeError(f"ph {args[0]}: exit {r.returncode} {r.stderr.strip()}")
    return r.stdout


def panes():
    return json.loads(ph("ls", "--json"))


def focus():
    return [p["pane"] for p in panes() if p["focused"]]


def new(*args):
    name = ph("new", *args).strip()
    opened.append(name)
    return name


def check(what, good, note=""):
    failed.extend([] if good else [what])
    print("ok  " if good else "FAIL", what, note, flush=True)


front = focus()
try:
    sh = f"stty size; KB_EDITOR='/usr/bin/env HOME={home} {nvim} --clean' {prog} {base}; echo after-$?; exec sleep 600"
    p = new("-c", os.path.dirname(base), "/bin/sh", "-c", sh)
    ph("wait", p, "--text", "50 pages", "--timeout", "60")
    check("ph new leaves the focus", focus() == front)
    text = ph("read", p)
    shown = text.split("\n")
    print("     rows read:", len(shown), "longest:", max(map(len, shown)))
    for l in shown[:8]:
        print("     |" + l[:60])

    began = time.monotonic()
    for key, seen in (("Enter", "Long page line 1/5000"), ("Tab", "link 1 back 0"), ("Enter", "You have arrived"), ("Backspace", "link 1 back 0")):
        ph("send", p, "--key", key)
        ph("wait", p, "--text", seen, "--timeout", "60")
    check("follow a link and go back", "Line 2500 leads to" in ph("read", p), f"{(time.monotonic() - began) / 8 * 1000:.0f} ms a command")

    before = ph("read", p)
    ph("send", p, "e")
    ph("wait", p, "--text", "01-long.md ", "--timeout", "60")
    ph("send", p, ":q", "--enter")
    ph("wait", p, "--text", "Long page line", "--timeout", "60")
    check("Neovim and back", ph("read", p) == before)

    q = new("--right", p, "-c", os.path.dirname(base), "/bin/sh", "-c", "exec sleep 600")
    end = time.monotonic() + 30
    while ph("read", p) == before and time.monotonic() < end:
        time.sleep(0.3)  # ph wait has no 'until the screen changes'
    half = ph("read", p)
    check("a narrower pane redraws", half != before and "Long page line 24" in half)
    ph("close", q)
    opened.remove(q)
    end = time.monotonic() + 30
    while ph("read", p) != before and time.monotonic() < end:
        time.sleep(0.3)
    check("wide again, the same screen", ph("read", p) == before)

    ph("send", p, "X")
    ph("wait", p, "--text", "after-101", "--timeout", "60")
    left = ph("read", p)
    check("a crash gives the screen back", "asked to crash" in left and "Filler" not in left)
    rows, cols = map(int, left.split("\n")[0].split())
    check("ph new and the rest leave the focus", focus() == front)

    t = Term([prog, base], cols, rows, env={"PATH": "/usr/bin:/bin", "HOME": home, "TERM": "xterm-256color", "LANG": "en_US.UTF-8"})
    t.see("50 pages")
    ours = [l.rstrip() for l in t.screen.display]
    theirs = [l.rstrip() for l in text.split("\n")][:rows]
    diff = [(a, b) for a, b in zip(ours, theirs) if a != b]
    check(f"ph and the test's own screen agree, {cols}x{rows}", not diff, diff[:8])
    t.close()
finally:
    for name in opened:
        ph("close", name)
    print("closed", opened)
print("failed:", failed)

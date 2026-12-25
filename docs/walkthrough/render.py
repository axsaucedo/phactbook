"""Makes the pictures of WALKTHROUGH.md: runs the built kb in a pseudo-terminal and writes the cells of its screen as SVG.

    make -C ROOT build && uv run --locked --project ROOT python ROOT/docs/walkthrough/render.py    (ROOT: this checkout)

Every step starts from a fresh harbour (demo.sh), as in the text, and runs in /, so that no path can be relative.
Nothing in a picture is typed by hand. The screen is read by the harness of the checks, tests/term.py.
"""
import os, subprocess, sys
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEMO = ROOT / "tmp/demo"
sys.path.insert(0, str(ROOT / "tests"))
from term import Term  # noqa: E402
from wcwidth import wcswidth  # noqa: E402

W, H, PAD = 8.4, 18, 10
GROUND, TEXT = "10081c", "ded4f0"
# kb uses exact colours only. git and others use names, and each terminal has its own idea of those.
NAMED = {"red": "ff5c5c", "green": "29c979", "brown": "fbb729", "blue": "00b0ff", "magenta": "a870ff", "cyan": "00b0ff", "white": TEXT, "black": "8a78ac", "default": TEXT}
R = 5  # of a rounded corner
# Lines are drawn and not written, because the fonts of a browser leave gaps between the rows.
LINES = {"─": "M0 9H8.4", "│": "M4.2 0V18", "├": "M4.2 0V18M4.2 9H8.4", "┼": "M4.2 0V18M0 9H8.4",
         "╭": f"M4.2 18V{9 + R}Q4.2 9 8.4 9", "╮": f"M4.2 18V{9 + R}Q4.2 9 0 9", "╰": f"M4.2 0V{9 - R}Q4.2 9 8.4 9", "╯": f"M4.2 0V{9 - R}Q4.2 9 0 9"}
BLOCKS = {"┃": (2.9, 2.6), "▌": (0, 4.2)}


def look(cell):
    fg, bg = NAMED.get(cell.fg.removeprefix("bright"), cell.fg), (GROUND if cell.bg == "default" else cell.bg)
    return (bg, fg) if cell.reverse else (fg, bg)


def save(name, screen, rows=None):
    """The rows of a screen as one SVG. Text goes in runs of one look, each held to the width of its cells."""
    cells = [[screen.buffer[y][x] for x in range(screen.columns)] for y in range(screen.lines)]
    if rows is None:
        rows = max(y for y, row in enumerate(cells) if any(c.data.strip() for c in row)) + 1
    out = []
    for y, row in enumerate(cells[:rows]):
        x = 0
        while x < len(row):  # the ground
            n = x + 1
            while n < len(row) and look(row[n])[1] == look(row[x])[1]:
                n += 1
            if look(row[x])[1] != GROUND:
                out.append(f'<rect x="{x * W:.1f}" y="{y * H}" width="{(n - x) * W:.1f}" height="{H}" fill="#{look(row[x])[1]}"/>')
            x = n
        x = 0
        while x < len(row):
            c, fg = row[x], look(row[x])[0]
            if c.data in LINES:
                out.append(f'<path d="{LINES[c.data]}" transform="translate({x * W:.1f} {y * H})" stroke="#{fg}" fill="none"/>')
                x += 1
            elif c.data in BLOCKS:
                left, width = BLOCKS[c.data]
                out.append(f'<rect x="{x * W + left:.1f}" y="{y * H}" width="{width}" height="{H}" fill="#{fg}"/>')
                x += 1
            elif not c.data.strip() and not c.underscore:
                x += 1
            else:
                same = lambda d: (look(d)[0], d.bold, d.italics, d.underscore, d.strikethrough) == (fg, c.bold, c.italics, c.underscore, c.strikethrough)
                n = x + 1
                if c.data.isascii():
                    while n < len(row) and row[n].data.isascii() and row[n].data and same(row[n]):
                        n += 1
                text = "".join(d.data for d in row[x:n])
                if not c.underscore:
                    text = text.rstrip()
                wide = len(text) if c.data.isascii() else max(1, wcswidth(c.data))
                css = "".join([' font-weight="bold"' * c.bold, ' font-style="italic"' * c.italics,
                               f' text-decoration="{"underline" if c.underscore else "line-through"}"' * (c.underscore or c.strikethrough)])
                out.append(f'<text x="{x * W:.1f}" y="{y * H + 13.5}" textLength="{wide * W:.1f}" lengthAdjust="spacingAndGlyphs" fill="#{fg}"{css}>{escape(text)}</text>')
                x = n
    w, h = screen.columns * W + 2 * PAD, rows * H + 2 * PAD
    (HERE / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h}" width="{w:.0f}" height="{h}">'
        f'<rect width="100%" height="100%" rx="8" fill="#{GROUND}"/>'
        f'<g transform="translate({PAD} {PAD})" font-family="SFMono-Regular, Menlo, Consolas, monospace" font-size="14" xml:space="preserve">'
        + "\n".join(out) + "</g></svg>\n")
    print(name, f"{screen.columns} x {rows}")


def fresh():
    subprocess.run(["sh", str(HERE / "demo.sh")], check=True, stdout=subprocess.DEVNULL)


def env(ph=True, **more):
    """What the program may know: nothing of the person who runs this. ph: as in a pane of ph, without its shader."""
    home = DEMO / "home"
    home.mkdir(exist_ok=True)
    return {"PATH": f"{ROOT}/target/release:{os.environ['PATH']}", "HOME": str(home), "KB_CONFIG": str(DEMO / "config.toml"),
            "TERM": "xterm-256color", "LANG": "en_US.UTF-8", "KB_MOTION": "off", **({"PH_PANE": "p1"} if ph else {}), **more}


def shot(name, command, cols=120, code=0):
    """What a command prints on a terminal."""
    t = Term(["sh", "-c", command], cols, 200, env())
    got = t.end()
    assert got == code, (command, got, t.text().strip())
    if name:
        save(name, t.screen)
    t.close()


def browser(ph=True, cols=120, rows=26, page=None, **more):
    t = Term(["kb", "open", page] if page else ["kb"], cols, rows, env(ph, **more))
    t.see("harbour")
    return t


def choose(t, title):
    """From the top of the column with the focus down, until the last row names this one."""
    t.press("g", "g")
    for _ in range(20):
        if t.screen.display[-1].strip().startswith(title):
            return
        t.press("j")
    raise SystemExit(f"{title} is not there:\n{t.text()}")


def quit(t):
    t.send("q")
    assert t.end() == 0
    t.close()


ENTER, ESC, BACK = "\r", "\x1b", "\x0f"


def browsing():
    fresh()
    t = browser()
    choose(t, "harbour")
    t.press("l")
    choose(t, "Ferry timetable")
    t.press("l")
    save("01-browser.svg", t.screen)
    t.press("?")
    save("03-keys.svg", t.screen)
    t.press(ESC)
    quit(t)
    t = browser(ph=False)
    save("02-browser-outside-ph.svg", t.screen)
    quit(t)


def links():
    fresh()
    t = browser(page="harbour/tides")
    t.press("n")
    save("04-link-chosen.svg", t.screen)
    t.press(ENTER)
    assert "spring tides" in t.text()
    t.press(BACK, "b")
    save("05-backlinks.svg", t.screen)
    t.press(ESC)
    quit(t)


def searching():
    fresh()
    t = browser()
    t.press("/", *"low water")
    save("06-search.svg", t.screen)
    t.press(ESC)
    quit(t)


def editing():
    """A real Neovim without anybody's settings."""
    fresh()
    t = browser(page="harbour/ferry", VISUAL="nvim --clean")
    n = t.raw.count(b"\x1b[?1049h")
    t.send("e")
    t.wait(lambda: t.raw.count(b"\x1b[?1049h") > n and "ferry.md" in t.text(), "Neovim")
    t.send(":set ls=2 stl=ready\r")
    t.see("ready")
    t.send(":%s/18:30/18:45/\r:wq\r")
    t.wait(lambda: "log line" in t.screen.display[-1], "the question for the log")
    save("07-log-question.svg", t.screen)
    t.press(ENTER)
    assert "is committed" in t.screen.display[-1], t.text()
    save("08-edit-committed.svg", t.screen)
    quit(t)


def commands():
    fresh()
    shot("09-note.svg", "kb note buy rope for the green buoy; kb find rope")
    fresh()
    shot("10-check.svg", "kb check harbour", code=1)
    shot(None, f"sed -i '' 's/the tides and the moon/the tides/' {DEMO}/harbour/log.md; git -C {DEMO}/harbour commit -qam 'tidy the log'")
    shot("11-rewritten-log.svg", "kb check harbour", code=1)
    shot("12-find.svg", f"kb find gate; echo; rg -il gate {DEMO}/harbour")
    shot("13-show-json.svg", "kb show harbour/moon --json")


# The new text of a page on standard input, and the version that was read before.
WRITE = f"""V=$(kb show harbour/moon --json | jq -r .version)
(kb show harbour/moon --json | jq -j .text; printf '\nThe neap tide comes 7 days after. **read**\n') > {DEMO}/moon.txt
"""
AGAIN = f"kb write harbour/moon --read %s --log '- Named the neap tide.' < {DEMO}/moon.txt"


def writing():
    fresh()
    old = subprocess.check_output(["sh", "-c", "kb show harbour/moon --json | jq -r .version"], env=env(), text=True).strip()
    shot("14-write.svg", WRITE + AGAIN % '"$V"' + f"; echo; git -C {DEMO}/harbour show --stat --format=%s")
    shot("15-refused.svg", AGAIN % old + "; echo exit $?")
    shot("16-history.svg", "kb history harbour/moon; echo; kb diff harbour/moon")
    shot("17-undo.svg", "kb undo harbour/moon")
    shot("18-proposal.svg", f"kb add {DEMO}/boatyard")


def agent():
    fresh()
    shot(None, f"git -C {DEMO}/harbour worktree add -q -b agent {DEMO}/harbour-agent")
    shot("19-agent.svg", f"(cd {DEMO}/harbour-agent && printf '# The gate\n\nTwo people, one winch.\n' | kb write harbour/gate --new "
         "--index '- [Gate](gate.md)' --log '- Added the gate.'; kb check harbour); kb check harbour", code=1)


def notes():
    joplin = f"'{sys.executable}' '{HERE}/joplin.py' "
    imports = f"kb import {DEMO}/joplin/profile notes"
    fresh()
    shot(None, joplin + "make")
    shot("20-import.svg", imports)
    shot("22-export.svg", f"kb export notes {DEMO}/back")
    shot("23-back-in-joplin.svg", joplin + "back")
    shot(None, joplin + "change")
    shot(None, f"echo 'Ask for Ana.' >> {DEMO}/notes/home/call-the-harbour-master.md; git -C {DEMO}/notes commit -qam 'ask for Ana'")
    shot("21-import-again.svg", imports)


def main():
    os.chdir("/")
    browsing(), links(), searching(), editing(), commands(), writing(), agent(), notes()


if __name__ == "__main__":
    main()

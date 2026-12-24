# Spike 07: the browser and how to test it

**The claim.** A small terminal program in Rust can show pages, hand the screen to Neovim and take it back, call `ph view`, and be checked from outside by Python tests that never sleep blindly.

**The result.** Yes, with one part not tried against the real thing. Use **ratatui**. Test in a **pseudo-terminal with pyte and a small correction to it**, and keep ph for one short smoke check at most. The real `ph view --tab` takes the owner's focus, so the program's call to it is checked only against a stand-in.

## What was run

Two programs share one file ([app.rs](07-browser/app.rs), 221 lines: pages, wrapping, links, the way back, keys) and differ only in drawing: [with-ratatui](07-browser/with-ratatui/src/main.rs) and [crossterm-alone](07-browser/crossterm-alone/src/main.rs). The base is 50 made-up pages. The Mac had a load average of 107 to 140 on 10 cores throughout. Run from the worktree root, with `S` set to this folder's `07-browser`:

~~~sh
for p in with-ratatui crossterm-alone; do CARGO_TARGET_DIR=$PWD/tmp/target cargo build --release -j 2 --manifest-path $S/$p/Cargo.toml; done
python3 $S/make_base.py tmp/base; mkdir -p tmp/home
uv run --no-project --with pyte==0.8.2 python $S/check.py tmp/target/release/with-ratatui tmp/base tmp/home
uv run --no-project --with pyte==0.8.2 python $S/ph_check.py tmp/target/release/with-ratatui tmp/base tmp/home /opt/homebrew/bin/nvim
uv run --no-project --with pyte==0.8.2 python $S/idle.py 600 tmp/base tmp/target/release/with-ratatui tmp/target/release/crossterm-alone
~~~

## ratatui or crossterm alone

| | ratatui 0.30.2 | crossterm 0.29.0 alone |
|---|---|---|
| Lines that draw and hold the terminal, without blank and comment lines | 45 | 72 |
| Crates in the program, itself included | 61 | 28 |
| Crates in `Cargo.lock` | 92 | 41 |
| Binary, stripped | 724 KB | 552 KB |
| Bytes written for one screen of scrolling | 366 | 2,879 |
| The 16 cases, last 10 runs | 160 of 160 | 160 of 160 |

**Take ratatui.** The price is 33 more crates and 172 KB. What it buys is the arithmetic of cells: cutting and filling wide titles, and keeping the chosen title in view. That arithmetic is where the only drawing bug of this spike was: the hand-written list crashed in a window of one row. ratatui also writes about an eighth of the bytes, because it sends only what changed. Use `default-features = false, features = ["crossterm"]`.

Wrapping stays ours with either one, about 20 lines. To keep a place over a resize, a link or an edit, the program must know which source line each row comes from.

Do not call ratatui's `Terminal::clear()` after the editor. It asks the terminal where the cursor is and ends the program with an error if no answer comes. A new `ratatui::init()` is enough, since the second screen starts empty.

## What works

Each case passes for both programs. The expected answers are our own rule, except where a source is named.

| Case | What is seen |
|---|---|
| List and page, a list longer than the screen | Yes |
| Wide titles: Japanese cut at the edge, emoji, a joined family, a heart with a selector, a flag, a combining accent | The line between list and page stays in column 30, in pyte as corrected and in ph |
| Escape codes in a title | Shown as text. The program must replace control characters itself when it reads a page |
| 5,000 lines | To the end in about 2 to 11 ms, a screen in about 1 to 12 ms, test included |
| Follow a link and go back | The same screen to the character, with the same link chosen. A link to no page says so |
| Resize to 60, 200 and 100 columns, 5 by 2, 1 by 1 and back | The first source line stays first |
| Neovim with `--clean` and its own `HOME` | Opens on the first line shown. The same screen after `:q`, also five times in a row. Neovim itself confirms the line and the `HOME` |
| An edit and a resize inside Neovim | New text, new title in the list, new size |
| An editor that does not exist | A message, and the program goes on |
| Quit and crash | Line mode as before, main screen, cursor shown. After a crash the message is on the main screen and the exit code is 101 |

**Not restored:** SIGTERM, SIGHUP and SIGKILL leave the terminal in raw mode on the second screen. These runs also show that the check for a restored terminal can fail. Nothing can be done for SIGKILL. SIGTERM would need a signal handler; leave it out until it matters.

**Keys typed ahead** of the editor's start can go to our program and not to the editor, because crossterm reads all there is.

## How a test waits

The program puts `ESC[?2026h` before each frame and `ESC[?2026l` after it (synchronized output), and draws one frame for each event, also when nothing changes. Two waits follow, both in [term.py](07-browser/term.py):

- `press(key)` sends a key and waits until one more frame has ended. The screen is then settled, so a test can also say that something did **not** change.
- `wait(condition)` is for what has no such frame, as Neovim. It sleeps in `select` until the program writes, and looks at the screen only between frames. The time limit is 30 seconds and only ends a failure.

What the harness needs, each found by a check that failed or hung:

| Trap | What to do |
|---|---|
| pyte 0.8.2 drops the rest of a text after a joiner or a selector, counts a flag as four cells, and its `display` fails on half a wide character | Override `draw` and `display`, about 30 lines, with `wcwidth`, which pyte brings along |
| pyte has no second screen | Keep and clear the buffer on mode 1049 |
| pyte's answers to a program's questions go nowhere | Point `write_process_input` at the terminal |
| macOS revokes the terminal when its first program ends | Read the line mode at the master end, and take an empty read as the end |
| macOS does not let a program finish ending while its output lies unread | Read on after a kill, or the test hangs |
| Text that our own page shows as well as the editor | Wait for text only the editor shows. This failed 2 of 10 runs before it was found |
| `PH_PANE`, `HOME` and the owner's settings | Start the program with a named environment, and never a copy of ours |

After the last fix, 20 runs in a row pass, 320 of 320 cases, about 6 seconds a run.

## In a ph pane

The same program in a pane from `ph new`: 8 of 8 steps pass for each program. The focus stays where it was, following a link and going back works, Neovim comes and goes, a narrower pane redraws, and a crash gives the screen back. The first screen in `ph read` equals the corrected pyte screen, 147 by 47, with all the wide titles. That is a second witness for the correction above, for these titles only.

**Is `ph read` enough to test a full-screen program?** For what the text says, yes. Not for the whole:

- It gives text without colour or reverse, so which title or link is chosen cannot be seen unless the program also writes it. Ours does, in its last line.
- It does not show the cursor, the line mode or the raw output, so a restored terminal is seen only by what stands on the screen.
- `ph wait --text` waits for text to appear. It cannot wait for a change, for text to go away or for a whole frame, so two steps had to ask in a loop.
- A pane cannot be opened at a given size.
- It needs the owner's running ph and puts tabs on his screen.
- A command costs 100 to 145 ms here, against about 1 ms for a key in the pseudo-terminal.

So `make test` uses the pseudo-terminal only.

## ph view

- **`ph view --tab` takes the focus.** Called once from a shell here, it brought its new tab to the front. After `ph close` the front was the tab beside it and not the one the owner had before. `ph focus` was not allowed, so his view was left there: it was on `factory` and is now on `friction-miner`.
- For that reason the real command was **not** called from the program. A stand-in named `ph` shows that the program asks for `view --tab FILE` when `PH_PANE` is set, prints the answer and goes on. Without `PH_PANE` it says "not in ph".
- For the built tool, use plain `ph view FILE`, the popup, when a person presses the key: it floats over the tab he is in, so there is no other tab to come back from. This is read from `ph skill`, **not tried**. An agent's command must never call it.
- **Can it give back the link somebody followed?** Not by anything `ph help view` says. `--wait` returns the notes, or `closed, no notes`, which is what came back here. No link was followed in it, so this is read and not measured. Our browser therefore follows links itself, and `ph view` is only for reading one page.
- `ph view --print --all FILE` writes the page to the output and opens nothing. It is not tried here.

## Idle for 10 minutes

In a pseudo-terminal, with the page of 5,000 lines open, on a loaded Mac:

| | ratatui | crossterm alone |
|---|---|---|
| CPU time by `ps` before and after | 0.02 s and 0.02 s | 0.01 s and 0.01 s |
| Whole life, start and end included | 19.7 ms | 12.4 ms |
| Bytes written while idle | 0 | 0 |
| Resident memory before and after | 3.3 MB and 1.1 MB | 2.7 MB and 0.9 MB |

The program waits in a blocking read and has no clock, so nothing runs. The memory falls because macOS takes back pages that are not used, so the first number is the honest one.

## The look

A third program, [look.rs](07-browser/with-ratatui/src/bin/look.rs) (101 lines with ratatui), draws the same browser in phactory's colours, and [look_check.py](07-browser/look_check.py) reads them back. 11 of 11 checks pass, twice. The colours come from the owner's `docs/look.md`.

~~~sh
CARGO_TARGET_DIR=$PWD/tmp/target cargo build --release -j 2 --bin look --manifest-path $S/with-ratatui/Cargo.toml
uv run --no-project --with pyte==0.8.2 python $S/look_check.py tmp/target/release/look tmp/base
~~~

- **The exact colours arrive.** With `PH_PANE` set, the title is `(184, 44, 255)` on `(55, 13, 77)` in all of its cells, the line of the focused page and the page's title are neon, and the selected row stands on `(50, 34, 77)`. Without it, the title starts at `(168, 112, 255)` and turns towards blue, and neither neon signal colour is sent.
- **The selection moves in 200 ms** with `1 - (1 - t)^4`. Between two rows both have a part of the ground, so it slides. It is at rest after 211 and 214 ms, measured from the first key.
- **No key waits.** Ten keys sent at once are all taken after 4 and 6 ms, long before the move ends. A key sent during a move shows in 0.8 and 1.3 ms (median of 20), 3.0 ms at worst.
- **What it costs.** One move is about 5 ms of CPU, 13 frames and 1.9 KB. That is about 2.5% of one core while something moves.
- **It comes to rest.** 60 seconds after a move: 0 wake-ups, 0 CPU time and 0 bytes, by the kernel's own count (`proc_pid_rusage`). The program asks for a clock of 16 ms only while something moves, and then goes back to the blocking read.

Motion breaks the rule of one frame for each event: after a key, the next frame can be one of the movement. So a check of what stands on the screen waits for the state it expects (`wait`), or the program needs a setting that turns motion off for the other checks. The second is simpler, and I recommend it.

**One risk for the real shader.** `docs/look.md` says that a ground within about 0.1 in green of the deep neon one is taken for it, in a pane that has neon. The selected row is 21 of 255 away in green, which is 0.08, and 5 and 0 away in red and blue. So the shader may light the whole selected row. This is **not tried**, because it needs the owner's screen. The very dark purple ground outside ph, `(16, 8, 28)`, the quiet purple `(84, 64, 120)` and the text `(222, 212, 240)` are my choice, since the look names no numbers for them.

## For the ADR

1. ratatui, with crossterm as its only backend.
2. Tests drive the program in a pseudo-terminal from Python, with `pyte==0.8.2` through uv and `term.py` as the start of the harness.
3. The program marks each frame, draws once for each event, and says in its last line what is chosen and where it is. This is a promise the tests rest on.
4. No check calls the real `ph view`.
5. A clock runs only while something moves, and motion can be turned off for checks.

## Not verified

What the look is like to the eye, with or without the shader. Pipes and `--json` without colour, since this program has neither. Other terminals than ph and pyte. Emoji beyond the four kinds tried. A mouse. Suspending with Ctrl-Z. The owner's own Neovim settings, on purpose.

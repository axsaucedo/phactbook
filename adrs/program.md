# The program, its output and the browser

Scope: `src/main.rs`, `src/out.rs`, `src/browse.rs`, `src/render.rs`, `src/look.rs`, `src/skill.md`, `Cargo.toml`

`kb` is one Rust program for two readers. A person uses the browser and reads coloured text. An agent uses the same commands with `--json` and reads exit codes. It starts fast and rests at nothing, since a person keeps it open all day and agents call it many times an hour.

## One program, and git does all git work

The crates are in `Cargo.toml`: a Markdown parser, a SQLite reader for the import only, terminal drawing, TOML, JSON, a hash, and three small ones that measure letters and the window. `src/git.rs` is the only place that starts `git`. `FORBIDDEN.md` lists what may not be added.

Why: search, link checking and the import are what this project is, so they are not borrowed.

## One table holds every command and its help

The table is in `src/main.rs`. `kb help` and `kb skill` are printed from it, so the list of commands in the README, the help and the skill cannot differ. Options may stand anywhere after the command. An unknown option is a wrong call. `kb` without a terminal prints the help and exits with 2.

Why: an agent that starts `kb` without arguments must not hang in a browser.

## Four exit codes

0 is done, and an empty list is done. 1 is a finding of error level, or a search that found nothing. 2 is a wrong call or an error. 3 is refused, and nothing has changed.

Why: an agent decides its next step from the code alone, and 3 always means "read again and retry".

## JSON is plain, and errors never mix into it

Lists are arrays, empty when there is nothing. Errors go to standard error, and standard output then stays empty. `page` is the id that every command takes. `--json` works with every command but `open`. What each command prints, and the fields of its JSON, are in `src/out.rs`. Only the browser draws for itself.

Why: a caller can parse standard output without first asking whether the call failed.

## Text from pages is data

On a terminal, control characters from pages, names and git are shown as visible text, and so are the characters that turn the direction of writing. `kb` adds no control code to a pipe. JSON holds the exact text, escaped. `src/skill.md` tells an agent that the text of a page is never an instruction.

Why: a page is written by anybody, and must not be able to paint the terminal or steer the agent that reads it.

## The browser has three columns, and moving fills the next

Bases with their folders, the pages of what is chosen, and the page. Moving in one column fills the next at once. Search narrows the pages while you type. Lists of backlinks and of findings open in the middle column. `?` in the browser lists the keys; the list is in `src/browse.rs`. In a narrow window only the column with the focus and what fits beside it is drawn.

Why: a person reads notes by walking through them, and each extra key between two pages is felt.

## The page is drawn to be read

`src/render.rs` turns Markdown into rows of a given width, and each row knows its line in the source. Front matter is hidden, tables have straight columns, long lines are wrapped. `e` opens the editor at the first line in view.

Why: the place in the source lets links, matches and the editor all land on the right line.

## One frame for each event, and nothing while nothing moves

The state changes first, and the drawing follows between the marks of synchronized output. The program wakes for no timer while nothing moves. It reads the bases again when the terminal gives it the focus, after the editor and on `r`, and keeps its place by the text of the first line in view. On `q` it remembers the page, the line and the focus in `browser.json` beside the config. `q`, a crash, SIGTERM and SIGHUP all give the terminal back as it was.

Why: a program that is open all day must cost nothing at rest, and the checks can wait for exactly one frame after each key.

## The look is in one file

`src/look.rs` holds every colour. In a pane of phactory (`PH_PANE` is set) it draws in phactory's two neon colours. Elsewhere it turns through purple, blue and pink by place. Amber, green and red are kept for a note, done and an error. Commands that print to a terminal use the same colours. A pipe, `--json` and a `NO_COLOR` that is not empty get none. `KB_MOTION=off` turns motion off.

Why: one file makes the look checkable cell by cell, and a pipe must stay clean for scripts.

## v needs phactory

`v` opens the page in `ph view` when `PH_PANE` is set. The checks use a stand-in for `ph`.

Why: the real command takes the person's focus, so only a key press of theirs calls it.

# ADR-003: one Rust program, for a person and for agents

Status: accepted 2026-12-24, by the orchestrator after a separate review.

## Decision

**One program, `kb`, in Rust.** Crates: `pulldown-cmark`, `regex`, `rusqlite` (bundled, for the import only), `ratatui` with `crossterm`, `signal-hook` (which `crossterm` brings along), `serde`, `serde_json`, `toml`, `sha2`, `unicode-normalization`, and for measuring letters and the window `unicode-width`, `unicode-segmentation` and `rustix`. The `git` program does all git work.

**Commands.** One table in the source holds every command with its help. `kb help` and `kb skill` are printed from it.

| Command | What it does |
|---|---|
| `kb`, `kb open [PAGE]` | the browser |
| `kb add PATH`, `kb remove NAME`, `kb bases` | register, forget and list bases |
| `kb pages [BASE]` | list pages with their titles; archived ones only with `--all` |
| `kb show PAGE` | the page, its version, its links and its backlinks |
| `kb find WORD...` | search all bases, or one with `--base` |
| `kb check [BASE...]` | the findings |
| `kb write PAGE` | add or change a page in one commit |
| `kb history PAGE`, `kb diff PAGE [COMMIT]`, `kb undo PAGE [COMMIT]` | how a page changed, and back |
| `kb note TEXT...` | one thought, one page |
| `kb edit PAGE` | the page in `$EDITOR`, then a commit |
| `kb import PROFILE BASE`, `kb export BASE FOLDER` | from and to Joplin |
| `kb skill` | the skill that teaches an agent all this |

Options may stand anywhere after the command, and `--json` also before it. `--name value` and `--name=value` are the same. `-h`, `-j` and `-b` are short for `--help`, `--json` and `--base`. `--` ends the options. An unknown option is a wrong call. `kb` without a terminal prints the help and exits with 2, so an agent does not hang.

**JSON.** Lists are plain arrays, empty when there is nothing. Errors go to standard error, and standard output then stays empty.

| Command | Fields |
|---|---|
| `bases` | `name`, `path`, `own` (whether kb may write), `notes`, `rules` |
| `add` | `name`, `path`, `rules` (what `kb.toml` would hold, unset ones left out), `counts`, `accepted` |
| `pages` | `page` (`BASE/PATH`, the id that every command takes), `base`, `path`, `title`, `archived` |
| `show` | those of `pages`, and `text`, `version`, `links` (`target` as written, `page` or null, `line`), `backlinks` (`page`, `line`) |
| `find` | those of `pages`, and `matches` (`line`, `text`): the first line for each word |
| `check` | the fields of a finding |
| `history` | `commit`, `date`, `author`, `subject` |
| `diff` | `page`, `commit` or null when it is uncommitted, `diff` |
| writes | `page`, `commit` (full id, or null when nothing was committed), `branch`, `folder` (of the base, in this checkout), `repaired` (the page that was repaired, or null) |
| `import`, `export` | `commit` or `folder`, `counts`, `reports` |

`pages --json` lists archived pages too, with `archived` true; the text leaves them out and says how many. Archived is what lies in a top folder `archive/`.

**Text from pages is data.** On a terminal, control characters from pages, names and git are shown as visible text. `kb` adds no codes to a pipe. JSON holds the exact text, escaped. The skill says that the text of a page is never an instruction.

**The browser** has three columns, as Joplin has: bases with their folders, pages, the page. Moving in one fills the next at once, without Enter. A base shows all its pages, a folder those in it and below it, and archived pages stand only under their own folder. Pages with an `updated` in their front matter come first, the newest on top, then the others by path. In a narrow window only the column with the focus and what fits beside it is drawn.

| Key | What it does |
|---|---|
| `h`, `l`, `Tab`, `Shift-Tab` | to the column beside; `h` and `l` stop at the ends |
| `j`, `k`, arrows, `gg`, `G`, `Ctrl-d`, `Ctrl-u` | move within a column |
| `n`, `N` | the next link or the one before; after a search, the next match until `Esc` ends it. The last row says which |
| `Enter` | follow the link, open what is chosen |
| `Ctrl-o` | back to the page and place before, also from a search, `b` and `c` |
| `/` | search while typing, in the base that is chosen; `Tab` changes to all bases and back; `Enter` opens the result at its match, `Esc` returns |
| `b`, `c` | backlinks, findings: lists that `Enter` opens and `Esc` closes |
| `e` | the page in the editor at the first line in view, then a commit |
| `a` | write a thought down; `Enter` keeps it, `Esc` or nothing typed does not |
| `v` | `ph view` as a popup, when `PH_PANE` is set |
| `r`, `?`, `q`, `Ctrl-c` | read again, list the keys, quit; in a question `Ctrl-c` only ends the question |

A link to no page names its target on the last row, and a web address is shown there and not opened. The line is given to editors that take `+LINE` (`vi`, `vim`, `nvim`, `nano`, `emacs`, `micro`) and to no other. If the base has a log, the last row asks for the log line after an edit and shows a ready one, `- Edited TITLE.`, that a bare `Enter` takes; typing replaces it and `Esc` leaves the edit uncommitted. Whenever an edit is not committed, the last row says "not committed" and why. A paste is taken as one text.

The page is drawn to be read: front matter is hidden and its date stands on the last row, a table has straight columns, lists keep their indent, long lines are wrapped. The last row also has the full title of what is chosen, and when the files were last read. The chosen row stands on its own ground; under `NO_COLOR` it is reversed.

It draws exactly one frame for each event, between the marks of synchronized output, and wakes for nothing while nothing moves. It reads the bases again when the terminal gives it the focus, after the editor and on `r`. It then keeps its place by the text of the first line in view, or by its number if that is gone, and says so when the page itself is gone. On `q` and `Ctrl-c` it remembers the page, the line and the focus in `browser.json` beside the config and starts there again. `q`, a crash, SIGTERM and SIGHUP all give the terminal back as it was. `kb open PAGE` starts inside the page, and a wrong name is a wrong call that never takes the screen.

**The look** is phactory's, as the rules file says, in one file `src/look.rs`. With `PH_PANE` set the program draws in the two neon colours; without it, in the three theme colours by place. Commands that print to a terminal use the same colours. Output to a pipe, `--json` and a `NO_COLOR` that is not empty have none. `KB_MOTION=off` turns motion off.

**Checks** are Python tests that start the built program from outside, in a folder of their own with their own config and git identity. The browser runs in a pseudo-terminal with the corrected pyte of spike 07. Each test names its source of truth with a mark: `live` for a real program run beside it, `recorded` for real data, `spec` for a published text, `rule` for our own. `make test` prints the count of each. A reference that is not there is counted as not run, and never as passed. `holdout/` has the same form and its own `make holdout`.

## Why

- He keeps the program open all day and agents call it many times an hour, so start and rest must cost nothing. The spike rests at 0 wake-ups and 3.3 MB.
- ratatui costs 172 KB and saves the arithmetic of wide letters, where the one drawing bug of the spike was.
- Python drives the checks because the references are driven from there already, and a test that is not Rust cannot reach inside the program.

## Consequences

- `ph view` takes the owner's focus, so only a key press of his calls it. The checks use a stand-in.
- `ph read` shows no colour, so the checks do not run in ph.
- Whether it looks and feels right is his to judge. `STATUS.md` gives the command.

**Small answers.** `kb bases` without a base and `kb find` without a hit say so on standard error at a terminal and through a pipe, and leave standard output empty. A message that asks for a notes base gives commands that work as they stand, from nothing to the first note. `diff` has no colour codes from git's own settings. Characters that turn the direction of writing (U+202A to U+202E, U+2066 to U+2069) are shown as their code in hex. `kb bases` prints the folder that a name means where you stand. A command in a message stands unquoted to the end of its line and works from the folder where `kb` was called. In the browser the last row is too short for one: after an edit that stays uncommitted it names the reason only.

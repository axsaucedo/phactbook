# ADR-003: one Rust program, for a person and for agents

Status: accepted 2026-12-24, by the orchestrator after a separate review.

## Decision

**One program, `kb`, in Rust.** Crates: `pulldown-cmark`, `regex`, `rusqlite` (bundled, for the import only), `ratatui` with `crossterm`, `serde`, `serde_json`, `toml`, `sha2`, `unicode-normalization`, and for measuring letters and the window `unicode-width`, `unicode-segmentation` and `rustix`. The `git` program does all git work.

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

**The browser** has three columns, as Joplin has: bases and folders, pages, the page. `Tab` and `Shift-Tab` or `h` and `l` move between columns, `j` and `k` and the arrows within one, `gg`, `G`, `Ctrl-d` and `Ctrl-u` as in Neovim. In the page `n` and `N` choose a link, or the next match after a search, `Enter` follows it and `Ctrl-o` goes back. `/` searches as one types, in the base that is chosen or in all. `b` shows backlinks, `c` findings, `e` opens the editor at the line in view and comes back to the same place, `v` opens `ph view` as a popup when `PH_PANE` is set, `a` writes a thought down, `?` lists the keys and `q` quits. It draws once for each event and wakes for nothing while nothing moves. It reads the bases again when the terminal gives it the focus, after the editor and on `r`, and keeps its place, since agents write while it is open. After the editor it commits the page if the base is ours, and if a base has a log it asks for the log line on the last row.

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

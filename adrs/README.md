# Architecture of kb

These files say how `kb` is built today, one file per area. They are the single source of truth: read them before a change, and when a change alters a decision, edit that decision here in the same change. Where a file and the code disagree, the code wins and the file is fixed. The history is in git. The design record of the first version, with its research and spikes, is in `.github/adrs/001-knowledge-base/`; the source cites its spikes by number.

| File | Covers |
|---|---|
| [bases.md](bases.md) | What a base and a page are, the rules of a base, links, the findings of `kb check`, and search |
| [writing.md](writing.md) | How a write lands as one commit, editing, taking back, notes, and the way from and to Joplin |
| [program.md](program.md) | The one program: commands, exit codes, JSON, the browser and the look |
| [checks.md](checks.md) | How it is tested: where an expected answer comes from, the holdout checks, the forbidden list |

## What runs

One program, `target/release/kb`. There is no daemon, no server, no index and no cache: every call reads the files again. The state is the Markdown files of each base and their git history. Beside them is one config, `~/.config/kb/config.toml` or the file that `KB_CONFIG` names, with the list of bases, and `browser.json` beside it with the last place of the browser. `kb` starts three other programs: `git`, for all git work, your editor, and `ph view` when you press `v` in a pane of phactory.

```mermaid
flowchart LR
    person[A person] -- keys --> kb
    agent[An agent] -- commands, JSON --> kb
    joplin[(Joplin profile)] -- read only --> kb
    kb -- through git --> bases[(Bases: folders of pages in git)]
    kb <--> config[(Config: the bases, the last place)]
    kb -- files --> export[(Export folder for Joplin)]
```

## How to run it

`make` lists the targets.

| Command | Does |
|---|---|
| `make setup` | fetches the crates and the Python packages of the checks |
| `make build` | builds `target/release/kb` |
| `make run ARGS="bases"` | runs `kb` on throwaway settings in `./tmp` |
| `make lint` | formatting, compiler warnings, mistakes in Python and shell, and the forbidden list |
| `make test` | the checks in `tests/` |
| `make holdout` | the checks in `holdout/` |
| `make test-all` | both, side by side, and those that measure seconds last |
| `make pictures` | draws the pictures of `WALKTHROUGH.md` and the films of the README |
| `make clean` | removes what was built and what the checks left in `./tmp` |

## Map

| Path | Holds |
|---|---|
| `src/` | the program, one file per part; each begins with a line on what it is |
| `src/skill.md` | the text that `kb skill` prints for agents |
| `tests/` | the checks written with the program |
| `holdout/` | the checks written apart from it |
| `docs/walkthrough/` | the demo bases, the pictures and the script that draws them |
| `FORBIDDEN.md` | what may not be a dependency |
| `.github/adrs/001-knowledge-base/` | the design record of version 1 |

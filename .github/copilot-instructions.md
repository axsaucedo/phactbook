# Working in phactbook

`kb` is a terminal program for knowledge bases: folders of Markdown pages in git, read and edited by a person in a browser and by agents through commands with JSON. The repository is called phactbook, and the program, the crate and the config are called `kb`.

## Architecture

- `adrs/` is the current architecture and the single source of truth. Read `adrs/README.md` first.
- A change that alters a decision updates its file in `adrs/` in the same change, and the commit or pull request names the file and decision.
- If `adrs/` disagrees with the code, the code wins: fix the file in the same change.

## Commands

Run everything through `make`, which lists the targets. `make setup` once, then `make lint test` before a commit and `make holdout` before a merge. `make run ARGS="bases"` runs `kb` on throwaway settings in `./tmp`. `make pictures` draws the pictures of `WALKTHROUGH.md` and the films again after a change to what the program shows.

## Rules

- **Keep it simple.** The simplest thing that works. Fewer files and fewer lines win.
- **Checks come before features.** A feature arrives with checks that fail before it and pass after. A check starts the built program from outside and looks at what it does across several steps.
- **Every check names its source of truth** with one mark: `live`, `recorded`, `spec` or `rule`. Prefer the first three.
- **Never weaken, skip or delete a check to make it pass.** If you think one is wrong, say why in the commit that corrects it.
- **Do not read or edit `holdout/`** while you build the feature it checks.
- **Dependencies.** `FORBIDDEN.md` lists what may not be used, and `make lint` fails if one appears.
- **Never run `joplin` by its bare name.** It opens the real profile of whoever runs it. Use `Profile` in `tests/joplin_ref.py`, which takes only a throwaway profile in a folder named `tmp`.
- **Nothing of the person who runs it.** Checks and scripts give `kb` a named environment with its own `HOME`, `KB_CONFIG` and git identity. Temporary files go in `./tmp`.
- **Output.** Everything drawn takes its colours from `src/look.rs`. A pipe and `--json` get no colour and no control code, and a check proves it.
- **Commits.** Small, one logical change each, with a conventional subject and a body that says why and how it was verified.
- **Writing.** Short plain sentences, present tense, straight quotes, no emojis, no em-dashes, no hard-wrapped Markdown. Code comments say why, not what.

## Agent instruction files

`.github/copilot-instructions.md` is the one real file. `CLAUDE.md` and `AGENTS.md` at the root are symlinks to it. Only ever edit the real file.

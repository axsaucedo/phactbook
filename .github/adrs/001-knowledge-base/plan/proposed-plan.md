# Plan

Status: accepted 2026-12-24, by the orchestrator after a separate review.

Five phases. Each ends in something that works, on main. The feature numbers are those of the research page.

## How each phase goes

1. A holdout writer gets the intents of the phase and the ADRs, and never the source. It writes checks in `holdout/` and lists what the ADRs leave open.
2. The orchestrator answers the open points in the ADRs.
3. A builder writes the checks in `tests/`, sees them fail, and builds until they pass. The first check of every feature is a real event: a real base, a real edit, a real kill.
4. The gate: the orchestrator merges, runs `make lint test` on main, then `make holdout`. A failing holdout goes back to the builder as behaviour in words, never as the check itself.

At most two workers run at once. The holdout writer of the next phase works beside the builder of this one.

## Phases

| Phase | Ends in | Features | Outside truth |
|---|---|---|---|
| 1a. Read and check | `kb add`, `remove`, `bases`, `pages`, `show`, `check`; the Makefile with `setup`, `build`, `run`, `test`, `lint`, `count`, `holdout` | 3 to 7, 9 | lychee and ripgrep live on the wiki, on phactory's `kb/` and on made-up bases; zk's recorded list; git |
| 1b. Search and look | `kb find`, `help`, `skill`; the look of printed output | 8 | ripgrep live; the colours are the owner's rule |
| 2. Write | `kb write`, `history`, `diff`, `undo`, `note`, `edit`, and repair after a kill | 10, 11, 14 | git for what landed; real SIGKILL at each named point |
| 3. Joplin | `kb import`, `kb export` | 1, 2 | Joplin's client live on throwaway profiles |
| 4. Browser | `kb` and `kb open` | 12, 13 | Neovim live; the rest is our own rule |
| 5. Close | README, `STATUS.md`, `REPORT.md`, and one walk through all features on a fresh clone | all | |

The reading half of phase 4 is built beside phases 2 and 3, by a worker of its own, since it needs only phase 1 and all holdouts are written. Its editing half waits for phase 2. There are never more than two workers.

Phase 2 starts with what spike 06 did not try: a base in a subfolder, a linked worktree and a repository without a commit, each with a kill after the branch has moved. Phase 3 includes a kill in the middle of a second import that adds, changes and moves pages, then a repeat that ends in the same files. Phase 4 includes another process that writes a page while the browser is open.

`make run` and every check set `HOME` and `KB_CONFIG` to folders in `./tmp`, so nothing writes the owner's config. `make lint` looks for forbidden names in `Cargo.lock` and in the programs that `src/` starts.

## What makes a gate fail

- A check or a holdout fails, or a reference did not run and the report does not say so.
- A file of the owner outside this repository was written.
- `make lint` finds a forbidden name, a warning of the compiler, or text that is not formatted.

## What sends us back to research

- The import loses or changes a note that Joplin's export has right.
- A write commits or loses text of others.
- A search or check of the wiki takes over a second on a quiet machine.

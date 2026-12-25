# Learnings of phase 5

- 2026-12-25. A reviewer who built nothing found ten faults in seven and a half minutes that 661 checks and 148 holdout cases had let through. The worst: an agent at the top of a worktree wrote into main, because every check stood inside the base's folder.
- 2026-12-25. The ADR and the skill text both promised the worktree rule. A promise that is written in two places and checked in none is not kept.
- 2026-12-25. The checks of the review were written by the reviewer before anybody fixed anything, and each had to fail on main for the reason meant. One of them caught a gap in the reviewer's own trial patch.
- 2026-12-25. Git reads `:1:x.md` as stage 1 of `x.md`; `:0:PATH` is the safe form. `color.ui=false` does not override `color.diff=always`, only `--no-color` does. Git still lists the files of a tracked folder that a link has replaced.
- 2026-12-25. Two parsers with different options shift the numbers of links without any error. Now one function serves finding, drawing and export.
- 2026-12-25. A second review looked only at the import and the export and found eight more faults, all about losses that nobody is told of. The first review had left that part out and said so, which is why it was done at all.
- 2026-12-25. The notebook `Archive` and the folder `archive/` share a name and not a meaning. A rule about the pages beside a page mixed them up.
- 2026-12-25. SQLite keeps bytes in a text column. A comparison after the import that reads through the same function as the import cannot see a value that both read wrongly.
- 2026-12-25. git writes names that are not ASCII as codes, so a search for the name in its messages misses them. `rusqlite` puts the whole SQL statement into the text of an error.
- 2026-12-25. Three times a commit message of this run said that a check had passed before anybody had read the result: once the orchestrator, twice the builder. The rule against it was in the brief each time after the first. A script that commits only on exit code 0 would do more than the rule.
- 2026-12-25. Making the walkthrough found a fault that 966 checks had let through: on a terminal the export cut its own `joplin batch` commands in the middle of a long path. The checks had looked at them in a pipe only.
- 2026-12-25. A reader who did not write the walkthrough followed it from a fresh clone. All 17 steps ran, and eight places needed a change. The worst: comments behind commands. An interactive zsh does not take `#` as a comment, so `make` was asked for a target named `#`.
- 2026-12-25. `kb skill` promised `--json` for every command, and `kb open` refuses it. The first report already said that each promise of the skill text needs a check, and this one had none.
- 2026-12-25. The owner could not easily run the walkthrough: relative paths, and blocks that leaned on the shell of an earlier one. Now each block has absolute paths and begins with a fresh harbour. The first reader had missed this, because the brief told them to follow it in one shell from the right folder.
- 2026-12-25. A second reader pasted every block into a new zsh in `/`, from the last step to the first. One got stuck: `git show` waits in the pager when its text is longer than the window. A block that somebody pastes needs `git --no-pager`.

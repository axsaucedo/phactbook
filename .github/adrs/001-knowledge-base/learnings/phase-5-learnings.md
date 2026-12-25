# Learnings of phase 5

- 2026-12-25. A reviewer who built nothing found ten faults in seven and a half minutes that 661 checks and 148 holdout cases had let through. The worst: an agent at the top of a worktree wrote into main, because every check stood inside the base's folder.
- 2026-12-25. The ADR and the skill text both promised the worktree rule. A promise that is written in two places and checked in none is not kept.
- 2026-12-25. The checks of the review were written by the reviewer before anybody fixed anything, and each had to fail on main for the reason meant. One of them caught a gap in the reviewer's own trial patch.
- 2026-12-25. Git reads `:1:x.md` as stage 1 of `x.md`; `:0:PATH` is the safe form. `color.ui=false` does not override `color.diff=always`, only `--no-color` does. Git still lists the files of a tracked folder that a link has replaced.
- 2026-12-25. Two parsers with different options shift the numbers of links without any error. Now one function serves finding, drawing and export.
- 2026-12-25. A second review looked only at the import and the export and found eight more faults, all about losses that nobody is told of. The first review had left that part out and said so, which is why it was done at all.
- 2026-12-25. The notebook `Archive` and the folder `archive/` share a name and not a meaning. A rule about the pages beside a page mixed them up.

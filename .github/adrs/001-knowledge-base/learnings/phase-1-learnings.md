# Learnings of phase 1

- 2026-12-24. `make test` and `make holdout` shared one pytest folder. Run side by side, each deleted the other's files and two checks failed. Every suite gets its own folder.
- 2026-12-24. A check that git variables of the caller do not leak in passed with the protection removed. It needed a page that is tracked and ignored. A check counts only after a planted error has made it fail.
- 2026-12-24. A check that asks git for `log.md` from the top of the repository sees no history when the base is a subfolder, and stays silent. Both real bases are subfolders.
- 2026-12-24. git lists a page in conflict three times. The page list drops the copies.

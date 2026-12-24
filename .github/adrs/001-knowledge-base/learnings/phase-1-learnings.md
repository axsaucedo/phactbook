# Learnings of phase 1

- 2026-12-24. `make test` and `make holdout` shared one pytest folder. Run side by side, each deleted the other's files and two checks failed. Every suite gets its own folder.
- 2026-12-24. A check that git variables of the caller do not leak in passed with the protection removed. It needed a page that is tracked and ignored. A check counts only after a planted error has made it fail.
- 2026-12-24. A check that asks git for `log.md` from the top of the repository sees no history when the base is a subfolder, and stays silent. Both real bases are subfolders.
- 2026-12-24. git lists a page in conflict three times. The page list drops the copies.
- 2026-12-24. The holdouts of phase 1 found what 548 checks of the builder did not: `serde_json` leaves U+007F to U+009F as they are, and U+009B is a control code that some terminals obey.
- 2026-12-24. A colour that depends on the row has to count the rows that the terminal wraps by itself.

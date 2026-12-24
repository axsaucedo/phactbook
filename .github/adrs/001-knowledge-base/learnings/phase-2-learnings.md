# Learnings of phase 2

- 2026-12-24. 96 of 107 holdout cases passed at first, among them every kill and all text of others. The failures were messages that did not name what was in the way, two exit codes and a tab lost from a title. Messages need the word a person searches for.
- 2026-12-24. A copy of git's index must keep the time of the original. Otherwise git misses a change of the same length made in the same second. The writer of spike 06 did not do that.
- 2026-12-24. An empty folder can stand in for the checkout, so one `git update-index` call stores any number of pages just as `git add` would.
- 2026-12-24. A pattern for terminal codes has to take 24-bit colours out first, since their parts look like other codes.

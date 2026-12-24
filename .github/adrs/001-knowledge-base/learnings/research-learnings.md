# Learnings of the research phase

- 2026-12-24. A bare `joplin version` in the owner's shell opens his real profile, because the name is an alias. Survey tools with `type` first.
- 2026-12-24. The Joplin gate holds: 18 of 18 notes, rerun twice. The raw export silently leaves out trash, conflicts, notes without a notebook, unlinked attachments and unused tags, so the import needs the profile's own rows as a second reference.
- 2026-12-24. Joplin's command line import into a profile that has any notebook drops the notebooks of the export and puts every note in one. Every id is new on import. The way back must handle both on purpose.
- 2026-12-24. Backslash-n in a title becomes a line break on Joplin's import.
- 2026-12-24. Joplin's data API changes what it is given (coordinates, times before 1970) and downloads linked web images. Checks compare with what was stored, and made-up notes hold no web images.
- 2026-12-24. On macOS a file "exists" under the wrong letter case, and lychee inherits that. Names are compared with the folder listing.
- 2026-12-24. A copy of a base shows broken links that are not there, because links out of the folder lose their target. A base is checked where it lies.
- 2026-12-24. "Listed in the index" and "reached from the index" are two rules. Removing an index line often leaves the page reached through another page. The rules file needs the choice.
- 2026-12-24. Grades are findings per page. Per claim the wiki would give 2,309.
- 2026-12-24. zk's recorded orphan list agrees with ours, 11 of 11. It is GPL, so a check fetches it and does not commit it.
- 2026-12-24. A script that changes folder into a worktree and then removes the worktree breaks its own later commands. Use `git -C`.
- 2026-12-24. Plain `git add` and `git commit` with paths commits other people's uncommitted text in the index and the log. The write is built in a temporary index and lands by `git update-ref` with the old value.
- 2026-12-24. A git child outlives its killed parent and can still land the commit. The lock file goes to every child as its stdin, so the lock is held until that child ends.
- 2026-12-24. After the branch moves, git's old staging area would undo the write at the next plain commit. `index.lock` is held across the move.
- 2026-12-24. A log without a final newline makes `git log --numstat` count the next append as one removed line.

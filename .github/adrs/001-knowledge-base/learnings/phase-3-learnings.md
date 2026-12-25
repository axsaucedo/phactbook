# Learnings of phase 3

- 2026-12-24. git starts maintenance in the background and changes `.git` while a check compares it. The holdout home turns it off.
- 2026-12-24. The total in Joplin's `status` leaves out notes in conflict, so it cannot be the only count.
- 2026-12-24. A tight loop of commits once lost an old git object. The cause was not found.
- 2026-12-25. Joplin's import also changes ids inside code blocks: a `:/id` there gets a made-up id, and so does the same id as plain text in that note.
- 2026-12-25. Copying a live profile with the file system can fail or tear the database. SQLite's own backup is safe.
- 2026-12-25. If somebody reverts an import in git, the next import takes those notes as deleted here, and they stay away. The builder read this from the rule; the orchestrator then ran it on a made-up profile, and all 67 notes stayed away. The README says it.
- 2026-12-25. 44 of 51 holdout cases passed at first. Six stopped at one cause: the design said "a quote mark" and meant the double one, so a folder named "Ana's way back" was refused. The other was a line separator in a title.
- 2026-12-25. Two workers each brought the skill text to just under its limit of 900 words, so merging them breaks it. A budget that several share needs an owner.
- 2026-12-25. A check of the browser failed once in a long run and passed alone. It was not the load. Keys that arrive together with `e` stayed in the queue of `kb` and ran as commands after the editor closed. The orchestrator had blamed Neovim. A check that fails once is worth twenty runs alone before anybody explains it.
- 2026-12-25. A wait for a text that can be empty waits for nothing. First make sure that the text is not blank.
- 2026-12-25. A signal has to be judged when it arrives, and not when a thread gets to it.

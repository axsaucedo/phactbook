# ADR-002: every write is one commit, and Joplin is only read

Status: proposed.

## Decision

**One write is one commit.** `kb` builds the commit in a temporary index, moves the branch with a compare-and-swap, and then brings the files on disk after it. Spike 06 has the steps and the repairs. The same function lands one page, a page with its index and log line, a take-back and a whole import. Uncommitted text of others is never committed and never lost. `kb` never pushes.

**A write names what it read.** `kb show PAGE --json` gives a `version`, the blob id of the page. `kb write PAGE --read VERSION` is refused if the page is no longer that. A new page needs `--new`. The body comes from standard input. `--index LINE` and `--log LINE` go with it. When the base has an index and `complete`, a new page needs an index line; when it has a log, every write needs a log line. Without one the write is refused with the reason.

**Exit codes.** 0 is done. 1 is findings, or nothing found. 2 is a wrong call or an error. 3 is refused, and nothing has changed.

**Repair.** The next command that writes finishes or removes what a killed one left, and says which. A command that reads only reports it.

**Taking back.** `kb undo COMMIT` puts the page and its index line back as they were and adds a new log line. The old log line stays, so the log still only grows. It is refused if the page changed since.

**Notes** are pages with front matter in the format of spike 02: title, times to the millisecond, to-do state, notebooks, Joplin's id, and a hash of the page as imported. The body is kept byte for byte. File names are slugs; the exact title is in the front matter. `kb note TEXT` writes one page into the base that the config names as `notes`.

**Import.** `kb import PROFILE BASE` reads `database.sqlite` with `mode=ro` in one short transaction, and never starts the client. It refuses in WAL mode and after a crash of the client. It can run while Joplin runs. It can be repeated: what changed on one side is taken or kept, and what changed on both sides keeps ours, puts Joplin's version beside it and reports it. It ends with counts that add up to the number of notes in the profile, and compares each page it wrote with the row it came from. One import is one commit. The profile's path is always given by hand; there is no default, and nothing looks for one.

**Export.** `kb export BASE FOLDER` writes a new folder of raw files that Joplin's own import takes, and never starts the client. Everything stands under one new notebook with the time in its name. Beside the notes lie two batch files, for an empty profile and for one in use, and `kb` prints the command and the number of notes to compare. `--changed` writes only pages that are new or changed since the import. Exported notes carry `source_application: kb`, and the import leaves those out and counts them. `kb` warns about links that lead out of the export.

## Why

- `git add` and `git commit` with paths commits other people's uncommitted lines in the index and the log. A lock that refuses while those files are dirty would refuse most of the time in a base that several agents use.
- `immutable=1` and a copied database gave wrong rows during writes, and `mode=ro` never did. Joplin's own export writes to the profile.
- Joplin leaves the date of a note alone when it goes to the trash, so only a hash tells which side changed.

## Consequences

- One write takes about 40 git calls, about 1 second on a loaded machine.
- `commit-tree` signs nothing and `post-commit` hooks do not run. `pre-commit` and `commit-msg` do.
- An empty `HEAD.lock` that a killed git leaves is reported and never deleted.
- A shallow clone or a new `git init` of the notes brings notes back that were deleted here.
- The notes folder needs `.gitattributes` with `* -text`, and the import writes it.
- Coordinates, attachments, tags, conflicts, trash and encrypted notes are left out and counted.

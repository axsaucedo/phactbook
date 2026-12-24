# ADR-002: every write is one commit, and Joplin is only read

Status: accepted 2026-12-24, by the orchestrator after a separate review.

## Decision

**One write is one commit.** `kb` builds the commit in a temporary index, moves the branch with a compare-and-swap, and then brings the files on disk after it. Spike 06 has the steps and the repairs. The same function lands one page, a page with its index and log line, a take-back and a whole import. Uncommitted text of others is never committed. `kb` never pushes. Every write prints the folder, the branch and the commit.

Paths are taken from the top of the repository. The state folder is `git rev-parse --git-path kb`, so a linked worktree has its own. A repository without a commit gets its first one. A detached HEAD is refused. The journal holds a list of paths with their old and new blob ids, and the staging edits go through one `update-index --index-info`, so an import of many pages costs few git calls.

**A write names what it read.** `kb show PAGE --json` gives a `version`, the git blob id of the bytes on disk, without filters. `kb write PAGE --read VERSION` is refused if the page is no longer that. A new page needs `--new`. The body comes from standard input. `--index LINE` and `--log LINE` go with it. When the base has an index and `complete`, a new page needs an index line; when it has a log, every write needs a log line. Without one the write is refused with the reason. Input that is empty, not UTF-8 or a terminal is a wrong call.

**The index line** of a page is the first line of the index with a link that resolves to it. `--index` replaces that line. A new one goes after the last line that links to a page in the same folder, else at the end. A line without a link to the page is refused. **The log line** goes at the end. If the log has dated headings and the last is not today, `kb` adds `## YYYY-MM-DD` first.

**Editing.** `kb edit PAGE` opens the real file in `$VISUAL`, else `$EDITOR`, else `vi`, and commits what was saved. For that write the page on disk is the text being written. If the page had uncommitted changes before, or the log line is not given, the edit stays on disk uncommitted and `kb` says so. In a base that is not ours it opens the file and never commits.

**Exit codes.** 0 is done, and empty lists are done. 1 is a finding of error level, or a search that found nothing. 2 is a wrong call or an error. 3 is refused, and nothing has changed.

**Repair.** The next command that writes finishes or removes what a killed one left, and says which. A command that reads only reports it.

**Taking back.** `kb undo PAGE [COMMIT]` takes back what that commit did to that page, by default the last commit that touched it. The page and its index line go back, and a new log line is added. The old log line stays, so the log still only grows. Undoing an addition removes the page. It is refused if the page or its index line changed since. `kb diff PAGE [COMMIT]` shows the uncommitted change if there is one, else the last commit.

**Notes** are pages with front matter in the format of spike 02: title, times to the millisecond, to-do state, notebooks, Joplin's id, and a hash of the page as imported. The body is kept byte for byte. File names are slugs; the exact title is in the front matter. `kb note TEXT...` joins its words with spaces and writes one page into the notes base: the text is the body, its first 100 characters the title, and the file name the slug, with `-2`, `-3` on a clash. Without a notes base it is refused and names `kb add --notes`.

**Import.** `kb import PROFILE BASE` reads `database.sqlite` with `mode=ro` in one short transaction, and never starts the client. It refuses in WAL mode and after a crash of the client. It can run while Joplin runs. It can be repeated: what changed on one side is taken or kept, and what changed on both sides keeps ours, puts Joplin's version beside it and reports it. It ends with counts that add up to the number of notes in the profile, and compares each page it wrote with the row it came from. One import is one commit. The profile's path is always given by hand; there is no default, and nothing looks for one. A page with uncommitted changes here is left alone and reported. It is refused into a base with an index or a log, and into a repository that has a remote unless `--allow-remote` is given, since private notes could be pushed from there.

**Export.** `kb export BASE FOLDER` writes a new folder of raw files that Joplin's own import takes, and never starts the client. Everything stands under one new notebook with the time in its name. Beside the notes lie two batch files, for an empty profile and for one in use, and `kb` prints the command and the number of notes to compare. `--changed` writes only pages that are new or changed since the import. Exported notes carry `source_application: kb`, and the import leaves those out and counts them. `kb` warns about links that lead out of the export and about a backslash before a line break in a title. A target path with a quote mark is refused.

## Why

- `git add` and `git commit` with paths commits other people's uncommitted lines in the index and the log. A lock that refuses while those files are dirty would refuse most of the time in a base that several agents use.
- `immutable=1` and a copied database gave wrong rows during writes, and `mode=ro` never did. Joplin's own export writes to the profile.
- Joplin leaves the date of a note alone when it goes to the trash, so only a hash tells which side changed.

## Consequences

- One write takes about 40 git calls, about 1 second on a loaded machine.
- `commit-tree` signs nothing and `post-commit` hooks do not run. `pre-commit` and `commit-msg` do.
- An edit that somebody saves in the few calls between the last look at a file and its rename is lost from the disk. Power loss is not covered.
- An empty `HEAD.lock` that a killed git leaves is reported and never deleted.
- A shallow clone or a new `git init` of the notes brings notes back that were deleted here.
- The notes folder needs `.gitattributes` with `* -text`, and the import writes it.
- Coordinates, attachments, tags, conflicts, trash and encrypted notes are left out and counted.

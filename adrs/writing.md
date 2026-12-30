# Writing, taking back, and Joplin

Scope: `src/write.rs`, `src/change.rs`, `src/git.rs`, `src/joplin.rs`, `src/export.rs`

Every change that `kb` makes to a base is one git commit or nothing. That holds for one page, for a page with its index and log line, for a take-back and for a whole import. Joplin's profile is only ever read.

## One write is one commit, built beside the work tree

`src/write.rs` builds the commit in a temporary index, moves the branch only if it is still where it was, and then brings the files on disk after it. If the branch moved, it starts again on top of it. Uncommitted text of others is never committed. `kb` never pushes. A detached HEAD is refused. Every write prints the folder, the branch and the commit.

Why: `git add` and `git commit` with paths would commit other people's uncommitted lines in the index and the log, and a lock that refuses while those files are dirty would refuse most of the time in a base that several agents use.

## The next write repairs what a killed one left

A write keeps a journal in the folder that `git rev-parse --git-path kb` names, so each worktree has its own. The next command that writes finishes or removes what a killed one left and says which. A command that only reads names the page and changes nothing. A lock of git is removed only when it is provably ours.

Why: an agent can be killed at any call, and the base must not stay half written.

## A write names the version it read

`kb show PAGE --json` gives a `version`, the git blob id of the bytes on disk. `kb write PAGE --read VERSION` is refused with exit code 3 if the page is no longer that. A new page takes `--new`. The text comes from standard input. A version read from uncommitted text is refused, also when git was told to look away from the page.

Why: two agents that write the same page must not overwrite each other without knowing.

## The page, its index line and its log line land together

When the base has an index and `complete`, a new page needs `--index LINE`. When it has a log, every write needs `--log LINE`. Without one the write is refused with the reason. `--index` replaces the line of the index that links to the page, or adds one after the last line that links into the same folder. The log line goes at the end, under a new `## YYYY-MM-DD` heading if the log has dated headings and the last is not today. The log page itself changes only through `--log`.

Why: an index and a log that are written in a second step are forgotten, and then the base breaks its own rules.

## An edit is committed only when kb knows whose text it is

`kb edit PAGE` opens the real file in `$VISUAL`, else `$EDITOR`, else `vi`, and commits what was saved. If the page had uncommitted changes before, or a log line is needed and not given, the edit stays on disk and `kb` prints the `git` command that commits it. In a base that is not ours it opens the file and never commits.

Why: `kb` never commits a text whose author it does not know. One limit stays: what another program saves into the file while the editor is open, and the editor keeps, is committed with the edit.

## Taking back is by page

`kb undo PAGE [COMMIT]` takes back what that commit did to that page, by default the last that touched it. The page and its index line go back, and a new log line is added, so the log still grows. It is refused if the page or its index line changed since. `kb history` and `kb diff` show what there is to take back, also for a page that is gone.

Why: one import commit holds hundreds of pages, so reverting a commit is too coarse.

## A note is a page with front matter

The front matter holds the title, times to the millisecond, the to-do state, the notebooks, Joplin's id and a hash of the page as imported. The body is kept byte for byte. File names are slugs of the title. `kb note TEXT...` writes one page into the notes base, with `title`, `created` and `updated`.

Why: the hash tells which side changed since the import, which Joplin's dates do not.

## The import reads the database and never starts Joplin

`kb import PROFILE BASE` opens `database.sqlite` with `mode=ro` in one short transaction. It refuses a database in WAL mode or left by a crash. The profile is always named by hand, and nothing looks for one. One import is one commit, and none when nothing changed. It is refused into a base with an index or a log, and into a repository with a remote unless `--allow-remote` is given.

Why: Joplin's own export writes to the profile, and a copied or `immutable` database gave wrong rows while the client wrote. Private notes must not reach a remote by accident.

## An import can be repeated, and yours wins

A note that changed on one side is taken or kept. One that changed on both keeps the page here, puts Joplin's version beside it as `NAME.joplin-ID.md` and reports it. A page with uncommitted changes is left alone and reported. Notes that `kb` exported are left out and counted, unless `--with-exported` is given.

Why: a text that somebody wrote here must never be lost to a repeat.

## Nothing is lost in silence

The import ends with counts that add up to the number of notes in the profile: each note is one of `new`, `same`, `changed`, `ours`, `both`, `deleted`, `uncommitted`, `trash`, `conflict`, `encrypted`, `no_notebook` and `from_kb`. Attachments, tags and coordinates stay in Joplin and are counted. What needs a person is in `reports`, by page or by the note's id. Every page written is compared with the row it came from. The export says each key and each page that Joplin has no place for. No error holds a title or a statement of SQL.

Why: a person compares one number with Joplin's own and knows whether to trust the rest.

## The export is a folder that Joplin's own import takes

`kb export BASE FOLDER` writes raw files into a new folder and never starts the client. Everything stands under one new notebook with the time in its name. Beside the notes lie two batch files, for an empty profile and for one in use, and `kb` prints the commands. `--changed` writes only pages that are new or changed since the import. The folder `archive/` is not a notebook.

Why: under a new notebook nothing in the profile is overwritten, and taking it back means deleting that notebook.

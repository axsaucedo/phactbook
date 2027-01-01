# Bases, rules, checks and search

Scope: `src/base.rs`, `src/pages.rs`, `src/add.rs`, `src/check.rs`, `src/log.rs`, `src/find.rs`

A base is a folder of Markdown pages with a few written rules. `kb` lists its pages, resolves their links, says where the rules are broken, and searches. All of this reads the files and git each time.

## The files are the only truth

There is no database, no index file of ours and no server. Every command lists and reads the pages again.

Why: an index is a second truth that goes stale when an agent or an editor changes a file. Real bases are small enough: a whole wiki is listed, read and searched in about 55 ms, most of it git.

## One list of pages for everything

A page is a regular file that ends in `.md`, that `git ls-files -co --exclude-standard` lists, and whose path inside the base has no part that starts with a dot. In a folder without git it is every such file on disk. A file whose real path lies outside the base is not a page. Links, checks, search and lists share this list, in `src/pages.rs`. A base may be a subfolder of its repository.

Why: if search and the checks disagreed on what a page is, a finding could name a page that no list shows.

## A page is BASE/PATH

`wiki/concepts/loop.md` is a page. Where a command takes a page it also takes a path inside the base you stand in, and `.md` may be left out. Letter case must match. Several matches are an error that lists them. A base has the name of its folder, or the one given with `--name`. The title is `title` in the front matter, else the first level-one heading, else the file name.

Why: one id that every command prints and takes lets an agent pass the output of one command to the next.

## In a git worktree, a name means the checkout you stand in

The current base is the nearest folder upwards with a `kb.toml`, else the registered base that holds the folder. In another worktree of a repository with registered bases, each name means its folder in this checkout. If this branch does not have the folder, the name means the registered folder for reading, and a write is refused with exit code 3. `World` in `src/base.rs` decides this for every command.

Why: an agent on a branch must not write into the main checkout.

## Each base states its own rules, and a rule left out is not checked

The rules stand in `kb.toml` in the folder, or in the config for a folder that is not ours to change. The folder's file wins.

```toml
links = "markdown"      # or "no-extension", or "wiki"
index = "README.md"
complete = "listed"     # every page is named in the index, or "reached" from it
log = "log.md"          # may only grow
log_since = "3f2a1c9"   # accept what happened to the log before this commit
grades = ["measured", "read", "reported"]
```

A missing `links` means `markdown`. An unknown key or value, an index that is not there, a log that never existed and a `log_since` that git does not know are errors that name the file.

Why: real bases link in three ways and keep different things, so one fixed rule set would call a healthy base broken. A typo must not switch a check off in silence.

## kb writes only into a base that has its own kb.toml

All other bases are read and checked. `kb add PATH` registers a folder that has a `kb.toml`. For any other folder it prints a proposal with the counts behind it and changes nothing. `--accept` stores the proposal in the config, and `--accept --own` writes it into the folder and commits it. `--notes` makes the base the one that `kb note` writes to.

`kb` changes only the lines in the config that have to change, with `toml_edit`. With a base that is removed go the lines and comments inside it and the comment right above it, and with rules that move into the folder those above them. All other comments stay, and so do the order, the blank lines and the line ends. Where that can't be done, as with a base in `base = [{ ... }]`, `kb` says so and changes nothing.

Why: a `kb.toml` in the folder is the owner's word that `kb` may commit there.

## Findings

`kb check` prints findings as `file:line: message`, and as JSON with `base`, `file`, `line`, `rule`, `severity` and `message`. The rules are `broken-link`, `log-rewritten`, `not-listed`, `not-reached`, `no-links-to`, `ungraded`, `not-text` and `not-checked`. `broken-link` and `log-rewritten` are errors and give exit code 1. All others are notes. The index and the log are never reported for being unlisted, unreached, unlinked or ungraded, and `no-links-to` is reported only in a base with an index. A base that cannot be read is named on standard error, the others still answer, and the exit code is 2. The last line says that the shape was checked and not whether a claim is true.

Why: only the two errors are surely wrong. The rest is for a person to look at.

## Links resolve by one rule for each style

Names are compared letter for letter with the folder listing. Raw HTML and anchors are not checked. A Joplin link `:/id` is broken only if no page carries that id.

Why: a link that works on a file system that ignores letter case breaks on one that does not.

## The log only grows, by our own walk of its versions

`src/log.rs` walks the versions of the log in git and reports a line that is gone or changed. Putting the line back clears it. A shallow clone or a folder without git gives a `not-checked` note.

Why: git's count of removed lines gives a wrong answer for moved and re-added lines.

## A page that states a number needs a grade

With `grades` set, a page is reported when it states a number and carries none of the grade words as a mark. A mark in a heading counts.

Why: a base kept by agents should say how each number is known. `kb` checks that the mark is there, not that it is true.

## Search has no options

`kb find WORD...` gives the pages that hold every word, in any letter case, on any line or in the file name. A quoted phrase is one word. It covers all registered bases, or one with `--base`. Pages whose name holds every word come first. A letter with an accent stored as two characters is not found by typing it as one.

Why: its answer can then be compared with ripgrep's, page for page.

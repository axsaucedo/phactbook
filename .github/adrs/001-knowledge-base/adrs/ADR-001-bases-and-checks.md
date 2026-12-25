# ADR-001: a base is a folder of pages with its own rules

Status: accepted 2026-12-24, by the orchestrator after a separate review.

## Decision

A base is a folder of Markdown pages with a few written rules. The files are the only truth. There is no database, no index file of ours and no server. Personal notes are a base with almost no rules.

**Pages.** A page is a regular file that ends in `.md`, that `git ls-files -co --exclude-standard` lists, and whose path inside the base has no part that starts with a dot. In a folder that is not in git, a page is every such file on disk. Links, checks, search and lists share this one list. A base may be a subfolder of its repository.

**Names.** A page is `BASE/PATH`, for example `wiki/concepts/loop.md`. Where a command takes a page it also takes a path inside the base you stand in, and `.md` may be left out. Letter case must match. A short path counts from the folder you stand in, else from the top of the base. Several matches are an error that lists them. Where a command takes a base it takes a name or a folder, so `kb check .` works. A registered name wins over a folder of that name. A base has the name of its folder, or the one given with `--name`. A name holds no slash. `kb` expands a leading `~/` itself, also in the config, and stores absolute paths.

**Where you stand.** The current base is the nearest folder upwards with a `kb.toml`, up to the top of the repository, registered or not; else the registered base that holds the folder. If you stand anywhere in another worktree of a repository that has registered bases, the name of each of them means its folder in this checkout, if that folder is here. If it is not, because this branch does not have it, the name still means the registered folder for reading, and a write there is refused with 3, since it would land on another branch. This holds at the top of the worktree too, and for every command. A base that you stand in and that is not registered keeps its name, unless a registered one has it: then it is `NAME-2`, and so on, so that a name never means two pages. So an agent in a worktree does not write into the main checkout. `find`, `pages` and `check` without a base still cover all registered bases, with this checkout in place of the registered one.

**The title** is `title` in the front matter if it is not empty, else the first level-one heading as plain text, else the file name without `.md`.

**Rules.** They stand in `kb.toml` in the folder, or in the tool's own config for a folder that is not ours to change. `kb` writes only into a base whose folder holds a `kb.toml`. All other bases are read and checked.

```toml
links = "markdown"      # or "no-extension", or "wiki"
index = "README.md"     # none if left out
complete = "listed"     # every page is named in the index, or "reached" from it; not checked if left out
log = "log.md"          # may only grow; not checked if left out
log_since = "3f2a1c9"   # accept what happened to the log before this commit
grades = ["measured", "read", "reported"]   # not checked if left out
```

A missing `links` means `markdown`. Grades are written as the bare word, `src` for `[src]`. An unknown key or value, an index that is not there, a log that never existed, and a `log_since` that git does not know are errors that name the file, so a typo cannot switch a check off. The folder's `kb.toml` wins over the config.

**Registering.** The config is `~/.config/kb/config.toml`, or the file that `KB_CONFIG` names. It lists each base with its name and path. `kb add PATH` registers a folder that has a `kb.toml`. For any other folder it prints a proposal with the counts behind it, and changes nothing. `kb add PATH --accept` stores that proposal in the config, and `--accept --own` writes it as `kb.toml` into the folder and commits it. That works on an empty folder too, which is how a new base begins. In a folder without git `--own` is refused and says to run `git init`. With an index, the proposal for `complete` is `reached`, and the counts for both are shown. If the log has lost lines already, the proposal names the commit for `log_since`. `--notes` makes the base the one that `kb note` writes to. Adding the same folder again changes nothing, or its name if `--name` says another. A name that another folder has is refused, with the hint to use `--name`. An empty base is valid.

**Links** resolve as spike 04 defines them, one rule for each of the three styles. Names are compared letter for letter with the folder listing. Raw HTML and anchors are not checked. A link `:/id` of Joplin counts as broken only if no page carries that id.

**The log only grows** by our own walk of its versions (spike 05), not by numstat. A lost line can be cleared by putting it back.

**Grades.** A page is reported when it states a number and has no grade mark. The exact rule is in spike 04, with two additions: a mark in a heading counts, and an opening bracket is `(` or `[` in the text itself, not the one of a link.

**Search.** `kb find WORD...` gives the pages that hold every word, in any letter case, on any line or in the file name. A quoted phrase is one word. There are no options for matching. It covers all registered bases, or one with `--base`. Pages whose name holds every word come first, then in the order of the bases, then by path. Archived pages are found too.

**Findings** read `file:line: message`, and as JSON have `base`, `file`, `line`, `rule`, `severity` and `message`. The rules are `broken-link`, `log-rewritten`, `not-listed`, `not-reached`, `no-links-to`, `ungraded`, `not-text` for a page that is not UTF-8, and `not-checked`. A finding stands on the line of its link, or on line 1 when it is about the whole page. The index and the log are never reported by the three rules about being listed, reached and linked, nor by the one about grades. `no-links-to` is only reported in a base with an index, or every private note would be one. Listed means that the index links to it. `broken-link` and `log-rewritten` are errors and make `kb check` exit with 1. All others are notes. A base whose folder is gone or whose rules are wrong is named on standard error, the others still run and print their results, and the exit code is 2; `kb find` does the same. The last line of the output says that the shape was checked and not whether a claim is true.

## Why

- One fixed rule set would call a healthy base broken: the real ones link in three ways.
- All eight bases together are 6 MB. The whole wiki is listed, read and searched in about 55 ms, most of it git.
- `listed` and `reached` differ on real bases: the wiki has 46 pages that break the first and 11 that break the second.
- A proposal rests on two real bases, so a person accepts it.

## Consequences

- lychee, ripgrep and zk's recorded list check the parts they are right about. Letter case, raw HTML, grades and the log rest on our own rule, and the checks say so.
- A letter with an accent stored as two characters is not found by typing it as one.
- A shallow clone or a folder without git gives a `not-checked` note for the log, also when `log_since` lies before the cut.

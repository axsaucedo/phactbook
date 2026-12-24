# ADR-001: a base is a folder of pages with its own rules

Status: proposed.

## Decision

A base is a folder of Markdown pages with a few written rules. The files are the only truth. There is no database, no index file of ours and no server. Personal notes are a base with almost no rules.

**Pages.** A page is a regular file that ends in `.md`, that `git ls-files -co --exclude-standard` lists, and whose path inside the base has no part that starts with a dot. In a folder that is not in git, a page is every such file on disk. Links, checks, search and lists share this one list. A page is named `BASE/PATH`, for example `wiki/concepts/loop.md`.

**Rules.** They stand in `kb.toml` in the folder, or in the tool's own config for a folder that is not ours to change. `kb` writes only into a base whose folder holds a `kb.toml`. All other bases are read and checked.

```toml
links = "markdown"      # or "no-extension", or "wiki"
index = "README.md"     # none if left out
complete = "listed"     # every page is named in the index, or "reached" from it; not checked if left out
log = "log.md"          # may only grow; not checked if left out
log_since = "3f2a1c9"   # accept what happened to the log before this commit
grades = ["measured", "read", "reported"]   # not checked if left out
```

**Registering.** The config is `~/.config/kb/config.toml`, or the file that `KB_CONFIG` names. It lists each base with its name and path. `kb add PATH` registers a folder that has a `kb.toml`. For any other folder it prints a proposal with the counts behind it, and changes nothing. `kb add PATH --accept` stores that proposal in the config, and `--accept --own` writes it as `kb.toml` into the folder.

**Links** resolve as spike 04 defines them, one rule for each of the three styles. Names are compared letter for letter with the folder listing. Raw HTML and anchors are not checked. A link `:/id` of Joplin counts as broken only if no page carries that id.

**The log only grows** by our own walk of its versions (spike 05), not by numstat. A lost line can be cleared by putting it back.

**Grades.** A page is reported when it states a number and has no grade mark. The exact rule is in spike 04.

**Search.** `kb find WORD...` gives the pages that hold every word, in any letter case, on any line or in the file name. A quoted phrase is one word. There are no options for matching. Pages whose name matches come first, then by path.

**Findings** read `file:line: message`, and as JSON have `base`, `file`, `line`, `rule`, `severity` and `message`. The rules are `broken-link`, `log-rewritten`, `not-listed`, `not-reached`, `no-links-to`, `ungraded` and `not-checked`. `broken-link` and `log-rewritten` are errors and make `kb check` exit with 1. All others are notes. The last line of the output says that the shape was checked and not whether a claim is true.

## Why

- One fixed rule set would call a healthy base broken: the real ones link in three ways.
- All eight bases together are 6 MB. The whole wiki is listed, read and searched in about 55 ms, most of it git.
- `listed` and `reached` differ on real bases: the wiki has 46 pages that break the first and 11 that break the second.
- A proposal rests on two real bases, so a person accepts it.

## Consequences

- lychee, ripgrep and zk's recorded list check the parts they are right about. Letter case, raw HTML, grades and the log rest on our own rule, and the checks say so.
- A letter with an accent stored as two characters is not found by typing it as one.
- A shallow clone or a folder without git gives a `not-checked` note for the log.

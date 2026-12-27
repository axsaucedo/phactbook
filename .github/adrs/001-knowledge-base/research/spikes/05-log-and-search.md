# Spike 05: the log and search

**The claim.** `git log --numstat` shows whether a log only grew, and a plain search with ripgrep's answers can be written small.

**The result.** The first half is wrong, the second holds. Plain numstat gives the wrong answer in 21 of 41 planted cases, and with every useful option still in 9. A rule of our own, about 70 lines of Python and only the git program, is wrong in 4, all named below. For search, a rule with no options gives the same pages as ripgrep in 191 of 191 queries on each of the two real bases. No index is needed: one search of the wiki takes about 55 ms, most of it git listing the files.

## What was run

git 2.54.0 (Apple), ripgrep 15.1.0, Python 3.13, Rust 1.95 with `regex` 1.13.2. Scripts are in [05-log-and-search/](05-log-and-search/). The right answers are our own rule, written into the scripts beside each case. Two things changed after a first run. Our log rule first compared every old version with the file, which made a repair a finding, so it was rewritten and two cases about repairs were added. The ripgrep command first picked pages with `-t`, which brought a hidden page in. The real bases were only read: the software-factories wiki at `5e5c654` and phactory's `kb/` at `7f631bc`.

From the worktree root, with `S` set to this folder's `05-log-and-search`, `WIKI` and `KB` to the two bases, and `F` to `tmp/target/release/find`:

~~~sh
CARGO_TARGET_DIR=$PWD/tmp/target cargo build --release -j2 --manifest-path $S/find/Cargo.toml
python3 $S/log_grows.py cases tmp/logs
python3 $S/log_grows.py check REPOSITORY PATH/TO/log.md
python3 $S/search.py cases $F tmp/search
python3 $S/search.py real $F $WIKI
python3 $S/search.py real $F $KB
python3 $S/timing.py $F $WIKI
~~~

## 1. The log only grows

> **The lines of a log** are its lines without space at both ends, without the empty ones, from the first second-level heading on. If there is no such heading, all of them.
>
> **One version keeps another** if every line of the old one is in the new file, in the same order. New lines may stand anywhere.
>
> **What must be kept** is worked out along the history, oldest first. A commit whose log keeps everything its parents needed takes their place. A commit that loses a line does not count, and what its parents needed stays needed.
>
> **The log only grows** if the file on disk now keeps everything that HEAD needs.

How a program asks git:

- `git rev-list --full-history --parents --topo-order --reverse HEAD -- LOG` gives the commits and their parents. These commands do not follow the owner's `log.*` and `diff.*` settings.
- One `git cat-file --batch` gives every version as stored. Line-end filters and `.gitattributes` play no part.
- Where the log appears for the first time, `git diff-tree -r -M --diff-filter=R --name-status COMMIT^ COMMIT` says whether it had another name. If so, go on with the old name from the parent.
- Read the working file straight from the disk, not through `git diff`.

What follows from it:

- **Newest first or newest last does not matter,** and needs no setting. The wiki's log is newest last, by day, and says so in its second line. No real log with the newest entry on top was at hand, so that is tested on made-up logs only.
- **The final newline does not matter.** Text glued to a last line that had none is a finding, because it does change that line.
- **A typo is free until the commit.** After it, a fix is a finding, also on the same day. A grace period would let an agent rewrite a whole day, and commit dates can be set freely. Fix it with a new line.
- **A finding can be cleared** by putting the old line back. Numstat would report it for ever.
- **A past that cannot be put back** needs one setting, a commit to start from (`log_since`). It works in one planted case. The research page counts real bases whose logs were rewritten, so they need it.
- The walk names the commit that lost the line, which is what a person wants to see.
- Merging two branches that both add is fine in either order.

### Planted cases

"All options" is `--follow`, then `--full-history -m`, then `git diff HEAD`, each with `--text --ignore-space-at-eol --ignore-blank-lines`. A dash in place of a count is taken as nothing removed.

| What happens | Right answer | plain numstat | numstat, all options | our rule |
|---|---|---|---|---|
| an entry is added at the end | ok | ok | ok | ok |
| the same, uncommitted | ok | ok | ok | ok |
| a new line is written and its typo fixed before the commit | ok | ok | ok | ok |
| newest first: a day is added at the top | ok | ok | ok | ok |
| newest first: an entry is added to the top day | ok | ok | ok | ok |
| append to a log without a final newline | ok | **false alarm** | ok | ok |
| only the final newline is added | ok | **false alarm** | ok | ok |
| Unix line ends become Windows ones | ok | **false alarm** | ok | ok |
| empty lines are tidied | ok | **false alarm** | ok | ok |
| the text above the first entry is reworded | ok | **false alarm** | **false alarm** | ok |
| two branches add, the merge keeps both | ok | ok | ok | ok |
| the log is renamed | ok | ok | ok | ok |
| the log is renamed and grows in one commit | ok | ok | ok | ok |
| an old entry is changed, and put back later | ok | **false alarm** | **false alarm** | ok |
| the same, and entries were added in between | ok | **false alarm** | **false alarm** | ok |
| the same, and an entry added in between is lost | finding | finding | finding | **missed** |
| an old entry is changed | finding | finding | finding | finding |
| a typo is fixed the same day, after the commit | finding | finding | finding | finding |
| words are added to an old line | finding | finding | finding | finding |
| an old entry is removed | finding | finding | finding | finding |
| one of two equal lines is removed | finding | finding | finding | finding |
| two entries change places | finding | finding | finding | finding |
| the last commit to the log is reverted | finding | finding | finding | finding |
| new text is glued to a last line without newline | finding | finding | finding | finding |
| an old entry is changed, uncommitted | finding | **missed** | finding | finding |
| the same, staged | finding | **missed** | finding | finding |
| the same, and git is told to look away (assume-unchanged) | finding | **missed** | **missed** | finding |
| the log is deleted, uncommitted | finding | **missed** | finding | finding |
| the log is deleted and begun anew | finding | finding | finding | finding |
| an old entry is changed on a branch, then merged | finding | finding | finding | finding |
| the merge commit itself changes an old entry | finding | **missed** | finding | finding |
| the merge drops the other branch's entry by hand | finding | **missed** | finding | finding |
| the merge drops the other branch (-s ours) | finding | **missed** | finding | finding |
| the log is renamed and an old entry changed | finding | **missed** | finding | finding |
| changed before a rename | finding | **missed** | finding | finding |
| the log is marked -diff, and an old entry changed | finding | **missed** | **missed** | finding |
| a NUL byte is added, and an old entry changed | finding | **missed** | **missed** | finding |
| the log is renamed and mostly rewritten | finding | **missed** | **missed** | **missed** |
| the old log is moved to an archive page, a new one begun | finding | finding | finding | finding |
| an entry is slipped into an old day | finding | **missed** | **missed** | **missed** |
| the commit is amended, so history never shows the old line | finding | **missed** | **missed** | **missed** |

wrong of 41: plain 21, all options 9, our rule 4

**Where our rule is wrong, and what to do:**

- *An entry added while the log was broken, then lost by the repair.* The check was failing all that time. Accept.
- *Renamed and mostly rewritten in one commit.* git sees no rename below half the lines alike. Accept.
- *An entry slipped into an old day.* Nothing old is lost, and a merge does the same quite rightly. Accept; the rule is "nothing is lost", not "only added at the end".
- *An amended commit.* No longer in the history. Accept.

A shallow clone cuts the history and hides faults. `git rev-parse --is-shallow-repository` tells, and the check must then say that it saw only part. The same goes for a base that is not in git. Neither was tried here.

Moving old entries to an archive page is a finding. Such a base starts again with `log_since`.

**On real logs:** the wiki's has 31 commits and loses nothing, by all three checks. This repository's `DECISIONS.md`, taken as if it were a log, loses 5 lines, in `7501c9e` and `2251a2e`. Those are the entries copied in from another run by mistake and a placeholder, so the rule fires on a real history too.

**For the checks:** numstat stays a reference for the simple committed cases, where it agrees. For the rest the source of truth is our own rule, and the tests must say so.

## 2. What a search is

> `kb find WORD...` prints the pages that hold **every** word. A word is plain text, not a pattern, and may be part of a longer word. Letter case never matters. A word counts if it stands on one line of the page, front matter included, or in the page's file name without `.md`. The words may stand on different lines. A quoted argument with spaces is one word: `kb find "only grows" log`.
>
> **A page** is a regular file that ends in `.md`, that `git ls-files -co --exclude-standard` lists, and whose path inside the base has no part that starts with a dot. A symbolic link is not a page.
>
> **The bytes** are searched as they are. Only a file that starts with a UTF-16 mark is turned into UTF-8 first.
>
> No word, an empty word, or a word with a line break is an error.

There are no options for matching. `--base` and `--json` are the only ones needed. In the browser the same words are typed in one line, split at spaces, with quotes for a phrase.

Why these defaults, measured:

| Choice | wiki, 169 pages | `kb/`, 16 pages |
|---|---|---|
| Smart case would lose pages for this many capitalised words | 1,749 of 2,311 | 193 of 263 |
| of these, more than half of the pages | 1,484 | 132 |
| 300 pairs of words, each taken from one page: pages that hold both | 4,912 | 729 |
| the same, both on one line | 876 | 135 |
| Words of file names that the page's own text lacks | 17 of 350 | 2 of 21 |

- **Never smart case.** `Search` finds 123 pages of the wiki in any case and 14 as typed. A person who types a capital does not expect that.
- **Whole page, not one line.** One line loses four of five pages.
- **File names count,** because the title of an imported note may stand nowhere else. Folder names do not: a word like the folder's name would find everything in it. If the import puts titles in the front matter, they are found there too.
- Front matter also means that a word like `created` finds every imported note. That is what an exact search does.

### The same set from ripgrep

For each word, from the base folder, the union of two lists. Then the intersection over the words.

~~~sh
rg --no-config --no-ignore-dot --text -l -i -F -e WORD .       # keep only paths that end in .md
rg --no-config --no-ignore-dot --files .                       # keep only .md, then match WORD against the bare names
~~~

191 of 191 queries agree on the wiki and on `kb/` (41 single words and phrases, 150 random pairs and triples, fixed seed). 88 and 78 of them find something. The queries with no result weigh little.

Traps in starting it:

- **`-g '*.md'` and `-t` with a type bring hidden files back,** and `-g` ignored ones too. So take the whole list and pick by name.
- Always give a path. Without one, rg reads its standard input when that is not a terminal.
- Exit 1 means nothing found, exit 2 an error. A word with a line break is exit 2.
- An empty word finds every page.

ripgrep uses the same `regex` library as our program. For letter case in Unicode the two are therefore not independent; those rows below rest on the hand-written answers.

## 3. Where ripgrep and a naive search differ

"Naive" reads each page as UTF-8, skips it if that fails, and lowers both sides. Bold is what our rule calls wrong.

| Page | Our rule | rg -i -F | rg, as the reference | naive | ours |
|---|---|---|---|---|---|
| plain.md | found | found | found | found | found |
| upper.md | found | found | found | found | found |
| lower.md | found | found | found | found | found |
| crlf.md | found | found | found | found | found |
| nul-before.md | found | **not found** | found | found | found |
| nul-after.md | found | **not found** | found | found | found |
| latin1.md | found | found | found | **not found** | found |
| latin1-word.md | not found | not found | not found | not found | not found |
| utf16le.md | found | found | found | **not found** | found |
| utf16be.md | found | found | found | **not found** | found |
| utf16-nobom.md | not found | not found | not found | not found | not found |
| utf8bom.md | found | found | found | found | found |
| umlaut.md | found | found | found | found | found |
| sigma.md | found | found | found | found | found |
| sigma-inside.md | found | found | found | **not found** | found |
| sharp-s.md | not found | not found | not found | not found | not found |
| capital-sharp-s.md | found | found | found | found | found |
| dotted-i.md | not found | not found | not found | not found | not found |
| kelvin.md | found | found | found | found | found |
| decomposed.md | not found | not found | not found | not found | not found |
| two-lines.md | not found | not found | not found | not found | not found |
| regex.md | found | found | found | found | found |
| regex-not.md | not found | not found | not found | not found | not found |
| dash.md | found | found | found | found | found |
| front.md | found | found | found | found | found |
| name-needle25.md | found | **not found** | found | **not found** | found |
| needle26/page.md | not found | not found | not found | not found | not found |
| notes.txt | not found | **found** | not found | not found | not found |
| UPPER-EXT.MD | not found | **found** | not found | not found | not found |
| .hidden.md | not found | not found | not found | not found | not found |
| .folder/page.md | not found | not found | not found | not found | not found |
| ignored.md | not found | not found | not found | not found | not found |
| tracked-ignored.md | found | **not found** | **not found** | found | found |
| dot-ignore.md | found | **not found** | found | found | found |
| untracked.md | found | found | found | found | found |
| link.md | not found | not found | not found | not found | not found |

Which side is right for us:

| Case | Right for us |
|---|---|
| A NUL byte | rg with `--text`. Without it rg does not report the page, before or after the match. |
| UTF-16 with a mark | rg. Six lines of code. Without a mark nobody finds it. |
| Not UTF-8 | rg: search the bytes. The words in ASCII are found, the broken ones not. |
| Windows line ends | no difference |
| Letter case | rg. Lowering text turns a Greek sigma at the end of a word into another letter and misses matches. `ß` is not `ss`, and `İ` is not `i`, on either side. |
| é as one or as two characters | Neither finds the other form. No page of the two bases has the split form, so version 1 leaves it. |
| Hidden files and folders | rg: not pages, as in spike 04 |
| Ignored files | git's list. rg leaves out a page that is committed although `.gitignore` names it. This is the one place where the reference is wrong for us. |
| `.ignore` files | ours: they are rg's own idea, so `--no-ignore-dot` |
| `.MD`, symbolic links | not pages |

A page that is not UTF-8, or has a NUL byte, is worth a line in `kb check`. The two bases have no page with a NUL byte, a carriage return or split letters.

## 4. Time without an index

A new process each time, 15 in a row, load average above 100, so the best and the median count.

| | wiki, 169 pages, 1.4 MB | ten copies, 1,690 pages, 14 MB |
|---|---|---|
| our program, wall | 41 ms best, 55 median | 111 best, 197 median |
| our program, CPU | 30 ms | 110 ms |
| rg, wall | 24 ms best, 43 median | 94 best, 112 median |
| `git ls-files` alone, wall | 27 ms best, 44 median | 33 best, 47 median |
| inside: list, read, one search | 30, 13, 0.5 ms | 50, 87, 1.2 ms |

Matching costs next to nothing. Reading is the rest, on one thread and with the files already in memory. A browser that keeps the text can search at every key press. The ten copies are made with `rsync` in `tmp/big`. The first read from a cold disk was not measured.

## What it means for the design

1. **The check for the log is our own walk, not numstat.** The page's line "any removed line is a finding" does not hold.
2. `kb.toml` needs `log` and, for bases with a past, `log_since`. It does not need to say which end is the newest.
3. Search has no options and no index, and needs only the `regex` crate.
4. Links, checks and search should share one list of pages, the one above. Spike 04 did not say what happens to ignored files; this list leaves them out.
5. The order of the results has no reference. The simplest is pages whose name matches first, then by path. Not tried.

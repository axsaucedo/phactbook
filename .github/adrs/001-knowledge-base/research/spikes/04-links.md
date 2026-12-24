# Spike 04: links, orphans, grades and proposed rules

**The claim.** lychee is a right reference for broken links, a page's rules for links, index and grades can be written down exactly, and a base can propose its own rules from what it holds.

**The result.** Mostly yes. lychee is right in 75 of 84 awkward Markdown cases, and the 9 others are known by name below. On both real bases it agrees exactly with two parsers and with `base_check.py`. For links without `.md` and for wikilinks it is right only with extra options, and less often. The grade rule works per page and is far too noisy per claim. The proposals match the rules written by hand in 24 of 24 answers, on only two real bases.

## What was run

lychee 0.24.2, pulldown-cmark 0.13.6 (`mdlinks/`, a throwaway program), markdown-it-py 4.0.0 as a second parser, and a copy of the wiki's `base_check.py` without its sweep. Scripts are in [04-links/](04-links/). The cases and their answers ([cases.py](04-links/cases.py)) and the rules by hand ([rules-by-hand.md](04-links/rules-by-hand.md)) were committed before any tool read the bases.

| Base | Commit | State |
|---|---|---|
| software-factories wiki, 169 pages | `5e5c654456318b7b55e555f2f544ed557c086220` | clean, copied once to `./tmp/sf/research` |
| phactory's `kb/`, 16 pages | `7f631bcf215b42798e859f74613633bfb52054ea` | clean, copied once to `./tmp/am/kb` |
| zk's sample notebook | `6b290378f1fe95ca92f0cfaf4bf943778d60f809` | fetched to `./tmp/zk`, not committed, GPL |

Run from the worktree root, with `S` set to this folder's `04-links` and `M` to `tmp/target/release/mdlinks`:

~~~sh
CARGO_TARGET_DIR=$PWD/tmp/target cargo build --release -j2 --manifest-path $S/mdlinks/Cargo.toml
python3 $S/cases.py tmp/made
uv run --with markdown-it-py==4.0.0 python $S/compare.py made tmp/made $M
uv run --with markdown-it-py==4.0.0 python $S/compare.py real tmp/sf/research $M
python3 $S/convert.py tmp/sf/research tmp/conv
python3 $S/propose_bases.py tmp/gen
python3 $S/analyse.py $M propose tmp/sf/research tmp/am/kb tmp/gen/gen-wiki tmp/gen/gen-noext tmp/gen/gen-notes tmp/gen/gen-decoy
python3 $S/analyse.py $M orphans tmp/sf/research markdown README.md
python3 $S/analyse.py $M claims tmp/sf/research markdown measured,read,reported README.md,log.md
~~~

## Broken links on the real bases

| Base | lychee | base_check | pulldown-cmark | markdown-it-py | The same set |
|---|---|---|---|---|---|
| wiki | 100 | 100 | 100 | 100 | yes, page and target |
| `kb/`, read in place | 0 | 0 | 0 | not run in place | yes |

The research page says 97 for the wiki. The wiki has grown from 159 to 169 pages since, and all 100 are in `reports/`. A copy of `kb/` alone shows 28 broken links, all to files outside the folder, so **a base must be checked where it lies, or links that leave it must be told apart**.

lychee with `--include-fragments` finds no broken anchor in the wiki.

## Where lychee --offline is right and wrong

Options used: `--offline --no-ignore --hidden --root-dir BASE --format json -vv`. Answers come from CommonMark and GFM, from RFC 3986, or from our own rule (HOUSE), as marked in `cases.py`.

**Wrong, or different from our rule, in Markdown style (9 of 84):**

| Case | lychee | Our answer | Source |
|---|---|---|---|
| `[x]()` | broken | ok, it is the same page | RFC 3986 |
| `[x](sub\page.md)` | ok, takes the backslash as a slash | broken | RFC 3986 |
| `[x](case.md)` for `Case.md` | ok, because this Mac's disk ignores case | broken | ours |
| decomposed é for a composed file name | ok, the disk again | broken | ours |
| `[x](plain.md/)` | ok | broken | ours |
| `<a href="missing.md">` | broken | not a link we read | ours |
| `<img src="missing.png">` | broken | not a link we read | ours |
| a link inside front matter | broken | not a link | ours |
| a page that is not UTF-8 | skips it without failing | broken | ours |

**Right, in every case tried:** inline, reference, shortcut and unused reference links; undefined references; titles; angle brackets; spaces raw and encoded; percent signs raw and encoded; plus signs; parentheses; `?` and `#`, raw and encoded; an encoded slash; `..` through a missing folder; code spans, fences and indented code; HTML comments and HTML blocks; Markdown inside `<details>`; images, and images inside links; tables; footnotes; Windows line ends; folders, also empty; links from the root and out of the base; http, mailto and `//host`; `[[x]]` left as text; anchors when asked with `--include-fragments`.

**How it must be started:**

- Without `--no-ignore` it leaves out what `.gitignore` names, and without `--hidden` it leaves out dot folders.
- It never read `UP.MD` (capital extension) or a symbolic link to a page.
- Its JSON lists the good links only when `-vv` is given. It counts bare web addresses as links, so totals differ (2,376 against 954). Compare broken sets, not totals.
- The same broken target twice on a page is two findings with two lines, as in our parser.

**Links without `.md`** (`--fallback-extensions md`): right in 14 of 18. Wrong: `[x](v1.2)` for `v1.2.md` is called broken, `[x](plain/)` is called ok, an image that points at a page is called ok, and letter case as above.

**Wikilinks** (`--include-wikilinks --base-url file://BASE/`): right in only 12 of 30, because it wants the `.md`. With `--fallback-extensions md` as well, 25 of 30. Wrong then: `[[nodir/page]]` is ok because it looks for the last part of the name anywhere; `[[sub]]` is ok for a folder; `[[v1.2]]` is broken; `[[#Here]]` is not seen; front matter is read.

These two styles were tested **only on bases made here**. One of them is the wiki with its links rewritten by `convert.py`. There our parser finds the same 100 broken links in both styles. lychee finds 100 of 100 without `.md`, and **only 10 of 100 as wikilinks**, for the reason above.

**For the checks:** use lychee as the live reference for Markdown and for links without `.md`, minus the cases named here. For wikilinks use it only where the name is given without a folder. The rest is our own rule.

`base_check.py` is right in 58 of 84 Markdown cases. It misses reference links and images, trips over parentheses and spaces, and reads links in HTML and in some code. That it agrees on the real bases shows how plain their links are. It is not a reference.

pulldown-cmark with our resolving gives the hand answer in 84 of 84, 30 of 30 and 18 of 18. The same worker wrote both, so the independent evidence is lychee and markdown-it-py. The latter gives 80 of 84, and its 4 differences are the links from the root and out of the base, which that script does not follow.

## How a link resolves

One rule for all three, then what differs.

> **Markdown.** Links and images are those CommonMark finds, with tables, footnotes and front matter known. Raw HTML is not read. A target with a scheme or a leading `//` is external and not checked. Cut the target at the first `?` or `#`, then decode percent signs; a percent sign without two hex digits stays. Nothing left means this page. A leading `/` starts at the base, anything else at the page's folder. Fold `.` and `..` as text. The link is good if a file has exactly that name, letter for letter, or a folder has. With a slash at the end it must be a folder. A link to a folder leads to the `index.md` or `README.md` in it.

> **Links without .md.** As Markdown. If no file has that name, and the target is not an image and does not end in a slash, try the name with `.md` added. This comes before looking for a folder.

> **Wikilink.** `[[target|label]]`. Cut the target at the first `|` or `#` and trim it. Nothing left means this page. The link is good if a file's path in the base ends with `target.md`, or else with `target`, beginning at a folder boundary, in any letter case. If several match, the one with the fewest folders wins, then the shortest. Markdown links in such a base follow the Markdown rule.

Notes for the build:

- Compare names with the folder listing, never with the disk's own "does it exist": macOS says yes to the wrong case, and Linux and GitHub do not.
- A link out of the base can only be asked of the disk, so letter case is not checked there.
- Hidden files can be linked to, but are not pages.
- Do not follow symbolic links to folders. The throwaway program does, and was not tried on a loop.
- pulldown-cmark keeps `\|` in a wikilink inside a table as `\` at the end of the target, so trim it.
- Anchors are not checked in version 1. lychee can be the reference when they are.
- The wikilink rule is meant to be close to Obsidian. Obsidian was not run, and its documentation was not read here.

## Pages nothing leads to

| | wiki | `kb/` |
|---|---|---|
| Not reached from the index, through any number of links | 11 | 0 |
| No page links to it | 10 | 0 |
| Not named in the index itself (`base_check.py`) | 46 | 0 |

`base_check.py` says 12 for the first line. The difference is a scripts folder that is linked as a folder, and its `README.md` counts as reached here.

**Reached is not the same as listed.** Removing the index line of `projects/zellij.md` from a copy of `kb/` gives no finding, because the comparison page still leads there. A new page without any link is found. So the fault "remove an index line" from the research page only fires for a rule that says "every page is named in the index". The wiki's own words ("new pages are added to the index below") ask for that stricter rule, and 46 pages break it. The rules file needs the choice: `listed`, `reached` or none.

**zk's recorded orphans fit as a check.** For its sample notebook `tests/cmd-list-filter-orphan.tesh` lists 11 pages, and our reading in the style without `.md` gives the same 11, once hidden folders are left out. zk's text and notebook are GPL and are not in this repository. A check can fetch them at the commit above into `./tmp` and must say when it did not run.

## A claim without a grade

The wiki says: "Every claim says how we know it: **measured**, **read**, or **reported**". The rule:

> A **claim** is a paragraph, list item or table row that states a number. Code, web addresses, dates (`2026-12-24`, `2026-12`) and years do not count as numbers, and neither does a digit that follows a letter, digit, dot or hyphen. A **grade** is a grade word, in any letter case, that opens a bold text or a piece of code, or stands right before a colon, right after an opening bracket, or first in a table cell. **A page is reported when it has a claim and no grade.** The index and the log are left out.

| | wiki | `kb/` |
|---|---|---|
| Claims, on pages | 3,245 on 164 | 180 on 15 |
| **Pages reported** | **37** | **1** (`projects/comparison.md`) |
| Claims with no grade in the same block or in the list item above it | 2,309 on 157 | 38 on 13 |

- **Report pages, not claims.** 2,309 findings would be ignored. The number can stand beside the page as information.
- The place of the word matters. If the word may stand anywhere, only 11 pages are reported, because "nobody has measured it" and "read-only" count as grades. If only bold counts, 74 are, because many pages write "Read: https://...".
- The 37 are mostly READMEs of script folders, comparison pages that say the grades are on another page, proposals and reports. Whether those need grades is the owner's call. The rules file may need a list of pages to leave out.
- The rule sees numbers only. "Nobody keeps intent" is a claim and is not seen. One grade anywhere clears a page, and a line that only explains the grades would clear it too. No wiki page is cleared only by such a line.
- It is our own rule. Taking all the tags out of `projects/tmux.md` in a copy makes that page appear, which shows that it fires and not that it is right.

## Proposing the rules

| Base | Style | Index | Log | Grade words |
|---|---|---|---|---|
| wiki | right | right | right | right |
| `kb/` | right | right | right, none | right |
| 4 made here | 4 of 4 | 4 of 4 | 4 of 4 | 4 of 4 |

- **Style:** count the links that resolve in each way, and take the largest. On the wiki rewritten into the other two styles it is right as well. No links means Markdown.
- **Index:** of `index.md` and `README.md` at the top, the one that links to most pages. None if neither links to any.
- **Log:** a page at the top where at least two, and more than half, of the second-level headings begin with a date.
- **Grade words:** the bold words or tags in the part of the index that speaks of grades, confidence or "how we know" or "how sure", if they stand on two other pages. Taking frequent bold words instead is worse: it finds nothing in `kb/`, proposes **note** and **warning** in the decoy, and takes page names in the wiki-style base for tags.

This is weaker than 24 of 24 sounds. Only two bases are real, both come from one owner, and the pattern for grades was written with both open. A base that explains its grades in other words gets none. So **the proposal is printed for a person to accept, never applied by itself**, and it shows the counts behind it.

## What it means for the design

1. lychee stays the reference for feature 4, with the named cases left out and the answer for those taken from the specification or our own rule.
2. pulldown-cmark is enough. The whole wiki is read and resolved in about 0.15 seconds on the loaded machine.
3. The rules file needs the link style, the index, `listed` or `reached`, the log, the grade words, and perhaps pages without grades.
4. Feature 5 gets a real outside check from zk's recorded list, if it may be fetched when the checks run.
5. Feature 7 reports pages. Its output must say that it looks at numbers and marks, and not at truth.

## Not verified

Obsidian's own resolving. Any real base with wikilinks or links without `.md`. Linux, where names differ by case. lychee's anchors beyond four made-up cases. Loops of symbolic links.

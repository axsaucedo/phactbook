# Walkthrough of kb

## What it is

`kb` is a terminal program for folders of Markdown pages in git: your own notes, and the knowledge bases that agents keep. You read, search and edit them in a browser with three columns. Agents use the same program through commands with JSON. Each folder has a few rules, and `kb` says where a page breaks them. Its answers are checked against Joplin's own client, git, ripgrep, lychee and Neovim, all run live.

## How it is built

![Diagram: you, an agent and a Joplin profile on the left go into one program, kb, which has a browser, reading, writing, and import and export. On the right are the bases in git, the config and the export folder.](docs/walkthrough/00-architecture.svg)

*A drawing, and the only picture here that is not program output. File: `docs/walkthrough/00-architecture.svg`.*

`kb` is one Rust program. Every call reads the files again, so there is no daemon, no index and no cache to go stale. The state is your Markdown files and their git history. Beside them is only a small config with the list of bases and the last place of the browser.

A write builds its commit in a temporary staging area, moves the branch only if nobody else moved it, and then puts the files in place. A write that gets killed is repaired by the next one.

The import opens Joplin's database read-only and never starts Joplin.

Left out on purpose: sync, a remote backup, a phone app, a server, and any use of a language model. `kb` checks the shape of pages and not whether they are true.

## Set up

You need Rust, git, [uv](https://docs.astral.sh/uv/), `jq` and `rg`. Steps 15 to 17 also need Node and Joplin's terminal client in `~/.joplin-bin`. All of this is on this Mac, and so is the checkout.

```sh
make -C knowledge-base setup
make -C knowledge-base build
```

The first command takes a second here, and longer if the packages have to be downloaded. The second takes about 1 minute 20 seconds, or a second if nothing has changed.

On another machine, clone it with `git clone git@github.com:axsaucedo/knowledge-base.git` and put your path in place of `knowledge-base` in every block.

## Feature tour

Every block works alone. Paste it into any shell, in any folder, in any order. Its first line does two things: it points `kb` at settings in `tmp/demo`, so nothing here touches your own, and it makes a fresh harbour with invented pages there. That takes a second and throws away what an earlier step did in the harbour.

In the text `kb` is short for `target/release/kb`. The first line stays in force in the shell where you paste it, so close that shell after the tour.

### 1. Browse

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb
target/release/kb
```

Move with `j` and `k`, change the column with `l` and `h`. Go to `harbour`, then to `Ferry timetable`. `?` lists the keys, `q` quits. The block starts the browser a second time after the first `q`, so quit twice.

![The browser with three columns: bases, the pages of harbour, and the ferry timetable with a table](docs/walkthrough/01-browser.svg)

*`kb`, as in a pane of ph, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/01-browser.svg`.*

![The list of keys in a box over the browser, which is dark behind it](docs/walkthrough/03-keys.svg)

*`kb`, then `?`, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/03-keys.svg`.*

![The same browser with lines and headings that turn from purple through blue to pink](docs/walkthrough/02-browser-outside-ph.svg)

*`kb`, outside of ph, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/02-browser-outside-ph.svg`.*

In a pane of ph the purple is one exact colour, which the shader of ph lights. In any other terminal the colours turn by themselves.

- **Right:** the third column follows at once as you move, the chosen row glides to its new place, the table has straight columns, and after the first `q` the browser comes back on the same page.
- **Broken:** a key that seems to wait, a line that does not close, or a terminal that stays odd after `q`.

### 2. Follow links and come back

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb open harbour/tides
```

`n` goes to the next link, `Enter` follows it, `Ctrl-o` comes back. `b` lists the pages that link to this one, and `Esc` closes the list.

![The page Tides with its first link, moon, chosen. The last row says link 1 of 3](docs/walkthrough/04-link-chosen.svg)

*`kb open harbour/tides`, then `n`, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/04-link-chosen.svg`.*

![A list of four pages that link to Tides, with the handbook beside it](docs/walkthrough/05-backlinks.svg)

*the same page, then `b`, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/05-backlinks.svg`.*

- **Right:** `Ctrl-o` brings you to the same line with the same link still chosen.
- **Broken:** you land at the top of the page, or a link opens another page than the one the last row names.

### 3. Search while you type

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb
```

Press `/` and type `low water`. `Tab` changes to all bases, `Enter` opens the page at its match, `Esc` goes back to where you were.

![Two pages hold both words, and the words are marked in the page on the right](docs/walkthrough/06-search.svg)

*`kb`, then `/low water`, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/06-search.svg`.*

- **Right:** the list gets shorter as you type, and at the end both words stand on every page in it.
- **Broken:** a page in the list that does not hold both words.

### 4. Edit in your own editor

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb open harbour/ferry
git --no-pager -C tmp/demo/harbour log -1 --stat
```

Press `e`. Your editor opens at the line that stands at the top of the column, here the first. Change `18:30` to `18:45`, save and quit. The last row asks for a line for the log and has one ready: press `Enter`. Then `q` quits, and git shows the commit.

![The changed page, and on the last row the question for the log line with a ready answer](docs/walkthrough/07-log-question.svg)

*after `:wq` in Neovim, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/07-log-question.svg`.*

![The last row says in green that harbour/ferry.md is committed](docs/walkthrough/08-edit-committed.svg)

*then `Enter`, on a terminal of 120 x 26 cells. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/08-edit-committed.svg`.*

In a pane of ph, `v` opens the page in `ph view`. Try that here: `v` was never tried for real, because it takes your focus.

- **Right:** you are back on the same page with the new time, and after `q` git shows one commit with the page and the log.
- **Broken:** the last row says "not committed" without a reason, or the page jumps to its top.

### 5. Write a thought down

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb note buy rope for the green buoy
target/release/kb find rope
```

![The note is committed as a page of its own, and the search finds it](docs/walkthrough/09-note.svg)

*`kb note` and `kb find`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/09-note.svg`.*

- **Right:** one page, one commit, found again at once. It works from any folder. `a` does the same in the browser.
- **Broken:** a refusal that does not say what to do next.

### 6. See what is broken

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb check harbour
```

![One error, a link that leads nowhere, and three notes: a page without a grade, and a page that the index does not lead to and nothing links to](docs/walkthrough/10-check.svg)

*`kb check harbour`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/10-check.svg`.*

`c` in the browser shows the same list, and `Enter` opens the page at the line.

- **Right:** it finds the four faults that were planted: a dead link and a number without a grade in `tmp/demo/harbour/storms.md`, and `tmp/demo/harbour/buoy.md`, which the index does not lead to and nothing links to. The exit code is 1.
- **Broken:** a missing fault, or one on a healthy page.

### 7. Catch a rewritten log

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
/usr/bin/sed -i '' 's/the tides and the moon/the tides/' tmp/demo/harbour/log.md
git -C tmp/demo/harbour commit -qam 'tidy the log'
target/release/kb check harbour
git -C tmp/demo/harbour revert --no-edit HEAD
target/release/kb check harbour
```

Somebody shortens a line of the log and commits it. The check runs once with that commit and once after it is taken back.

![A second error: the log may only grow, but one line is changed, with the commit that did it and the old line](docs/walkthrough/11-rewritten-log.svg)

*the first `kb check harbour`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/11-rewritten-log.svg`.*

- **Right:** it names the commit and the line that was lost. In the second check, after the revert, that error is gone.
- **Broken:** the log still counts as healthy after the bad commit, or as broken after the revert.

### 8. Search from the shell

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb find gate
rg -il gate tmp/demo/harbour
```

![kb finds two pages with their lines, and ripgrep names the same two files below](docs/walkthrough/12-find.svg)

*`kb find` and `rg`, one after the other, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/12-find.svg`.*

- **Right:** both name the same pages, in any order. Several words find the pages that hold all of them, in any letter case.
- **Broken:** ripgrep names a page that `kb` does not.

### 9. Read as an agent does

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb show harbour/moon --json
target/release/kb show harbour/moon --json | jq .title
target/release/kb skill
```

![JSON with the text of the page, its version, one link and three backlinks](docs/walkthrough/13-show-json.svg)

*`kb show harbour/moon --json`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/13-show-json.svg`.*

- **Right:** plain JSON without colours, also in a terminal. `kb bases`, `kb pages harbour` and every other command but the browser take `--json` too, and `kb skill`, the last command, prints what an agent has to know.
- **Broken:** `jq` prints anything but `"Moon"`.

### 10. Write in one step

The block reads the page and its version, adds a line, and writes it back with a line for the log:

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
V=$(target/release/kb show harbour/moon --json | jq -r .version)
(target/release/kb show harbour/moon --json | jq -j .text; printf '\nThe neap tide comes 7 days after. **read**\n') > tmp/demo/moon.txt
target/release/kb write harbour/moon --read "$V" --log '- Named the neap tide.' < tmp/demo/moon.txt
git --no-pager -C tmp/demo/harbour show --stat --format=%s
git -C tmp/demo/harbour status --short
```

![The page is committed, and git shows one commit with the page and the log](docs/walkthrough/14-write.svg)

*`kb write` and `git show`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/14-write.svg`.*

- **Right:** one commit with both files, and the last command, `git status --short`, prints nothing.
- **Broken:** a commit with only one of the two files.

### 11. Get refused when somebody was faster

The block writes twice with the version that it read at the start. The first write changes the page, so the second one comes too late:

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
V=$(target/release/kb show harbour/moon --json | jq -r .version)
(target/release/kb show harbour/moon --json | jq -j .text; printf '\nThe neap tide comes 7 days after. **read**\n') > tmp/demo/moon.txt
target/release/kb write harbour/moon --read "$V" --log '- Named the neap tide.' < tmp/demo/moon.txt
target/release/kb write harbour/moon --read "$V" --log '- Named the neap tide.' < tmp/demo/moon.txt; echo exit $?
```

![kb says that moon.md changed since it was read, and the exit code is 3](docs/walkthrough/15-refused.svg)

*the second write, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/15-refused.svg`.*

- **Right:** the first write is committed. The second ends with exit 3 and changes nothing.
- **Broken:** the second write is committed too.

### 12. Look back and take it back

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
V=$(target/release/kb show harbour/moon --json | jq -r .version)
(target/release/kb show harbour/moon --json | jq -j .text; printf '\nThe neap tide comes 7 days after. **read**\n') > tmp/demo/moon.txt
target/release/kb write harbour/moon --read "$V" --log '- Named the neap tide.' < tmp/demo/moon.txt
target/release/kb history harbour/moon
target/release/kb diff harbour/moon
target/release/kb undo harbour/moon
git --no-pager -C tmp/demo/harbour show --format=%s
```

![Two commits of the page, and the difference that the last one made](docs/walkthrough/16-history.svg)

*`kb history` and `kb diff`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/16-history.svg`.*

![The page is as it was before the commit, and a second undo takes that back](docs/walkthrough/17-undo.svg)

*`kb undo harbour/moon`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/17-undo.svg`.*

- **Right:** the line about the neap tide is gone, the log has gained a line instead of losing one, as git shows at the end. A second undo brings the text back.
- **Broken:** the log is shorter than before.

### 13. Let it propose the rules of a folder

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
target/release/kb add tmp/demo/boatyard
target/release/kb bases
git -C tmp/demo/boatyard status --short
```

![The proposed rules for a folder nobody described, with the counts behind each of them](docs/walkthrough/18-proposal.svg)

*`kb add tmp/demo/boatyard`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/18-proposal.svg`.*

`--accept` keeps the rules in the settings of `kb` and leaves the folder alone. `--accept --own` writes them into the folder, here as `tmp/demo/boatyard/kb.toml`, and commits that. Only then does `kb` write there.

- **Right:** it sees that this folder links in another style, `[[Varnish]]`, and it changes nothing: `kb bases` still lists two bases, and git prints no changed file.
- **Broken:** a file in the folder has changed.

### 14. Let an agent work on a branch

An agent stands in a git worktree and adds the page that is missing. The brackets keep its change of folder away from your shell:

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
git -C tmp/demo/harbour worktree add -q -b agent tmp/demo/harbour-agent
(cd tmp/demo/harbour-agent && printf '# The gate\n\nTwo people, one winch.\n' | target/release/kb write harbour/gate --new --index '- [Gate](gate.md)' --log '- Added the gate.'; target/release/kb check harbour)
target/release/kb check harbour
```

![The commit is on the branch agent. The check has no error there, and still one error in the main folder](docs/walkthrough/19-agent.svg)

*the write and both checks, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/19-agent.svg`.*

- **Right:** the commit is on the branch `agent`. The dead link is healed there, and the main folder, `tmp/demo/harbour`, still has it.
- **Broken:** the commit says `on main`.

### 15. Bring notes in from Joplin

A made-up profile, made by Joplin's own client in `tmp/demo/joplin/profile`. Your real one is not touched. The second command takes about 10 seconds.

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
uv run --locked --project knowledge-base python docs/walkthrough/joplin.py make
target/release/kb import tmp/demo/joplin/profile notes
target/release/kb
```

![Nine notes: seven are pages now, one was in the trash, and one has no notebook. The one without a notebook is named](docs/walkthrough/20-import.svg)

*`kb import tmp/demo/joplin/profile notes`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/20-import.svg`.*

- **Right:** the counts add up to nine, and what was left out is named. In the browser the notes stand under `notes`, with your notebooks as folders. A finished to-do, here `Pay the mooring`, stands under `archive`. The line `1 x notebook without notes` is expected: the demo makes an empty one.
- **Broken:** the numbers do not add up, or a note is missing and nothing says so.

### 16. Import again after changes on both sides

After the first import Joplin changes two notes, and you add `Ask for Ana.` to one of the same two:

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
uv run --locked --project knowledge-base python docs/walkthrough/joplin.py make
target/release/kb import tmp/demo/joplin/profile notes
uv run --locked --project knowledge-base python docs/walkthrough/joplin.py change
echo 'Ask for Ana.' >> tmp/demo/notes/home/call-the-harbour-master.md
git -C tmp/demo/notes commit -qam 'ask for Ana'
target/release/kb import tmp/demo/joplin/profile notes
cat tmp/demo/notes/home/call-the-harbour-master.md
```

![One note is taken over, five are the same, and one changed on both sides: yours stays and the version of Joplin has a page of its own](docs/walkthrough/21-import-again.svg)

*the second `kb import`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/21-import-again.svg`.*

- **Right:** the page still ends with `Ask for Ana.`, and Joplin's version lies beside it under the name that the report gives.
- **Broken:** your line is gone.

### 17. Take the notes back to Joplin

**Do not paste the `joplin batch` commands that this prints.** In your shell `joplin` opens your real profile. The last command here uses a new, empty one in `tmp/demo/joplin-empty`.

```sh
export KB_CONFIG=tmp/demo/config.toml; sh docs/walkthrough/demo.sh
uv run --locked --project knowledge-base python docs/walkthrough/joplin.py make
target/release/kb import tmp/demo/joplin/profile notes
target/release/kb export notes tmp/demo/back
uv run --locked --project knowledge-base python docs/walkthrough/joplin.py back
```

![Seven notes in four notebooks, and three ways to take them into Joplin](docs/walkthrough/22-export.svg)

*`kb export notes tmp/demo/back`, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/22-export.svg`.*

![The seven notes in Joplin, under one new notebook, each in its old notebook](docs/walkthrough/23-back-in-joplin.svg)

*the last command, which reads the notes from the new Joplin profile, on a terminal of 120 columns. A rendering of the program's real output, not a photograph of a window. The shader of ph is not in it. File: `docs/walkthrough/23-back-in-joplin.svg`.*

- **Right:** Joplin has seven notes with their notebooks, and "Work & Play!" has its exact name back.
- **Broken:** fewer than seven notes, or all of them in one notebook.

## Try it on your own things

These two blocks use your own settings, in `~/.config/kb`. Their first line makes sure of that, also in a shell where you took the tour.

**First, only look.** The wiki of the software factories is a good start, since `kb` was tried on it many times and never wrote there:

```sh
unset KB_CONFIG
target/release/kb add .github/adrs/001-software-factories/research --name wiki
target/release/kb add .github/adrs/001-software-factories/research --name wiki --accept
target/release/kb check wiki
target/release/kb
```

The first `add` only prints a proposal. The second writes one file, `~/.config/kb/config.toml`, and nothing in the wiki. The browser keeps its last place beside it, in `~/.config/kb/browser.json`. There `kb` refuses to commit, because there is no `.github/adrs/001-software-factories/research/kb.toml`. In the browser `e` still opens your editor on the real file, so what you save there is changed. To undo it:

```sh
unset KB_CONFIG
target/release/kb remove wiki
```

**Then your real notes.** `kb` has never seen them, nor any profile made by the desktop app. It was built and tried on made-up profiles only. Close Joplin first if you want to be careful, although the import may run beside it.

```sh
unset KB_CONFIG
git init ~/kb-notes
target/release/kb add ~/kb-notes --accept --own --notes
target/release/kb import ~/.config/joplin kb-notes
target/release/kb check kb-notes
```

`~/.config/joplin` is the profile of the terminal client. If your notes are in the desktop app, write `~/.config/joplin-desktop` instead. The import reads the profile and writes only to `~/kb-notes`. Compare the number of notes it prints with Joplin's own. To undo it:

```sh
unset KB_CONFIG
target/release/kb remove kb-notes
```

Then delete the folder `~/kb-notes`. Do not use `git revert` for that: the next import takes it as you having deleted the notes, and leaves them out.

## What is not there

- **Sync, a phone and a remote backup.** Your notes are as safe as this Mac and its backups.
- **Attachments, tags, revisions and the order of notes** stay in Joplin. The import counts what it leaves.
- **The browser cannot make a page, except for a thought with `a`, and it cannot rename or delete one.** `kb write --new` makes a page. For the rest use git.
- **A wide table in a narrow window** has straight columns but breaks words in the middle.
- **Text that another program saves while your editor is open** on the same page is committed with yours, if your editor keeps it.
- **Linux and editors other than Neovim** were never tried.
- **Only you can judge** the glow under the shader of ph, the movement of the chosen row, and `v`, which opens `ph view`. The pictures here show the exact colours and not the light.

## If something looks wrong

```sh
make -C knowledge-base test
```

It runs the 737 checks of the builders in `tests` in about 9 minutes, and says how many of them compare with a real program. `make -C knowledge-base holdout` runs 229 more in `holdout`, written by somebody who did not build the program. Read `README.md` first, then `DECISIONS.md` for why something is the way it is, and `REPORT.md` for what is known to be unproven.

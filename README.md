<h1 align="center"><img src="docs/banner.png" alt="phactbook: notes, linked and searched" width="820"></h1>

`kb` is a terminal program for knowledge bases: folders of Markdown pages in git, some written by hand and some kept by agents. A person reads, searches and edits them in a browser with three columns, and an agent uses the same program through commands with JSON. Each base states a few rules, and `kb` says where they are broken.

![A short film of the browser of kb: a walk to a page, a link followed and the way back, a search that narrows while it is typed, the findings of the check, and an edit in Neovim that lands as one commit with its line in the log.](docs/film.svg)

The same program for an agent: every command takes `--json`, a write names the version it read, and exit code 3 means refused, nothing changed.

![A short film of kb in a shell: find, check, a page as JSON, a write that is committed, the same write refused because the version is old, and undo.](docs/film-commands.svg)

Both films are made by a script from the real program on made-up pages.

## Install

You need a recent [Rust](https://rustup.rs) and git. It was built and tested with Rust 1.95, on macOS only.

```sh
git clone https://github.com/axsaucedo/phactbook
cd phactbook
cargo install --path . --locked
```

That puts one program, `kb`, into `~/.cargo/bin`.

## Try it on a made-up harbour

This needs nothing of yours. In the clone, the first line builds `kb`, and the second points it at settings in `tmp/demo` for this shell and makes a small handbook with four planted faults there.

```sh
make build
export KB_CONFIG=$PWD/tmp/demo/config.toml PATH=$PWD/target/release:$PATH; sh docs/walkthrough/demo.sh
kb                         # the browser: ? lists the keys, q quits
kb find ferry timetable    # pages that hold both words
kb check harbour           # finds the four faults, and exits with 1
```

[WALKTHROUGH.md](WALKTHROUGH.md) goes through every feature in 17 steps like these, with pictures of the real program. Close the shell afterwards, so that `kb` reads your own settings again.

## On your own pages

```sh
kb add ~/notes             # shows the rules it proposes, and changes nothing
kb add ~/notes --accept    # registers the folder, and leaves its files alone
kb                         # the browser
kb check notes             # what breaks its rules: broken links and orphans at first
```

`kb` commits only into a base that is in git and has its own `kb.toml`. `kb add PATH --accept --own` writes one and commits it. It never pushes.

Quick notes go into a base of their own, since `kb note` refuses one with an index or a log:

```sh
git init ~/thoughts && kb add ~/thoughts --accept --own --notes
kb note a thought in one line    # one page, one commit
```

The rules stand in `~/.config/kb/config.toml` after `--accept`, under `[base.rules]`, and in the folder's own `kb.toml` with `--own`. A rule that is left out is not checked. A proposal names only what the pages show clearly, so read it and add there what it missed:

```toml
links = "markdown"           # or "no-extension", or "wiki"
index = "README.md"
complete = "reached"         # or "listed": the index names every page
log = "log.md"               # must be there, and may only grow
grades = ["measured", "read", "reported"]
```

`kb help` lists all commands.

## For agents

`kb skill` prints a skill file that tells an agent how to use it. The loop is read, write with the version, check. Here on the made-up harbour, in the shell with its settings:

```sh
kb show harbour/tides --json     # gives the text and its version
kb write harbour/tides --read VERSION --log '- Added the spring tides.' < new.md    # the whole page, not only the change
kb history harbour/tides
kb undo harbour/tides            # takes the last commit to this page back
```

The page, its line in the index and its line in the log land as one commit or not at all. If somebody wrote the page since you read it, `kb` refuses and nothing changes. Uncommitted text of others stays uncommitted. What a killed `kb` left behind, the next one repairs. In a git worktree, the name of a base means the checkout you stand in, so an agent on a branch does not write into the main one.

## Notes from Joplin

The import reads a Joplin profile, the folder that holds `database.sqlite`. It never writes there and never starts Joplin. `kb` looks for no profile by itself, so you name it.

```sh
git init ~/joplin-notes && kb add ~/joplin-notes --accept --own --notes
kb import PATH-OF-THE-PROFILE joplin-notes
kb check joplin-notes
```

With `--notes`, `kb note` writes here from now on, and no longer into another base.

- The counts it prints add up to the number of notes in the profile. Compare that number with Joplin's own.
- Attachments, tags and revisions stay in Joplin. Encrypted notes and notes in the trash or in conflict are left out and counted.
- It adds the line `* -text` to `.gitattributes` of the base, so that git never changes the line ends of a note.
- It can be repeated. If a note changed on both sides, yours stays, Joplin's version is put beside it, and the report names it.
- Do not take an import back with `git revert`. The next import would read that as you having deleted those notes, and leave them out. Start again with an empty folder.

`kb export joplin-notes FOLDER` goes the other way. It writes a folder and prints the command with which Joplin takes it in, under a new notebook, so nothing you have there is overwritten.

## What works

- A browser with three columns: bases, pages and the page, with links, backlinks, search while you type and the findings of the check
- Editing in your own editor, committed with its line in the log
- Rules for each base: the style of links, an index that lists or reaches every page, a log that only grows, and a grade for every number
- Search that gives the pages ripgrep gives
- Writes as one commit or nothing, history, diff and undo by page
- Every command as JSON, four exit codes, and a skill file for agents
- Import from Joplin that can be repeated, and export back

## What is missing on purpose

- Sync, a phone app, a server and a remote backup. Your notes are as safe as your machine and its backups
- An index or a cache. Every call reads the files again
- Any use of a language model. `kb` checks the shape of pages and not whether they are true
- Attachments, tags and the order of notes from Joplin
- Making, renaming or deleting a page in the browser, except a thought with `a`. `kb write --new` makes a page, and git does the rest

**Take care:**

- If another program saves into a page while you have it open in your editor, and your editor keeps that text, `kb` commits it with yours.
- The import was tested with Joplin's terminal client on made-up notes, and never with a profile of the desktop app.
- Linux and editors other than Neovim were never tried.
- In a pane of [phactory](https://github.com/axsaucedo/phactory) `v` opens the page in `ph view`. That was tried only with a stand-in.
- Few people have used it yet: please [open an issue](https://github.com/axsaucedo/phactbook/issues) when it does something you did not expect.

## How it is checked

The checks are Python tests that start the built `kb` from outside. Each one names where its expected answer comes from: a real program that runs beside it (lychee for broken links, ripgrep for search, git, Joplin's own client, Neovim), recorded data, a published text, or only our own rule. `holdout/` holds checks that were written apart from the code.

On 27 December 2026, on macOS, `make test` ran 727 of its 739 checks and `make holdout` 224 of its 229, and all of them passed. The other 17 need two real bases from other repositories beside the clone, and say so. Of the 951 that ran, 470 compare with something that is not us: 395 with a real program run live, 2 with recorded data and 73 with a published text. The other 481 rest on our own rule.

With the two real bases there, one check fails: the second case of `test_the_proposal_is_what_a_person_wrote` in `tests/test_real.py`. It compares the rules that `kb` proposes for a real base with rules written by hand, and that base has two more grade words today than on the day they were written. The check is left as it is.

```sh
make setup      # needs uv: fetches the crates and the Python packages of the checks
make lint
make test       # 21 minutes in that run, on a busy machine
make holdout    # 10 minutes
```

A check whose reference is not on your machine is reported as not run, with the reason, and never as passed. The references are `rg`, `lychee`, `nvim`, `node` with Joplin's terminal client in `~/.joplin-bin` or at `JOPLIN_CLIENT`, and two real bases from two other repositories, looked for beside the clone or under `KB_REAL_BASES`. The checks in `tests/test_real.py` and a few others need those two bases, which are not part of this repository, so without them they do not run. Two checks fetch the sample notebook of zk from GitHub.

[adrs/](adrs/README.md) says how `kb` is built and why.

## License

[Apache-2.0](LICENSE). `kb` reads and writes the formats of Joplin and is not part of that project. [NOTICE](NOTICE) says what comes from where.

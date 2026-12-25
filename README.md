# knowledge-base

`kb` is a terminal program for knowledge bases: folders of Markdown pages in git, some written by hand and some kept by agents. Each base has a few rules, and `kb` says where they are broken. People use the browser, agents use the commands with `--json`.

## Start

It needs Rust, git and, for the checks, [uv](https://docs.astral.sh/uv/). `make build` writes one program, `target/release/kb`. Put it on your `PATH` in the way you prefer. `make run` tries it on throwaway settings instead of your own.

```sh
kb add ~/notes                # shows the rules it proposes, and changes nothing
kb add ~/notes --accept       # registers the folder, and leaves its files alone
kb                            # the browser: ? lists the keys, q quits
kb find ferry timetable       # pages that hold both words
kb check notes                # broken links, orphans, a rewritten log, missing grades
```

`kb` commits only into a base that has its own `kb.toml`. `kb add PATH --accept --own` writes one and commits it, and `--notes` makes that base the place for `kb note a thought from any pane`. It never pushes.

The rules stand in `kb.toml`, and a rule that is left out is not checked. A proposal names only what the pages show clearly, such as a log with dates as headings, so read it and add what it missed:

```toml
links = "markdown"           # or "no-extension", or "wiki"
index = "README.md"
complete = "reached"         # or "listed": the index names every page
log = "log.md"               # may only grow
grades = ["measured", "read", "reported"]
```

`kb help` lists all commands, and `kb skill` prints what an agent has to know.

## Writing

```sh
kb show wiki/tides --json     # gives the text and its version
kb write wiki/tides --read VERSION --log '- Added the spring tides.' < new.md
kb history wiki/tides
kb undo wiki/tides            # takes the last commit to this page back
```

The page, its line in the index and its line in the log land as one commit or not at all. If somebody wrote the page since you read it, `kb` refuses and nothing changes. Uncommitted text of others stays uncommitted. What a killed `kb` left behind, the next one repairs.

One limit: if another program saves into a page while you have it open in an editor, and your editor takes that text over, `kb` commits it with yours.

## Notes from Joplin

The import reads a Joplin profile, the folder that holds `database.sqlite`. It never writes there and never starts Joplin. `kb` looks for no profile by itself, so you name it.

```sh
git init ~/notes && kb add ~/notes --accept --own --notes
kb import PATH-OF-THE-PROFILE notes
kb check notes
```

Before the first real import:

- The counts it prints add up to the number of notes in the profile. Compare that number with Joplin's own.
- Attachments and revisions stay in Joplin. Encrypted notes and notes in the trash or in conflict are left out and counted.
- It can be repeated. If a note changed on both sides, yours stays, Joplin's version is put beside it, and the report names it.
- Do not take an import back with `git revert`. The next import would read that as you having deleted those notes, and leave them out. Start again with an empty folder.
- It was tested with Joplin's terminal client on made-up notes, and never with a profile of the desktop app.

`kb export notes FOLDER` goes the other way. It writes a folder and prints the command with which Joplin takes it in, under a new notebook, so nothing you have there is overwritten.

## Work on it

`make` lists the targets. `make lint test` runs the checks, each of which names where its expected answer comes from: a real program run live, recorded data, a specification, or only our own rule. `make holdout` runs the checks that were written by somebody who did not build the program.

An autonomous run built this repository. `RUN.md` is its brief, `STATUS.md` and `REPORT.md` say how it went, `DECISIONS.md` lists every choice made in the owner's place, and the design record is under `.github/adrs/001-knowledge-base/`.

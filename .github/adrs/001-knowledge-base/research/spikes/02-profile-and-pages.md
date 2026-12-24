# Spike 02: reading a profile and holding a note

**The claim.** A Joplin profile can be read without changing it, also while Joplin runs. A note can be held as a Markdown file and come back whole through git. The import can be repeated.

**The result.** All three hold on throwaway profiles, client 3.5.1. The import does not have to refuse while Joplin runs. It refuses in two rare states of the database, named below.

## What was run

Scripts are in [02-profile-and-pages/](02-profile-and-pages/). They use the module of spike 01. From the worktree root, with `S` set to that folder:

~~~sh
python3 $S/open_profile.py tmp/open
uv run --no-project --with pyyaml python3 $S/round_trip.py tmp/round
python3 $S/repeat.py tmp/repeat          # exit 0 if all 30 expectations hold
CARGO_TARGET_DIR=$PWD/tmp/target cargo build -j 2 --manifest-path $S/read-only-rust/Cargo.toml
tmp/target/debug/read-only tmp/round/a/profile/database.sqlite
~~~

## 1. Opening the database

Joplin sets no journal mode, so SQLite's default holds: a rollback journal (`journal_mode=delete`). 12 notes of 400 KB; title and body carry the same letter, so a read that mixes two states shows. "Changed" compares names, inodes, sizes, times and hashes of the whole profile.

| | `mode=ro` | `mode=ro&immutable=1` | copy with side files |
|---|---|---|---|
| Client stopped, or server idle: right, and nothing changed | yes | yes | yes |
| 150 reads while the server writes | **150 right** | 10 wrong | 9 wrong |
| A half-written database left by a program that died | refused, `SQLITE_READONLY_ROLLBACK` | `SQLITE_CORRUPT` | right |
| WAL mode, no program has it open | Python: refused. **Rust: right, but leaves `-shm` and `-wal` files** | right | right |
| WAL mode, open in a program that has written | right, but changes `-shm` | right here by luck: it ignores the side files | right |

The number of wrong reads differs per run (8, 2 and 10 for immutable). It was 0 for `mode=ro` in each run whose notes were all there. It also reads a folder and file without write permission, so it needs to write nothing there.

**Decision: read only, in one short transaction.**

1. Read byte 18 of the file, then close it. 1 is a rollback journal. 2 is WAL: refuse, because a read would leave or change side files.
2. Open with `SQLITE_OPEN_READ_ONLY` and a busy timeout of 10 seconds. Never `immutable`, never a copy.
3. `BEGIN`, read notes and notebooks into memory, close. Write pages only after that. All rows then belong to one moment.
4. On `SQLITE_READONLY_ROLLBACK` say: Joplin stopped in the middle of a write, start and close it once, then import again. Any other error also stops the import before a page is written.

**The one effect on Joplin:** it cannot commit while our read is open. With a read held open for 3 seconds, its write landed after 3.08 seconds and was not lost. Its source retries for about 20 seconds. So the read must stay short and never wait for a person.

**Rust.** `rusqlite` 0.44 with its bundled SQLite 3.55.0 gave the same 73 notes and the same 1,049,037 characters, and the same refusal. Two differences matter. The WAL row above. And column types are strict: `latitude` and `longitude` are integers in most rows and reals in others, so read numbers through `ValueRef`, not `get::<f64>`. The stream of writes was run with Python only.

## 2. Which notes are left out

Each note is counted once, under the first row that holds:

| Counted as | Test |
|---|---|
| encrypted | `notes.encryption_applied` is not 0. Title and body are then empty |
| conflict | `notes.is_conflict` is not 0 |
| trash | `notes.deleted_time` is not 0, or that of any notebook above it |
| no notebook | `parent_id` is empty or not in `folders`, here or for any notebook above it |
| encrypted | a notebook above it has `encryption_applied` |
| normal | none of these |

The notebooks are walked from the note upwards, and the first that fails decides. The normal notes are **the same set** as those in Joplin's raw export, 66 of 73. The seven others hold two in the trash, two conflicts, two without a notebook and one encrypted.

Two rows were made by hand with SQL: the encrypted note, because no sync is allowed, after what Joplin's source writes; and the notebook with a missing parent. An encrypted notebook was not tried.

Also counted and left out: coordinates, attachments, tag links. Left out and not counted: `order`, `source`, `source_application`, `application_data`, sharing, and the internal `created_time` and `updated_time`. The page holds the two times the user sees.

## 3. The page file

~~~markdown
---
title: "Call: the plumber"
created: 2022-04-15T05:20:01.234Z
updated: 2022-04-15T05:20:09.001Z
todo: true
due: 2022-04-16T08:00:00.000Z
done: 2022-04-16T07:30:00.500Z
author: "A. Writer"
source: "https://example.invalid/a"
markup: 2
notebook: ["Home", "a/b"]
joplin_id: 0123456789abcdef0123456789abcdef
joplin_seen: 2885f15a90c1d2e3
---
The body, from here to the end of the file.
~~~

- **Keys** come in this order. `todo`, `due`, `done`, `author` and `source` are written only when set, and `markup` only when it is not 1 (2 is HTML). Keys that the import does not know are kept.
- **Texts** are JSON strings, which YAML reads too. Control characters from U+007F to U+009F, U+2028, U+2029 and U+FEFF are escaped. PyYAML reads the same values from all 66. A title typed by hand without quotes is accepted.
- **The body** starts right after the line `---` and is not touched: no blank line before it, no line break added at the end. The first closing line counts, so a body that itself starts with front matter is safe.
- **`.gitattributes` with `* -text`** is part of the format. The import writes it. Without it, a clone with `autocrlf=true` left 3 of 66 pages readable, and a commit with `autocrlf=input` changed a Windows body for good.

**Measured:** written, committed and cloned under `autocrlf` true, input and false, 65 of 66 notes equal the raw export in 11 fields. The other has a title with an empty line, which the export cannot hold (spike 01). Against the database, title and body are the same in 66 of 66.

**File names.** Title in Unicode form NFC, lower case, every run of characters that are not letters or digits becomes one `-`, no `-` at the ends, at most 100 bytes, `untitled` if nothing is left. Such names need no escaping in a link or a shell. The exact title is in the front matter. A page lies in the folders of its notebooks, named the same way. A finished to-do lies in `archive/` with those folders below it.

**Clashes.** Two names are one if they are equal after NFD, case folding and NFD. That catches case, Unicode form and "straße" beside "strasse". Notes are taken in order of `user_created_time`, then id. The first gets the plain name. A later one gets `-` and the first 8 characters of its id, or the whole id if that is taken too. `index`, `log`, `readme`, `agents` and `claude` always get the id, because they mean something in a base.

**The same on every import.** A page is found again by `joplin_id`, never by its name, and keeps its name. A second import changed 0 files. 20 imports into an empty folder with the rows shuffled gave the same files each time.

Notebooks whose names come out the same share one folder. The exact names stay in `notebook`, so only two notebooks with one path can no longer be told apart. Empty notebooks are not kept.

## 4. Importing again

**What is stored:** only `joplin_seen`, the first 16 hex digits of the SHA-256 of the page as the import would write it, without that line. It is computed twice. From the note now: if it differs, Joplin changed. From our page: if it differs, we changed. Dates alone do not work: moving a note to the trash leaves `user_updated_time` as it was, and an editor does not touch `updated`.

| In Joplin | Here | What the tool does |
|---|---|---|
| same | same or changed | nothing |
| new | - | writes a page |
| text, title, to-do or times changed | same | takes it; the file keeps its name when the title changes |
| moved, or to-do finished | not moved | takes it and moves the file |
| moved | moved | takes the fields, the file stays where we put it |
| changed | moved or renamed only | takes it, in our place |
| changed | changed the same way | takes Joplin's times, one page |
| **changed** | **changed** | **keeps ours, writes `name.joplin-<8 of hash>.md` beside it, reports it** |
| same | deleted | stays deleted |
| changed | deleted | writes Joplin's version under such a name, reports it |
| trash, conflict or gone | any | keeps ours, reports it |

- The file beside carries `joplin_version_of` instead of `joplin_id`, so it is never taken for the page. On our page `joplin_seen` moves to the new version, so each version is reported once. If the file is deleted, it does not come back.
- **What we deleted is read from git,** not from a list: the pages in HEAD that are not on disk, and the blobs of all deletions in `git log --diff-filter=D`. So a history that is cut off (a shallow clone, or a new `git init`) brings deleted notes back.
- A note that is gone from Joplin is reported on every import, until the page is deleted here.

All 30 expectations hold over seven imports of a profile whose server was running.

## What surprised us

- **Joplin's data API can answer before the write is committed.** Once, 1 of 12 notes was acknowledged with an id and lost when the server was stopped right after; a repeat hit it in 1 of 8 runs. A likely cause is that all its work shares one connection, where another transaction is open. Checks must wait until a last marker shows in the database, before they read it and before they stop the server. [settle.py](02-profile-and-pages/settle.py) does that. `Profile.server()` of spike 01 does not.
- The client's `log-clipper.txt` holds the API token in clear text. Never print that file.
- The raw export does say something about an encrypted note: "was not exported".

## Not checked

A profile made by the desktop app or an older client, a truly encrypted or shared note, more than 73 notes, a disk other than this APFS that ignores case, a deletion inside a merge commit, a page whose line ends an editor changed (it would no longer be recognised, and its note would look deleted here), what a stop in the middle of an import leaves behind (spike 06), Joplin links `:/id`, which stay as they are and which the link check must know. Python and Rust may differ on what counts as a letter in some scripts; since a page keeps its name, that matters only for the first import.

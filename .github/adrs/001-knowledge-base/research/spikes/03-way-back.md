# Spike 03: the way back

**The claim.** Pages of a base can go back into Joplin through its own import, as small files that `kb` writes and a person imports.

**The result.** Yes, on throwaway profiles, client 3.5.1. A raw folder with 6 to 12 lines of properties per note brings back 66 of 66 notes in the 11 fields a page holds. Three things need care: the command line client **can lose the last notes of an import without a word**, it flattens the notebooks in a profile that is in use, and every import makes copies.

## What was run

Scripts are in [03-way-back/](03-way-back/), and use those of spikes 01 and 02. The 66 notes are the made-up ones of spike 02. From the worktree root, with `S` set to the `spikes` folder:

~~~sh
python3 $S/02-profile-and-pages/round_trip.py tmp/round
python3 $S/03-way-back/try_import.py tmp/round tmp/back        # all parts; "4 6" after it runs only those
TIMES=40 python3 $S/03-way-back/try_import.py tmp/round tmp/back 8   # how often an import loses notes
~~~

Everything is read back through the raw export and compared field by field. Harm to existing items is checked on every column of five tables.

## 1. The file format: raw

| Into an empty profile | Exact in 11 fields | What is lost |
|---|---|---|
| **raw folder** | 65 of 66 | nothing: the one difference is a title with an empty line, which only the export used for reading back cannot hold. The database has it right |
| JEX | 65 of 66, the same one | the same; it is a tar of the raw folder |
| Markdown with front matter | 58 of 66 | the time a to-do was finished, an empty title, characters such as `/` in notebook names, notebooks that differ only in case, links between notes |

**Take raw.** JEX adds a tar step and gains only that it is one file. A note is `<id>.md`:

~~~
Call: the plumber

The body, untouched.

id: 0123456789abcdef0123456789abcdef
parent_id: <id of its notebook>
created_time: 2022-04-15T05:20:01.234Z
updated_time: 2022-04-15T05:20:09.001Z
is_todo: 1
todo_due: 1650096000000
todo_completed: 1650094200500
author: A. Writer
source_url: https://example.invalid/a
markup_language: 2
source_application: kb
type_: 1
~~~

A notebook is a title, an empty line, then `id`, `parent_id` (empty at the top), `updated_time` and `type_: 2`. An empty body is left out together with its empty line.

| Property | If left out |
|---|---|
| `id` | the second note without one stops the import |
| `parent_id` | stops the import. Empty: the note lands in a new notebook "Imported" |
| `updated_time` | stops the import (NOT NULL) |
| `type_` | stops the import |
| `created_time` | now |
| `user_created_time`, `user_updated_time` | taken from the two times above, so we never write them |
| `is_todo`, `todo_due`, `todo_completed`, `author`, `source_url` | 0 or empty |
| `markup_language` | 1, Markdown |
| `source_application`, `source`, `order` | the client's name, the client's name, now |

- To-do times are milliseconds, the others ISO text. A time of exactly 1970-01-01T00:00:00.000Z becomes now.
- **An import that stops keeps what it did so far.** A stray `README.md` in the folder does that. So the folder holds nothing of ours that ends in `.md`, and `kb` writes only into a new folder.

## 2. What a person types

**An import can lose notes.** When the client is started for one import and ends right after it, the last notes by file name can be missing. It says nothing and exits with 0. It happened in 13 of 115 runs, also with Joplin's own export and with 66 tiny notes: mostly 1 note, up to 9 of 66. The likely cause, from its source and not proven: a note is written while a transaction of the change log is open on the same connection, and the client ends before the commit. With one more command after the import, in one batch file, nothing was lost in 80 runs. That is evidence, not proof, so the person also compares the count.

So `kb` writes two small batch files into the folder. Joplin skips them, because they do not end in `.md`.

~~~sh
joplin batch /path/to/out/into-empty.txt     # a profile without any notebook
joplin batch /path/to/out/into-used.txt      # a profile in use
~~~

~~~
import --format raw "/path/to/out"
status
~~~

~~~
mkbook "From kb 2026-12-24 201500"
import --format raw "/path/to/out" "From kb 2026-12-24 201500"
status
~~~

`status` prints the number of notes in the profile. `kb` says how many it wrote.

**Notebooks:**

| Way | Notebooks |
|---|---|
| Command line, empty profile | all kept |
| Command line, in use, no notebook named | all notes in the newest notebook, **also if that one is in the trash**, where nobody sees them |
| Command line, in use, new notebook named | all notes in that one. Nothing in the export changes that: the importer skips notebooks when it has a target |
| Command line, Markdown, new notebook named | kept as folders, but a name that exists anywhere becomes "Book (1)", and the losses of section 1 apply |
| **Desktop app, File > Import > RAW, directory** | **all kept** |

The desktop app was not run. Its menu (`MenuBar.tsx`, v3.5.1) passes no target for raw, and calls the same library. The command line client, made to pass no target too, kept all notebooks in a profile in use.

**Decision:** put the whole export under one new notebook with the time in its name. Then the desktop import keeps the tree below it and renames nothing (without it, "Book" becomes "Book (1)"). Undo is deleting one notebook. In an empty profile it costs one extra level. For a profile in use, `kb` names the desktop app first and the batch file second, and says that the second puts all notes in one notebook. The name must be new, because the client takes the first notebook with that name.

## 3. Back into the profile the notes came from

- **Every note comes back as a copy.** 67 pages gave 67 new notes, with new ids. 0 kept their id. The originals stay. Raw has no way to update a note.
- **The next `kb import` then doubles the base:** 67 new pages. The mark `source_application: kb` survives the import. Leaving out notes with it gives 0 new pages. The import should do that, and count them. The price: an edit made in Joplin on such a copy does not come back.
- **Only new or changed pages:** `joplin_seen` already tells them, in one line of code: 2 of 67 were written, 2 arrived. The price: a link from them to a page that is not in the export is dead.

**Decision:** one flag, `--changed`, and nothing more. Whole is the default and right for an empty profile. In the profile the notes came from, 2 notes beat 67 copies. Updating or merging in Joplin is over-engineering, and impossible with these files.

## 4. What the import changes, and what kb does about it

| Case | With our files | kb |
|---|---|---|
| Backslash-n, line break, empty line, carriage return in a title | **survives.** The import undoes an escape in titles that Joplin's own export forgets to write. We write it: `\n` becomes `\\n`, a line break becomes `\n` | nothing to warn about |
| A backslash right before a line break in a title | becomes backslash-n | warns |
| An id that also stands in the body as text | **survives.** We give each page an id of our own, a hash of its path, and use it only in links | nothing |
| Link `:/id` or `page.md#part` to a page in the export | leads to the right note | rewrites it to `:/` and our id |
| Link to anything else, attachments included | gets a made-up id, dead even in the profile that has the target | warns with page and id |
| Spaces at the ends of author or source | cut | warns |
| Tags, attachments, coordinates | not in a page, so not in the copy | says so once |

This corrects spike 01: the backslash-n and the plain-text id are faults of Joplin's export and of keeping the old id. They do not hold for files we write.

## 5. Harm to existing notes

**Raw: none seen.** In a profile in use and in the source profile, 0 of 73 notes, 11 notebooks, 1 tag, 1 tag link and 1 attachment were changed or gone, in any column.

**Markdown with front matter can overwrite.** If the front matter has a key `id` with the id of a note that exists, the import replaces the text of that note and moves it, and leaves a junk note beside it. In an empty profile, the note keeps its front matter as text. Joplin's own export does not write that key. **A page of ours must never have a key `id`**. Our key is `joplin_id`, which the import ignores.

## Not checked

- The desktop app itself, and an import while Joplin runs on the same profile.
- What a sync does with the copies. No sync is allowed here.
- A path with a quote mark in the batch file. `kb` should refuse it.
- More than 67 notes in one import.
- Links are found with two regular expressions here, so a link inside code is rewritten too. The product should use the parser of spike 04.
- A page that never was in Joplin has no dates. Here both become the time of the export.

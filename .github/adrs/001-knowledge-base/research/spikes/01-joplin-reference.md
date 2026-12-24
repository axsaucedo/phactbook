# Spike 01: Joplin as the reference

## The claim

Joplin's own raw export shows what a profile holds, and its import takes that back without loss. The research page measured this with 18 made-up notes. Features 1 and 2 are checked against it.

## Result

**The gate holds.** The page's table comes out the same, on client 3.5.1:

| What | Same title, body and to-do state | Same with times to the millisecond |
|---|---|---|
| Stored through the data API | 18 of 18 | 18 of 18 (the page did not compare this) |
| Raw export, note by note by id | 18 of 18 | 18 of 18 (new) |
| Out and in as raw files | 18 of 18 | 18 of 18 |
| Out and in as JEX | 18 of 18 | 18 of 18 |
| Out and in as Markdown with front matter | 18 of 18 | 1 of 18 |

**With wider notes, the export is a good reference for what it contains, but it leaves things out without a word. The import is weaker.** 46 notes were stored. 42 were exported, 40 of them exact in all 30 columns. All 42 came back into an empty profile, 31 of them exact, with the new ids in links allowed for.

## What was run

From [01-joplin-reference/](01-joplin-reference/), with any work folder inside a folder named `tmp`:

~~~sh
python3 check_guard.py tmp/guard       # 7 bad profile paths refused, 1 good one accepted
python3 gate_18_notes.py tmp/gate      # prints GATE HOLDS, exit 0
python3 wide_notes.py tmp/wide         # prints every difference
~~~

The export is compared with every column of the throwaway profile's own SQLite file, read after the server has stopped. The import is compared with the profile that the export came from. Notes are matched by the time they were made, which differs for each, because the import gives new ids.

## Where the raw export is exact

- Notes in all 30 columns, apart from the two cases below: ids, times, order, to-do state with due and finished times, coordinates, author, address, markup language.
- Bodies: empty, one line break, spaces and line breaks at both ends, Windows line ends, a lone carriage return, control characters, a zero byte, a byte order mark, decomposed letters, one megabyte, front matter, lines that look like Joplin's own properties.
- Titles: empty, 180 characters, slashes, emoji, spaces at the ends, a byte order mark, one line break, a backslash followed by n.
- Notebooks (15 columns), nested three deep, empty, or two with one name. Tags (11 columns) and tag links (10 columns).
- Attachments that a note links to: 23 columns and the same bytes. The one sent without a file ending does not prove that case: the client took an odd ending from the path of its temp folder and stored it.

## Where the raw export is wrong or silent

1. **Not exported, and nothing says so:** notes in the trash, notes in a notebook in the trash, the trashed notebook, notes marked as conflicts, notes whose notebook does not exist, attachments that no note links to, tags that are on no note.
2. **An attachment whose file is missing** is left out with its record. The client prints an ENOENT error and still exits with 0.
3. **A title that holds an empty line** cannot be told from the start of the body. The file format has no escape for it.
4. **A backslash followed by a line break** in a property such as the author is written the same way as backslash, backslash, n. It reads back as backslash-n.
5. **Shared notes:** the export clears `is_shared` and `share_id` (read in its source, not run).

## Where the import is exact

Into an empty profile: every note, notebook, tag, tag link and attachment of the export arrives. Bodies, times to the millisecond, to-do state, coordinates, order, markup language, nesting and attachment bytes are the same, apart from the cases below. Links between notes and to attachments point at the new ids, also with an anchor, inside a code block and in HTML.

## Where the import is wrong

1. **Every id is new.** 0 of 44 notes and attachments keep theirs.
2. **Into a profile that has any notebook, the command line import puts all notes into one notebook and drops the notebooks of the export.** 7 notebooks became 0 and all 42 notes landed in the one that was there. The client takes its default notebook as the target when none is named.
3. **Backslash-n in a title becomes a line break,** and by the same code backslash-r a carriage return. This holds for notes, notebooks and tags: `C:\new\readme` comes back broken over lines. Only `\n` was seen in each of the three; `\r` was seen in a note title.
4. **A title with a line break is cut at it.** The rest goes into the body or is lost: "one, line break, two" comes back as "one", and "two" is gone.
5. **A link to something that is not in the export gets a made-up new id.** The dead link stays dead, but its text changes.
6. **An id that is also written as plain text is replaced too,** if the same note links to it.
7. **Spaces at the ends of a property** such as the author are cut. Titles and bodies keep theirs.
8. **The second of two notebooks with one name** is renamed, "Twin" to "Twin (1)".

## The way in changes notes as well

A check that writes through the data API must compare with what was stored, not with what was sent. The API rounds coordinates to 8 digits and altitude to 4, refuses times before 1970, and turns an updated time of 0 into now. It also downloads images that a new note's body links to on the web (read, not run), so made-up notes must not hold such links.

## What it means for the design

- **Feature 1 is checked against the raw export** for everything the export contains. Trash, conflicts, notes without a notebook, unlinked attachments and unused tags need another source: the rows of the throwaway profile. Our import must count them and say what it does with each, because Joplin itself does not.
- **Feature 2 is checked by importing into an empty profile** and exporting again. The cases above are expected and are listed as Joplin's, not ours. A way back into a profile in use needs its notebooks handled on purpose. That is spike 03.
- A title of ours that holds backslash-n does not survive Joplin's import. `kb` should warn when it exports one.
- Link ids can only be compared after mapping old ids to new ones.

## The module for later checks

[joplin_ref.py](01-joplin-reference/joplin_ref.py) and [no-keychain.js](01-joplin-reference/no-keychain.js) are copied together. The module starts a server on a free port, talks to the data API, exports, imports, reads a raw export and reads the rows of a throwaway profile. It refuses a profile outside a folder named `tmp` and a folder that it did not make. It passes the client only `PATH` from the caller's environment.

## Not checked

Encrypted items, really shared notes, notes with revisions, a profile made by the desktop app or by an older client, attachments larger than 1 KB, attachments stored without a file ending, an export into a folder that already has one. Whether the client makes network calls was not measured; the runs never sync, and the location lookup is off.

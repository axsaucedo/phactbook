# Research proposal

## The question

Can version 1 be built as the research page describes it, and is each outside reference right in the cases where we use it? The page (the research page) is desk research with some measurements. This round checks the claims that the design rests on, and nothing else.

## What exists already

The page surveys the field and finds no tool that takes bases with different rules as they are. We take that as given. Its scripts (`joplin_reference.py`, `base_check.py`, `no-keychain.js`) are in the software-factories wiki, read-only for us. The spikes start from copies of them.

Installed here: Rust 1.95, lychee 0.24.2, ripgrep 15.1, git, uv, Joplin's client. zk is not installed and stays so.

## Spikes

Each tests one thing with the smallest code that can. Each ends in `research/spikes/NN-slug.md`: the claim, what was run, what came out, what it means for the design. A script needed to repeat a number sits in a folder of the same name beside it. Every number comes from a command that is given. At most three run at once, and 02 and 03 start only after 01 passes.

**01, the Joplin reference.** The first gate. Rerun the page's 18 notes on throwaway profiles and confirm its table. Then widen the notes: nested notebooks, tags, attachments, links between notes, finished to-dos, deleted and conflicting notes, coordinates, other markup. Say where the raw export and import are exact and where they are not.

**02, reading a profile and holding a note.** Only on throwaway profiles; this is never tried on the owner's.
- Joplin's own export opens the profile and writes to it, so an import of real data cannot use it. Read the SQLite file instead. Record the journal mode. Compare `mode=ro`, `mode=ro&immutable=1` and a copy of the database with its side files, each with the client idle, with its server idle, and during a stream of writes. Compare the full file list, hashes and times of the profile before and after; a new file counts as a change. If no mode is both correct and harmless under writes, the import refuses while Joplin runs.
- Write every made-up note as `title.md` with front matter, commit it, clone, read it back, and compare each field with the raw export. Cases: Windows line ends and `autocrlf`, newlines at both ends, a body that starts with front matter, titles that differ only in case or Unicode form, slashes, 180 characters, milliseconds.
- Import, then edit, rename, move, delete and add notes in the profile, edit some on our side, and import again. Say which stored fields tell each case.

**03, the way back.** Find the smallest files that Joplin's import accepts from us and what it does with ids, times and notebooks. Import into an empty profile, then into the one the notes came from, and count duplicates and changed ids.

**04, links and orphans.** Compare lychee, `base_check.py` and a Markdown parser on the software-factories wiki, phactory's `kb/` and made-up pages with awkward links: spaces, percent signs, angle brackets, reference links, links in code, anchors, images, folders, front matter. Record the commit of each real base. Wikilinks and links without `.md` are tested only on bases we generate, and the result says so. Try proposing link style, index, log and grade words from what a folder holds, against rules written by hand beforehand. Write one exact rule for a claim without a grade and count what it reports. Fetch zk's recorded orphan test at a fixed commit into `./tmp`, see whether it fits as a check, and do not commit it: zk is GPL.

**05, the log and search.** Find what `git log --numstat` misses for "the log only grows": renames, merges, uncommitted edits. Compare a plain search with ripgrep on case, Unicode, Windows line ends and files that are not UTF-8.

**06, one write, whole or not at all.** Land a page, an index line and a log line as one commit. Other changes lie uncommitted in an unrelated file, the index, the log, the same page, and the staging area. Two writers run at once; a page changed since it was read; a hook fails; the program is killed at each named point. It passes if HEAD holds all three changes or none, nobody else's uncommitted text is committed or lost, and the next command repairs or reports what a kill left. Then take one write back after later writes touched the same index and log: the page and index line go back, the old log line stays, a new one is added, and the log check still passes.

**07, the browser and how to test it.** Build a throwaway list and page view in Rust. Drive and read it from outside, in a pseudo-terminal and in a ph pane. Hand the screen to Neovim (`--clean`, throwaway `HOME`) and take it back. Call `ph view` from it. Measure CPU time and memory over 10 idle minutes. Use only ph panes the worker opened, close them by name, and change nothing in ph; if ph cannot be reached, say so and use the pseudo-terminal only.

Rules for the copied scripts: `base_check.py` runs only as `--names BASE` on the two allowed folders or generated bases, and the copy has no sweep in it. Joplin runs from its full path through the wrapper, in a new folder under `./tmp`, on a free port per profile that is not Joplin's default, after checking that the server answering is the one just started.

## Done when

Each claim has a result, each reference has a list of cases where it is right and where it is wrong, `FORBIDDEN.md` is filled, and what is left open is small enough to decide in at most three ADRs. If a claim fails in a way that changes version 1, it goes into `DECISIONS.md` and the smaller honest version is taken.

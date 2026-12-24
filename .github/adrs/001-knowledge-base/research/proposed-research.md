# Research proposal

## The question

Can version 1 be built as the research page describes it, and is each outside reference right in the cases where we use it? The page (the research page) is desk research with some measurements. This round checks the claims that the design rests on, and nothing else.

## What exists already

The page surveys the field and finds no tool that takes bases with different rules as they are. We take that as given. Its scripts (`joplin_reference.py`, `base_check.py`, `no-keychain.js`) are in the software-factories wiki, read-only for us. The spikes start from copies of them.

Installed here: Rust 1.95, lychee 0.24.2, ripgrep 15.1, git, uv, Joplin's client. zk is not installed and stays so.

## Spikes

Each tests one thing with the smallest code that can, and ends in one file under `spikes/`: the claim, what was run, what came out, what it means for the design. Every number comes from a command that is given.

**1. The Joplin reference and the way in.** First the gate: rerun the page's 18 notes on throwaway profiles and confirm its table. Then widen the notes to nested notebooks, tags, attachments, links between notes, finished to-dos, deleted and conflicting notes, coordinates and other markup. Then the claim that matters most: can we read a profile with nothing in it changed? Joplin's own export opens the profile and writes to it, so the import cannot use it on real data. Try reading the SQLite file read-only, while the client is idle and while its server is running, and compare every field with the raw export. Hash the files before and after. Then find the smallest files that Joplin's import accepts from us, and what it does with ids, times and notebooks on the way in.

**2. Links, orphans, the log and search.** Compare lychee, `base_check.py` and a Markdown parser on the wiki, phactory's `kb/` and made-up pages with awkward links: spaces, percent signs, angle brackets, reference links, links in code, anchors, images, folders, front matter. Say where each is wrong. Write down how links resolve in each of the three styles. Get zk's recorded orphan output and see whether it fits as a check. Find what `git log --numstat` misses for "the log only grows": renames, merges, uncommitted edits. Compare a plain search with ripgrep on case, Unicode and Windows line ends.

**3. One write, whole or not at all.** Test the smallest way to land a page, an index line and a log line as one commit, with other changes lying uncommitted in the folder, two writers at once, a page changed since it was read, a failing hook and a kill at every step. Git is the reference for what landed.

**4. The browser and how to test it.** Build a throwaway list and page view in Rust. Test that it can be driven and read from outside, in a pseudo-terminal and in a ph pane, that an editor can take the screen and give it back, that `ph view` works from it, and what it costs idle, all day.

Three run at once. 4 starts when a place is free.

## Done when

Each claim has a result, each reference has a list of cases where it is right and where it is wrong, and what is left open is small enough to decide in at most three ADRs. If a claim fails in a way that changes version 1, it goes into `DECISIONS.md` and the smaller honest version is taken.

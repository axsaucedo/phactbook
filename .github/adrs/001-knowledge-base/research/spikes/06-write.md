# Spike 06: one write, whole or not at all

**Claim.** A page, its index line and its log line can land as one commit, beside other people's uncommitted work, with the git program and plain file calls only.

**Result.** It holds, with the method called `plumb` below. It passes all 51 cases, and 100 kills at random moments. Plain `git add` and `git commit` with paths does not hold. A careful version of it comes close, and refuses whenever the index or the log is dirty.

Scripts: [write.py](06-write/write.py) is the writer, [check.py](06-write/check.py) the harness. git 2.54.0, Python 3.13.6, macOS, 24 December 2026. The machine was under heavy load (load average near 200).

```sh
cd 06-write
python3 check.py ../../../../../../tmp/new 25              # the tables below
python3 check.py ../../../../../../tmp/new2 100 random     # the random kills
```

The expected answers come from git (`show`, `log -p`, `diff`, `fsck`) and the files on disk. What should be refused is our own rule.

## The three methods

- **plain**: edit the three files, `git add` them, `git commit --only` with their paths, under a lock file. 15 of 32 cases pass.
- **careful**: the same, but it refuses when one of the three files is dirty, and keeps a journal to go back. 38 of 40.
- **plumb**: build the commit in a temporary index, move the branch only if it still is where we read it, then update the files. 51 of 51.

The case counts differ because each method has its own kill points, and take back is written for `plumb` only.

**Take plumb.** careful refuses every write while anybody has an uncommitted line in the index or the log. That is the normal state of a base that several agents use. It also has a hole that no check closes: git reads the files from disk when it commits, so a line that somebody adds after our check is committed under our name. plumb commits from memory, so this cannot happen. It costs about 40 git calls against 11. One write took 1.3 seconds against 0.4 to 1.0 on the loaded machine, where one git call alone took 61 ms.

## The recommended write, step by step

Everything of ours lives in `kb/` inside the git folder.

1. Take a lock with `flock` on `kb/lock` (`File::lock` in Rust's std). The kernel frees it when we die, so it never goes stale. Give the lock file to every git child as its stdin. A git that outlives us then still holds the lock.
2. Repair what an earlier write left (see below).
3. Refuse if a merge, rebase, cherry-pick or revert is in progress.
4. Read HEAD. Refuse unless the page in HEAD, in the staging area and on disk is the version that was read. Refuse if the index line of this page has uncommitted changes.
5. Store the page, HEAD's index with our line, and HEAD's log with our line as blobs. Build the tree in a temporary index: `read-tree`, `update-index --cacheinfo`, `write-tree`.
6. Run the `pre-commit` and `commit-msg` hooks with `git hook run` on that temporary index. Refuse if one fails or changes the tree. `commit-tree` runs no hooks by itself.
7. `commit-tree` with HEAD as parent. Nothing visible has changed so far.
8. Copy git's staging area to `kb/index` and make the same three edits in the copy. What others have staged stays in it.
9. Write the journal: old commit, new commit, page, old and new index line, log line. Write it beside and rename.
10. Hard link `kb/index` to `.git/index.lock`. This is git's own lock. The link appears whole or fails, and its inode proves later that it is ours. If it exists, wait 5 seconds, then refuse.
11. Check again that the staging area and the page are unchanged. Start over if the staging area changed, refuse if the page did.
12. `git update-ref HEAD NEW OLD`. **This is the moment the write lands.** If the branch has moved, remove our lock and journal and start again from step 3.
13. Bring the files on disk after it. Page: replace it if it is still the old one. Index: put our line into whatever is there now. Both are written beside and renamed, after one more look that nobody changed them. Log: append in place.
14. Rename `.git/index.lock` to `.git/index`. Remove the journal.

**Take back** is the same write with other content: the page and the index line as they were before that commit, plus a new log line. It is refused if the page or its index line changed since. Plain `git revert` conflicts in the same case.

## Cases

Landed means HEAD holds all three changes. Refused and not landed mean it holds none. No method ever left HEAD with a part. "Foreign" text was checked in every commit, in the staging area and on disk.

| Case | plain | careful | plumb |
|---|---|---|---|
| a new page, nothing else going on | pass, landed | pass, landed | pass, landed |
| a changed page | pass, landed | pass, landed | pass, landed |
| uncommitted text: other | pass, landed | pass, landed | pass, landed |
| uncommitted text: other staged | pass, landed | pass, landed | pass, landed |
| uncommitted text: index | FAIL: commits their text | pass, refused | pass, landed |
| uncommitted text: index staged | FAIL: commits their text | pass, refused | pass, landed |
| uncommitted text: log | FAIL: commits their text | pass, refused | pass, landed |
| uncommitted text: log staged | FAIL: commits their text | pass, refused | pass, landed |
| uncommitted text: page | FAIL: loses their text | pass, refused | pass, refused |
| uncommitted text: page staged | FAIL: loses their text | pass, refused | pass, refused |
| uncommitted text: everything | FAIL: commits their text | pass, refused | pass, landed |
| page changed since it was read | pass, refused | pass, refused | pass, refused |
| pre-commit hook fails | FAIL: leaves its edits on disk | pass, refused | pass, refused |
| commit-msg hook fails | FAIL: leaves its edits on disk | pass, refused | pass, refused |
| two writers at once, two pages | pass | pass | pass |
| two writers at once, one page | pass | pass | pass |
| somebody commits another file before we commit | pass, landed | pass, landed | pass, landed |
| the branch moves at the last moment | pass, landed | pass, landed | pass, landed |
| somebody edits index and log just before the commit | FAIL: commits their text | FAIL: commits their text | pass, landed |
| somebody edits index and log just after the commit | pass, landed | pass, landed | pass, landed |
| somebody edits index and log while we replace the index | FAIL: commits their text and loses some | FAIL: commits their text and loses some | pass, landed |
| somebody makes the same page while we write it | not run | not run | pass, landed |
| a merge is in progress | pass, not landed | pass, refused | pass, refused |
| core.autocrlf is true | pass, landed | pass, landed | pass, landed |
| the log has no final newline | pass, landed | pass, landed | pass, landed |
| killed inside pre-commit, with its git | not run | pass, refused | pass, not landed |
| killed inside pre-commit, without its git | not run | pass, landed | pass, not landed |
| killed inside reference-transaction, with its git | not run | pass, refused | pass, not landed |
| killed inside reference-transaction, without its git | not run | pass, landed | pass, landed |
| killed after the branch moved, then a person removes index.lock | not run | not run | pass, landed |
| killed after the branch moved, then a person commits | not run | pass, landed | pass, landed |
| the same, and the person removes index.lock first | not run | not run | pass, not landed |
| killed at random moments, 100 times | not run | FAIL: 3 times stuck behind a lock of git, its edits still on disk | pass, 28 landed and 72 did not |
| take back after later writes | not run | not run | pass |
| take back a new page | not run | not run | pass |
| take back when the page changed later | not run | not run | pass |

plain fails at 6 of its 8 kill points, because its edits stay on disk and nothing says whose they are. careful passes all 10 of its own. These are plumb's 15, each with a real SIGKILL and with foreign text in `other.md`, the index and the log:

| Killed at | Left in `.git` | HEAD holds |
|---|---|---|
| lock taken | nothing | none |
| before the hooks | nothing | none |
| commit built | nothing | none |
| staging prepared | nothing | none |
| journal written | kb/journal | none |
| staging locked | index.lock, kb/journal | none |
| before the branch moves | index.lock, kb/journal | none |
| branch moved | index.lock, kb/journal | all |
| page half written | index.lock, kb/journal | all |
| page written | index.lock, kb/journal | all |
| index half written | index.lock, kb/journal | all |
| index written | index.lock, kb/journal | all |
| log written | index.lock, kb/journal | all |
| staging in place | kb/journal | all |
| journal removed | nothing | all |

Two rows need a word. Both failed in the first run. I then changed what the case asks for, because the proposal allows "repairs or reports":

- **Killed inside reference-transaction, with its git.** git leaves its own locks on the branch and on HEAD. The branch lock holds our commit id, so we remove it. `HEAD.lock` is empty, so nobody can prove whose it is. We name it and refuse to write until a person deletes it.
- **The person removes index.lock first.** After a kill, git tells a person to remove `.git/index.lock` by hand. If they do that and commit before our next command runs, they commit from the old staging area and take our three changes out again, without being told. HEAD then holds none of them, but the landed commit is still in the history. The next command says so. Without step 10 this would happen on every such commit, with no message from git at all.

## What the next command must repair

Any command that writes does this first, under the lock. The journal decides.

| Found | Do |
|---|---|
| No journal | Nothing landed halfway. Empty `kb/` except the lock |
| Journal, its commit is not in HEAD's history | Remove `index.lock` if it is ours by inode, and the journal. Say the write did not land |
| Journal, its commit is in HEAD's history | Do steps 13 and 14 again; both can be repeated. Say the write landed |
| The same, but `index.lock` was deleted by hand | Make the three edits in git's staging area with `update-index` |
| The same, but HEAD no longer has our page | Change nothing. Report that a later commit took it out |
| `refs/heads/NAME.lock` that holds our commit id | Remove it |
| `HEAD.lock`, or an `index.lock` that is not ours | Report the path. Never delete it |
| A page or index line on disk that is neither old nor new | Leave it. Report it |

A command that only reads should report a journal and not repair. That is a proposal, not tested.

## What this means for the design

- An agent whose write was killed does not know whether it landed. The next command tells it. A blind retry is refused, because the page is no longer the one it read.
- **The log check has a false alarm.** If a log has no final newline, git counts the next appended line as one removed and two added. This happens with every method. The check must treat a last line that only gained its newline as unchanged. The same goes for spike 05.
- A refused hook, a busy lock and a changed page are all "refused, nothing changed", with one exit code of their own.

## Not covered

- Power loss. Only SIGKILL was tested, and nothing is synced to disk on purpose.
- A gap of a few calls remains between the last look at a file and the rename. An edit saved exactly there is lost from the disk. The tests stop the writer just before that look, not after it.
- An editor that has the index open and saves later writes over our line on disk. HEAD keeps it.
- Hooks see the new content in the staging area, not on disk. `post-commit` does not run, and commits are not signed.
- Not tried: a repository without a first commit, a linked worktree, a base in a subfolder of its repository, Linux. Pages always get mode 100644.
- Six writers at once passed in the first run. The committed harness starts two, because of the load limit on this machine.

//! Landing a write: one commit, or nothing. The commit is built beside everything, the branch moves only if it is still where
//! it was read, and then the files come after it. Spike 06 has the steps, and why git add and git commit would not do.
use crate::{Fail, Res, git, git::Repo, look::Tone, out, refused, wrong};
use serde::{Deserialize, Serialize};
use std::{
    collections::{HashMap, HashSet},
    fs::{self, File, TryLockError},
    hash::{DefaultHasher, Hash, Hasher},
    io::{self, Write},
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
    thread::sleep,
    time::{Duration, Instant},
};

/// One file that changes. The path is from the top of the repository.
pub struct Change {
    pub path: String,
    /// The version that was read, from the bytes on disk, or None for a file that must not be there.
    pub old: Option<String>,
    pub new: Option<Vec<u8>>,
    /// The new text is on disk already, because an editor saved it there.
    pub saved: bool,
    /// A file that comes back with its executable bit. All others keep the mode they have.
    pub runs: bool,
}

/// One line that changes in a file which others may have changed too. It is made in HEAD's text, in the staged one and on disk.
#[derive(Clone, Serialize, Deserialize)]
pub struct Edit {
    pub path: String,
    pub was: Option<String>,
    pub line: Option<String>,
    /// A new line goes behind the last one like this, else to the end.
    pub after: Option<String>,
    /// Only for the log: today, which gets a heading if the log has such headings.
    pub day: Option<String>,
}

pub struct Plan {
    /// What is written, for messages: the page, or the file.
    pub name: String,
    pub message: String,
    pub changes: Vec<Change>,
    pub edits: Vec<Edit>,
}

#[derive(Serialize)]
pub struct Landed {
    pub page: String,
    pub commit: Option<String>,
    pub branch: String,
    pub folder: PathBuf,
    pub repaired: Option<String>,
}

#[derive(Serialize, Deserialize)]
struct Entry {
    path: String,
    mode: String,
    old: String,
    new: String,
    /// The mark of the file on disk that may be replaced, or None when it is left alone.
    seen: Option<u64>,
}

/// What a killed write leaves behind, for the next one to finish or to remove.
#[derive(Serialize, Deserialize)]
struct Journal {
    name: String,
    commit: String,
    entries: Vec<Entry>,
    edits: Vec<Edit>,
}

/// Holds the program at a named place until a file is gone, so that a check can kill it there or act meanwhile.
fn point(name: &str) {
    let Ok(pause) = std::env::var("KB_PAUSE") else { return };
    if let Some((_, flag)) = pause.split_once('=').filter(|(at, _)| *at == name)
        && File::create(flag).is_ok()
    {
        while Path::new(flag).exists() {
            sleep(Duration::from_millis(20));
        }
    }
}

fn at<T>(path: &Path, r: io::Result<T>) -> Res<T> {
    r.map_err(|e| wrong(format!("{}: {e}", path.display())))
}

/// The bytes of a file, or None when nothing has that name.
fn read(path: &Path) -> Res<Option<Vec<u8>>> {
    match fs::symlink_metadata(path) {
        Err(e) if matches!(e.kind(), io::ErrorKind::NotFound | io::ErrorKind::NotADirectory) => Ok(None),
        Ok(m) if !m.is_file() => Err(refused(format!("{} is not a plain file", path.display()))),
        _ => at(path, fs::read(path)).map(Some),
    }
}

fn save(path: &Path, bytes: &[u8]) -> Res<()> {
    at(path, path.parent().map_or(Ok(()), fs::create_dir_all).and_then(|()| fs::write(path, bytes)))
}

fn mark(bytes: &Option<Vec<u8>>) -> u64 {
    let mut h = DefaultHasher::new();
    bytes.hash(&mut h);
    h.finish()
}

fn bare(line: &[u8]) -> &[u8] {
    let line = line.strip_suffix(b"\n").unwrap_or(line);
    line.strip_suffix(b"\r").unwrap_or(line)
}

fn is_day(line: &[u8]) -> Option<&[u8]> {
    let level = line.iter().take_while(|b| **b == b'#').count();
    let text = line[level..].trim_ascii();
    let shape = |(i, b): (usize, &u8)| if i == 4 || i == 7 { *b == b'-' } else { b.is_ascii_digit() };
    text.get(..10).filter(|d| level > 0 && d.iter().enumerate().all(shape))
}

impl Edit {
    fn apply(&self, text: &[u8]) -> Vec<u8> {
        let eol: &[u8] = if text.windows(2).any(|w| w == b"\r\n") { b"\r\n" } else { b"\n" };
        let mut lines: Vec<Vec<u8>> = text.split_inclusive(|b| *b == b'\n').map(<[u8]>::to_vec).collect();
        let new = self.line.as_ref().map(|l| [l.as_bytes(), eol].concat());
        if let Some(was) = &self.was {
            if let Some(i) = lines.iter().position(|l| bare(l) == was.as_bytes()) {
                lines.splice(i..=i, new);
            }
            return lines.concat();
        }
        let Some(mut new) = new else { return text.to_vec() };
        let mut to = lines.len();
        if let Some(i) = self.after.as_ref().and_then(|a| lines.iter().rposition(|l| bare(l) == a.as_bytes())) {
            // An item may go on in the lines below it, and those stay with it.
            let more = lines[i + 1..].iter().take_while(|l| l.starts_with(b" ") && !l.trim_ascii().is_empty()).count();
            to = i + 1 + more;
        }
        if let (Some(day), Some(last)) = (&self.day, lines.iter().rev().find_map(|l| is_day(l)))
            && last != day.as_bytes()
        {
            let space = if lines.last().is_some_and(|l| l.trim_ascii().is_empty()) { b"" } else { eol };
            new = [space, b"## ", day.as_bytes(), eol, eol, &new].concat();
        }
        if let Some(before) = to.checked_sub(1).and_then(|i| lines.get_mut(i)).filter(|l| !l.ends_with(b"\n")) {
            before.extend(eol);
        }
        lines.insert(to, new);
        lines.concat()
    }

    /// Whether a text has the change, judged by the text that was committed.
    fn done(&self, text: &[u8], goal: &[u8]) -> bool {
        let count =
            |t: &[u8], want: &Option<String>| want.as_ref().map_or(0, |w| t.split(|b| *b == b'\n').filter(|l| bare(l) == w.as_bytes()).count());
        count(text, &self.line) >= count(goal, &self.line) && count(text, &self.was) <= count(goal, &self.was)
    }
}

/// The right to write in one checkout, held until it is dropped.
struct Store {
    repo: Repo,
    /// Our own folder inside the git folder: the lock, the journal, and all that is built before anything is visible.
    kb: PathBuf,
    lock: File,
}

/// Says on standard error that a killed write waits for its repair. A command that only reads does no more than that.
pub fn notice(repo: &Repo) {
    let Ok(text) = fs::read(repo.dir.join("kb/journal")) else { return };
    // Somebody who holds the lock is just writing, and that is no news.
    if let (Ok(j), Ok(lock)) = (serde_json::from_slice::<Journal>(&text), File::open(repo.dir.join("kb/lock")))
        && lock.try_lock_shared().is_ok()
    {
        out::say(Tone::Note, &format!("a write of {} was killed. The next command that writes finishes or removes it", j.name));
    }
}

/// A copy of a staging area in which git was not told to look away from these pages. Each name ends with a zero byte. Call it under the lock.
pub fn unmarked(repo: &Repo, index: &Path, names: &str) -> Res<PathBuf> {
    let look = repo.dir.join("kb/look-index");
    save(&look, &read(index)?.unwrap_or_default())?;
    // It keeps the time, by which git knows what it must look at again.
    let time = at(index, fs::metadata(index).and_then(|m| m.modified()))?;
    at(&look, File::options().append(true).open(&look).and_then(|f| f.set_modified(time)))?;
    for mark in ["--no-assume-unchanged", "--no-skip-worktree"] {
        let args = ["update-index", mark, "-z", "--stdin"];
        git::good(git::start(&repo.top, &args, Ok(names.as_bytes()), Some(&look))?, &args)?;
    }
    Ok(look)
}

/// Finishes or removes what a killed write left in the checkout that holds this folder, and gives the name of its page.
pub fn repair(folder: &Path) -> Res<Option<String>> {
    let Some(repo) = git::repo(folder)? else { return Ok(None) };
    let left = fs::read_dir(repo.dir.join("kb")).is_ok_and(|names| names.count() > 1);
    if left { Ok(Store::open(&repo)?.1) } else { Ok(None) }
}

/// Lands a list of changes as one commit, or changes nothing. The plan is made under the lock from the commit it builds on, which
/// is empty in a repository without one, and made again when the branch moves meanwhile. The number of calls of git does not
/// depend on the number of changes.
pub fn land(repo: &Repo, folder: &Path, mut plan: impl FnMut(&str) -> Res<Plan>) -> Res<Landed> {
    let (store, repaired) = Store::open(repo)?;
    for _ in 0..8 {
        // A rebase leaves the branch, so what git is busy with is the better reason.
        let busy = [
            ("rebase-merge", "rebase"),
            ("rebase-apply", "rebase"),
            ("MERGE_HEAD", "merge"),
            ("CHERRY_PICK_HEAD", "cherry-pick"),
            ("REVERT_HEAD", "revert"),
        ];
        if let Some((_, what)) = busy.iter().find(|(name, _)| repo.dir.join(name).exists()) {
            return Err(refused(format!("a {what} is in progress in {}", repo.top.display())));
        }
        let Some(branch) = git::ask(&repo.top, &["symbolic-ref", "-q", "--short", "HEAD"])? else {
            return Err(refused(format!("{} is on no branch (HEAD is detached), so a commit there would get lost", repo.top.display())));
        };
        let head = git::ask(&repo.top, &["rev-parse", "-q", "--verify", "HEAD"])?.unwrap_or_default();
        let built = plan(&head).and_then(|p| Ok((p.name.clone(), store.build(&head, p)?)));
        let (page, journal) = match built {
            Ok((_, Built::Again)) => {
                store.abandon();
                continue;
            }
            Ok((page, Built::Nothing)) => (page, None),
            Ok((page, Built::Moved(j))) => (page, Some(j)),
            Err(f) => {
                store.abandon();
                return Err(f);
            }
        };
        if let Some(j) = &journal {
            let late = |f: Fail| wrong(format!("the write landed as {}, but its files are not in place yet: {}", j.commit, f.message));
            store.finish(j).map_err(late)?;
        }
        store.clean();
        return Ok(Landed { page, commit: journal.map(|j| j.commit), branch, folder: folder.into(), repaired });
    }
    Err(refused("the branch kept moving"))
}

enum Built {
    Moved(Journal),
    Nothing,
    /// Somebody else was faster.
    Again,
}

impl Store {
    fn open(repo: &Repo) -> Res<(Store, Option<String>)> {
        let kb = repo.dir.join("kb");
        let path = kb.join("lock");
        at(&kb, fs::create_dir_all(&kb))?;
        let lock = at(&path, File::options().read(true).append(true).create(true).open(&path))?;
        let end = Instant::now() + Duration::from_secs(60);
        while let Err(e) = lock.try_lock() {
            match e {
                TryLockError::Error(e) => return at(&path, Err(e)),
                _ if Instant::now() > end => return Err(refused("another write has been running for 60 seconds")),
                _ => sleep(Duration::from_millis(50)),
            }
        }
        let store = Store { repo: repo.clone(), kb, lock };
        point("lock taken");
        let repaired = store.repair()?;
        Ok((store, repaired))
    }

    /// Runs git at the top. Without an input it gets our lock as its standard input, so a git that outlives us still holds it.
    fn git(&self, args: &[&str], input: Option<&[u8]>, index: Option<&Path>) -> Res<String> {
        git::good(git::start(&self.repo.top, args, input.ok_or(&self.lock), index)?, args)
    }

    fn disk(&self, path: &str) -> PathBuf {
        self.repo.top.join(path)
    }

    fn build(&self, head: &str, plan: Plan) -> Res<Built> {
        let Plan { name, message, changes, edits } = plan;
        let paths: Vec<&String> = changes.iter().map(|c| &c.path).chain(edits.iter().map(|e| &e.path)).collect();
        if let Some(p) = paths.iter().find(|p| p.contains('\n')) {
            return Err(refused(format!("{p:?} has a line break in its name")));
        }
        // Such a part would lead a write out of the folder where the commit is built, and out of the repository.
        if let Some(p) = paths.iter().find(|p| p.split('/').any(|part| matches!(part, "" | "." | ".."))) {
            return Err(refused(format!("{p:?} is no path inside the repository, and nothing was written")));
        }
        // The next staging area begins as a copy. It keeps the time of the real one, by which git knows what it must look at again.
        let (real, ours, mine) = (self.repo.dir.join("index"), self.kb.join("index"), self.kb.join("commit-index"));
        let time = fs::metadata(&real).and_then(|m| m.modified());
        let staging = read(&real)?;
        if let (Some(bytes), Ok(time)) = (&staging, time) {
            save(&ours, bytes)?;
            at(&ours, File::options().append(true).open(&ours).and_then(|f| f.set_modified(time)))?;
        }

        let from = if head.is_empty() { "HEAD" } else { head };
        let names: Vec<String> = paths.iter().flat_map(|p| [format!("{from}:{p}"), format!(":0:{p}")]).collect();
        let stored = git::blobs(&self.repo.top, &names, Some(&ours))?;
        let disk = changes.iter().map(|c| read(&self.disk(&c.path))).collect::<Res<Vec<_>>>()?;
        self.free(&changes, &stored, &disk)?;
        let tree = self.kb.join("tree");
        at(&tree, fs::create_dir_all(&tree))?;
        for c in &changes {
            c.new.as_ref().map_or(Ok(()), |new| save(&tree.join(&c.path), new))?;
        }
        for (e, both) in edits.iter().zip(stored[2 * changes.len()..].chunks_exact(2)) {
            let (Some((_, text)), Some(_), Some(_)) = (&both[0], &both[1], read(&self.disk(&e.path))?) else {
                return Err(refused(format!("{} was never committed, or it is deleted and that is not committed", e.path)));
            };
            save(&tree.join(&e.path), &e.apply(text))?;
        }

        // A folder of its own stands in for the checkout, so that git stores the bytes as git add would.
        self.git(&["read-tree", if head.is_empty() { "--empty" } else { head }], None, Some(&mine))?;
        let (dir, all) = (self.repo.dir.to_string_lossy(), paths.iter().map(|p| format!("{p}\0")).collect::<String>());
        let args = ["--git-dir", &dir, "--work-tree", ".", "update-index", "-z", "--add", "--remove", "--stdin"];
        git::good(git::start(&tree, &args, Ok(all.as_bytes()), Some(&mine))?, &args[4..])?;
        let mut new = self.git(&["write-tree"], None, Some(&mine))?;
        let old = if head.is_empty() { self.git(&["hash-object", "-w", "-t", "tree", "--stdin"], Some(b""), None)? } else { head.into() };
        let changed = |new: &str| self.git(&["diff-tree", "-r", "-z", "--raw", "--no-renames", &old, new], None, None);
        let mut raw = changed(&new)?;
        // The files in that folder are new and have no executable bit, so it is given back to those that had it.
        let runs = |path: &str| changes.iter().any(|c| c.runs && c.path == path);
        let row = |f: &[&str]| {
            let part: Vec<&str> = f[0].split(' ').collect();
            (part[1] == "100644" && (part[0] == ":100755" || runs(f[1]))).then(|| format!("100755 {}\t{}\0", part[3], f[1]))
        };
        let rows: String = raw.split('\0').collect::<Vec<_>>().chunks_exact(2).filter_map(row).collect();
        if !rows.is_empty() {
            self.git(&["update-index", "-z", "--index-info"], Some(rows.as_bytes()), Some(&mine))?;
            new = self.git(&["write-tree"], None, Some(&mine))?;
            raw = changed(&new)?;
        }
        let seen: HashMap<&str, u64> = changes.iter().zip(&disk).filter(|(c, _)| !c.saved).map(|(c, d)| (&c.path[..], mark(d))).collect();
        let fields: Vec<&str> = raw.split('\0').collect();
        let entry = |f: &[&str]| {
            let part: Vec<&str> = f[0].split(' ').collect();
            Entry { path: f[1].into(), mode: part[1].into(), old: part[2].into(), new: part[3].into(), seen: seen.get(f[1]).copied() }
        };
        let entries: Vec<Entry> = fields.chunks_exact(2).map(entry).collect();
        // A line in the log about a change that is none would be all that is left of it.
        if entries.iter().all(|e| edits.iter().any(|l| l.day.is_some() && l.path == e.path)) {
            return Ok(Built::Nothing);
        }

        let words = self.kb.join("message");
        save(&words, format!("{message}\n").as_bytes())?;
        let words = words.to_string_lossy();
        point("before the hooks");
        for hook in [&["hook", "run", "--ignore-missing", "pre-commit"][..], &["hook", "run", "--ignore-missing", "commit-msg", "--", &words]] {
            self.git(hook, None, Some(&mine)).map_err(|f| refused(format!("a hook said no: {}", f.message)))?;
        }
        if self.git(&["write-tree"], None, Some(&mine))? != new {
            return Err(refused("the pre-commit hook changed the commit"));
        }
        let mut args = vec!["commit-tree", &new, "-F", &words];
        args.extend(if head.is_empty() { vec![] } else { vec!["-p", head] });
        let commit = self.git(&args, None, None)?;
        point("commit built");

        // The files as they will stand on disk, with the line ends that this checkout wants.
        let prefix = format!("--prefix={}/", self.kb.join("out").display());
        let files: String = entries.iter().filter(|e| e.seen.is_some() && !gone(&e.new)).map(|e| format!("{}\0", e.path)).collect();
        self.git(&["checkout-index", "-q", "-z", "--stdin", &prefix], Some(files.as_bytes()), Some(&mine))?;
        let journal = Journal { name, commit, entries, edits };
        self.stage(&journal, Some(&ours))?;
        point("staging prepared");
        let (draft, path) = (self.kb.join("journal.new"), self.kb.join("journal"));
        save(&draft, &serde_json::to_vec(&journal).expect("plain data always becomes JSON"))?;
        at(&path, fs::rename(&draft, &path))?;
        point("journal written");

        // git's own lock on the staging area. A hard link appears whole or not at all, and its inode says that it is ours.
        let lock = self.repo.dir.join("index.lock");
        let end = Instant::now() + Duration::from_secs(5);
        while let Err(e) = fs::hard_link(&ours, &lock) {
            if e.kind() != io::ErrorKind::AlreadyExists {
                return at(&lock, Err(e));
            }
            if Instant::now() > end {
                return Err(refused(format!("{} is there: another git is running, or it was killed", lock.display())));
            }
            sleep(Duration::from_millis(50));
        }
        point("staging locked");
        if read(&real)? != staging {
            return Ok(Built::Again);
        }
        for (c, before) in changes.iter().zip(&disk) {
            if read(&self.disk(&c.path))? != *before {
                return Err(refused(format!("{} was changed meanwhile", c.path)));
            }
        }
        point("before the branch moves");
        let args = ["update-ref", "-m", &format!("kb: {message}"), "HEAD", &journal.commit, head];
        if let Err(f) = self.git(&args, None, None) {
            let now = git::ask(&self.repo.top, &["rev-parse", "-q", "--verify", "HEAD"])?.unwrap_or_default();
            return if now == head { Err(refused(f.message)) } else { Ok(Built::Again) };
        }
        point("branch moved");
        Ok(Built::Moved(journal))
    }

    /// Refuses unless each file is, in HEAD, in the staging area and on disk, what the writer read.
    fn free(&self, changes: &[Change], stored: &[Option<git::Blob>], disk: &[Option<Vec<u8>>]) -> Res<()> {
        let there: Vec<&Change> = changes.iter().zip(disk).filter(|(c, d)| !c.saved && d.is_some()).map(|(c, _)| c).collect();
        let versions = git::versions(&self.repo.top, &there.iter().map(|c| c.path.clone()).collect::<Vec<_>>())?;
        let versions: HashMap<&str, &str> = there.iter().map(|c| &c.path[..]).zip(versions.iter().map(String::as_str)).collect();
        let mut args = vec!["--literal-pathspecs", "diff", "--name-only", "-z", "--no-ext-diff", "--"];
        // A command line has room for so many names only, and without any git looks at all files.
        args.extend(there.iter().map(|c| &c.path[..]).filter(|_| there.len() <= 100));
        let look = self.looks_at_all(changes, stored, &versions)?;
        let dirty = if there.is_empty() { String::new() } else { self.git(&args, None, look.as_deref())? };
        let dirty: HashSet<&str> = dirty.split('\0').collect();
        for ((c, d), both) in changes.iter().zip(disk).zip(stored.chunks_exact(2)) {
            let (head, staged) = (both[0].as_ref().map(|b| &b.0), both[1].as_ref().map(|b| &b.0));
            let why = if !c.saved && c.old.is_none() && d.is_some() {
                "is there already"
            } else if head != staged || dirty.contains(&c.path[..]) || (d.is_none() && head.is_some()) {
                "has changes that are not committed"
            } else if head.is_none() && d.is_some() {
                "was never committed"
            } else if !c.saved && c.old.as_deref() != versions.get(&c.path[..]).copied() {
                "changed since it was read"
            } else {
                continue;
            };
            return Err(refused(format!("{} {why}", c.path)));
        }
        Ok(())
    }

    /// git diff is silent about a page that git was told to look away from. So when the bytes of a page are not the staged ones, it is
    /// asked with a copy of the staging area that has no such marks. An id alone cannot tell, since line ends may differ in a clean page.
    fn looks_at_all(&self, changes: &[Change], stored: &[Option<git::Blob>], versions: &HashMap<&str, &str>) -> Res<Option<PathBuf>> {
        let differs = |(c, both): &(&Change, &[Option<git::Blob>])| {
            both[1].as_ref().zip(versions.get(&c.path[..])).is_some_and(|(staged, version)| staged.0 != *version)
        };
        let names: String = changes.iter().zip(stored.chunks_exact(2)).filter(differs).map(|(c, _)| format!("{}\0", c.path)).collect();
        if names.is_empty() {
            return Ok(None);
        }
        unmarked(&self.repo, &self.kb.join("index"), &names).map(Some)
    }

    /// Makes our changes in a staging area, in ours before it is put in place or in the real one. What others have staged stays.
    fn stage(&self, j: &Journal, index: Option<&Path>) -> Res<()> {
        let names: Vec<String> = j.entries.iter().flat_map(|e| [format!(":0:{}", e.path), format!("{}:{}", j.commit, e.path)]).collect();
        let mut rows = String::new();
        for (e, both) in j.entries.iter().zip(git::blobs(&self.repo.top, &names, index)?.chunks_exact(2)) {
            let staged = both[0].as_ref().map_or("", |b| &b.0);
            let id = match (j.edits.iter().find(|l| l.path == e.path), both) {
                _ if staged == e.old || (staged.is_empty() && gone(&e.old)) => e.new.clone(),
                (Some(edit), [Some((_, text)), Some((_, goal))]) if !edit.done(text, goal) => {
                    self.git(&["hash-object", "-w", "--no-filters", "--stdin"], Some(&edit.apply(text)), None)?
                }
                _ => continue,
            };
            rows.push_str(&format!("{} {id}\t{}\0", e.mode, e.path));
        }
        self.git(&["update-index", "-z", "--index-info"], Some(rows.as_bytes()), index).map(|_| ())
    }

    /// The commit has landed. Brings the files and the staging area after it. Doing it twice does no harm.
    fn finish(&self, j: &Journal) -> Res<()> {
        let left =
            |what: &str| out::say(Tone::Note, &format!("{what} was changed by somebody else and stays as it is. The write is in {}", j.commit));
        for e in j.entries.iter() {
            let Some(seen) = e.seen else { continue };
            let (path, new) = (self.disk(&e.path), read(&self.kb.join("out").join(&e.path))?);
            let now = read(&path)?;
            if now != new && (mark(&now) != seen || !self.replace(&path, &now, new.as_deref(), "page half written")?) {
                left(&if j.name.ends_with(PRIVATE) { "a page of the import".into() } else { format!("{} on disk", e.path) });
            }
        }
        point("page written");
        let goals: Vec<String> = j.edits.iter().map(|e| format!("{}:{}", j.commit, e.path)).collect();
        for (e, goal) in j.edits.iter().zip(git::blobs(&self.repo.top, &goals, None)?) {
            let (path, goal) = (self.disk(&e.path), goal.map(|g| g.1).unwrap_or_default());
            loop {
                let now = read(&path)?;
                let text = now.clone().unwrap_or_default();
                if e.done(&text, &goal) {
                    break;
                }
                let new = e.apply(&text);
                if now.is_none() || new == text {
                    left(&format!("the line in {}", e.path));
                    break;
                }
                if let Some(more) = new.strip_prefix(&text[..]) {
                    // Written behind the end, which cannot lose a line that somebody adds at the same moment.
                    at(&path, File::options().append(true).open(&path).and_then(|mut f| f.write_all(more)))?;
                    break;
                }
                self.replace(&path, &now, Some(&new), "index half written")?;
            }
            point(if e.day.is_some() { "log written" } else { "index written" });
        }
        if self.holds_index() {
            let lock = self.repo.dir.join("index.lock");
            at(&lock, fs::rename(&lock, self.repo.dir.join("index")))?;
        } else {
            // A person removed our lock, as the message of git advises.
            self.stage(j, None)?;
        }
        point("staging in place");
        fs::remove_file(self.kb.join("journal")).ok();
        point("journal removed");
        Ok(())
    }

    /// Writes beside the file and renames, so that nobody reads half a file. False when the file is no longer what it was.
    fn replace(&self, path: &Path, was: &Option<Vec<u8>>, new: Option<&[u8]>, name: &str) -> Res<bool> {
        let beside = beside(path);
        if let Some(new) = new {
            fs::remove_file(&beside).ok(); // it can be a link that came with a clone, and the text would go where it leads
            save(&beside, new)?;
            // A file that is not there gets the mode that git gave it beside its text.
            let out = self.kb.join("out").join(path.strip_prefix(&self.repo.top).unwrap_or(path));
            if let Ok(m) = fs::metadata(path).or_else(|_| fs::metadata(out)) {
                fs::set_permissions(&beside, m.permissions()).ok();
            }
        }
        point(name);
        if read(path)? != *was {
            fs::remove_file(&beside).ok();
            return Ok(false);
        }
        if new.is_some() {
            at(path, fs::rename(&beside, path))?;
        } else {
            at(path, fs::remove_file(path))?;
            // git keeps no empty folder either. The first that is not empty ends this.
            path.ancestors().skip(1).take_while(|a| **a != *self.repo.top && fs::remove_dir(a).is_ok()).count();
        }
        Ok(true)
    }

    fn holds_index(&self) -> bool {
        let id = |p: PathBuf| fs::metadata(p).ok().map(|m| (m.dev(), m.ino()));
        id(self.repo.dir.join("index.lock")).is_some_and(|lock| id(self.kb.join("index")) == Some(lock))
    }

    fn abandon(&self) {
        if self.holds_index() {
            fs::remove_file(self.repo.dir.join("index.lock")).ok();
        }
        self.clean();
    }

    /// Empties our folder and leaves the lock.
    fn clean(&self) {
        for e in fs::read_dir(&self.kb).into_iter().flatten().flatten().filter(|e| e.file_name() != "lock") {
            fs::remove_file(e.path()).or_else(|_| fs::remove_dir_all(e.path())).ok();
        }
    }

    fn repair(&self) -> Res<Option<String>> {
        let path = self.kb.join("journal");
        let Some(text) = read(&path)? else {
            self.clean();
            return Ok(None);
        };
        let j: Journal = serde_json::from_slice(&text).map_err(|e| wrong(format!("{}: {e}", path.display())))?;
        // A git that died with us may have left its lock on the branch. It is ours if it holds our commit.
        let mut locks = vec![self.repo.dir.join("HEAD.lock")];
        if let Some(branch) = git::ask(&self.repo.top, &["symbolic-ref", "-q", "HEAD"])? {
            let lock = self.repo.common.join(format!("{branch}.lock"));
            if fs::read_to_string(&lock).is_ok_and(|id| id.trim() == j.commit) {
                fs::remove_file(&lock).ok();
            }
            locks.push(lock);
        }
        for lock in locks.iter().filter(|l| l.exists()) {
            // git had made it and not filled it yet, so nobody can prove whose it is.
            out::say(Tone::Note, &format!("{} is there. If no git is running, a killed one left it, and you may delete it", lock.display()));
        }
        let landed = git::ask(&self.repo.top, &["merge-base", "--is-ancestor", &j.commit, "HEAD"])?.is_some();
        let names: Vec<String> = j.entries.iter().map(|e| format!("HEAD:{}", e.path)).collect();
        let now = git::blobs(&self.repo.top, &names, None)?;
        let holds = j.entries.iter().zip(&now).any(|(e, b)| b.as_ref().map_or(gone(&e.new), |b| b.0 == e.new));
        let end = match (landed, holds) {
            (false, _) => "had not landed, and nothing of it is left".into(),
            (true, false) => format!("had landed as {}, but a later commit took it out again", j.commit),
            (true, true) => format!("had landed as {}, and its files are now in place", j.commit),
        };
        if landed && holds {
            for path in j.entries.iter().map(|e| self.disk(&e.path)) {
                fs::remove_file(beside(&path)).ok();
            }
            self.finish(&j)?;
        }
        self.abandon();
        out::say(Tone::Note, &format!("a write of {} was killed. It {end}", j.name));
        Ok(Some(j.name))
    }
}

/// The name under which a file is written before it takes its place.
fn beside(path: &Path) -> PathBuf {
    path.with_file_name(format!(".{}.kb-tmp", path.file_name().unwrap_or_default().to_string_lossy()))
}

/// Ends the name of a write whose pages have the titles of notes as their names, so that no message has them.
pub const PRIVATE: &str = "(the import from Joplin)";

/// How git writes that there is no file.
fn gone(id: &str) -> bool {
    id.bytes().all(|b| b == b'0')
}

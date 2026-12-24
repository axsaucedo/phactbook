//! Whether a log only grew. The rule and why it is not git's own count of removed lines: spike 05.
use crate::{Res, base::Base, git, git::Repo, wrong};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs, io,
    rc::Rc,
};

type Lines = Rc<Vec<Vec<u8>>>;

/// The lines without space at their ends and without empty ones. The entries begin at the first second-level heading.
fn lines(raw: &[u8], entries_only: bool) -> Vec<Vec<u8>> {
    let all: Vec<&[u8]> = raw.split(|b| *b == b'\n').map(<[u8]>::trim_ascii).collect();
    let first = all.iter().position(|l| entries_only && l.starts_with(b"## ")).unwrap_or(0);
    all[first..].iter().filter(|l| !l.is_empty()).map(|l| l.to_vec()).collect()
}

/// The lines of old that new does not have in the same order.
fn missing<'a>(old: &'a [Vec<u8>], new: &[Vec<u8>]) -> Vec<&'a Vec<u8>> {
    let mut at = 0;
    let gone = |line: &&Vec<u8>| match new[at..].iter().position(|n| n == *line) {
        Some(i) => {
            at += i + 1;
            false
        }
        None => true,
    };
    old.iter().filter(gone).collect()
}

#[derive(Default)]
struct History {
    /// The versions that must still be there, by commit.
    need: BTreeMap<String, Lines>,
    /// The commits that lost lines, oldest first.
    broke: Vec<(String, HashSet<Vec<u8>>)>,
}

/// Contents of many files as stored, so that no filter for line ends plays a part.
fn blobs(repo: &Repo, names: &[String]) -> Res<Vec<Option<Vec<u8>>>> {
    let raw = git::run(&repo.top, &["cat-file", "--batch"], names.join("\n").as_bytes())?.stdout;
    let (mut out, mut at) = (vec![], 0);
    while out.len() < names.len() {
        let end = raw[at..].iter().position(|b| *b == b'\n').ok_or_else(|| wrong("git cat-file stopped early"))? + at;
        let head = String::from_utf8_lossy(&raw[at..end]).into_owned();
        at = end + 1;
        if head.ends_with(" missing") {
            out.push(None);
            continue;
        }
        let size: usize = head.rsplit(' ').next().and_then(|n| n.parse().ok()).ok_or_else(|| wrong(format!("git cat-file says {head}")))?;
        out.push(Some(raw.get(at..at + size).ok_or_else(|| wrong("git cat-file stopped early"))?.to_vec()));
        at += size + 1;
    }
    Ok(out)
}

/// Walks the versions, oldest first. A commit whose log holds all that its parents needed takes their place. One that lost a
/// line does not count, and what its parents needed stays needed, so that putting the lines back clears the finding.
fn walk(repo: &Repo, path: &str, tip: &str, since: Option<&str>) -> Res<History> {
    let (place, not) = (format!(":(top,literal){path}"), since.map(|s| format!("^{s}")));
    let mut args = vec!["rev-list", "--full-history", "--parents", "--topo-order", "--reverse", tip];
    args.extend(not.as_deref());
    args.extend(["--", &place]);
    let r = git::run(&repo.top, &args, b"")?;
    if !r.status.success() {
        return Err(wrong(format!("the history of {path}: {}", String::from_utf8_lossy(&r.stderr).trim())));
    }
    let text = String::from_utf8_lossy(&r.stdout).into_owned();
    let rows: Vec<Vec<&str>> = text.lines().map(|l| l.split(' ').collect()).collect();
    let names: Vec<String> = rows.iter().map(|r| r[0]).chain(since).map(|c| format!("{c}:{path}")).collect();
    let mut blobs = blobs(repo, &names)?;
    let mut start = BTreeMap::new();
    if let Some(since) = since {
        start.insert(since.to_string(), Rc::new(lines(&blobs.pop().flatten().unwrap_or_default(), true)));
    }
    let mut out = History::default();
    let mut need: HashMap<&str, BTreeMap<String, Lines>> = HashMap::new();
    let (mut exists, mut gone): (HashSet<&str>, HashMap<&str, HashSet<Vec<u8>>>) = Default::default();
    for (row, blob) in rows.iter().zip(&blobs) {
        let (commit, parents) = (row[0], &row[1..]);
        let mut old = BTreeMap::new();
        for p in parents {
            old.extend(need.get(p).unwrap_or(&start).clone());
        }
        if parents.is_empty() {
            old.extend(start.clone());
        }
        // Where the log appears, it may have had another name before.
        if blob.is_some() && parents.len() < 2 && !parents.iter().any(|p| exists.contains(p)) {
            let before = format!("{commit}^");
            let moves = git::ask(&repo.top, &["diff-tree", "-r", "-z", "-M", "--diff-filter=R", "--name-status", &before, commit])?;
            let moves = moves.unwrap_or_default();
            for m in moves.split('\0').collect::<Vec<_>>().chunks_exact(3).filter(|m| m[2] == path) {
                let earlier = walk(repo, m[1], &before, since)?;
                old.extend(earlier.need);
                out.broke.extend(earlier.broke);
            }
        }
        if blob.is_some() {
            exists.insert(commit);
        }
        let new = lines(blob.as_deref().unwrap_or_default(), false);
        let lost: HashSet<Vec<u8>> = old.values().flat_map(|want| missing(want, &new)).cloned().collect();
        // Name the commit that did it, and not the ones that came after.
        let fresh: HashSet<Vec<u8>> = lost.iter().filter(|l| !parents.iter().any(|p| gone.get(p).is_some_and(|g| g.contains(*l)))).cloned().collect();
        if !fresh.is_empty() {
            out.broke.push((commit.to_string(), fresh));
        }
        if lost.is_empty() {
            old = BTreeMap::from([(commit.to_string(), Rc::new(lines(blob.as_deref().unwrap_or_default(), true)))]);
        }
        need.insert(commit, old);
        gone.insert(commit, lost);
    }
    out.need = rows.last().and_then(|r| need.remove(r[0])).unwrap_or(start);
    Ok(out)
}

pub struct Lost {
    /// Each line that is gone, with the commit that lost it, or None when that is not committed.
    pub lines: Vec<(String, Option<String>)>,
}

/// What the log on disk has lost since the commit, or since its beginning.
pub fn lost(base: &Base, repo: &Repo, log: &str, since: Option<&str>) -> Res<Lost> {
    let mut lost = Lost { lines: vec![] };
    if git::ask(&repo.top, &["rev-parse", "-q", "--verify", "HEAD"])?.is_none() {
        return Ok(lost);
    }
    let now = match fs::read(base.root.join(log)) {
        Ok(raw) => lines(&raw, false),
        Err(e) if e.kind() == io::ErrorKind::NotFound => vec![],
        Err(e) => return Err(wrong(format!("{log}: {e}"))),
    };
    let history = walk(repo, &base.in_repo(log), "HEAD", since)?;
    let mut seen = HashSet::new();
    for line in history.need.values().flat_map(|want| missing(want, &now)) {
        if seen.insert(line) {
            let by = history.broke.iter().rev().find(|(_, l)| l.contains(line)).map(|(c, _)| c.clone());
            lost.lines.push((String::from_utf8_lossy(line).into_owned(), by));
        }
    }
    Ok(lost)
}

//! The git program does all git work, and it is started only here.
use crate::{Res, wrong};
use std::{
    fs::File,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Output, Stdio},
};

pub fn run(dir: &Path, args: &[&str], input: &[u8]) -> Res<Output> {
    start(dir, args, Ok(input), None)
}

/// Runs git with an input, or with a file as its standard input, and with another file as its staging area.
pub fn start(dir: &Path, args: &[&str], input: Result<&[u8], &File>, index: Option<&Path>) -> Res<Output> {
    let failed = |e| wrong(format!("git does not start: {e}"));
    let mut git = Command::new("git");
    // A clone can hold a folder that git takes for a repository of its own, with settings that name programs to run.
    git.args(["-c", "safe.bareRepository=explicit", "-C"]).arg(dir).args(args);
    // A git hook that calls kb passes these on, and they would lead to another repository than dir.
    for name in ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR"] {
        git.env_remove(name);
    }
    git.env("GIT_OPTIONAL_LOCKS", "0").env("LC_ALL", "C");
    if let Some(index) = index {
        git.env("GIT_INDEX_FILE", index);
    }
    git.stdin(input.map_or_else(|f| f.try_clone().map(Stdio::from), |_| Ok(Stdio::piped())).map_err(failed)?);
    let mut child = git.stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(failed)?;
    let pipe = child.stdin.take();
    // Written beside the reading, or both sides could wait for each other on a long answer.
    let done = std::thread::scope(|s| {
        if let (Some(mut pipe), Ok(input)) = (pipe, input) {
            s.spawn(move || pipe.write_all(input));
        }
        child.wait_with_output()
    });
    done.map_err(|e| wrong(format!("git does not answer: {e}")))
}

/// What git prints, without the last line break, or None when it ends with an error.
pub fn ask(dir: &Path, args: &[&str]) -> Res<Option<String>> {
    let r = run(dir, args, b"")?;
    Ok(r.status.success().then(|| String::from_utf8_lossy(&r.stdout).trim_end_matches('\n').to_string()))
}

/// The same, but an error of git ends the command.
pub fn must(dir: &Path, args: &[&str]) -> Res<String> {
    good(run(dir, args, b"")?, args)
}

pub fn good(r: Output, args: &[&str]) -> Res<String> {
    if !r.status.success() {
        return Err(wrong(format!("git {}: {}", args[0], String::from_utf8_lossy(&r.stderr).trim())));
    }
    Ok(String::from_utf8_lossy(&r.stdout).trim_end_matches('\n').to_string())
}

/// The id that git gives to these very bytes, without filters.
pub fn version(dir: &Path, raw: &[u8]) -> Res<String> {
    good(run(dir, &["hash-object", "--stdin"], raw)?, &["hash-object"])
}

/// The same for many files on disk, named from the top, in one call.
pub fn versions(dir: &Path, paths: &[String]) -> Res<Vec<String>> {
    let args = ["hash-object", "--no-filters", "--stdin-paths"];
    let all: String = paths.iter().map(|p| format!("{p}\n")).collect();
    Ok(good(run(dir, &args, all.as_bytes())?, &args)?.lines().map(String::from).collect())
}

/// The id and the content.
pub type Blob = (String, Vec<u8>);

/// Id and content of many blobs as stored, so that no filter for line ends plays a part. None for what is not there.
pub fn blobs(dir: &Path, names: &[String], index: Option<&Path>) -> Res<Vec<Option<Blob>>> {
    let raw = start(dir, &["cat-file", "--batch"], Ok(names.join("\n").as_bytes()), index)?.stdout;
    let early = || wrong("git cat-file stopped early");
    let (mut out, mut at) = (vec![], 0);
    while out.len() < names.len() {
        let end = raw[at..].iter().position(|b| *b == b'\n').ok_or_else(early)? + at;
        let head = String::from_utf8_lossy(&raw[at..end]).into_owned();
        at = end + 1;
        if head.ends_with(" missing") {
            out.push(None);
            continue;
        }
        let size: usize = head.rsplit(' ').next().and_then(|n| n.parse().ok()).ok_or_else(|| wrong(format!("git cat-file says {head}")))?;
        let id = head.split(' ').next().unwrap_or_default().to_string();
        out.push(Some((id, raw.get(at..at + size).ok_or_else(early)?.to_vec())));
        at += size + 1;
    }
    Ok(out)
}

#[derive(Clone)]
pub struct Repo {
    /// The git folder of this checkout. A linked worktree has its own.
    pub dir: PathBuf,
    pub top: PathBuf,
    /// The way from the top to the folder that was asked for, empty or with a slash at the end.
    pub prefix: String,
    /// The same for all worktrees of a repository.
    pub common: PathBuf,
    pub shallow: bool,
}

pub fn repo(dir: &Path) -> Res<Option<Repo>> {
    let args = [
        "rev-parse",
        "--path-format=absolute",
        "--absolute-git-dir",
        "--show-toplevel",
        "--git-common-dir",
        "--is-shallow-repository",
        "--show-prefix",
    ];
    let r = run(dir, &args, b"")?;
    if !r.status.success() {
        let why = String::from_utf8_lossy(&r.stderr);
        if ["not a git repository", "must be run in a work tree", "cannot use bare repository"].iter().any(|w| why.contains(w)) {
            return Ok(None);
        }
        return Err(wrong(format!("{}: {}", dir.display(), why.trim())));
    }
    let text = String::from_utf8_lossy(&r.stdout);
    let mut line = text.lines();
    let mut next = || line.next().unwrap_or_default().to_string();
    Ok(Some(Repo { dir: next().into(), top: next().into(), common: next().into(), shallow: next() == "true", prefix: next() }))
}

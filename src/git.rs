//! The git program does all git work, and it is started only here.
use crate::{Res, wrong};
use std::{
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Output, Stdio},
};

pub fn run(dir: &Path, args: &[&str], input: &[u8]) -> Res<Output> {
    let mut git = Command::new("git");
    git.arg("-C").arg(dir).args(args);
    // A git hook that calls kb passes these on, and they would lead to another repository than dir.
    for name in ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR"] {
        git.env_remove(name);
    }
    git.env("GIT_OPTIONAL_LOCKS", "0").env("LC_ALL", "C");
    git.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = git.spawn().map_err(|e| wrong(format!("git does not start: {e}")))?;
    let mut pipe = child.stdin.take().expect("stdin is piped");
    // Written beside the reading, or both sides could wait for each other on a long answer.
    let done = std::thread::scope(|s| {
        s.spawn(move || pipe.write_all(input));
        child.wait_with_output()
    });
    done.map_err(|e| wrong(format!("git does not answer: {e}")))
}

/// What git prints, without the last line break, or None when it ends with an error.
pub fn ask(dir: &Path, args: &[&str]) -> Res<Option<String>> {
    let r = run(dir, args, b"")?;
    Ok(r.status.success().then(|| String::from_utf8_lossy(&r.stdout).trim_end_matches('\n').to_string()))
}

pub struct Repo {
    pub top: PathBuf,
    /// The way from the top to the folder that was asked for, empty or with a slash at the end.
    pub prefix: String,
    /// The same for all worktrees of a repository.
    pub common: PathBuf,
    pub shallow: bool,
}

pub fn repo(dir: &Path) -> Res<Option<Repo>> {
    let args = ["rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir", "--is-shallow-repository", "--show-prefix"];
    let r = run(dir, &args, b"")?;
    if !r.status.success() {
        let why = String::from_utf8_lossy(&r.stderr);
        if why.contains("not a git repository") || why.contains("must be run in a work tree") {
            return Ok(None);
        }
        return Err(wrong(format!("{}: {}", dir.display(), why.trim())));
    }
    let text = String::from_utf8_lossy(&r.stdout);
    let mut line = text.lines();
    let mut next = || line.next().unwrap_or_default().to_string();
    Ok(Some(Repo { top: next().into(), common: next().into(), shallow: next() == "true", prefix: next() }))
}

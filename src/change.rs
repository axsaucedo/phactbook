//! The commands that write: a page, a note, an edit, and the way back. All of them land through write.rs.
use crate::{
    Args, Fail, Res,
    base::{Base, Place, World, expand},
    git,
    git::Repo,
    joplin,
    look::Tone,
    out,
    pages::slug,
    refused,
    write::{Change, Edit, Landed, Plan, land},
    wrong,
};
use serde::Serialize;
use std::{
    fs,
    io::{IsTerminal, Read},
    path::Path,
    process::Command,
    time::{SystemTime, UNIX_EPOCH},
};

/// Year, month and day of a number of days since 1970, by the usual reckoning in eras of 400 years.
pub fn day(days: i64) -> String {
    let z = days + 719_468;
    let (era, d) = (z.div_euclid(146_097), z.rem_euclid(146_097));
    let y = (d - d / 1460 + d / 36_524 - d / 146_096) / 365;
    let d = d - (365 * y + y / 4 - y / 100);
    let m = (5 * d + 2) / 153;
    let (month, date) = (if m < 10 { m + 3 } else { m - 9 }, d - (153 * m + 2) / 5 + 1);
    format!("{:04}-{month:02}-{date:02}", y + era * 400 + (month <= 2) as i64)
}

/// The seconds since 1970 by the clock on the writer's wall. Only git knows the zone without another crate.
pub fn now() -> Res<i64> {
    let who = git::must(Path::new("/"), &["-c", "user.name=kb", "-c", "user.email=kb", "var", "GIT_COMMITTER_IDENT"])?;
    let mut end = who.rsplit(' ').map(|n| n.parse::<i64>().unwrap_or(0));
    let (zone, seconds) = (end.next().unwrap_or(0), end.next().unwrap_or(0));
    Ok(seconds + (zone / 100 * 60 + zone % 100) * 60)
}

fn repo(base: &Base) -> Res<&Repo> {
    base.repo.as_ref().ok_or_else(|| refused(format!("{} is not in git. Run 'git init' there first", base.root.display())))
}

/// A base that this branch lacks is that of another checkout, and a write there would land on its branch.
fn not_elsewhere(base: &Base) -> Res<()> {
    let Some(top) = &base.lacks else { return Ok(()) };
    let (name, top, root) = (&base.name, top.display(), base.root.display());
    Err(refused(format!("the branch of {top} does not have {name}, so it can only be read here. A write would land on another branch, in {root}")))
}

pub fn ours(base: &Base) -> Res<&Repo> {
    not_elsewhere(base)?;
    if !base.own {
        return Err(refused(format!("kb writes only into a base with its own kb.toml, and {} has none", base.root.display())));
    }
    repo(base)
}

/// The value of an option that is one line of text.
fn line<'a>(a: &'a Args, name: &str) -> Res<Option<&'a str>> {
    match a.get(name) {
        Some(l) if l.trim().is_empty() || l.contains(['\n', '\r']) => Err(wrong(format!("{name} takes one line of text"))),
        l => Ok(l),
    }
}

/// The line that the log gets. A base with a log wants one for every write.
fn log_edit(base: &Base, line: Option<&str>) -> Res<Option<Edit>> {
    match (&base.rules.log, line) {
        (Some(log), Some(line)) => {
            ours(base)?;
            let day = Some(day(now()?.div_euclid(86_400)));
            Ok(Some(Edit { path: base.in_repo(log), was: None, line: Some(line.into()), after: None, day }))
        }
        (Some(log), None) => Err(refused(format!("{} has a log, so say with --log LINE what {log} gets", base.name))),
        (None, Some(_)) => Err(refused(format!("{} has no log, so --log has no place", base.name))),
        (None, None) => Ok(None),
    }
}

/// The change of the index line of a page, or None when the line stays. Refused when somebody has it open.
fn index_edit(base: &Base, head: &str, page: &str, line: Option<String>) -> Res<Option<Edit>> {
    let Some(index) = &base.rules.index else { return Ok(None) };
    let (path, repo) = (base.in_repo(index), ours(base)?);
    let texts = git::blobs(&repo.top, &[format!("{head}:{path}"), format!(":0:{path}")], None)?;
    let (Some((_, text)), Some((_, staged)), Ok(disk)) = (&texts[0], &texts[1], fs::read(base.root.join(index))) else {
        return Err(refused(format!("the index {index} was never committed, or it is deleted and that is not committed")));
    };
    let was = base.line_of(index, text, page);
    if was == line {
        return Ok(None);
    }
    if [staged, &disk].into_iter().any(|t| base.line_of(index, t, page) != was) {
        return Err(refused(format!("the index line of {page} in {index} has changes that are not committed")));
    }
    let after = if was.is_none() { base.last_line_beside(index, text, page) } else { None };
    Ok(Some(Edit { path, was, line, after, day: None }))
}

pub fn write(a: &Args) -> Res<i32> {
    let (new, version) = (a.has("--new"), a.get("--read"));
    if new == version.is_some() {
        return Err(wrong("say either --new, or --read VERSION with the version that 'kb show PAGE --json' gives"));
    }
    if version.is_some_and(|v| !matches!(v.len(), 40 | 64) || !v.bytes().all(|b| b.is_ascii_hexdigit())) {
        return Err(refused("--read takes the full version that 'kb show PAGE --json' gives, and this is none"));
    }
    let (listed, said) = (line(a, "--index")?, line(a, "--log")?);
    let mut body = vec![];
    if std::io::stdin().is_terminal() {
        return Err(wrong("the text of the page comes from standard input"));
    }
    std::io::stdin().read_to_end(&mut body).map_err(|e| wrong(format!("standard input: {e}")))?;
    if body.is_empty() || std::str::from_utf8(&body).is_err() {
        return Err(wrong("the text of the page is empty or not UTF-8"));
    }
    let world = World::new()?;
    let repaired = world.repair(&a.words[0])?;
    let (mut base, page) = if new { world.fresh(&a.words[0])? } else { world.known(&a.words[0])? };
    let repo = ours(&base)?.clone();
    base.imagine(&page);
    let (index, is) = (base.rules.index.clone(), |rule: &Option<String>| rule.as_deref() == Some(&page));
    if is(&base.rules.log) {
        return Err(refused("the log only grows, by the --log of other writes"));
    }
    match (&index, listed) {
        (None, Some(_)) => return Err(refused(format!("{} has no index, so --index has no place", base.name))),
        (Some(index), Some(l)) if is(&base.rules.index) || base.line_of(index, l.trim_start().as_bytes(), &page).is_none() => {
            return Err(refused(format!("the line for {index} has no link that leads to {page}")));
        }
        (Some(index), None) if new && base.rules.complete.is_some() => {
            return Err(refused(format!("{index} names every page, so say with --index LINE how it names this one")));
        }
        _ => {}
    }
    let log = log_edit(&base, said)?;
    let landed = land(&repo, &base.root, |head| {
        let index = listed.map_or(Ok(None), |l| index_edit(&base, head, &page, Some(l.into())))?;
        let change = Change { path: base.in_repo(&page), old: version.map(String::from), new: Some(body.clone()), saved: false, runs: false };
        Ok(plan(&base, &page, "write", vec![change], [index, log.clone()]))
    })?;
    done(landed, repaired, "is committed", (Tone::Quiet, ""), a)
}

fn plan(base: &Base, page: &str, verb: &str, changes: Vec<Change>, edits: [Option<Edit>; 2]) -> Plan {
    let name = format!("{}/{page}", base.name);
    Plan { message: format!("docs: {verb} {page}"), name, changes, edits: edits.into_iter().flatten().collect() }
}

fn done(mut landed: Landed, repaired: Option<String>, what: &str, more: (Tone, &str), a: &Args) -> Res<i32> {
    landed.repaired = repaired.or(landed.repaired);
    out::landed(&landed, what, more, a.json);
    Ok(0)
}

#[derive(Serialize)]
pub struct Version {
    pub commit: String,
    pub date: String,
    pub author: String,
    pub subject: String,
}

/// The commits that touched a page, newest first.
fn versions(base: &Base, page: &str) -> Res<Vec<Version>> {
    let path = base.in_repo(page);
    let args = ["--literal-pathspecs", "log", "-z", "--format=%H%x1f%aI%x1f%an%x1f%s", "--", &path];
    // git calls it an error when there is no commit yet.
    let text = git::ask(&repo(base)?.top, &args)?.unwrap_or_default();
    let version = |row: &str| {
        let mut f = row.splitn(4, '\x1f').map(String::from);
        Some(Version { commit: f.next()?, date: f.next()?, author: f.next()?, subject: f.next()? })
    };
    Ok(text.split('\0').filter_map(version).collect())
}

pub fn history(a: &Args) -> Res<i32> {
    let (base, page) = World::new()?.known(&a.words[0])?;
    out::history(&format!("{}/{page}", base.name), &versions(&base, &page)?, a.json);
    Ok(0)
}

/// The commit that was named, or the last one that touched the page.
fn commit(base: &Base, page: &str, word: Option<&String>) -> Res<String> {
    let none = || wrong(format!("no commit has touched {}/{page} yet", base.name));
    let Some(word) = word else { return versions(base, page)?.into_iter().next().map(|v| v.commit).ok_or_else(none) };
    let found = git::ask(&repo(base)?.top, &["rev-parse", "-q", "--verify", "--end-of-options", &format!("{word}^{{commit}}")])?;
    found.ok_or_else(|| wrong(format!("git knows no commit {word}")))
}

#[derive(Serialize)]
pub struct Diff {
    pub page: String,
    pub commit: Option<String>,
    pub diff: String,
}

pub fn diff(a: &Args) -> Res<i32> {
    let (base, page) = World::new()?.known(&a.words[0])?;
    let (top, path) = (&repo(&base)?.top, base.in_repo(&page));
    let show = |args: &[&str]| -> Res<String> {
        let r = git::run(top, &[&["--literal-pathspecs"], args, &["--", &path]].concat(), b"")?;
        Ok(String::from_utf8_lossy(&r.stdout).into_owned())
    };
    let mut out = Diff { page: format!("{}/{page}", base.name), commit: None, diff: String::new() };
    if a.words.len() == 1 {
        out.diff = show(&["diff", "--no-color", "--no-ext-diff", "HEAD"])?;
        if out.diff.is_empty()
            && git::ask(top, &["--literal-pathspecs", "ls-files", "--error-unmatch", "--", &path])?.is_none()
            && base.is_page(&page)
        {
            let r = git::run(top, &["diff", "--no-color", "--no-ext-diff", "--no-index", "--", "/dev/null", &path], b"")?;
            out.diff = String::from_utf8_lossy(&r.stdout).into_owned();
        }
    }
    if out.diff.is_empty() {
        let commit = commit(&base, &page, a.words.get(1))?;
        out.diff = show(&["show", "--no-color", "--no-ext-diff", "--format=", "--first-parent", "-m", &commit])?;
        if out.diff.is_empty() {
            return Err(wrong(format!("{commit} did not touch {}", out.page)));
        }
        out.commit = Some(commit);
    }
    out::diff(&out, a.json);
    Ok(0)
}

pub fn undo(a: &Args) -> Res<i32> {
    let world = World::new()?;
    let repaired = world.repair(&a.words[0])?;
    let (mut base, page) = world.known(&a.words[0])?;
    let repo = ours(&base)?.clone();
    base.imagine(&page);
    if base.rules.log.as_ref() == Some(&page) {
        return Err(refused("the log only grows, so nothing in it is taken back"));
    }
    if versions(&base, &page)?.is_empty() {
        return Err(refused(format!("no commit has touched {}/{page} yet, so there is nothing to take back", base.name)));
    }
    let (commit, path) = (commit(&base, &page, a.words.get(1))?, base.in_repo(&page));
    let index = base.rules.index.clone().filter(|i| *i != page);
    let at = |p: &str| [format!("{commit}:{p}"), format!("{commit}^:{p}")];
    let names: Vec<String> = at(&path).into_iter().chain(index.iter().flat_map(|i| at(&base.in_repo(i)))).collect();
    let blobs = git::blobs(&repo.top, &names, None)?;
    if blobs[0] == blobs[1] {
        return Err(wrong(format!("{commit} did not touch {}/{page}", base.name)));
    }
    let tree = ["--literal-pathspecs", "ls-tree", &format!("{commit}^"), "--", &path];
    let runs = blobs[0].is_none() && git::must(&repo.top, &tree)?.starts_with("100755");
    let line = |i: usize| blobs.get(i).and_then(|b| base.line_of(index.as_ref()?, &b.as_ref()?.1, &page));
    let (now, before) = (line(2), line(3));
    let short: String = commit.chars().take(12).collect();
    let said = base.rules.log.as_ref().map(|_| format!("- took back {page}, as it was before {short}"));
    let log = log_edit(&base, said.as_deref())?;
    let landed = land(&repo, &base.root, |head| {
        let mut names = vec![format!("{head}:{path}")];
        names.extend(index.iter().map(|i| format!("{head}:{}", base.in_repo(i))));
        let held = git::blobs(&repo.top, &names, None)?;
        if held[0] != blobs[0] {
            return Err(refused(format!("{page} changed since {short}")));
        }
        let held = held.get(1).and_then(|b| base.line_of(index.as_ref()?, &b.as_ref()?.1, &page));
        if now != before && held != now {
            return Err(refused(format!("the index line of {page} in {} changed since {short}", index.as_deref().unwrap_or_default())));
        }
        let edit = if now == before { None } else { index_edit(&base, head, &page, before.clone())? };
        let old = fs::read(base.root.join(&page)).ok().map(|raw| git::version(&repo.top, &raw)).transpose()?;
        let change = Change { path: path.clone(), old, new: blobs[1].as_ref().map(|b| b.1.clone()), saved: false, runs };
        Ok(plan(&base, &page, &format!("take back {short} in"), vec![change], [edit, log.clone()]))
    })?;
    let what = match (&blobs[0], &blobs[1]) {
        (_, None) => "is removed".into(),
        (None, _) => "is back".into(),
        _ => format!("is as it was before {short}"),
    };
    let again = format!("A second undo takes this back:\nkb undo {}", out::shell(&format!("{}/{page}", base.name)));
    done(landed, repaired, &what, (Tone::Quiet, &again), a)
}

/// The base for notes, or how to get one.
pub fn notes(world: &World) -> Res<Place> {
    let place = world.all().iter().find(|p| p.entry.is_some_and(|i| world.config.bases[i].notes));
    let free = |name: &String| !world.all().iter().any(|p| p.name == *name) && !expand(&format!("~/{name}")).exists();
    let name = std::iter::once("notes".into()).chain((2..).map(|n| format!("notes-{n}"))).find(free).unwrap_or_default();
    let commands = format!("git init ~/{name}\nkb add --notes --accept --own ~/{name}");
    place.cloned().ok_or_else(|| refused(format!("no base takes notes yet, and 'kb add --notes' makes one:\n{commands}")))
}

/// Keeps one thought as one page.
pub fn keep(text: &str) -> Res<Landed> {
    let first = text.lines().map(str::trim).find(|l| !l.is_empty()).ok_or_else(|| wrong("a note needs a text"))?;
    let title = first.chars().take(100).collect::<String>().trim_end().to_string();
    let world = World::new()?;
    let place = notes(&world)?;
    let repaired = world.heal(&place)?;
    let base = world.load(&place)?;
    let repo = ours(&base)?;
    if base.rules.log.is_some() || base.rules.complete.is_some() {
        return Err(refused(format!("{} has a log or an index that names every page. Use 'kb write' there", base.name)));
    }
    let time = joplin::time(SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as i64);
    let page = format!("---\ntitle: {}\ncreated: {time}\nupdated: {time}\n---\n{text}", out::quoted(&title));
    let mut landed = land(repo, &base.root, |head| {
        // Names that are taken, on disk or in the last commit, in any letter case.
        let mut taken: Vec<String> = ["index", "log", "readme", "agents", "claude"].map(|n| format!("{n}.md")).into();
        taken.extend(fs::read_dir(&base.root).into_iter().flatten().flatten().map(|e| e.file_name().to_string_lossy().to_lowercase()));
        if !head.is_empty() {
            let args = ["ls-tree", "--name-only", "-z", &format!("{head}:{}", repo.prefix)];
            taken.extend(git::must(&repo.top, &args)?.split('\0').map(str::to_lowercase));
        }
        let slug = slug(&title);
        let names = std::iter::once(format!("{slug}.md")).chain((2..).map(|n| format!("{slug}-{n}.md")));
        let name = names.into_iter().find(|n| !taken.contains(&n.to_lowercase())).unwrap_or_default();
        let change = Change { path: base.in_repo(&name), old: None, new: Some(page.clone().into()), saved: false, runs: false };
        Ok(plan(&base, &name, "note", vec![change], [None, None]))
    })?;
    landed.repaired = repaired.or(landed.repaired);
    Ok(landed)
}

pub fn note(a: &Args) -> Res<i32> {
    out::landed(&keep(&a.words.join(" "))?, "is committed", (Tone::Quiet, ""), a.json);
    Ok(0)
}

/// A page in an editor, from the text before it to the commit after it.
pub struct Draft {
    base: Base,
    page: String,
    before: Vec<u8>,
    after: Vec<u8>,
    /// Its version in HEAD when it was opened.
    first: Option<String>,
    dirty: bool,
    repaired: Option<String>,
}

impl Draft {
    pub fn new(word: &str) -> Res<Draft> {
        let world = World::new()?;
        let repaired = world.repair(word)?;
        let (base, page) = world.page(word)?;
        not_elsewhere(&base)?;
        let dirty = match &base.repo {
            Some(r) => {
                let path = base.in_repo(&page);
                let args = ["--literal-pathspecs", "status", "--porcelain", "-uall", "--ignored", "--", &path];
                // It is silent about a page that git was told to look away from, which ls-files -v shows by a small letter or an S.
                let mark = git::must(&r.top, &["--literal-pathspecs", "ls-files", "-v", "-z", "--", &path])?;
                let changed = || -> Res<bool> {
                    let held = git::blobs(&r.top, &[format!("HEAD:{path}")], None)?.remove(0).map(|b| b.0);
                    Ok(held != git::versions(&r.top, std::slice::from_ref(&path))?.pop())
                };
                !git::must(&r.top, &args)?.is_empty() || (mark.starts_with(|c: char| c == 'S' || c.is_lowercase()) && changed()?)
            }
            None => true,
        };
        let mut draft = Draft { base, page, before: vec![], after: vec![], first: None, dirty, repaired };
        (draft.before, draft.first) = (draft.read()?, draft.held("HEAD")?);
        Ok(draft)
    }

    fn read(&self) -> Res<Vec<u8>> {
        let file = self.base.root.join(&self.page);
        fs::read(&file).map_err(|e| wrong(format!("{}: {e}", file.display())))
    }

    /// The version of the page in a commit.
    fn held(&self, head: &str) -> Res<Option<String>> {
        let Some(repo) = &self.base.repo else { return Ok(None) };
        Ok(git::blobs(&repo.top, &[format!("{head}:{}", self.base.in_repo(&self.page))], None)?.remove(0).map(|b| b.0))
    }

    /// Opens the editor and waits for its end. The line is for those that take one.
    pub fn edit(&mut self, line: Option<usize>) -> Res<()> {
        let editor = ["VISUAL", "EDITOR"].into_iter().filter_map(|n| std::env::var(n).ok()).find(|v| !v.trim().is_empty());
        let editor = editor.unwrap_or_else(|| "vi".into());
        let name = editor.split_whitespace().next().unwrap_or_default().trim_matches(['\'', '"']).rsplit('/').next().unwrap_or_default();
        let line = line.filter(|_| ["vi", "vim", "nvim", "nano", "emacs", "micro"].contains(&name)).map(|l| format!("+{l}"));
        // As git does it: a shell reads the name, which may hold options and quotes.
        let mut call = Command::new("sh");
        call.arg("-c").arg(format!("{editor} \"$@\"")).arg(&editor).args(line).arg(self.base.root.join(&self.page));
        match call.status() {
            Ok(end) if end.success() => {}
            Ok(end) if end.code() == Some(127) => return Err(wrong(format!("the editor {editor} is not there"))),
            _ => return Err(wrong(format!("the editor {editor} failed"))),
        }
        self.after = self.read()?;
        Ok(())
    }

    /// Why the edit stays as it is on disk, whatever the log gets.
    pub fn stays(&self) -> Res<Option<String>> {
        let base = &self.base;
        Ok(if self.after == self.before {
            Some("nothing was saved".into())
        } else if !base.own || base.repo.is_none() {
            Some(format!("{} is not a base that kb writes to", base.name))
        } else if base.rules.log.as_ref() == Some(&self.page) {
            Some("the log only grows by --log".into())
        } else if self.dirty {
            Some("the page had changes before that were not committed".into())
        } else {
            self.late("HEAD")?
        })
    }

    fn late(&self, head: &str) -> Res<Option<String>> {
        let late = self.held(head)? != self.first;
        Ok(late.then(|| format!("somebody has written {} meanwhile. Your text is on disk", self.page)))
    }

    /// The git command that commits this page as it is on disk, and nothing of others. None when there is nothing to commit, and
    /// when somebody else has written the page meanwhile, since it would take their text out again.
    fn way_out(&self) -> Res<Option<String>> {
        let Some(repo) = self.base.repo.as_ref().filter(|_| self.after != self.before) else { return Ok(None) };
        if self.late("HEAD")?.is_some() {
            return Ok(None);
        }
        // Without this git reads a star or a bracket in a name as a pattern, and other pages may match it.
        let git = format!(
            "git -C {}{}",
            out::shell(&self.base.root.to_string_lossy()),
            if self.page.contains(['*', '?', '[', ':', '\\']) { " --literal-pathspecs" } else { "" }
        );
        let page = out::shell(&self.page);
        let known = git::ask(&repo.top, &["--literal-pathspecs", "ls-files", "--error-unmatch", "--", &self.base.in_repo(&self.page)])?.is_some();
        let add = if known { String::new() } else { format!("{git} add -- {page} && ") };
        Ok(Some(format!("{add}{git} commit -m {} -- {page}", out::shell(&format!("docs: edit {}", self.page)))))
    }

    pub fn has_log(&self) -> bool {
        self.base.rules.log.is_some()
    }

    /// Commits what was saved, or says why not.
    pub fn land(&self, said: Option<&str>) -> Res<(Landed, String)> {
        let (base, page) = (&self.base, &self.page);
        let mut why = self.stays()?;
        let log = if why.is_none() { log_edit(base, said) } else { Ok(None) };
        why = why.or(log.as_ref().err().map(|f| f.message.clone()));
        if why.is_none() {
            let log = log?;
            let landed = land(ours(base)?, &base.root, |head| {
                why = self.late(head)?;
                if let Some(why) = &why {
                    return Err(refused(why.clone()));
                }
                let change = Change { path: base.in_repo(page), old: None, new: Some(self.after.clone()), saved: true, runs: false };
                Ok(plan(base, page, "edit", vec![change], [None, log.clone()]))
            });
            if why.is_none() {
                let landed = landed?;
                return Ok((Landed { repaired: self.repaired.clone().or(landed.repaired), ..landed }, String::new()));
            }
        }
        let branch = base.repo.as_ref().map_or(Ok(None), |r| git::ask(&r.top, &["symbolic-ref", "-q", "--short", "HEAD"]))?.unwrap_or_default();
        let (name, folder) = (format!("{}/{page}", base.name), base.root.clone());
        let why = format!("not committed: {}", why.unwrap_or_default());
        Ok((Landed { page: name, commit: None, branch, folder, repaired: self.repaired.clone() }, why))
    }
}

pub fn edit(a: &Args) -> Res<i32> {
    let said = line(a, "--log")?;
    let mut draft = Draft::new(&a.words[0])?;
    let name = format!("{}/{}", draft.base.name, draft.page);
    draft.edit(None).map_err(|f| Fail { message: format!("{}, and nothing of {name} is committed", f.message), ..f })?;
    let (landed, mut why) = draft.land(said)?;
    if !why.is_empty()
        && let Some(command) = draft.way_out()?
    {
        why += &format!(". This commits the page as it is on disk, and nothing else:\n{command}");
    }
    if a.json && !why.is_empty() {
        out::say(Tone::Note, &why);
    }
    out::landed(&landed, "is committed", (Tone::Note, &why), a.json);
    Ok(0)
}

/// Writes kb.toml into the folder of a base that has none, and commits this one file.
pub fn own_rules(base: &Base) -> Res<Landed> {
    let text = toml::to_string(&base.rules).map_err(|e| wrong(e.to_string()))?;
    land(repo(base)?, &base.root, |_| {
        let change = Change { path: base.in_repo("kb.toml"), old: None, new: Some(text.clone().into()), saved: false, runs: false };
        let message = "docs: add the rules of this knowledge base".into();
        Ok(Plan { name: format!("{}/kb.toml", base.name), message, changes: vec![change], edits: vec![] })
    })
}

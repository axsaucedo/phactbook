//! The commands that write: a page, a note, an edit, and the way back. All of them land through write.rs.
use crate::{
    Args, Res,
    base::{Base, World},
    git,
    git::Repo,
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
    process::Command,
    time::{SystemTime, UNIX_EPOCH},
};

/// Year, month and day of a number of days since 1970, by the usual reckoning in eras of 400 years.
fn day(days: i64) -> String {
    let z = days + 719_468;
    let (era, d) = (z.div_euclid(146_097), z.rem_euclid(146_097));
    let y = (d - d / 1460 + d / 36_524 - d / 146_096) / 365;
    let d = d - (365 * y + y / 4 - y / 100);
    let m = (5 * d + 2) / 153;
    let (month, date) = (if m < 10 { m + 3 } else { m - 9 }, d - (153 * m + 2) / 5 + 1);
    format!("{:04}-{month:02}-{date:02}", y + era * 400 + (month <= 2) as i64)
}

/// The day where the writer is. Only git knows the zone without another crate.
fn today(repo: &Repo) -> Res<String> {
    let who = git::must(&repo.top, &["var", "GIT_COMMITTER_IDENT"])?;
    let mut end = who.rsplit(' ').map(|n| n.parse::<i64>().unwrap_or(0));
    let (zone, seconds) = (end.next().unwrap_or(0), end.next().unwrap_or(0));
    Ok(day((seconds + (zone / 100 * 60 + zone % 100) * 60).div_euclid(86_400)))
}

fn repo(base: &Base) -> Res<&Repo> {
    base.repo.as_ref().ok_or_else(|| refused(format!("{} is not in git. Run 'git init' there first", base.root.display())))
}

fn ours(base: &Base) -> Res<&Repo> {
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
            let day = Some(today(ours(base)?)?);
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
    let texts = git::blobs(&repo.top, &[format!("{head}:{path}"), format!(":{path}")], None)?;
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
        let change = Change { path: base.in_repo(&page), old: version.map(String::from), new: Some(body.clone()), saved: false };
        Ok(plan(&base, &page, "write", vec![change], [index, log.clone()]))
    })?;
    done(landed, repaired, a)
}

fn plan(base: &Base, page: &str, verb: &str, changes: Vec<Change>, edits: [Option<Edit>; 2]) -> Plan {
    let name = format!("{}/{page}", base.name);
    Plan { message: format!("docs: {verb} {page}"), name, changes, edits: edits.into_iter().flatten().collect() }
}

fn done(mut landed: Landed, repaired: Option<String>, a: &Args) -> Res<i32> {
    landed.repaired = repaired.or(landed.repaired);
    out::landed(&landed, "", a.json);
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
        let r = git::run(top, &[&["--literal-pathspecs", "-c", "color.ui=false"], args, &["--", &path]].concat(), b"")?;
        Ok(String::from_utf8_lossy(&r.stdout).into_owned())
    };
    let mut out = Diff { page: format!("{}/{page}", base.name), commit: None, diff: String::new() };
    if a.words.len() == 1 {
        out.diff = show(&["diff", "--no-ext-diff", "HEAD"])?;
        if out.diff.is_empty()
            && git::ask(top, &["--literal-pathspecs", "ls-files", "--error-unmatch", "--", &path])?.is_none()
            && base.is_page(&page)
        {
            let r = git::run(top, &["-c", "color.ui=false", "diff", "--no-ext-diff", "--no-index", "--", "/dev/null", &path], b"")?;
            out.diff = String::from_utf8_lossy(&r.stdout).into_owned();
        }
    }
    if out.diff.is_empty() {
        let commit = commit(&base, &page, a.words.get(1))?;
        out.diff = show(&["show", "--no-ext-diff", "--format=", "--first-parent", "-m", &commit])?;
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
        let change = Change { path: path.clone(), old, new: blobs[1].as_ref().map(|b| b.1.clone()), saved: false };
        Ok(plan(&base, &page, &format!("take back {short} in"), vec![change], [edit, log.clone()]))
    })?;
    done(landed, repaired, a)
}

pub fn note(a: &Args) -> Res<i32> {
    let text = a.words.join(" ");
    let first = text.lines().map(str::trim).find(|l| !l.is_empty()).ok_or_else(|| wrong("a note needs a text"))?;
    let title = first.chars().take(100).collect::<String>().trim_end().to_string();
    let world = World::new()?;
    let place = world.all().into_iter().find(|p| p.entry.is_some_and(|i| world.config.bases[i].notes));
    let place = place.ok_or_else(|| refused("no base takes notes yet. 'kb add --notes PATH' makes one do so"))?;
    let repaired = crate::write::repair(&place.root)?;
    let base = world.load(&place)?;
    let repo = ours(&base)?;
    if base.rules.log.is_some() || base.rules.complete.is_some() {
        return Err(refused(format!("{} has a log or an index that names every page. Use 'kb write' there", base.name)));
    }
    let time = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default();
    let s = time.as_secs() as i64;
    let time = format!("{}T{:02}:{:02}:{:02}.{:03}Z", day(s / 86_400), s / 3600 % 24, s / 60 % 60, s % 60, time.subsec_millis());
    let page = format!("---\ntitle: {}\ncreated: {time}\nupdated: {time}\n---\n{text}", out::quoted(&title));
    let landed = land(repo, &base.root, |head| {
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
        let change = Change { path: base.in_repo(&name), old: None, new: Some(page.clone().into()), saved: false };
        Ok(plan(&base, &name, "note", vec![change], [None, None]))
    })?;
    done(landed, repaired, a)
}

pub fn edit(a: &Args) -> Res<i32> {
    let said = line(a, "--log")?;
    let world = World::new()?;
    let repaired = world.repair(&a.words[0])?;
    let (base, page) = world.page(&a.words[0])?;
    let (file, path) = (base.root.join(&page), base.in_repo(&page));
    let read = || fs::read(&file).map_err(|e| wrong(format!("{}: {e}", file.display())));
    let top = base.repo.as_ref().map(|r| &r.top);
    let held = |head: &str| top.map_or(Ok(None), |top| Ok(git::blobs(top, &[format!("{head}:{path}")], None)?.remove(0).map(|b| b.0)));
    let (before, first) = (read()?, held("HEAD")?);
    let dirty = match top {
        Some(top) => !git::must(top, &["--literal-pathspecs", "status", "--porcelain", "-uall", "--ignored", "--", &path])?.is_empty(),
        None => true,
    };

    let editor = ["VISUAL", "EDITOR"].into_iter().filter_map(|n| std::env::var(n).ok()).find(|v| !v.trim().is_empty());
    let editor = editor.unwrap_or_else(|| "vi".into());
    // As git does it: a shell reads the name, which may hold options and quotes.
    let end = Command::new("sh").arg("-c").arg(format!("{editor} \"$@\"")).arg(&editor).arg(&file).status();
    if !end.as_ref().is_ok_and(|s| s.success()) {
        return Err(wrong(format!("the editor {editor} failed, and nothing of {}/{page} is committed", base.name)));
    }
    let after = read()?;
    let log = if base.own { log_edit(&base, said) } else { Ok(None) };
    let why = if after == before {
        "nothing was saved".into()
    } else if !base.own || base.repo.is_none() {
        format!("{} is not a base that kb writes to, so the edit is not committed", base.name)
    } else if base.rules.log.as_ref() == Some(&page) {
        "the log only grows by --log, so this edit is not committed".into()
    } else if dirty {
        "the page had changes before that were not committed, so the edit is not committed either".into()
    } else if let Err(f) = &log {
        format!("{}. The edit is not committed", f.message)
    } else {
        String::new()
    };
    let stays = |why: &str| {
        if a.json {
            out::say(Tone::Note, why);
        }
        let branch = top.map_or(Ok(None), |top| git::ask(top, &["symbolic-ref", "-q", "--short", "HEAD"]))?.unwrap_or_default();
        let folder = base.root.clone();
        out::landed(&Landed { page: format!("{}/{page}", base.name), commit: None, branch, folder, repaired: repaired.clone() }, why, a.json);
        Ok(0)
    };
    if !why.is_empty() {
        return stays(&why);
    }
    let (log, mut late) = (log?, false);
    let landed = land(ours(&base)?, &base.root, |head| {
        if held(head)? != first {
            late = true;
            return Err(refused(format!("somebody has written {page} meanwhile. Your text is on disk and not committed")));
        }
        let change = Change { path: path.clone(), old: None, new: Some(after.clone()), saved: true };
        Ok(plan(&base, &page, "edit", vec![change], [None, log.clone()]))
    });
    match landed {
        Err(f) if late => stays(&f.message),
        landed => done(landed?, repaired, a),
    }
}

/// Writes kb.toml into the folder of a base that has none, and commits this one file.
pub fn own_rules(base: &Base) -> Res<Landed> {
    let text = toml::to_string(&base.rules).map_err(|e| wrong(e.to_string()))?;
    land(repo(base)?, &base.root, |_| {
        let change = Change { path: base.in_repo("kb.toml"), old: None, new: Some(text.clone().into()), saved: false };
        let message = "docs: add the rules of this knowledge base".into();
        Ok(Plan { name: format!("{}/kb.toml", base.name), message, changes: vec![change], edits: vec![] })
    })
}

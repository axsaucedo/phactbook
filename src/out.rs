//! What each command prints. Nothing else writes to standard output or standard error, and look.rs says how it looks.
use crate::{
    Args, CODES, COMMANDS, Command,
    add::{Added, as_toml},
    base::Rules,
    change::{Diff, Version},
    check::Finding,
    find::Found,
    joplin::Report,
    look::{Cell, Screen, Tone, cell, glow, markdown, plain, quiet},
    pages::{Row, Shown, one_line},
    write::Landed,
};
use regex::RegexBuilder;
use serde::Serialize;
use std::{
    collections::BTreeMap,
    io::{Write, stderr, stdout},
    path::Path,
    sync::Mutex,
};

fn put(text: &str) {
    // A reader that has seen enough, as head does, is no error.
    let _ = stdout().write_all(text.as_bytes()).and_then(|()| stdout().flush());
}

/// serde leaves some control characters as they are, and some terminals obey them. Outside of a string there are none.
fn safe(json: String) -> String {
    let safe = |c: char| match c {
        '\x7f'..='\u{9f}' | '\u{2028}' | '\u{2029}' | '\u{feff}' | '\u{fffe}' | '\u{ffff}' => format!("\\u{:04x}", c as u32),
        c => c.to_string(),
    };
    json.chars().map(safe).collect()
}

pub fn json(value: &impl Serialize) {
    put(&(safe(serde_json::to_string_pretty(value).expect("plain data always becomes JSON")) + "\n"));
}

/// A text as JSON writes it, which YAML reads too.
pub fn quoted(text: &str) -> String {
    safe(serde_json::Value::from(text).to_string())
}

/// A word as a shell reads it.
pub fn shell(word: &str) -> String {
    let safe = !word.is_empty() && word.chars().all(|c| c.is_ascii_alphanumeric() || "/._-+,@%".contains(c));
    if safe { word.into() } else { format!("'{}'", word.replace('\'', r"'\''")) }
}

fn screen() -> Screen {
    Screen::new(&stdout())
}

pub fn many(n: usize, what: &str) -> String {
    format!("{n} {what}{}", if n == 1 { "" } else { "s" })
}

/// What was said while the browser has the screen, or None when it goes to standard error.
static KEPT: Mutex<Option<Vec<(Tone, String)>>> = Mutex::new(None);

pub fn keep() {
    *KEPT.lock().unwrap() = Some(vec![]);
}

pub fn kept() -> Vec<(Tone, String)> {
    KEPT.lock().unwrap().as_mut().map(std::mem::take).unwrap_or_default()
}

/// Says what nobody has seen yet, and from then on says all at once.
pub fn release() {
    let left = KEPT.lock().unwrap().take();
    left.into_iter().flatten().for_each(|(tone, message)| say(tone, &message));
}

/// Says something on standard error: a failure, or with Tone::Note a hint.
pub fn say(tone: Tone, message: &str) {
    if let Some(kept) = KEPT.lock().unwrap().as_mut() {
        return kept.push((tone, message.into()));
    }
    let mut s = Screen::new(&stderr());
    let (first, rest) = message.split_once('\n').unwrap_or((message, ""));
    s.prose_after(cell(tone, "kb: "), first);
    rest.lines().for_each(|l| s.whole(&format!("    {l}")));
    let _ = stderr().write_all(s.out.as_bytes());
}

pub fn help(command: Option<&Command>, as_json: bool) {
    let mut s = if as_json { Screen::pipe() } else { screen() };
    let common = [vec![glow("-j, --json"), plain("print JSON")], vec![glow("-h, --help"), plain("print this help")]];
    if let Some(c) = command {
        s.title(&[glow(c.call()), plain(c.help)]);
        let options = c.options.iter().map(|o| vec![glow(format!("{} {}", o.0, o.1).trim_end()), plain(o.2)]);
        s.table(&options.chain(common).collect::<Vec<_>>(), 2, true);
    } else {
        s.title(&[glow("kb"), plain("knowledge bases of Markdown pages")]);
        s.table(&COMMANDS.iter().map(|c| vec![glow(c.call()), plain(c.help)]).collect::<Vec<_>>(), 2, true);
        s.table(&common, 2, true);
        s.prose(Tone::Quiet, "A page is BASE/PATH, or a path in the base you stand in.");
        s.prose(Tone::Quiet, CODES);
    }
    if as_json { json(&s.out) } else { put(&s.out) }
}

pub fn text(text: &str, as_json: bool) {
    if as_json {
        return json(&text);
    }
    let mut s = screen();
    s.text(text, markdown());
    put(&s.out);
}

#[derive(Serialize)]
pub struct BaseRow {
    pub name: String,
    pub path: String,
    pub own: bool,
    pub notes: bool,
    pub rules: Option<Rules>,
}

pub const NO_BASE: &str = "no base is registered. 'kb add PATH' registers one";

pub fn bases(rows: &[BaseRow], as_json: bool) {
    if as_json {
        return json(&rows);
    }
    if rows.is_empty() {
        return say(Tone::Note, NO_BASE);
    }
    let mut s = screen();
    if s.terminal {
        s.title(&[glow("bases"), plain(many(rows.len(), "knowledge base"))]);
    }
    let row = |b: &BaseRow| {
        let state = match (&b.rules, b.own, b.notes) {
            (None, ..) => cell(Tone::Error, "✕ not readable"),
            (_, own, notes) => plain(format!("{}{}", if own { "own rules" } else { "read only" }, if notes { ", notes" } else { "" })),
        };
        vec![glow(&b.name), state, quiet(&b.path).path()]
    };
    s.table(&rows.iter().map(row).collect::<Vec<_>>(), 0, false);
    put(&s.out);
}

fn place(l: &Landed) -> String {
    let commit = l.commit.as_ref().map_or("nothing is committed".into(), |c| format!("commit {}", short(c)));
    format!("{commit} on {} in {}", l.branch, l.folder.display())
}

fn short(commit: &str) -> &str {
    commit.get(..12).unwrap_or(commit)
}

/// What became of a page, and more about it: a line of prose, and under it a command to copy.
pub fn landed(l: &Landed, what: &str, (tone, more): (Tone, &str), as_json: bool) {
    if as_json {
        return json(l);
    }
    let mut s = screen();
    s.title(&[glow(&l.page), plain(if l.commit.is_some() { what } else { "has no new commit" })]);
    let (first, command) = more.split_once('\n').unwrap_or((more, ""));
    if !more.is_empty() {
        s.prose(tone, first);
    }
    command.lines().for_each(|l| s.whole(l));
    s.prose(Tone::Quiet, &place(l));
    put(&s.out);
}

/// What became of each note, in the order in which it is printed. These add up to all notes.
const NOTES: [(&str, &str); 12] = [
    ("new", "new, and pages here now"),
    ("changed", "changed in Joplin, and taken over"),
    ("same", "the same here and in Joplin"),
    ("ours", "changed here only, and left as they are"),
    ("both", "changed on both sides. Yours stays, and Joplin's version has a page of its own"),
    ("uncommitted", "left alone, since the page has changes that are not committed"),
    ("deleted", "deleted here, and they stay deleted"),
    ("trash", "left out: in the trash of Joplin"),
    ("conflict", "left out: marked as a conflict by Joplin"),
    ("encrypted", "left out: encrypted, so there is no text to read"),
    ("no_notebook", "left out: their notebook does not exist"),
    ("from_kb", "left out, with what changed in them: kb exported them. --with-exported takes them"),
];
type Counts = BTreeMap<&'static str, usize>;

fn reports(s: &mut Screen, all: &[Report], none: &str) {
    s.prose(Tone::Quiet, &if all.is_empty() { none.to_string() } else { format!("For you to look at: {}", all.len()) });
    let mut causes: Vec<(&str, &str, Vec<&str>)> = vec![];
    for r in all {
        // A note goes by its id, which stands in front of its cause.
        let id = r.note.as_deref();
        let (about, cause) =
            (id.or(r.page.as_deref()).unwrap_or("all"), id.and_then(|i| r.message.split_once(i)).map_or(&r.message[..], |m| m.1.trim()));
        match causes.iter_mut().find(|(c, ..)| *c == cause) {
            Some((.., more)) => more.push(about),
            None => causes.push((cause, if id.is_some() { "note" } else { "page" }, vec![about])),
        }
    }
    let row = |about: &str, message: &str| vec![cell(Tone::Note, "▲"), glow(about).path(), plain(message)];
    let rows = causes.iter().flat_map(|(cause, what, about)| match &about[..] {
        [a, b, c, _, ..] => vec![row(&many(about.len(), what), &format!("{cause}. The first: {a}, {b}, {c}. --json has them all"))],
        few => few.iter().map(|a| row(a, cause)).collect(),
    });
    s.table(&rows.collect::<Vec<_>>(), 2, true);
}

pub fn import(base: &str, l: &Landed, counts: &mut Counts, all: &[Report], as_json: bool) {
    for (key, _) in NOTES.iter().chain(&[("coordinates", "")]) {
        counts.entry(key).or_default();
    }
    if as_json {
        return json(&serde_json::json!({ "commit": l.commit, "counts": counts, "reports": all }));
    }
    let (n, mut s) = (|key: &str| counts[key], screen());
    s.title(&[glow("import"), plain(format!("{} in the Joplin profile", many(n("notes"), "note")))]);
    let row = |n: usize, what: &str| vec![glow(format!("{n:>6}")), plain(what)];
    let mut rows: Vec<_> = NOTES.iter().filter(|(key, _)| n(key) > 0).map(|(key, what)| row(n(key), what)).collect();
    rows.push(row(n("notes"), "in all"));
    s.table(&rows, 0, true);
    if n("deleted") > 0 {
        s.prose(Tone::Plain, "To get back what was deleted here, revert the commit that removed it. This lists these commits with their pages:");
        s.whole(&format!("git -C {} -c core.quotePath=false log --diff-filter=D --oneline --name-only", shell(&l.folder.to_string_lossy())));
    }
    if n("compared") > 0 {
        s.prose(Tone::Plain, &format!("Compared with Joplin after writing: {}, and each says what its note says.", many(n("compared"), "page")));
    }
    let left =
        [("attachments", "attachment"), ("tags", "tag on notes"), ("coordinates", "place of a note"), ("empty_notebooks", "notebook without notes")];
    let left: Vec<String> = left.iter().filter(|(key, _)| n(key) > 0).map(|(key, what)| format!("{} x {what}", n(key))).collect();
    if !left.is_empty() {
        s.prose(Tone::Plain, &format!("Not taken over, since pages have no place for them: {}.", left.join(", ")));
    }
    if n("notes") > 0 {
        s.prose(Tone::Plain, "The order of notes that you made by hand stays in Joplin.");
    }
    if n("attachments") > 0 {
        s.prose(Tone::Plain, &format!("Links to attachments lead nowhere here. 'kb check {}' lists them.", shell(base)));
    }
    reports(&mut s, all, "Nothing needs you.");
    s.prose(Tone::Quiet, &place(l));
    put(&s.out);
}

pub fn export(folder: Option<&Path>, root: &str, counts: &Counts, all: &[Report], as_json: bool) {
    if as_json {
        return json(&serde_json::json!({ "folder": folder, "counts": counts, "reports": all }));
    }
    let (n, mut s) = (|key: &str| counts[key], screen());
    s.title(&[glow("export"), plain(format!("{} in {}", many(n("notes"), "note"), many(n("notebooks"), "notebook")))]);
    let rows = [("unchanged", "unchanged since the import, and left out"), ("versions", "versions from Joplin beside a page, and left out")];
    let rows: Vec<_> = rows.iter().filter(|(key, _)| n(key) > 0).map(|(key, what)| vec![glow(n(key)), plain(what)]).collect();
    s.table(&rows, 0, true);
    if let Some(folder) = folder {
        s.prose(Tone::Plain, &format!("The files are in {}. All notes come as new ones, under one new notebook: {root}", folder.display()));
        s.prose(Tone::Plain, "Take one of these three ways in:");
        let batch = |name: &str| glow(format!("joplin batch \"{}/{name}\"", folder.display())).path();
        s.table(
            &[
                vec![plain("the desktop app"), glow("File > Import > RAW, and this folder")],
                vec![plain("an empty profile"), batch("into-empty.txt")],
                vec![plain("a profile in use, all in one notebook"), batch("into-used.txt")],
            ],
            2,
            false,
        );
        s.prose(
            Tone::Plain,
            &format!(
                "Then compare: 'status' of Joplin must count {} there. Tags, attachments and places are not in pages.",
                many(n("notes"), "note")
            ),
        );
    } else {
        s.prose(Tone::Plain, "There is nothing to export, so no folder was made.");
    }
    reports(&mut s, all, "Nothing needs you.");
    put(&s.out);
}

pub fn history(page: &str, rows: &[Version], as_json: bool) {
    if as_json {
        return json(&rows);
    }
    let mut s = screen();
    if s.terminal {
        s.title(&[glow(page), plain(many(rows.len(), "commit"))]);
    }
    let row =
        |v: &Version| vec![glow(short(&v.commit)), quiet(v.date.get(..16).unwrap_or(&v.date).replace('T', " ")), quiet(&v.author), plain(&v.subject)];
    s.table(&rows.iter().map(row).collect::<Vec<_>>(), 0, true);
    put(&s.out);
}

pub fn diff(d: &Diff, as_json: bool) {
    if as_json {
        return json(d);
    }
    let mut s = screen();
    if s.terminal {
        let from = d.commit.as_ref().map_or("not committed".into(), |c| format!("commit {}", short(c)));
        s.title(&[glow(&d.page), plain(from)]);
    }
    let mut inside = false;
    s.text(&d.diff, |line| {
        inside |= line.starts_with("@@");
        match line.chars().next() {
            Some('+') if inside => Tone::Glow,
            Some(' ') => Tone::Plain,
            _ => Tone::Quiet,
        }
    });
    put(&s.out);
}

pub fn removed(name: &str, path: &str, as_json: bool) {
    if as_json {
        return json(&serde_json::json!({ "name": name, "path": path }));
    }
    let mut s = screen();
    s.title(&[glow(name), plain("is forgotten")]);
    s.line(&[quiet("its folder is as it was: "), quiet(path).path()]);
    put(&s.out);
}

pub fn added(a: &Added, landed: Option<&Landed>, as_json: bool) {
    if as_json {
        return json(a);
    }
    let (c, mut s) = (&a.counts, screen());
    s.title(&[glow(&a.name), plain(if a.accepted { "is registered with these rules" } else { "a proposal, and nothing is changed" })]);
    s.line(&[quiet(&a.path).path()]);
    as_toml(&a.rules).lines().for_each(|l| s.line(&[plain("  "), plain(l)]));
    let mut why = vec![("pages", c.pages.to_string())];
    why.push(("links", c.links.iter().map(|(style, n)| format!("{n} {style}")).collect::<Vec<_>>().join(", ")));
    why.push(("broken links", c.broken_links.to_string()));
    if let (Some(listed), Some(reached)) = (c.not_listed, c.not_reached) {
        why.push(("not listed", format!("{listed}, for complete = \"listed\"")));
        why.push(("not reached", format!("{reached}, for complete = \"reached\"")));
    }
    if let Some(days) = c.log_days {
        let since = if a.rules.log_since.is_some() { " since log_since" } else { "" };
        why.push(("log", many(days, "dated heading") + &c.log_lost.map_or(String::new(), |n| format!(", {} lost{since}", many(n, "line")))));
    }
    if !c.grades.is_empty() {
        why.push(("grades", c.grades.iter().map(|(w, n)| format!("{w} on {}", many(*n, "page"))).collect::<Vec<_>>().join(", ")));
    }
    s.line(&[glow("What is behind it")]);
    s.table(&why.into_iter().map(|(what, n)| vec![quiet(what), plain(n)]).collect::<Vec<_>>(), 2, true);
    if let Some(landed) = landed {
        s.prose(Tone::Plain, &format!("kb.toml is written: {}", place(landed)));
    }
    if !a.accepted {
        s.prose(Tone::Plain, "--accept keeps these rules in the config of kb, and --accept --own writes them into the folder and commits them.");
    }
    put(&s.out);
}

fn page(r: &Row) -> Vec<Cell> {
    vec![if r.archived { quiet(&r.page) } else { glow(&r.page) }.path(), plain(&r.title)]
}

pub fn pages(rows: &[Row], as_json: bool, all: bool) {
    if as_json {
        return json(&rows);
    }
    let mut s = screen();
    let shown: Vec<_> = rows.iter().filter(|r| all || !r.archived).map(page).collect();
    if s.terminal {
        s.title(&[glow("pages"), plain(many(shown.len(), "page"))]);
    }
    s.table(&shown, 0, false);
    if shown.len() < rows.len() {
        s.line(&[quiet(format!("{} left out, --all shows them", many(rows.len() - shown.len(), "archived page")))]);
    }
    put(&s.out);
}

pub fn found(found: &[Found], a: &Args) {
    if a.json {
        return json(&found);
    }
    if found.is_empty() {
        return say(Tone::Note, &format!("no page holds {}", a.words.join(" + ")));
    }
    let mut s = screen();
    if s.terminal {
        s.title(&[glow("find"), plain(format!("{} with {}", many(found.len(), "page"), a.words.join(" + ")))]);
    }
    let words: Vec<String> = a.words.iter().map(|w| regex::escape(w)).collect();
    let words = RegexBuilder::new(&words.join("|")).case_insensitive(true).build().expect("each word is escaped");
    for f in found {
        s.table(&[page(&f.row)], 0, false);
        for m in &f.matches {
            let (text, mut at, mut cells) = (m.text.trim(), 0, vec![quiet(format!("  {}: ", m.line))]);
            for hit in words.find_iter(text) {
                cells.extend([plain(&text[at..hit.start()]), glow(hit.as_str())]);
                at = hit.end();
            }
            cells.push(plain(&text[at..]));
            // A long line begins shortly before the word, or the window would not show it.
            if s.terminal && cells.len() > 2 {
                cells[1] = cells[1].clone().path().cut(24);
            }
            s.line(&cells);
        }
    }
    put(&s.out);
}

pub fn show(p: &Shown, as_json: bool) {
    if as_json {
        return json(p);
    }
    let mut s = screen();
    s.title(&[glow(&p.row.page), plain(one_line(&p.row.title))]);
    s.line(&[quiet(format!("version {}", p.version))]);
    s.text(&p.text, markdown());
    if !p.links.is_empty() {
        s.title(&[glow("links"), plain(p.links.len())]);
        let row = |l: &crate::pages::ShownLink| vec![quiet(l.line), plain(&l.target).path(), quiet(l.page.as_deref().unwrap_or("-")).path()];
        s.table(&p.links.iter().map(row).collect::<Vec<_>>(), 2, false);
    }
    if !p.backlinks.is_empty() {
        s.title(&[glow("backlinks"), plain(p.backlinks.len())]);
        s.table(&p.backlinks.iter().map(|l| vec![plain(format!("{}:{}", l.page, l.line)).path()]).collect::<Vec<_>>(), 2, false);
    }
    put(&s.out);
}

/// The findings of each base: its name, its number of pages, and what was found.
pub fn findings(done: &[(String, usize, Vec<Finding>)], as_json: bool) {
    if as_json {
        return json(&done.iter().flat_map(|d| &d.2).collect::<Vec<_>>());
    }
    let mut s = screen();
    for (name, pages, found) in done {
        let errors = found.iter().filter(|f| f.severity == "error").count();
        let state = |tone, n, what| if n > 0 { cell(tone, many(n, what)) } else { plain(many(n, what)) };
        let mut title = vec![glow(name), plain(many(*pages, "page"))];
        if s.terminal && found.is_empty() {
            title.push(cell(Tone::Good, "● all well"));
        } else {
            title.extend([state(Tone::Error, errors, "error"), state(Tone::Note, found.len() - errors, "note")]);
        }
        s.title(&title);
        if !s.terminal {
            found.iter().for_each(|f| s.line(&[plain(format!("{}:{}: {} [{}]", f.file, f.line, f.message, f.rule))]));
            continue;
        }
        let mut files: Vec<&str> = vec![];
        for f in found {
            if files.contains(&f.file.as_str()) {
                continue;
            }
            files.push(&f.file);
            s.line(&[glow(&f.file).path()]);
            let mark = |f: &Finding| if f.severity == "error" { cell(Tone::Error, "✕") } else { cell(Tone::Note, "▲") };
            let here = found.iter().filter(|o| o.file == f.file);
            s.table(&here.map(|f| vec![mark(f), quiet(f.line), quiet(f.rule), plain(&f.message)]).collect::<Vec<_>>(), 2, true);
        }
    }
    s.prose(Tone::Quiet, "This checks the shape of the pages, and not whether a claim is true.");
    put(&s.out);
}

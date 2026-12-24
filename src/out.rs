//! All that kb prints. Nothing else writes to standard output or standard error, so the look has one home.
use crate::{
    Args, COMMANDS, Command,
    add::{Added, as_toml},
    base::{Entry, Rules},
    check::Finding,
    find::Found,
    pages::{Row, Shown},
};
use serde::Serialize;
use std::io::{IsTerminal, Write, stderr, stdout};

fn put(text: &str) {
    // A reader that has seen enough, as head does, is no error.
    let _ = stdout().write_all(text.as_bytes()).and_then(|()| stdout().flush());
}

fn json(value: &impl Serialize) {
    put(&format!("{}\n", serde_json::to_string_pretty(value).expect("plain data always becomes JSON")));
}

/// Text from pages, names and git, for one line. A control character would steer the terminal or break the list, so it is shown.
fn line(text: &str) -> String {
    let show = |c: char| match c as u32 {
        n @ 0..=31 => char::from_u32(0x2400 + n).unwrap_or('?').to_string(),
        127 => '\u{2421}'.to_string(),
        n if c.is_control() => format!("\\u{{{n:x}}}"),
        _ => c.to_string(),
    };
    text.chars().map(show).collect()
}

/// The text of a page: exact in a pipe, and made harmless on a terminal.
fn body(text: &str) -> String {
    let mut out = text.to_string();
    if stdout().is_terminal() {
        out = out.replace("\r\n", "\n").split('\n').map(|l| l.split('\t').map(line).collect::<Vec<_>>().join("\t")).collect::<Vec<_>>().join("\n");
    }
    if !out.is_empty() && !out.ends_with('\n') {
        out.push('\n');
    }
    out
}

fn many(n: usize, what: &str) -> String {
    format!("{n} {what}{}", if n == 1 { "" } else { "s" })
}

/// Rows of cells in columns. The last cell of a row is not padded.
fn table(rows: &[Vec<String>], indent: &str) -> String {
    let width = |i: usize| rows.iter().filter_map(|r| r.get(i)).map(|c| c.chars().count()).max().unwrap_or(0);
    let widths: Vec<usize> = (0..rows.iter().map(Vec::len).max().unwrap_or(0)).map(width).collect();
    let mut out = String::new();
    for row in rows {
        let cells: Vec<String> = row.iter().zip(&widths).map(|(c, w)| format!("{c:<w$}")).collect();
        out.push_str(&format!("{indent}{}\n", cells.join("  ").trim_end()));
    }
    out
}

pub fn say(message: &str) {
    let text: Vec<String> = message.lines().map(line).collect();
    let _ = writeln!(stderr(), "kb: {}", text.join("\n    "));
}

pub fn help(command: Option<&Command>) {
    let common = [vec!["-j, --json".to_string(), "print JSON".into()], vec!["-h, --help".to_string(), "print this help".into()]];
    let Some(c) = command else {
        let rows: Vec<_> = COMMANDS.iter().map(|c| vec![format!("kb {} {}", c.name, c.args).trim_end().to_string(), c.help.into()]).collect();
        let codes = "Exit codes: 0 done, 1 a finding that is an error, 2 a wrong call or an error, 3 refused and nothing changed.";
        return put(&format!(
            "kb: knowledge bases of Markdown pages\n\n{}\n{}\nA page is BASE/PATH, or a path in the base you stand in.\n{codes}\n",
            table(&rows, "  "),
            table(&common, "  ")
        ));
    };
    let option = |o: &(&str, &str, &str)| vec![format!("{} {}", o.0, o.1).trim_end().to_string(), o.2.into()];
    let rows: Vec<_> = c.options.iter().map(option).chain(common).collect();
    put(&format!("kb {} {}\n\n{}\n\n{}", c.name, c.args, c.help, table(&rows, "  ")));
}

#[derive(Serialize)]
pub struct BaseRow {
    pub name: String,
    pub path: String,
    pub own: bool,
    pub notes: bool,
    pub rules: Option<Rules>,
}

pub fn bases(rows: &[BaseRow], as_json: bool) {
    if as_json {
        return json(&rows);
    }
    let row = |b: &BaseRow| {
        let mut what = vec![if b.own { "own rules" } else { "read only" }];
        if b.notes {
            what.push("notes");
        }
        if b.rules.is_none() {
            what = vec!["not readable"];
        }
        vec![line(&b.name), what.join(", "), line(&b.path)]
    };
    put(&table(&rows.iter().map(row).collect::<Vec<_>>(), ""));
}

pub fn removed(e: &Entry, as_json: bool) {
    #[derive(Serialize)]
    struct Removed<'a> {
        name: &'a str,
        path: &'a str,
    }
    if as_json {
        return json(&Removed { name: &e.name, path: &e.path });
    }
    put(&format!("{} is forgotten. Its folder {} is as it was.\n", line(&e.name), line(&e.path)));
}

pub fn added(a: &Added, landed: Option<&str>, as_json: bool) {
    if as_json {
        return json(a);
    }
    let c = &a.counts;
    let mut why = vec![vec!["pages".to_string(), c.pages.to_string()]];
    why.push(vec!["links".into(), c.links.iter().map(|(style, n)| format!("{n} {style}")).collect::<Vec<_>>().join(", ")]);
    why.push(vec!["broken links".into(), c.broken_links.to_string()]);
    if let (Some(listed), Some(reached)) = (c.not_listed, c.not_reached) {
        why.push(vec!["not listed".into(), format!("{listed}, for complete = \"listed\"")]);
        why.push(vec!["not reached".into(), format!("{reached}, for complete = \"reached\"")]);
    }
    if let Some(days) = c.log_days {
        let lost = c
            .log_lost
            .map_or(String::new(), |n| format!(", {} lost{}", many(n, "line"), if a.rules.log_since.is_some() { " since log_since" } else { "" }));
        why.push(vec!["log".into(), format!("{}{lost}", many(days, "dated heading"))]);
    }
    if !c.grades.is_empty() {
        why.push(vec!["grades".into(), c.grades.iter().map(|(w, n)| format!("{w} on {}", many(*n, "page"))).collect::<Vec<_>>().join(", ")]);
    }
    let head = if a.accepted { "is registered with these rules" } else { "has no kb.toml. This is a proposal, and nothing is changed" };
    let rules: String = as_toml(&a.rules).lines().map(|l| format!("  {}\n", line(l))).collect();
    let mut out = format!("{} {head}: {}\n\n{rules}\nWhat is behind it:\n\n{}", line(&a.name), line(&a.path), table(&why, "  "));
    if let Some(landed) = landed {
        out.push_str(&format!("\nkb.toml is written: {}\n", line(landed)));
    }
    if !a.accepted {
        out.push_str("\nAdd --accept to keep these rules in the config of kb, or --accept --own to write them into the folder and commit them.\n");
    }
    put(&out);
}

pub fn pages(rows: &[Row], as_json: bool, all: bool) {
    if as_json {
        return json(&rows);
    }
    let shown: Vec<_> = rows.iter().filter(|r| all || !r.archived).map(|r| vec![line(&r.page), line(&r.title)]).collect();
    let mut out = table(&shown, "");
    if shown.len() < rows.len() {
        out.push_str(&format!("{} left out, --all shows them\n", many(rows.len() - shown.len(), "archived page")));
    }
    put(&out);
}

pub fn found(found: &[Found], a: &Args) {
    if a.json {
        return json(&found);
    }
    let mut out = String::new();
    for f in found {
        out.push_str(&format!("{}  {}\n", line(&f.row.page), line(&f.row.title)));
        out.extend(f.matches.iter().map(|m| format!("  {}: {}\n", m.line, line(m.text.trim()))));
    }
    put(&out);
}

pub fn show(s: &Shown, as_json: bool) {
    if as_json {
        return json(s);
    }
    let mut out = format!("{}: {}\nversion {}\n\n{}", line(&s.row.page), line(&s.row.title), s.version, body(&s.text));
    if !s.links.is_empty() {
        let rows: Vec<_> =
            s.links.iter().map(|l| vec![format!("line {}", l.line), line(&l.target), line(l.page.as_deref().unwrap_or("-"))]).collect();
        out.push_str(&format!("\nLinks\n{}", table(&rows, "  ")));
    }
    if !s.backlinks.is_empty() {
        let rows: Vec<_> = s.backlinks.iter().map(|l| vec![format!("{}:{}", line(&l.page), l.line)]).collect();
        out.push_str(&format!("\nBacklinks\n{}", table(&rows, "  ")));
    }
    put(&out);
}

/// The findings of each base: its name, its number of pages, and what was found.
pub fn findings(done: &[(String, usize, Vec<Finding>)], as_json: bool) {
    if as_json {
        return json(&done.iter().flat_map(|d| &d.2).collect::<Vec<_>>());
    }
    let mut out = String::new();
    for (name, pages, found) in done {
        let errors = found.iter().filter(|f| f.severity == "error").count();
        let (errors, notes) = (many(errors, "error"), many(found.len() - errors, "note"));
        out.push_str(&format!("{}: {}, {errors}, {notes}\n", line(name), many(*pages, "page")));
        for f in found {
            out.push_str(&format!("{}:{}: {} [{}]\n", line(&f.file), f.line, line(&f.message), f.rule));
        }
        out.push('\n');
    }
    out.push_str("This checks the shape of the pages, and not whether a claim is true.\n");
    put(&out);
}

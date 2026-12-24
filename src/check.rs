//! The findings: what breaks the rules of a base. They speak of its shape, and never of whether a claim is true.
use crate::{
    Res,
    base::{Base, Complete},
    git, log,
    pages::{Block, Page, To},
    wrong,
};
use regex::Regex;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Serialize)]
pub struct Finding {
    pub base: String,
    pub file: String,
    pub line: usize,
    pub rule: &'static str,
    pub severity: &'static str,
    pub message: String,
}

/// The pages that each page links to, without itself.
pub fn graph(base: &Base, pages: &[Page]) -> BTreeMap<String, BTreeSet<String>> {
    let to = |p: &Page| p.links.iter().filter_map(|l| base.page_of(&base.resolve(&p.path, l))).filter(|t| *t != p.path).collect();
    pages.iter().map(|p| (p.path.clone(), to(p))).collect()
}

/// The pages that the index leads to, through any number of links or, for "listed", through one.
pub fn led_to(graph: &BTreeMap<String, BTreeSet<String>>, index: &str, rule: Complete) -> BTreeSet<String> {
    let direct = graph.get(index).cloned().unwrap_or_default();
    if rule == Complete::Listed {
        return direct;
    }
    let (mut seen, mut todo) = (direct.clone(), Vec::from_iter(direct));
    while let Some(page) = todo.pop() {
        todo.extend(graph.get(&page).into_iter().flatten().filter(|p| seen.insert(p.to_string())).cloned());
    }
    seen
}

pub struct Grades {
    opens: Regex,
    within: Regex,
    address: Regex,
    number: Regex,
}

impl Grades {
    pub fn new(words: &[String]) -> Res<Grades> {
        let words: Vec<String> = words.iter().map(|w| regex::escape(w.trim_matches(['[', ']', ' ']))).collect();
        let (word, end) = (format!("(?:{})", words.join("|")), r"(?:[^\w-]|$)");
        let regex = |r: String| Regex::new(&r).map_err(|e| wrong(format!("grades: {e}")));
        Ok(Grades {
            opens: regex(format!(r"(?i)^\s*[\[(]?{word}{end}"))?,
            within: regex(format!(r"(?i)(?:^|[^\w-]){word}:|[(\[]{word}{end}|\| *{word}{end}"))?,
            address: regex(r"https?://\S+|\d{4}-\d\d(?:-\d\d)?|\b(?:19|20)\d\d\b".into())?,
            number: regex(r"(?:^|[^\w.-])\d".into())?,
        })
    }

    fn graded(&self, b: &Block) -> bool {
        b.marked.iter().any(|m| self.opens.is_match(m)) || self.within.is_match(&b.text)
    }

    fn claim(&self, b: &Block) -> bool {
        !b.heading && self.number.is_match(&self.address.replace_all(&b.text, ""))
    }

    /// A page that states a number and says nowhere how anybody knows.
    pub fn misses(&self, page: &Page) -> bool {
        page.blocks.iter().any(|b| self.claim(b)) && !page.blocks.iter().any(|b| self.graded(b))
    }
}

pub fn check(base: &Base) -> Res<Vec<Finding>> {
    let mut found = vec![];
    let mut add = |file: &str, line, rule, message: String| {
        let severity = if matches!(rule, "broken-link" | "log-rewritten") { "error" } else { "note" };
        found.push(Finding { base: base.name.clone(), file: file.into(), line, rule, severity, message });
    };
    let (rules, pages) = (&base.rules, base.read_all());
    for p in &pages {
        if let Some(why) = &p.unread {
            add(&p.path, 1, "not-checked", format!("the page cannot be read: {why}"));
        } else if let Err(e) = std::str::from_utf8(&p.raw) {
            let line = 1 + p.raw[..e.valid_up_to()].iter().filter(|b| **b == b'\n').count();
            add(&p.path, 1, "not-text", format!("the page is not UTF-8, first on line {line}"));
        }
        for l in p.links.iter().filter(|l| base.resolve(&p.path, l) == To::Nowhere) {
            add(&p.path, l.line, "broken-link", format!("the link {} leads nowhere", l.target));
        }
    }
    let special = |p: &str| rules.index.as_deref() == Some(p) || rules.log.as_deref() == Some(p);
    if let Some(index) = &rules.index {
        let graph = graph(base, &pages);
        let led = rules.complete.map(|c| (c, led_to(&graph, index, c)));
        let linked: BTreeSet<&String> = graph.values().flatten().collect();
        for p in pages.iter().map(|p| &p.path).filter(|p| !special(p)) {
            match &led {
                Some((Complete::Listed, led)) if !led.contains(p) => add(p, 1, "not-listed", format!("{index} has no link to this page")),
                Some((Complete::Reached, led)) if !led.contains(p) => add(p, 1, "not-reached", format!("no way of links leads here from {index}")),
                _ => {}
            }
            if !linked.contains(p) {
                add(p, 1, "no-links-to", "no other page links to this one".into());
            }
        }
    }
    if let Some(words) = &rules.grades {
        let grades = Grades::new(words)?;
        for p in pages.iter().filter(|p| !special(&p.path) && grades.misses(p)) {
            add(&p.path, 1, "ungraded", format!("the page states a number and has no grade: {}", words.join(", ")));
        }
    }
    if let Some(log) = &rules.log {
        check_log(base, log, &mut add)?;
    }
    found.sort_by(|a, b| (a.severity, &a.file, a.line).cmp(&(b.severity, &b.file, b.line)));
    Ok(found)
}

fn check_log(base: &Base, log: &str, add: &mut impl FnMut(&str, usize, &'static str, String)) -> Res<()> {
    let Some(repo) = &base.repo else {
        add(log, 1, "not-checked", "the folder is not in git, so nobody can say whether the log only grew".into());
        return Ok(());
    };
    let since = base.rules.log_since.as_deref();
    if repo.shallow {
        add(log, 1, "not-checked", "the clone is shallow, so older changes of the log are not seen".into());
        if let Some(since) = since
            && git::ask(&repo.top, &["rev-parse", "-q", "--verify", &format!("{since}^{{commit}}")])?.is_none()
        {
            return Ok(());
        }
    }
    let lost = log::lost(base, repo, log, since)?.lines;
    if let Some((line, _)) = lost.first() {
        let mut by: Vec<String> = vec![];
        for (_, commit) in &lost {
            let name = commit.as_ref().map_or("a change that is not committed".into(), |c| c.chars().take(12).collect());
            if !by.contains(&name) {
                by.push(name);
            }
        }
        let lines = if lost.len() == 1 { "1 line is".into() } else { format!("{} lines are", lost.len()) };
        add(log, 1, "log-rewritten", format!("the log may only grow, but {lines} gone or changed, by {}. The first: {line}", by.join(", ")));
    }
    Ok(())
}

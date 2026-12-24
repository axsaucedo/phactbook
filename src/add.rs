//! Registering a base, and the proposal of rules for a folder that has none.
use crate::{
    Args, Res,
    base::{self, Base, Complete, Config, Entry, Links, Rules},
    check, git, log,
    look::Tone,
    out,
    pages::{Page, To, text},
    refused, wrong,
};
use regex::Regex;
use serde::Serialize;
use std::{collections::BTreeMap, fs};

/// What stands behind the rules, for the person who accepts them.
#[derive(Default, Serialize)]
pub struct Counts {
    pub pages: usize,
    /// Links that lead somewhere, by the style they are written in.
    pub links: BTreeMap<&'static str, usize>,
    pub broken_links: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub not_listed: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub not_reached: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub log_days: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub log_lost: Option<usize>,
    /// On how many pages besides the index each grade word stands.
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub grades: BTreeMap<String, usize>,
}

#[derive(Serialize)]
pub struct Added {
    pub name: String,
    pub path: String,
    pub rules: Rules,
    pub counts: Counts,
    pub accepted: bool,
}

pub fn add(a: &Args) -> Res<i32> {
    let folder = base::folder(&a.words[0])?;
    let known = Config::load()?.bases.into_iter().find(|e| e.dir() == folder);
    let has = fs::symlink_metadata(folder.join("kb.toml")).is_ok();
    if a.has("--own") && !a.has("--accept") && !has {
        return Err(wrong("--own needs --accept as well: look at the proposal first"));
    }
    let name = a.get("--name").map(String::from).or(known.as_ref().map(|e| e.name.clone())).unwrap_or_else(|| base::folder_name(&folder));
    base::good_name(&name)?;
    let stored = known.as_ref().and_then(|e| e.rules.clone());
    let settled = has || stored.is_some();
    let mut base = Base::load(&name, &folder, Some(&stored.clone().unwrap_or_default()))?;
    if !settled {
        base.rules = propose(&base)?;
    }
    let added = Added {
        name: name.clone(),
        path: folder.to_string_lossy().into(),
        rules: base.rules.clone(),
        counts: count(&base)?,
        accepted: settled || a.has("--accept"),
    };
    let mut landed = None;
    if added.accepted {
        let free = |config: &Config| match config.bases.iter().find(|e| e.name == name && e.dir() != folder) {
            Some(e) => Err(base::taken(&name, &e.path)),
            None => Ok(()),
        };
        free(&Config::load()?)?;
        let own = a.has("--own") && !has;
        if own {
            landed = Some(commit_rules(&base)?);
        }
        let rules = if has { stored } else { Some(base.rules.clone()).filter(|_| !own) };
        Config::change(|config| {
            free(config)?;
            if a.has("--notes") {
                config.bases.iter_mut().for_each(|e| e.notes = false);
            }
            let old = config.bases.iter().position(|e| e.dir() == folder);
            let notes = a.has("--notes") || old.is_some_and(|i| config.bases[i].notes);
            let entry = Entry { name: name.clone(), path: added.path.clone(), notes, rules };
            match old {
                Some(i) => config.bases[i] = entry,
                None => config.bases.push(entry),
            }
            Ok(())
        })?;
        if a.has("--notes") && !has && !own {
            out::say(Tone::Note, "kb writes only into a base with its own kb.toml. 'kb add PATH --accept --own' writes one");
        }
    }
    out::added(&added, landed.as_deref(), a.json);
    Ok(0)
}

/// Writes kb.toml and commits this one path. Whatever else is staged or changed stays as it is.
fn commit_rules(base: &Base) -> Res<String> {
    let root = &base.root;
    let Some(repo) = &base.repo else {
        return Err(refused(format!("{} is not in git, and --own commits kb.toml. Run 'git init' there first", root.display())));
    };
    let Some(branch) = git::ask(root, &["symbolic-ref", "-q", "--short", "HEAD"])? else {
        return Err(refused(format!("{} is on no branch, so a commit there would get lost", repo.top.display())));
    };
    let file = root.join("kb.toml");
    let text = toml::to_string(&base.rules).map_err(|e| wrong(e.to_string()))?;
    let made = fs::OpenOptions::new().write(true).create_new(true).open(&file).and_then(|mut f| std::io::Write::write_all(&mut f, text.as_bytes()));
    made.map_err(|e| wrong(format!("{}: {e}", file.display())))?;
    // git commits a path by name only when it knows it, and -N makes it known without staging its content.
    let steps: [&[&str]; 2] = [
        &["add", "-N", "--", "kb.toml"],
        &["-c", "commit.gpgsign=false", "commit", "-q", "--only", "-m", "docs: add the rules of this knowledge base", "--", "kb.toml"],
    ];
    for step in steps {
        let r = git::run(root, step, b"")?;
        if !r.status.success() {
            git::ask(root, &["rm", "-q", "--cached", "-f", "--ignore-unmatch", "--", "kb.toml"])?;
            fs::remove_file(&file).ok();
            let why = format!("{}{}", String::from_utf8_lossy(&r.stderr), String::from_utf8_lossy(&r.stdout));
            return Err(wrong(format!("kb.toml is not committed, and nothing is changed: {}", why.trim())));
        }
    }
    let commit = git::ask(root, &["rev-parse", "HEAD"])?.unwrap_or_default();
    Ok(format!("commit {} on {branch} in {}", commit.chars().take(12).collect::<String>(), root.display()))
}

/// How many links that lead somewhere are written in each style.
fn styles(base: &Base) -> BTreeMap<&'static str, usize> {
    let mut count = BTreeMap::from([("markdown", 0), ("no-extension", 0), ("wiki", 0)]);
    for path in &base.pages {
        let page = base.read_as(path, true);
        for l in &page.links {
            let written = l.target.split(['#', '?']).next().unwrap_or_default().to_lowercase();
            let style = match (l.wiki, written.ends_with(".md")) {
                (true, _) if base.resolve(path, l) != To::Nowhere => "wiki",
                (false, true) if matches!(base.path(path, &l.target, false, Links::Markdown), To::File(_)) => "markdown",
                (false, false) if !written.is_empty() && !written.ends_with('/') => match base.path(path, &l.target, false, Links::NoExtension) {
                    To::File(f) if f.ends_with(".md") => "no-extension",
                    _ => continue,
                },
                _ => continue,
            };
            *count.entry(style).or_default() += 1;
        }
    }
    count
}

fn dated_headings(page: &Page) -> (usize, usize) {
    let text = text(&page.raw);
    let heads: Vec<&str> = text.lines().filter_map(|l| l.strip_prefix("## ")).collect();
    let date = Regex::new(r"^\d{4}-\d\d-\d\d").expect("a fixed pattern");
    (heads.iter().filter(|h| date.is_match(h)).count(), heads.len())
}

/// On how many pages besides the index a word stands.
fn spread(pages: &[Page], index: &str, word: &str) -> usize {
    let word = Regex::new(&format!(r"(?:^|\W){}(?:\W|$)", regex::escape(word))).expect("the word is escaped");
    pages.iter().filter(|p| p.path != index && word.is_match(&text(&p.raw))).count()
}

/// The words that the index gives where it speaks of how sure it is, if they are in use on two other pages.
fn grade_words(pages: &[Page], index: &Page) -> Vec<String> {
    let asks = Regex::new(r"(?i)\bgrades?\b|how (we know|sure)|confidence").expect("a fixed pattern");
    let marked = Regex::new(r"\*\*([a-z]+)\*\*|`(\[[a-z]+\])`").expect("a fixed pattern");
    let (mut blocks, mut under): (Vec<String>, bool) = (vec![String::new()], false);
    for line in text(&index.raw).lines() {
        let heading = line.starts_with('#') && line.trim_start_matches('#').starts_with(' ');
        if heading {
            under = asks.is_match(line);
        }
        if heading || (!under && (line.is_empty() || line.starts_with("- ") || line.starts_with("* "))) {
            blocks.push(String::new());
        }
        let block = blocks.last_mut().expect("it begins with one");
        block.push_str(line);
        block.push('\n');
    }
    let mut words: Vec<String> = vec![];
    for block in blocks.iter().filter(|b| asks.is_match(b)) {
        for c in marked.captures_iter(block) {
            let word = c.get(1).or(c.get(2)).map_or("", |m| m.as_str());
            let bare = word.trim_matches(['[', ']']).to_string();
            if !words.contains(&bare) && spread(pages, &index.path, word) >= 2 {
                words.push(bare);
            }
        }
    }
    words
}

/// Rules read from what the base holds: spike 04. A person accepts them, since two real bases stand behind this.
fn propose(base: &Base) -> Res<Rules> {
    let count = styles(base);
    let mut links = ("markdown", Links::Markdown);
    for other in [("wiki", Links::Wiki), ("no-extension", Links::NoExtension)] {
        if count[other.0] > count[links.0] {
            links = other;
        }
    }
    let mut rules = Rules { links: Some(links.1), ..Rules::default() };
    let styled = Base::load(&base.name, &base.root, Some(&rules))?;
    let pages = styled.read_all();
    let graph = check::graph(&styled, &pages);
    let fronts = pages.iter().filter(|p| ["index.md", "readme.md"].contains(&p.path.to_lowercase().as_str()) && !graph[&p.path].is_empty());
    // Of two that link to as many pages, index.md is the index.
    let index = fronts.max_by_key(|p| (graph[&p.path].len(), p.path.to_lowercase() == "index.md"));
    let is_index = |p: &Page| index.is_some_and(|i| i.path == p.path);
    let days = |p: &&Page| Some(dated_headings(p)).filter(|(dated, all)| *dated >= 2 && dated * 2 > *all).map(|(dated, _)| dated);
    let logs = pages.iter().filter(|p| !p.path.contains('/') && !is_index(p) && days(p).is_some());
    if let Some(p) = logs.max_by_key(|p| days(p)) {
        rules.log = Some(p.path.clone());
        rules.log_since = since(&styled, &p.path)?;
    }
    if let Some(index) = index {
        rules.index = Some(index.path.clone());
        rules.complete = Some(Complete::Reached);
        rules.grades = Some(grade_words(&pages, index)).filter(|w| !w.is_empty());
    }
    Ok(rules)
}

/// The commit from which on the log only grew, when it did not always. What is not committed yet cannot be accepted this way.
fn since(base: &Base, log: &str) -> Res<Option<String>> {
    let Some(repo) = &base.repo else { return Ok(None) };
    let lost = log::lost(base, repo, log, None)?.lines;
    let committed: Vec<&String> = lost.iter().filter_map(|(_, commit)| commit.as_ref()).collect();
    let head = git::ask(&repo.top, &["rev-parse", "HEAD"])?.unwrap_or_default();
    for commit in committed.into_iter().chain([&head]) {
        let left = log::lost(base, repo, log, Some(commit))?.lines;
        if !lost.iter().any(|(_, c)| c.is_some()) {
            return Ok(None);
        }
        if left.iter().all(|(_, c)| c.is_none()) {
            return Ok(Some(commit.chars().take(12).collect()));
        }
    }
    Ok(None)
}

fn count(base: &Base) -> Res<Counts> {
    let (rules, pages) = (&base.rules, base.read_all());
    let mut out = Counts { pages: pages.len(), links: styles(base), ..Counts::default() };
    out.broken_links = pages.iter().map(|p| p.links.iter().filter(|l| base.resolve(&p.path, l) == To::Nowhere).count()).sum();
    if let Some(index) = &rules.index {
        let graph = check::graph(base, &pages);
        let others = |led: std::collections::BTreeSet<String>| {
            base.pages.iter().filter(|p| *p != index && Some(*p) != rules.log.as_ref() && !led.contains(*p)).count()
        };
        out.not_listed = Some(others(check::led_to(&graph, index, Complete::Listed)));
        out.not_reached = Some(others(check::led_to(&graph, index, Complete::Reached)));
    }
    if let Some(log) = &rules.log {
        out.log_days = pages.iter().find(|p| p.path == *log).map(|p| dated_headings(p).0);
        if let Some(repo) = &base.repo {
            out.log_lost = Some(log::lost(base, repo, log, rules.log_since.as_deref())?.lines.len());
        }
    }
    for word in rules.grades.iter().flatten() {
        out.grades.insert(word.clone(), spread(&pages, rules.index.as_deref().unwrap_or(""), word));
    }
    Ok(out)
}

/// The rules as kb.toml would hold them, one line each.
pub fn as_toml(rules: &Rules) -> String {
    toml::to_string(rules).unwrap_or_default()
}

//! The browser: bases with their folders, the pages in one, and the page. The state changes at once, and the drawing follows.
use crate::{
    Res,
    base::{self, Base, Config, World},
    change::{self, Draft},
    check, find,
    look::{Ink, Skin, Tone, Under, plain, visible, wrap},
    out,
    pages::{Page, To, one_line, text},
    render::{Bit, Drawn, Row, bit, render},
    write::Landed,
    wrong,
};
use ratatui::{
    Frame, Terminal,
    backend::CrosstermBackend,
    buffer::Buffer,
    crossterm::{
        cursor,
        event::{self, Event, KeyCode, KeyEvent, KeyEventKind, KeyModifiers},
        execute,
        terminal::{self, BeginSynchronizedUpdate, Clear, ClearType, EndSynchronizedUpdate, EnterAlternateScreen, LeaveAlternateScreen},
    },
    layout::Rect,
    style::{Modifier, Style},
};
use regex::Regex;
use rustix::{
    fs::{fcntl_getfl, fcntl_setfl},
    termios::{OptionalActions, tcgetattr, tcsetattr},
};
use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::{IsTerminal, stdin, stdout},
    path::Path,
    process::{Command, Stdio},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

const MOVE: f32 = 0.2;
/// True while an editor has the terminal, where Ctrl-c is the editor's and does not end us.
static LENT: AtomicBool = AtomicBool::new(false);
/// Whether the last Ctrl-c came while the terminal was ours.
static OURS: AtomicBool = AtomicBool::new(false);
const KEYS: &[(&str, &str)] = &[
    ("h l  Tab", "to the column beside"),
    ("j k  ↓ ↑", "move in a column"),
    ("gg G", "to the top, to the end"),
    ("^d ^u", "half a screen down, up"),
    ("n N", "next link or match, the one before"),
    ("Enter", "follow the link, open what is chosen"),
    ("^o", "back to where you were"),
    ("/", "search while typing, Tab for all bases"),
    ("b", "backlinks: the pages that link here"),
    ("c", "findings of the check in this base"),
    ("Esc", "end a search, close a list"),
    ("e", "edit this page, and commit it"),
    ("a", "add a thought to your notes"),
    ("v", "this page in ph view"),
    ("r", "read the files again"),
    ("q", "quit, and start here next time"),
];

struct Shelf {
    name: String,
    place: String,
    /// The base with its pages, sorted by path, or why it cannot be read.
    base: Res<(Base, Vec<Page>)>,
}

/// A row of the first column: a base, or a folder in it with a slash at its end.
struct Node {
    shelf: usize,
    folder: String,
    pages: usize,
}

/// A row of the second column.
struct Item {
    shelf: usize,
    path: String,
    title: String,
    /// What stands at its right end.
    side: String,
    mark: Tone,
    /// Where to open it, or 0 for its top.
    line: usize,
}

#[derive(Clone, PartialEq)]
enum List {
    Search { text: String, all: bool },
    Backlinks { base: String, path: String },
    Findings { base: String },
}

/// What the last row asks for.
enum Ask {
    Thought,
    /// The line for the log after an edit, and the one that a bare Enter takes.
    Log(Box<Draft>, String),
}

/// A place to come back to.
#[derive(Clone)]
struct Place {
    base: String,
    folder: String,
    path: Option<String>,
    focus: usize,
    seat: Seat,
    link: Option<usize>,
}

/// The first row in view: a byte of the source and its line, and the row and the width it had, which say it exactly.
#[derive(Clone, Copy, Default)]
struct Anchor {
    at: usize,
    line: usize,
    row: usize,
    width: usize,
}

/// Where the page is to stand once it is drawn.
#[derive(Clone, Default)]
enum Seat {
    #[default]
    Top,
    At(Anchor),
    /// The first row of a line at the top.
    From(usize),
    /// A line with something before it in view.
    Line(usize),
    Hit(usize),
    Head(String),
}

/// Beside the config, so that the next start is where the last one ended.
#[derive(Serialize, Deserialize)]
struct Last {
    page: String,
    line: usize,
    focus: usize,
}

/// Something that moves from its old place to its new one, fast and then settling.
#[derive(Default)]
struct Glide {
    from: f32,
    to: f32,
    since: Option<Instant>,
}

impl Glide {
    fn now(&self) -> f32 {
        let t = self.since.map_or(1.0, |s| (s.elapsed().as_secs_f32() / MOVE).min(1.0));
        self.from + (self.to - self.from) * (1.0 - (1.0 - t).powi(4))
    }

    fn go(&mut self, to: f32, glides: bool) {
        if to != self.to || !glides {
            // The first frame shows a move that has begun, or a key would seem to wait for it.
            let begun = Instant::now().checked_sub(Duration::from_millis(16));
            *self = Glide { from: self.now(), to, since: begun.filter(|_| glides) };
        }
    }

    fn moves(&self) -> bool {
        self.since.is_some_and(|s| s.elapsed().as_secs_f32() < MOVE)
    }
}

#[derive(Default)]
struct App {
    shelves: Vec<Shelf>,
    nodes: Vec<Node>,
    items: Vec<Item>,
    /// The chosen row of the first and of the second column.
    row: [usize; 2],
    /// The first row in view of both.
    first: [usize; 2],
    focus: usize,
    list: Option<List>,
    /// The place before the list was opened.
    origin: Option<Place>,
    typing: bool,
    /// A question, and what is typed so far.
    asks: Option<(Ask, String)>,
    page: Option<(usize, String)>,
    drawn: Drawn,
    /// The width it is drawn for, or 0 when it is to be drawn again.
    width: usize,
    height: usize,
    top: usize,
    seat: Seat,
    /// Where the reader left the page, and the row that this is at now. A window that changes its size moves only the second.
    anchor: Anchor,
    put_at: usize,
    link: Option<usize>,
    hit: Option<usize>,
    words: Option<Regex>,
    back: Vec<Place>,
    note: Option<(Tone, String)>,
    /// Something else has drawn on the screen.
    spoilt: bool,
    help: bool,
    /// A g that waits for the second one.
    g: bool,
    read_at: String,
    motion: bool,
    glides: [Glide; 4],
    jumps: [bool; 2],
    skin: Skin,
}

/// How a write ended, for the last row.
fn told(done: Res<(Landed, String)>) -> (Tone, String) {
    match done {
        Ok((l, _)) if l.commit.is_some() => (Tone::Good, format!("● {} is committed", l.page)),
        Ok((_, why)) => (Tone::Note, why),
        Err(f) => (Tone::Error, format!("not committed: {}", f.message)),
    }
}

fn many(n: usize, what: &str) -> String {
    format!("{n} {what}{}", if n == 1 { "" } else { "s" })
}

/// The time of day where the reader is.
fn clock() -> String {
    let minutes = (change::now().unwrap_or(0) / 60).rem_euclid(1440);
    format!("{:02}:{:02}", minutes / 60, minutes % 60)
}

fn shelves() -> Res<Vec<Shelf>> {
    let world = World::new()?;
    // The folder you stand in counts too, registered or not.
    let places = world.chosen(&[])?.into_iter().chain(world.here.clone().filter(|h| h.entry.is_none()));
    let one = &|p: base::Place| {
        let base = world.load(&p).map(|b| {
            let mut pages = b.read_all();
            // Each title here stands in a list or in a line.
            pages.iter_mut().for_each(|p| p.title = one_line(&p.title));
            (b, pages)
        });
        Shelf { name: p.name, place: p.root.to_string_lossy().into(), base }
    };
    // Side by side, since each base waits for a few calls of git, and somebody waits for all of them.
    Ok(std::thread::scope(|s| {
        let readers: Vec<_> = places.map(|p| s.spawn(move || one(p))).collect();
        readers.into_iter().map(|r| r.join().expect("a base is read without a panic")).collect()
    }))
}

/// What was typed, as words. A quoted phrase is one word.
fn words(text: &str) -> Vec<String> {
    let part = |(i, p): (usize, &str)| if i % 2 == 1 { vec![p.to_string()] } else { p.split_whitespace().map(String::from).collect() };
    text.split('"').enumerate().flat_map(part).filter(|w| !w.trim().is_empty()).collect()
}

impl App {
    fn new(start: Option<(String, String)>) -> Res<App> {
        let mut app = App {
            shelves: shelves()?,
            height: 1,
            read_at: clock(),
            motion: std::env::var_os("KB_MOTION").is_none_or(|v| v != "off"),
            jumps: [true; 2],
            skin: Skin::new(),
            ..App::default()
        };
        app.plant();
        app.fill();
        if let Some((base, path)) = start {
            app.open(&base, &path, Seat::Top);
        } else if let Some(last) = Last::load()
            && let Some((base, path)) = last.page.split_once('/')
        {
            app.open(base, path, Seat::From(last.line));
            app.focus = last.focus.min(2);
        } else if let Some(here) = World::new()?.here {
            app.row[0] = app.nodes.iter().position(|n| n.folder.is_empty() && app.shelves[n.shelf].name == here.name).unwrap_or(0);
            app.fill();
        }
        Ok(app)
    }

    /// The rows of the first column.
    fn plant(&mut self) {
        self.nodes.clear();
        for (shelf, s) in self.shelves.iter().enumerate() {
            let paths: Vec<&str> = s.base.iter().flat_map(|(_, pages)| pages.iter().map(|p| p.path.as_str())).collect();
            let mut folders: Vec<&str> = paths.iter().flat_map(|p| p.match_indices('/').map(|(i, _)| &p[..=i])).chain([""]).collect();
            folders.sort_by_key(|f| (f.starts_with("archive/"), *f));
            folders.dedup();
            for folder in folders {
                let pages = paths.iter().filter(|p| holds(folder, p)).count();
                self.nodes.push(Node { shelf, folder: folder.into(), pages });
            }
        }
    }

    fn base(&self, shelf: usize) -> Option<&(Base, Vec<Page>)> {
        self.shelves.get(shelf)?.base.as_ref().ok()
    }

    fn named(&self, name: &str) -> Option<usize> {
        self.shelves.iter().position(|s| s.name == name)
    }

    fn node(&self) -> Option<&Node> {
        self.nodes.get(self.row[0])
    }

    fn item(&self) -> Option<&Item> {
        self.items.get(self.row[1])
    }

    fn find(&self, shelf: usize, path: &str) -> Option<&Page> {
        let (_, pages) = self.base(shelf)?;
        pages.binary_search_by(|p| p.path.as_str().cmp(path)).ok().map(|i| &pages[i])
    }

    fn shown(&self) -> Option<&Page> {
        self.page.as_ref().and_then(|(shelf, path)| self.find(*shelf, path))
    }

    /// The rows of the second column, and the page of the first of them.
    fn fill(&mut self) {
        let (items, words) = match self.list.clone() {
            None => (self.browse(), None),
            Some(List::Search { text, all }) => self.search(&words(&text), all),
            Some(List::Backlinks { base, path }) => (self.named(&base).map_or(vec![], |s| self.backlinks(s, &path)), None),
            Some(List::Findings { base }) => match self.named(&base).map_or(Ok(vec![]), |s| self.findings(s)) {
                Ok(items) => (items, None),
                Err(f) => {
                    self.note = Some((Tone::Error, f.message));
                    (vec![], None)
                }
            },
        };
        self.items = items;
        self.words = words;
        self.row[1] = 0;
        self.jumps[1] = true;
        self.preview();
    }

    fn browse(&self) -> Vec<Item> {
        let Some((shelf, folder)) = self.node().map(|n| (n.shelf, n.folder.as_str())) else { return vec![] };
        let mut pages: Vec<&Page> = self.base(shelf).into_iter().flat_map(|(_, pages)| pages).filter(|p| holds(folder, &p.path)).collect();
        // The newest first, and those without a date after them, still by path.
        pages.sort_by(|a, b| b.updated.cmp(&a.updated));
        let side = |p: &Page| p.updated.as_ref().map_or(String::new(), |d| d.chars().take(10).collect());
        pages.into_iter().map(|p| Item { shelf, path: p.path.clone(), title: p.title.clone(), side: side(p), mark: Tone::Plain, line: 0 }).collect()
    }

    fn search(&self, words: &[String], all: bool) -> (Vec<Item>, Option<Regex>) {
        let chosen = self.node().map(|n| n.shelf);
        let Ok(each) = words.iter().map(|w| find::word(w)).collect::<Res<Vec<_>>>() else { return (vec![], None) };
        if each.is_empty() {
            return (vec![], None);
        }
        let mut found = vec![];
        for shelf in (0..self.shelves.len()).filter(|s| all || Some(*s) == chosen) {
            for p in self.base(shelf).into_iter().flat_map(|(_, pages)| pages) {
                if let Some((matches, named)) = find::on_page(&p.path, &p.raw, &each) {
                    let side = if all { self.shelves[shelf].name.clone() } else { String::new() };
                    let line = matches.first().map_or(0, |m| m.line);
                    found.push((!named, Item { shelf, path: p.path.clone(), title: p.title.clone(), side, mark: Tone::Plain, line }));
                }
            }
        }
        found.sort_by_key(|f| f.0);
        let any = words.iter().map(|w| regex::escape(w)).collect::<Vec<_>>().join("|");
        (found.into_iter().map(|f| f.1).collect(), Regex::new(&format!("(?i){any}")).ok())
    }

    fn backlinks(&self, shelf: usize, path: &str) -> Vec<Item> {
        let Some((base, pages)) = self.base(shelf) else { return vec![] };
        let mut found: Vec<Item> = vec![];
        for p in pages.iter().filter(|p| p.path != path) {
            for l in p.links.iter().filter(|l| base.page_of(&base.resolve(&p.path, l)).as_deref() == Some(path)) {
                if found.last().is_none_or(|f| f.path != p.path || f.line != l.line) {
                    let side = format!("line {}", l.line);
                    found.push(Item { shelf, path: p.path.clone(), title: p.title.clone(), side, mark: Tone::Plain, line: l.line });
                }
            }
        }
        found
    }

    fn findings(&self, shelf: usize) -> Res<Vec<Item>> {
        let Some((base, _)) = self.base(shelf) else { return Ok(vec![]) };
        let item = |f: check::Finding| {
            let mark = if f.severity == "error" { Tone::Error } else { Tone::Note };
            Item { shelf, title: format!("{}:{} {}", f.file, f.line, f.message), path: f.file, side: String::new(), mark, line: f.line }
        };
        Ok(check::check(base)?.into_iter().map(item).collect())
    }

    /// The page of the chosen row, at once and without Enter.
    fn preview(&mut self) {
        let Some(item) = self.item() else { return self.show(None, Seat::Top) };
        let seat = match self.list {
            None => Seat::Top,
            Some(List::Search { .. }) => Seat::Hit(item.line),
            Some(_) => Seat::Line(item.line),
        };
        let page = Some((item.shelf, item.path.clone())).filter(|(s, p)| self.find(*s, p).is_some());
        self.show(page, seat);
    }

    fn show(&mut self, page: Option<(usize, String)>, seat: Seat) {
        (self.page, self.seat, self.width) = (page, seat, 0);
        (self.link, self.hit) = (None, None);
        self.jumps[0] = true;
    }

    fn here(&self) -> Option<Place> {
        let node = self.node()?;
        Some(Place {
            base: self.shelves[self.page.as_ref().map_or(node.shelf, |p| p.0)].name.clone(),
            folder: node.folder.clone(),
            path: self.page.as_ref().map(|p| p.1.clone()),
            focus: self.focus,
            seat: Seat::At(self.anchor()),
            link: self.link,
        })
    }

    /// Chooses a base or a folder of it in the first column.
    fn choose(&mut self, shelf: usize, folder: &str) {
        let at = self.nodes.iter().position(|n| n.shelf == shelf && n.folder == folder);
        self.row[0] = at.or_else(|| self.nodes.iter().position(|n| n.shelf == shelf)).unwrap_or(0);
    }

    /// Shows a page in the columns: in the folder that is chosen if it holds the page, else in its base. False when it is gone.
    fn open(&mut self, base: &str, path: &str, seat: Seat) -> bool {
        let Some(shelf) = self.named(base).filter(|s| self.find(*s, path).is_some()) else { return false };
        if !self.node().is_some_and(|n| n.shelf == shelf && holds(&n.folder, path)) {
            let folder = if path.starts_with("archive/") { &path[..=path.rfind('/').unwrap_or(0)] } else { "" };
            self.choose(shelf, folder);
        }
        (self.list, self.origin, self.typing) = (None, None, false);
        self.fill();
        self.row[1] = self.items.iter().position(|i| i.path == path).unwrap_or(0);
        self.show(Some((shelf, path.into())), seat);
        self.focus = 2;
        true
    }

    fn restore(&mut self, to: Place) {
        (self.list, self.origin, self.typing) = (None, None, false);
        if let Some(shelf) = self.named(&to.base) {
            self.choose(shelf, &to.folder);
        }
        let there = match &to.path {
            Some(path) => self.open(&to.base, path, to.seat),
            None => false,
        };
        if there {
            self.link = to.link;
        } else {
            self.fill();
            if let Some(path) = to.path {
                self.note = Some((Tone::Note, format!("{}/{path} is gone", to.base)));
            }
        }
        self.focus = to.focus;
    }

    /// Opens a list in the second column. The way back is the place before the first of them.
    fn start(&mut self, list: List) {
        if self.list.is_none() {
            self.origin = self.here();
        }
        (self.typing, self.list, self.focus) = (matches!(list, List::Search { .. }), Some(list), 1);
        self.fill();
    }

    /// Closes a list, or ends a search that was opened, or lets go of the link.
    fn escape(&mut self) {
        if self.list.take().is_some() {
            match self.origin.take() {
                Some(origin) => self.restore(origin),
                None => (self.typing, self.focus) = (false, 0),
            }
        } else if self.words.take().is_some() {
            // The rows are the same without the marks, so the page stays where it is.
            (self.seat, self.hit, self.width) = (Seat::At(self.anchor()), None, 0);
        } else {
            self.link = None;
        }
    }

    fn anchor(&self) -> Anchor {
        match self.drawn.rows.get(self.top) {
            Some(r) if self.top != self.put_at => Anchor { at: r.at, line: r.line, row: self.top, width: self.width },
            _ => self.anchor,
        }
    }

    /// Opens the chosen row of a list for good, or goes on into the page.
    fn enter(&mut self) {
        let Some(item) = self.item() else { return };
        if self.list.is_none() {
            self.focus = 2;
            return;
        }
        let (base, path) = (self.shelves[item.shelf].name.clone(), item.path.clone());
        let seat = Seat::At(self.anchor());
        let (words, hit, link, origin) = (self.words.clone(), self.hit, self.link, self.origin.clone());
        if self.open(&base, &path, seat) {
            (self.words, self.hit, self.link) = (words, hit, link);
            self.back.extend(origin);
        } else {
            self.note = Some((Tone::Note, format!("{base}/{path} is not a page")));
        }
    }

    fn follow(&mut self) {
        let Some(goal) = self.link.and_then(|l| self.drawn.links.get(l)) else {
            return self.note = Some((Tone::Quiet, "n chooses a link".into()));
        };
        let Some((shelf, _)) = self.page else { return };
        let target = goal.target.clone();
        let Some(page) = goal.page.clone() else {
            let (tone, why) = match goal.to {
                To::Nowhere => (Tone::Error, "there is no page"),
                To::Away => (Tone::Note, "not opened, it leads out of the base:"),
                _ => (Tone::Note, "this is not a page:"),
            };
            return self.note = Some((tone, format!("{why} {target}")));
        };
        let head = target.split_once('#').map(|(_, h)| h.to_lowercase().replace(' ', "-")).filter(|h| !h.is_empty());
        let from = self.here();
        let base = self.shelves[shelf].name.clone();
        if self.open(&base, &page, head.map_or(Seat::Top, Seat::Head)) {
            self.back.extend(from);
        }
    }

    /// The next match of a search, or else the next link.
    fn next(&mut self, forward: bool) {
        let matches = self.words.is_some();
        let rows: Vec<usize> = if matches { self.drawn.hits.clone() } else { self.drawn.links.iter().map(|l| l.row).collect() };
        if rows.is_empty() {
            return self.note = Some((Tone::Quiet, if matches { "no match in the text" } else { "no links on this page" }.into()));
        }
        self.focus = 2;
        let now = if matches { self.hit } else { self.link };
        let in_view = |r: &usize| *r >= self.top && *r < self.top + self.height;
        let to = match (now.filter(|n| *n < rows.len()), forward) {
            (Some(n), true) => (n + 1) % rows.len(),
            (Some(n), false) => (n + rows.len() - 1) % rows.len(),
            // The first one that the reader sees, not the first of the page.
            (None, true) => rows.iter().position(|r| *r >= self.top).unwrap_or(0),
            (None, false) => rows.iter().rposition(|r| in_view(r) || *r < self.top).unwrap_or(rows.len() - 1),
        };
        if matches {
            self.hit = Some(to)
        } else {
            self.link = Some(to)
        }
        if !in_view(&rows[to]) {
            self.top = rows[to].saturating_sub(self.height / 3).min(self.end());
        }
    }

    /// The last row that can stand at the top.
    fn end(&self) -> usize {
        self.drawn.rows.len().saturating_sub(self.height)
    }

    fn go(&mut self, by: isize) {
        let count = match self.focus {
            0 => self.nodes.len(),
            1 => self.items.len(),
            _ => return self.top = self.top.saturating_add_signed(by).min(self.end()),
        };
        let to = self.row[self.focus].saturating_add_signed(by).min(count.saturating_sub(1));
        if to == self.row[self.focus] {
            return;
        }
        self.row[self.focus] = to;
        if self.focus == 0 {
            (self.list, self.origin) = (None, None);
            self.fill();
        } else {
            if self.list.is_none() {
                self.words = None;
            }
            self.preview();
        }
    }

    fn chosen_base(&self) -> Option<String> {
        self.node().map(|n| self.shelves[n.shelf].name.clone())
    }

    /// Reads all files again and stays where the reader is, by the text of the first line in view, or by its number when that is gone.
    fn read_again(&mut self) {
        let new = match shelves() {
            Ok(new) => new,
            Err(f) => return self.note = Some((Tone::Error, f.message)),
        };
        let source = |p: &Page| text(&p.raw).trim_start_matches('\u{feff}').to_string();
        let old = self.shown().map(source).unwrap_or_default();
        let anchor = self.anchor();
        let page = self.page.as_ref().map(|(s, p)| (self.shelves[*s].name.clone(), p.clone()));
        let node = self.node().map(|n| (self.shelves[n.shelf].name.clone(), n.folder.clone()));
        let chosen = self.item().map(|i| (i.path.clone(), i.line));
        let (row, link, hit, words) = (self.row, self.link, self.hit, self.words.take());
        self.shelves = new;
        self.read_at = clock();
        self.plant();
        self.row[0] = row[0].min(self.nodes.len().saturating_sub(1));
        if let Some((base, folder)) = node
            && let Some(shelf) = self.named(&base)
        {
            self.choose(shelf, &folder);
        }
        self.fill();
        let same = |i: &Item| chosen.as_ref().is_some_and(|(p, l)| i.path == *p && (self.list.is_none() || i.line == *l));
        let kept = self.items.iter().position(same);
        self.row[1] = kept.unwrap_or(row[1]).min(self.items.len().saturating_sub(1));
        self.preview();
        let Some((base, path)) = page else { return };
        let Some((shelf, new)) = self.named(&base).and_then(|s| Some((s, source(self.find(s, &path)?)))) else {
            return self.note = Some((Tone::Note, format!("{base}/{path} is gone")));
        };
        if kept.is_none() {
            return;
        }
        let (old, new): (Vec<&str>, Vec<&str>) = (old.split('\n').collect(), new.split('\n').collect());
        let start = |lines: &[&str], n: usize| lines[..n].iter().map(|l| l.len() + 1).sum::<usize>();
        let line = anchor.line.saturating_sub(1).min(old.len() - 1);
        let near = (0..new.len()).filter(|n| new[*n] == old[line]).min_by_key(|n| n.abs_diff(line));
        let to = near.unwrap_or(line.min(new.len() - 1));
        // Below zero for the blank row before a line.
        let within = if near.is_some() { anchor.at as isize - start(&old, line) as isize } else { 0 };
        let at = start(&new, to).saturating_add_signed(within);
        self.show(Some((shelf, path)), Seat::At(Anchor { at, line: to + 1, ..anchor }));
        (self.link, self.hit) = (link, hit);
        if self.list.is_none() {
            self.words = words;
        }
    }

    /// ph draws the page in a popup over the pane, so there is nothing to give back.
    fn view(&mut self) {
        let Some((shelf, path)) = &self.page else { return };
        if std::env::var_os("PH_PANE").is_none_or(|v| v.is_empty()) {
            return self.note = Some((Tone::Note, "v needs a pane of ph".into()));
        }
        let file = Path::new(&self.shelves[*shelf].place).join(path);
        let done = Command::new("ph").arg("view").arg(file).stdin(Stdio::null()).output();
        let failed = match done {
            Ok(o) if o.status.success() => None,
            Ok(o) => Some(String::from_utf8_lossy(&o.stderr).trim().to_string()),
            Err(e) => Some(e.to_string()),
        };
        self.note = Some(failed.map_or((Tone::Quiet, "shown in ph view".into()), |why| (Tone::Error, format!("ph view: {why}"))));
    }

    /// The page in the editor, at the first line in view. If its base has a log, the last row then asks for a line.
    fn edit(&mut self) {
        let Some((shelf, path)) = &self.page else { return self.note = Some((Tone::Quiet, "no page is open".into())) };
        let (name, line) = (format!("{}/{path}", self.shelves[*shelf].name), self.anchor().line);
        let draft = Draft::new(&name).and_then(|mut d| self.lend(|| d.edit(Some(line))).map(|()| d));
        let draft = draft.and_then(|d| Ok((d.has_log() && d.stays()?.is_none(), d)));
        let done = match draft {
            Ok((true, draft)) => {
                self.read_again();
                let title = self.shown().map_or(name, |p| p.title.clone());
                return self.asks = Some((Ask::Log(draft.into(), format!("- Edited {title}.")), String::new()));
            }
            Ok((false, draft)) => draft.land(None),
            Err(f) => Err(f),
        };
        self.read_again();
        self.note = Some(told(done));
    }

    /// Gives the terminal to a program in its normal state, and takes it back.
    fn lend<T>(&mut self, run: impl FnOnce() -> Res<T>) -> Res<T> {
        give_back();
        let (modes, flags) = (tcgetattr(stdin()), fcntl_getfl(stdout()));
        LENT.store(true, Ordering::SeqCst);
        let done = run();
        LENT.store(false, Ordering::SeqCst);
        // An editor that was killed leaves the terminal as it had it, and what we find we would give back in the end.
        if let Ok(modes) = modes {
            let _ = tcsetattr(stdin(), OptionalActions::Flush, &modes);
        }
        // Neovim makes it non-blocking, and then a long frame would fail halfway.
        if let Ok(flags) = flags {
            let _ = fcntl_setfl(stdout(), flags);
        }
        // Keys that came in one read with the one that opened the editor were meant for it, and must not act here as commands.
        while event::poll(Duration::ZERO).unwrap_or(false) {
            let _ = event::read();
        }
        if done.is_err() {
            let _ = execute!(stdout(), event::DisableMouseCapture, event::PopKeyboardEnhancementFlags, cursor::SetCursorStyle::DefaultUserShape);
        }
        let _ = take_screen();
        self.spoilt = true;
        done
    }

    /// Ends a question. Nothing is lost when a thought cannot be kept: it stands there again.
    fn answer(&mut self, yes: bool) {
        let Some((ask, text)) = self.asks.take() else { return };
        let empty = text.trim().is_empty();
        let done = match &ask {
            Ask::Thought if !yes || empty => return,
            Ask::Thought => change::keep(&text).map(|l| (l, String::new())),
            Ask::Log(..) if !yes => return self.note = Some((Tone::Note, "not committed: the log got no line".into())),
            Ask::Log(draft, ready) => draft.land(Some(if empty { ready } else { &text })),
        };
        if let (Ask::Thought, Err(_)) = (&ask, &done) {
            self.asks = Some((ask, text));
        }
        self.read_again();
        self.note = Some(told(done));
    }

    /// Changes what is being typed.
    fn ask(&mut self, change: impl FnOnce(&mut String)) {
        if let Some((_, text)) = &mut self.asks {
            change(text);
        } else if let Some(List::Search { text, .. }) = &mut self.list {
            change(text);
            self.fill();
        }
    }

    fn type_key(&mut self, key: KeyEvent) {
        let control = key.modifiers.contains(KeyModifiers::CONTROL);
        match key.code {
            KeyCode::Esc if self.asks.is_some() => self.answer(false),
            KeyCode::Char('c') if control && self.asks.is_some() => self.answer(false),
            KeyCode::Enter if self.asks.is_some() => self.answer(true),
            KeyCode::Esc => self.escape(),
            KeyCode::Char('c' | 'o') if control => self.escape(),
            KeyCode::Char('u') if control => self.ask(String::clear),
            KeyCode::Char('w') if control => self.ask(|text| text.truncate(text.trim_end().rfind(' ').map_or(0, |i| i + 1))),
            KeyCode::Backspace => self.ask(|text| {
                text.truncate(text.grapheme_indices(true).next_back().map_or(0, |g| g.0));
            }),
            KeyCode::Char(c) if !control => self.ask(|text| text.push(c)),
            _ if self.asks.is_some() => {}
            KeyCode::Char('n' | 'j') if control => self.go(1),
            KeyCode::Char('p' | 'k') if control => self.go(-1),
            KeyCode::Down => self.go(1),
            KeyCode::Up => self.go(-1),
            KeyCode::Tab => {
                if let Some(List::Search { all, .. }) = &mut self.list {
                    *all = !*all;
                    self.fill();
                }
            }
            KeyCode::Enter if self.items.is_empty() => self.note = Some((Tone::Quiet, "nothing to open".into())),
            KeyCode::Enter => self.enter(),
            _ => {}
        }
    }

    /// Takes one key, and says whether to go on.
    fn key(&mut self, key: KeyEvent) -> bool {
        self.note = None;
        let g = std::mem::take(&mut self.g);
        if self.typing || self.asks.is_some() {
            self.type_key(key);
            return true;
        }
        let control = key.modifiers.contains(KeyModifiers::CONTROL);
        if std::mem::take(&mut self.help) {
            return true;
        }
        let half = (self.height / 2).max(1) as isize;
        match key.code {
            KeyCode::Char('c') if control => return false,
            KeyCode::Char('d') if control => self.go(half),
            KeyCode::Char('u') if control => self.go(-half),
            KeyCode::Char('o') if control && self.list.is_some() => self.escape(),
            KeyCode::Char('o') if control => match self.back.pop() {
                Some(place) => self.restore(place),
                None => self.note = Some((Tone::Quiet, "this is where you began".into())),
            },
            KeyCode::Char(_) if control => {}
            KeyCode::Char('q') => return false,
            KeyCode::Char('h') | KeyCode::Left => self.focus = self.focus.saturating_sub(1),
            KeyCode::Char('l') | KeyCode::Right => self.focus = (self.focus + 1).min(2),
            KeyCode::Tab => self.focus = (self.focus + 1) % 3,
            KeyCode::BackTab => self.focus = (self.focus + 2) % 3,
            KeyCode::Char('j') | KeyCode::Down => self.go(1),
            KeyCode::Char('k') | KeyCode::Up => self.go(-1),
            KeyCode::PageDown => self.go(2 * half),
            KeyCode::PageUp => self.go(-2 * half),
            KeyCode::Char('g') if g => self.go(isize::MIN),
            KeyCode::Char('g') => self.g = true,
            KeyCode::Char('G') => self.go(isize::MAX),
            KeyCode::Char('n') => self.next(true),
            KeyCode::Char('N') => self.next(false),
            KeyCode::Enter if self.focus == 0 => self.focus = 1,
            KeyCode::Enter if self.focus == 1 => self.enter(),
            KeyCode::Enter => self.follow(),
            KeyCode::Esc => self.escape(),
            KeyCode::Char('/') => self.start(List::Search { text: String::new(), all: false }),
            KeyCode::Char('b') => {
                let Some((shelf, path)) = self.page.clone() else { return true };
                if self.backlinks(shelf, &path).is_empty() {
                    self.note = Some((Tone::Quiet, "no page links here".into()));
                } else {
                    self.start(List::Backlinks { base: self.shelves[shelf].name.clone(), path });
                }
            }
            KeyCode::Char('c') => {
                let Some(base) = self.chosen_base() else { return true };
                self.start(List::Findings { base: base.clone() });
                if self.items.is_empty() {
                    let note = self.note.take();
                    self.escape();
                    self.note = note.or(Some((Tone::Good, format!("● all well in {base}"))));
                }
            }
            KeyCode::Char('e') => self.edit(),
            KeyCode::Char('a') => match World::new().and_then(|w| change::notes(&w)) {
                Ok(_) => self.asks = Some((Ask::Thought, String::new())),
                // The last row has no room for the commands below the reason.
                Err(f) => self.note = Some((Tone::Note, f.message.lines().next().unwrap_or_default().trim_end_matches(':').into())),
            },
            KeyCode::Char('v') => self.view(),
            KeyCode::Char('r') => {
                self.read_again();
                self.note = self.note.take().or(Some((Tone::Quiet, "read again".into())));
            }
            KeyCode::Char('?') => self.help = true,
            _ => {}
        }
        true
    }

    fn take(&mut self, event: Event) -> bool {
        match event {
            Event::Key(k) if k.kind != KeyEventKind::Release => return self.key(k),
            // Terminals send the end of a line as a carriage return. Only a thought has more than one line.
            Event::Paste(text) if matches!(self.asks, Some((Ask::Thought, _))) => {
                self.ask(|all| all.push_str(&text.replace("\r\n", "\n").replace('\r', "\n")));
            }
            Event::Paste(text) if self.typing || self.asks.is_some() => {
                self.ask(|all| all.push_str(&text.split_whitespace().collect::<Vec<_>>().join(" ")));
            }
            Event::FocusGained => self.read_again(),
            _ => {}
        }
        true
    }

    /// The columns that are drawn, each with its place and its width.
    fn columns(&self, width: u16) -> Vec<(usize, u16, u16)> {
        let (bases, pages) = ((width / 6).clamp(20, 30), (width / 4).clamp(26, 46));
        let page = |x: u16| (2, x, width - x);
        match (width, self.focus) {
            (100.., _) => vec![(0, 0, bases), (1, bases, pages), page(bases + pages)],
            (48.., 0) => vec![(0, 0, bases), (1, bases, width - bases)],
            (64.., _) => vec![(1, 0, pages), page(pages)],
            (_, 2) => vec![page(0)],
            (_, focus) => vec![(focus, 0, width)],
        }
    }

    /// Draws the page again when it or its width is new, and puts it where it is to stand.
    fn fit(&mut self, width: usize, height: usize) {
        let (width, height) = (width.max(1), height.max(1));
        let sits = (width, height) != (self.width, self.height);
        if self.width != 0 {
            self.anchor = self.anchor();
            if sits {
                (self.seat, self.jumps[0]) = (Seat::At(self.anchor), true);
            }
        }
        self.height = height;
        if width != self.width {
            let page = self.page.as_ref().and_then(|(s, p)| Some((&self.base(*s)?.0, self.find(*s, p)?)));
            self.drawn = page.map_or_else(Drawn::default, |(base, page)| render(base, page, width, self.words.as_ref()));
            self.width = width;
        }
        if sits {
            self.sit();
        }
        self.top = self.top.min(self.end());
        self.put_at = self.top;
        self.link = self.link.filter(|l| *l < self.drawn.links.len());
        self.hit = self.hit.filter(|h| *h < self.drawn.hits.len());
    }

    fn sit(&mut self) {
        let rows = &self.drawn.rows;
        let above = |row: usize| row.saturating_sub(self.height / 3);
        let at_line = |line: usize| if line > 1 { rows.iter().rposition(|r| r.line <= line).unwrap_or(0) } else { 0 };
        let mut kept = None;
        self.top = match std::mem::replace(&mut self.seat, Seat::Top) {
            Seat::Top => 0,
            Seat::At(anchor) => {
                let Anchor { at, row, width, .. } = anchor;
                kept = Some(anchor);
                if width == self.width && rows.get(row).is_some_and(|r| r.at == at) {
                    row
                } else {
                    let row = rows.partition_point(|r| r.at < at);
                    if rows.get(row).is_some_and(|r| r.at == at) { row } else { row.saturating_sub(1) }
                }
            }
            Seat::From(line) => rows.iter().position(|r| r.line >= line).unwrap_or(0),
            Seat::Line(line) => {
                self.link = self.drawn.links.iter().position(|l| l.line == line).filter(|_| self.list.is_some());
                above(self.link.map_or(at_line(line), |l| self.drawn.links[l].row))
            }
            Seat::Hit(line) => {
                self.hit = Some(0).filter(|_| !self.drawn.hits.is_empty());
                above(self.drawn.hits.first().copied().unwrap_or(at_line(line)))
            }
            Seat::Head(name) => self.drawn.heads.iter().find(|h| h.0 == name).map_or(0, |h| h.1),
        };
        // The end of the page may stop it before the row it was to have, and going on from there is no move of the reader.
        let top = self.top.min(self.end());
        let row = |r: &Row| Anchor { at: r.at, line: r.line, row: top, width: self.width };
        self.anchor = kept.or_else(|| self.drawn.rows.get(top).map(row)).unwrap_or_default();
    }

    fn draw(&mut self, f: &mut Frame) {
        let all = f.area();
        let buf = f.buffer_mut();
        buf.set_style(all, self.skin.style(Ink::default(), 0));
        if all.is_empty() {
            return;
        }
        let main = Rect { height: all.height - 1, ..all };
        let columns = self.columns(all.width);
        // A window of a few rows has no room for lines round its columns.
        let framed = main.height > 3 && all.width > 8;
        let inner =
            |x: u16, w: u16| if framed { Rect { x: x + 1, y: 1, width: w - 2, height: main.height - 2 } } else { Rect { x, width: w, ..main } };
        let page = columns.iter().find(|c| c.0 == 2).map_or(inner(0, all.width), |c| inner(c.1, c.2));
        self.fit(page.width.saturating_sub(2) as usize, page.height as usize);
        let glides = self.motion;
        self.glides[2].go(self.focus as f32, glides);
        // A step of a row or two would only seem late.
        let far = (self.top as f32 - self.glides[3].to).abs() > 2.0;
        self.glides[3].go(self.top as f32, glides && far && !std::mem::take(&mut self.jumps[0]));
        for n in 0..2 {
            let jumps = n == 1 && std::mem::take(&mut self.jumps[1]);
            self.glides[n].go(self.row[n] as f32, glides && !jumps);
        }
        for (n, x, width) in columns {
            let area = inner(x, width);
            let (first, count) = if n == 2 { (self.glides[3].now().round() as usize, self.drawn.rows.len()) } else { self.rows(buf, n, area) };
            if framed {
                let focus = (1.0 - (self.glides[2].now() - n as f32).abs()).max(0.0);
                self.frame(buf, Rect { x, width, ..main }, n, focus, (first, count));
            }
            if n == 2 {
                self.text(buf, area, first);
            }
        }
        let cursor = self.status(buf, Rect { y: main.height, height: 1, ..all });
        if self.help {
            self.keys(buf, all);
        } else if let Some(x) = cursor {
            f.set_cursor_position((x, main.height));
        }
    }

    /// A thin line round a box. Its right side is heavy where the thumb is.
    fn outline(&self, buf: &mut Buffer, area: Rect, focus: f32, thumb: impl Fn(usize) -> bool) {
        let (right, bottom) = (area.right() - 1, area.bottom() - 1);
        for p in area.positions() {
            let mark = match (p.x == area.x, p.x == right, p.y == area.y, p.y == bottom) {
                (true, _, true, _) => "╭",
                (_, true, true, _) => "╮",
                (true, _, _, true) => "╰",
                (_, true, _, true) => "╯",
                (_, _, true, _) | (_, _, _, true) => "─",
                (_, true, ..) if thumb((p.y - area.y) as usize - 1) => "┃",
                (true, ..) | (_, true, ..) => "│",
                _ => continue,
            };
            buf[p].set_symbol(mark).set_style(self.skin.line(focus, (p.x + p.y) as usize));
        }
    }

    /// The line round a column, with its title in it, and on its right side how much of the rows is in view.
    fn frame(&self, buf: &mut Buffer, area: Rect, n: usize, focus: f32, (first, count): (usize, usize)) {
        let (right, shown) = (area.right() - 1, area.height as usize - 2);
        let size = (shown * shown / count.max(1)).max(1);
        let from = first * (shown - size.min(shown)) / count.saturating_sub(shown).max(1);
        self.outline(buf, area, focus, |y| count > shown && y >= from && y < from + size);
        let (title, side) = self.heading(n);
        let ink = Ink::new(if focus >= 0.5 { Tone::Glow } else { Tone::Quiet }).how(if focus >= 0.5 { Modifier::BOLD } else { Modifier::empty() });
        let room = area.width.saturating_sub(4) as usize;
        let side = if side.width() + 8 < room { side } else { String::new() };
        let title = cut(&title, room.saturating_sub(2 + if side.is_empty() { 0 } else { side.width() + 3 }));
        if !title.is_empty() {
            self.put(buf, area.x + 2, 0, right, &[bit(format!(" {title} "), ink)]);
        }
        if !side.is_empty() {
            self.put(buf, right - 3 - side.width() as u16, 0, right, &[bit(format!(" {side} "), Ink::new(Tone::Quiet))]);
        }
    }

    fn heading(&self, n: usize) -> (String, String) {
        let count = self.items.len();
        match (n, &self.list) {
            (0, _) => ("bases".into(), self.shelves.len().to_string()),
            (1, Some(List::Search { all, .. })) => {
                let place = if *all { "all bases".into() } else { self.chosen_base().unwrap_or_default() };
                (format!("search {place}"), count.to_string())
            }
            (1, Some(List::Backlinks { .. })) => ("links to this page".into(), count.to_string()),
            (1, Some(List::Findings { base })) => (format!("findings in {base}"), count.to_string()),
            (1, None) => (self.node().map_or("pages".into(), |n| self.node_name(n)), count.to_string()),
            _ => {
                let part = (self.top * 100).checked_div(self.end()).map_or(String::new(), |part| format!("{part}%"));
                (self.page.as_ref().map_or("no page".into(), |(s, p)| format!("{}/{p}", self.shelves[*s].name)), part)
            }
        }
    }

    fn node_name(&self, n: &Node) -> String {
        format!("{}/{}", self.shelves[n.shelf].name, n.folder).trim_end_matches('/').into()
    }

    /// Draws one of the two lists, and says which row is the first in view and how many there are.
    fn rows(&mut self, buf: &mut Buffer, n: usize, area: Rect) -> (usize, usize) {
        let (count, height, row) = (if n == 0 { self.nodes.len() } else { self.items.len() }, area.height as usize, self.row[n]);
        // The chosen row stays in view, and no row is left empty while there is more.
        let first = self.first[n].clamp((row + 1).saturating_sub(height.max(1)), row).min(count.saturating_sub(height));
        self.first[n] = first;
        let at = self.glides[n].now() - first as f32;
        for y in 0..height.min(count - first) {
            let place = area.y + y as u16;
            // Between two rows both have a part of the ground, so that it slides and does not jump.
            let part = 1.0 - (y as f32 - at).abs();
            if part > 0.0 {
                let bar = area.width.min(1);
                buf.set_style(Rect { x: area.x + bar, y: place, width: area.width - bar, height: 1 }, self.skin.chosen(part));
            }
            let chosen = first + y == row;
            if chosen && self.focus == n {
                self.put(buf, area.x, place, area.right(), &[bit("▌", Ink::new(Tone::Glow))]);
            }
            let room = area.width.saturating_sub(2) as usize;
            let (left, side) = if n == 0 { self.node_row(first + y, chosen) } else { self.item_row(first + y, chosen, room) };
            let side = if side.is_empty() || room < side.width() + 12 { String::new() } else { side };
            let mut space = room.saturating_sub(if side.is_empty() { 0 } else { side.width() + 1 });
            let left: Vec<Bit> = left
                .into_iter()
                .map(|b| {
                    let text = cut(&b.text, space);
                    space = space.saturating_sub(text.width());
                    Bit { text, ..b }
                })
                .collect();
            self.lay(buf, area.x + 1, place, area.right(), &left);
            if !side.is_empty() {
                self.lay(buf, area.right() - 1 - side.width() as u16, place, area.right(), &[bit(side, Ink::new(Tone::Quiet))]);
            }
        }
        (first, count)
    }

    fn node_row(&self, n: usize, chosen: bool) -> (Vec<Bit>, String) {
        let node = &self.nodes[n];
        let shelf = &self.shelves[node.shelf];
        let strong = if chosen { Modifier::BOLD } else { Modifier::empty() };
        if node.folder.is_empty() {
            return match &shelf.base {
                Ok(_) => (vec![bit(&shelf.name, Ink::default().how(Modifier::BOLD))], node.pages.to_string()),
                Err(_) => (vec![bit("✕ ", Ink::new(Tone::Error)), bit(&shelf.name, Ink::default().how(strong))], String::new()),
            };
        }
        let deep = node.folder.matches('/').count();
        let name = node.folder.trim_end_matches('/').rsplit('/').next().unwrap_or_default();
        // At each depth a line goes on as long as the folder above has more folders to come.
        let more = |level: usize| {
            let parent: String = node.folder.split_inclusive('/').take(level - 1).collect();
            let own: String = node.folder.split_inclusive('/').take(level).collect();
            let after = self.nodes[n + 1..].iter().take_while(|o| o.shelf == node.shelf && o.folder.starts_with(&parent));
            after.into_iter().any(|o| !o.folder.starts_with(&own))
        };
        let above: String = (1..deep).map(|l| if more(l) { "│ " } else { "  " }).collect();
        let line = format!("{above}{} ", if more(deep) { "├" } else { "╰" });
        let tone = if chosen { Tone::Plain } else { Tone::Quiet };
        (vec![bit(line, Ink::new(Tone::Faint)), bit(name, Ink::new(tone).how(strong))], node.pages.to_string())
    }

    fn item_row(&self, n: usize, chosen: bool, room: usize) -> (Vec<Bit>, String) {
        let item = &self.items[n];
        let mark = match item.mark {
            Tone::Error => "✕ ",
            Tone::Note => "▲ ",
            _ => "",
        };
        let ink = Ink::default().how(if chosen { Modifier::BOLD } else { Modifier::empty() });
        if mark.is_empty() {
            return (vec![bit(&item.title, ink)], item.side.clone());
        }
        // The end of a file name says which one it is, and the last row has the whole finding.
        let name = item.path.rsplit('/').next().unwrap_or_default();
        let name = plain(format!("{name}:{}", item.line)).path().cut(room.saturating_sub(2)).into_text();
        (vec![bit(mark, Ink::new(item.mark)), bit(name, ink)], String::new())
    }

    fn text(&self, buf: &mut Buffer, area: Rect, first: usize) {
        if self.page.is_none() {
            let broken = self.node().and_then(|n| self.shelves[n.shelf].base.as_ref().err());
            let (tone, text) = match (broken, self.nodes.is_empty(), self.typing) {
                (Some(f), ..) => (Tone::Error, f.message.as_str()),
                (_, true, _) => (Tone::Plain, "No base is registered. 'kb add PATH' registers one."),
                (.., true) => (Tone::Quiet, "Type words. A page has to hold all of them."),
                _ => (Tone::Quiet, "No page is here."),
            };
            for (y, line) in wrap(&visible(text), area.width.saturating_sub(2) as usize).into_iter().take(area.height as usize).enumerate() {
                self.put(buf, area.x + 1, area.y + y as u16, area.right(), &[bit(line, Ink::new(tone))]);
            }
            return;
        }
        for (y, Row { bits, .. }) in self.drawn.rows.iter().skip(first).take(area.height as usize).enumerate() {
            let bits: Vec<Bit> = bits
                .iter()
                .map(|b| {
                    let chosen = (b.link.is_some() && b.link == self.link) || (b.hit.is_some() && b.hit == self.hit);
                    let ink = match (chosen, b.hit) {
                        (true, _) => Ink::new(Tone::Glow).how(b.ink.how | Modifier::BOLD).on(Under::Deep),
                        (_, Some(_)) => Ink::new(Tone::Glow).how(b.ink.how | Modifier::UNDERLINED),
                        _ => b.ink,
                    };
                    Bit { ink, ..b.clone() }
                })
                .collect();
            self.put(buf, area.x + 1, area.y + y as u16, area.right(), &bits);
        }
    }

    /// Writes pieces of text one after the other, and gives the column after the last.
    fn put(&self, buf: &mut Buffer, x: u16, y: u16, end: u16, bits: &[Bit]) -> u16 {
        self.write(buf, x, y, end, bits, false)
    }

    /// The same, but on the ground that is there.
    fn lay(&self, buf: &mut Buffer, x: u16, y: u16, end: u16, bits: &[Bit]) -> u16 {
        self.write(buf, x, y, end, bits, true)
    }

    fn write(&self, buf: &mut Buffer, mut x: u16, y: u16, end: u16, bits: &[Bit], bare: bool) -> u16 {
        for b in bits {
            for g in b.text.graphemes(true) {
                let style = self.skin.style(b.ink, (x + y) as usize);
                let style = if bare { Style { bg: None, ..style } } else { style };
                if x + g.width() as u16 > end {
                    return x;
                }
                x = buf.set_stringn(x, y, g, (end - x) as usize, style).0;
            }
        }
        x
    }

    /// The last row. When there is no room for all of its pieces, the least important go first.
    fn status(&self, buf: &mut Buffer, area: Rect) -> Option<u16> {
        let quiet = |text: String| bit(text, Ink::new(Tone::Quiet));
        let title = |text: &str| bit(format!(" {} ", visible(text)), Ink::new(Tone::Glow).how(Modifier::BOLD).on(Under::Deep));
        let mut pieces: Vec<(usize, Bit)> = vec![];
        let mut cursor = None;
        if let Some((ask, text)) = &self.asks {
            let (label, ready, hint) = match ask {
                Ask::Thought => ("a thought", "", "Enter keeps it, Esc does not"),
                Ask::Log(_, ready) => ("log line", &ready[..], "Enter commits, Esc does not"),
            };
            pieces.push((0, title(label)));
            let room = area.width as usize / if self.note.is_some() { 3 } else { 1 };
            // The end of a long text stays in view, since that is where one types.
            let typed = plain(text).path().cut(room.saturating_sub(label.width() + 5).max(1)).into_text();
            let start = label.width() + 5;
            cursor = Some(start + typed.width());
            pieces.push((0, if text.is_empty() { bit(visible(ready), Ink::default().how(Modifier::ITALIC)) } else { bit(typed, Ink::default()) }));
            pieces.push((4, quiet(hint.into())));
        } else if let (true, Some(List::Search { text, all })) = (self.typing, &self.list) {
            pieces.push((0, title(&format!("/ {text}"))));
            cursor = Some(pieces[0].1.text.width());
            pieces.push((4, quiet(if *all { "Tab: only this base".into() } else { "Tab: all bases".into() })));
            if let Some(item) = self.item() {
                pieces.push((2, bit(visible(&item.title), Ink::default())));
            }
        } else {
            let node = self.node();
            pieces.push((
                1,
                title(&match (self.focus, self.item(), self.shown()) {
                    (0, ..) => node.map_or("kb".into(), |n| self.node_name(n)),
                    (1, Some(item), _) => item.title.clone(),
                    (_, _, Some(page)) => page.title.clone(),
                    _ => "kb".into(),
                }),
            ));
            if let (0, Some(n)) = (self.focus, node) {
                pieces.push((4, quiet(many(n.pages, "page"))));
                pieces.push((7, quiet(visible(&self.shelves[n.shelf].place))));
            }
        }
        if let Some((tone, text)) = &self.note {
            let at = if self.asks.is_some() { 2 } else { 1 };
            pieces.insert(at, (0, bit(visible(text), Ink::new(*tone))));
        }
        let shown = !self.typing && self.asks.is_none() && self.focus > 0;
        if let (true, Some(hit)) = (shown, self.hit) {
            pieces.push((2, quiet(format!("match {} of {}", hit + 1, self.drawn.hits.len()))));
        } else if let (true, Some(goal)) = (shown, self.link.and_then(|l| self.drawn.links.get(l))) {
            pieces.push((3, quiet(format!("link {} of {}", self.link.unwrap_or(0) + 1, self.drawn.links.len()))));
            let gone = goal.to == To::Nowhere;
            let text = if gone { format!("there is no page {}", goal.target) } else { goal.target.clone() };
            // What a press of Enter has said already is not said twice.
            if self.note.is_none() {
                pieces.push((2, bit(visible(&text), Ink::new(if gone { Tone::Error } else { Tone::Link }))));
            }
        }
        if let Some(date) = self.shown().and_then(|p| p.updated.as_ref()).filter(|_| shown) {
            pieces.push((4, quiet(format!("updated {}", visible(&date.chars().take(16).collect::<String>().replace('T', " "))))));
        }
        let left = pieces.len();
        // In a question the ? is a letter.
        if self.asks.is_none() {
            pieces.extend([(5, quiet(format!("read {}", self.read_at))), (6, quiet("? keys".into()))]);
        }
        let width = area.width as usize;
        let full = |p: &[(usize, Bit)]| p.iter().map(|p| p.1.text.width() + 2).sum::<usize>().saturating_sub(1);
        while full(&pieces) > width && pieces.iter().any(|p| p.0 > 1) {
            let least = pieces.iter().map(|p| p.0).max();
            pieces.retain(|p| Some(p.0) != least);
        }
        // What is left is a title and a message, and the title gives way.
        let over = full(&pieces).saturating_sub(width);
        if over > 0 && pieces.len() > 1 {
            pieces[0].1.text = cut(&pieces[0].1.text, pieces[0].1.text.width().saturating_sub(over).max(4));
        }
        let kept = pieces.iter().filter(|p| p.0 != 5 && p.0 != 6).count().min(left);
        let mut x = area.x;
        for (n, (_, piece)) in pieces.iter().enumerate() {
            if n == kept {
                x = x.max(area.right().saturating_sub(full(&pieces[kept..]) as u16));
            }
            let text = cut(&piece.text, area.right().saturating_sub(x) as usize);
            x = self.put(buf, x, area.y, area.right(), &[Bit { text, ..piece.clone() }]) + 2;
        }
        cursor.map(|c| (c as u16).saturating_sub(1).min(area.right() - 1))
    }

    /// The keys, on a box over everything else, which goes dark behind it.
    fn keys(&self, buf: &mut Buffer, all: Rect) {
        for cell in &mut buf.content {
            let style = self.skin.behind(cell.style());
            cell.set_style(style);
        }
        let wide = KEYS.iter().map(|k| k.1.width()).max().unwrap_or(0) as u16 + 15;
        let (width, height) = (wide.min(all.width), (KEYS.len() as u16 + 2).min(all.height));
        let area = Rect { x: (all.width - width) / 2, y: (all.height - height) / 2, width, height };
        area.positions().for_each(|p| buf[p].reset());
        buf.set_style(area, self.skin.style(Ink::default(), 0));
        if width < 4 || height < 3 {
            return;
        }
        self.outline(buf, area, 1.0, |_| false);
        self.put(buf, area.x + 2, area.y, area.right() - 1, &[bit(" keys ", Ink::new(Tone::Glow).how(Modifier::BOLD))]);
        for (n, (key, what)) in KEYS.iter().enumerate().take(height.saturating_sub(2) as usize) {
            let y = area.y + 1 + n as u16;
            self.put(buf, area.x + 2, y, area.right() - 1, &[bit(*key, Ink::new(Tone::Glow))]);
            self.put(buf, area.x + 12, y, area.right() - 1, &[bit(*what, Ink::default())]);
        }
    }
}

fn holds(folder: &str, path: &str) -> bool {
    path.starts_with(folder) && (folder.starts_with("archive/") || !path.starts_with("archive/"))
}

/// The text without control characters, cut to a width.
fn cut(text: &str, width: usize) -> String {
    if width == 0 { String::new() } else { plain(text).cut(width).into_text() }
}

impl Last {
    fn file() -> Res<std::path::PathBuf> {
        Ok(Config::path()?.with_file_name("browser.json"))
    }

    fn load() -> Option<Last> {
        serde_json::from_slice(&fs::read(Last::file().ok()?).ok()?).ok()
    }

    fn save(&self) -> Res<()> {
        let file = Last::file()?;
        let fail = |e: std::io::Error| wrong(format!("{}: {e}", file.display()));
        fs::create_dir_all(file.parent().unwrap_or(Path::new("/"))).map_err(fail)?;
        fs::write(&file, serde_json::json!(self).to_string()).map_err(fail)
    }
}

fn take_screen() -> std::io::Result<()> {
    terminal::enable_raw_mode()?;
    execute!(stdout(), EnterAlternateScreen, event::EnableBracketedPaste, event::EnableFocusChange)
}

fn give_back() {
    let _ = execute!(stdout(), event::DisableFocusChange, event::DisableBracketedPaste, LeaveAlternateScreen, cursor::Show);
    let _ = terminal::disable_raw_mode();
}

/// The browser, from a page or from where it last ended.
pub fn open(page: Option<&str>) -> Res<i32> {
    // What is said beside an answer goes to the last row, and not over the screen.
    out::keep();
    let done = browse(page);
    out::release();
    done
}

fn browse(page: Option<&str>) -> Res<i32> {
    let start = page.map(|p| World::new()?.page(p)).transpose()?.map(|(base, path)| (base.name, path));
    if !terminals() {
        return Err(wrong("the browser needs a terminal. 'kb show PAGE' prints a page"));
    }
    let fail = |e: std::io::Error| wrong(format!("the terminal: {e}"));
    let mut app = App::new(start)?;
    let hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        give_back();
        hook(info);
    }));
    use signal_hook::consts::{SIGHUP, SIGINT, SIGTERM};
    // Noted as the signal arrives: the editor may be gone, and the terminal ours again, before the thread below sees it.
    // SAFETY: the handler touches two atomics and nothing else.
    unsafe { signal_hook::low_level::register(SIGINT, || OURS.store(!LENT.load(Ordering::SeqCst), Ordering::SeqCst)) }.map_err(fail)?;
    let mut signals = signal_hook::iterator::Signals::new([SIGTERM, SIGHUP, SIGINT]).map_err(fail)?;
    std::thread::spawn(move || {
        for signal in signals.forever() {
            if signal == SIGINT && !OURS.load(Ordering::SeqCst) {
                continue;
            }
            // Held to the end, so that no half of a frame lands on the screen that was given back.
            let _hold = stdout().lock();
            give_back();
            let _ = signal_hook::low_level::emulate_default_handler(signal);
        }
    });
    let done = take_screen().and_then(|()| app.run());
    give_back();
    done.map_err(fail)?;
    if let Some((shelf, path)) = &app.page {
        let line = app.anchor().line;
        Last { page: format!("{}/{path}", app.shelves[*shelf].name), line, focus: app.focus }.save()?;
    }
    Ok(0)
}

pub fn terminals() -> bool {
    stdin().is_terminal() && stdout().is_terminal()
}

impl App {
    fn run(&mut self) -> std::io::Result<()> {
        let mut term = Terminal::new(CrosstermBackend::new(stdout()))?;
        loop {
            for (tone, text) in out::kept() {
                self.note = Some(match self.note.take() {
                    Some((tone, note)) if note.contains(&text) => (tone, note),
                    Some((tone, note)) => (tone, format!("{note}. {text}")),
                    None => (tone, text),
                });
            }
            // Asked before the frame is drawn, so that the last one shows everything at rest.
            let mut moves = self.glides.iter().any(Glide::moves);
            {
                let _hold = stdout().lock();
                execute!(stdout(), BeginSynchronizedUpdate)?;
                if std::mem::take(&mut self.spoilt) {
                    execute!(stdout(), Clear(ClearType::All))?;
                    term = Terminal::new(CrosstermBackend::new(stdout()))?;
                }
                term.draw(|f| self.draw(f))?;
                execute!(stdout(), EndSynchronizedUpdate)?;
            }
            moves |= self.glides.iter().any(Glide::moves);
            // A clock only while something moves. A key ends the wait at once, and at rest nothing wakes us.
            if moves && !event::poll(Duration::from_millis(16))? {
                continue;
            }
            if !self.take(event::read()?) {
                return Ok(());
            }
        }
    }
}

// What both programs share: pages, rows, links, the way back and the keys. Only drawing and the terminal differ.
use crate::crossterm::event::{Event, KeyCode, KeyEventKind, KeyModifiers};
use std::{fs, path::{Path, PathBuf}, process::Command};
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

pub const LEFT: u16 = 30;

pub struct Row { pub line: usize, pub start: usize, pub end: usize }
pub struct Link { pub line: usize, pub start: usize, pub end: usize, target: String }
struct Place { page: usize, line: usize, byte: usize, link: Option<usize> }
pub enum Ask { Nothing, Quit, Edit(PathBuf, usize) }

#[derive(Default)]
pub struct App {
    dir: PathBuf,
    files: Vec<PathBuf>,
    pub titles: Vec<String>,
    pub sel: usize,
    pub in_page: bool,
    pub page: Option<usize>,
    pub lines: Vec<String>,
    pub rows: Vec<Row>,
    pub links: Vec<Link>,
    pub link: Option<usize>,
    pub top: usize,
    width: usize,
    pub height: usize,
    back: Vec<Place>,
    pub msg: String,
}

// A page can hold escape codes. They must never reach the terminal.
fn clean(s: &str) -> String {
    s.replace('\t', "    ").chars().map(|c| if c.is_control() { '\u{fffd}' } else { c }).collect()
}

fn read(path: &Path) -> Vec<String> {
    String::from_utf8_lossy(&fs::read(path).unwrap_or_default()).lines().map(clean).collect()
}

impl App {
    pub fn new(dir: PathBuf) -> App {
        let mut files: Vec<_> = fs::read_dir(&dir).expect("folder").map(|e| e.unwrap().path())
            .filter(|p| p.extension().is_some_and(|e| e == "md")).collect();
        files.sort();
        let mut app = App { dir, files, ..App::default() };
        app.read_titles();
        app
    }

    fn read_titles(&mut self) {
        self.titles = self.files.iter().map(|p| read(p).iter().find_map(|l| l.strip_prefix("# ").map(String::from))
            .unwrap_or_else(|| p.file_name().unwrap().to_string_lossy().into())).collect();
    }

    fn load(&mut self, at: Place) {
        self.lines = read(&self.files[at.page]);
        self.links.clear();
        for (line, text) in self.lines.iter().enumerate() {
            let mut from = 0;
            while let Some(mid) = text[from..].find("](").map(|i| i + from) {
                let Some(end) = text[mid..].find(')').map(|i| i + mid) else { break };
                let start = text[..mid].rfind('[').unwrap_or(mid);
                self.links.push(Link { line, start, end: end + 1, target: text[mid + 2..end].into() });
                from = end;
            }
        }
        self.page = Some(at.page);
        self.link = at.link.filter(|l| *l < self.links.len());
        self.wrap();
        self.show(at.line, at.byte);
    }

    fn wrap(&mut self) {
        self.rows.clear();
        for (line, text) in self.lines.iter().enumerate() {
            let (mut start, mut used, mut space) = (0, 0, None);
            for (i, g) in text.grapheme_indices(true) {
                if used + g.width() > self.width && i > start {
                    let end = space.filter(|s| *s > start).unwrap_or(i);
                    self.rows.push(Row { line, start, end });
                    start = end;
                    used = text[start..i].width();
                }
                used += g.width();
                if g == " " { space = Some(i + 1) }
            }
            self.rows.push(Row { line, start, end: text.len() });
        }
    }

    fn show(&mut self, line: usize, byte: usize) {
        self.top = self.rows.iter().rposition(|r| (r.line, r.start) <= (line, byte)).unwrap_or(0);
        self.scroll(0);
    }

    fn scroll(&mut self, by: isize) {
        let last = self.rows.len().saturating_sub(self.height);
        self.top = self.top.saturating_add_signed(by).min(last);
    }

    // Called by each drawing with the room the page has. The first source line shown stays the first.
    pub fn fit(&mut self, width: usize, height: usize) {
        self.height = height;
        if width != self.width {
            self.width = width;
            let (line, byte) = self.rows.get(self.top).map_or((0, 0), |r| (r.line, r.start));
            self.wrap();
            self.show(line, byte);
        }
        self.scroll(0);
    }

    fn here(&self) -> Option<Place> {
        let (line, byte) = self.rows.get(self.top).map_or((0, 0), |r| (r.line, r.start));
        self.page.map(|page| Place { page, line, byte, link: self.link })
    }

    fn open(&mut self, page: usize) {
        self.back.extend(self.here());
        self.load(Place { page, line: 0, byte: 0, link: None });
        self.in_page = true;
    }

    fn next_link(&mut self, by: isize) {
        if self.links.is_empty() { return }
        let first = self.rows[self.top].line;
        let n = match self.link {
            Some(l) => (l as isize + by).rem_euclid(self.links.len() as isize) as usize,
            None => self.links.iter().position(|l| l.line >= first).unwrap_or(0),
        };
        self.link = Some(n);
        let (line, byte) = (self.links[n].line, self.links[n].start);
        let row = self.rows.iter().rposition(|r| (r.line, r.start) <= (line, byte)).unwrap();
        if row < self.top || row >= self.top + self.height { self.top = row.saturating_sub(self.height / 2) }
        self.scroll(0);
    }

    fn follow(&mut self) {
        let Some(l) = self.link else { return };
        let target = self.dir.join(&self.links[l].target);
        match self.files.iter().position(|f| *f == target) {
            Some(p) => self.open(p),
            None => self.msg = format!("no page {}", self.links[l].target),
        }
    }

    fn view(&mut self) {
        let Some(p) = self.page else { return };
        if std::env::var_os("PH_PANE").is_none() { self.msg = "not in ph".into(); return }
        self.msg = match Command::new("ph").args(["view", "--tab"]).arg(&self.files[p]).output() {
            Ok(o) => format!("ph view: {}{}", String::from_utf8_lossy(&o.stdout).trim(), String::from_utf8_lossy(&o.stderr).trim()),
            Err(e) => format!("ph view: {e}"),
        };
    }

    // After the editor: the file and its title may have changed.
    pub fn reload(&mut self) {
        self.read_titles();
        if let Some(at) = self.here() { self.load(at) }
    }

    pub fn status(&self) -> String {
        match self.page {
            Some(p) => format!("{} line {}/{} link {} back {} {}", self.titles[p], self.rows.get(self.top).map_or(0, |r| r.line + 1),
                self.lines.len(), self.link.map_or(0, |l| l + 1), self.back.len(), self.msg),
            None => format!("{} pages {}", self.files.len(), self.msg),
        }
    }

    pub fn handle(&mut self, ev: Event) -> Ask {
        let Event::Key(k) = ev else { return Ask::Nothing };
        if k.kind == KeyEventKind::Release { return Ask::Nothing }
        self.msg.clear();
        let page = self.height as isize;
        match (k.code, self.in_page) {
            (KeyCode::Char('q'), _) => return Ask::Quit,
            (KeyCode::Char('X'), _) => panic!("asked to crash"),
            (KeyCode::Char('v'), _) => self.view(),
            (KeyCode::Char('e'), _) => if let Some(p) = self.page {
                return Ask::Edit(self.files[p].clone(), self.here().unwrap().line + 1);
            },
            (KeyCode::Char('o'), _) if k.modifiers.contains(KeyModifiers::CONTROL) => self.go_back(),
            (KeyCode::Backspace, _) => self.go_back(),
            (KeyCode::Char('j') | KeyCode::Down, false) => self.sel = (self.sel + 1).min(self.files.len().saturating_sub(1)),
            (KeyCode::Char('k') | KeyCode::Up, false) => self.sel = self.sel.saturating_sub(1),
            (KeyCode::Enter | KeyCode::Char('l'), false) if !self.files.is_empty() => self.open(self.sel),
            (KeyCode::Char('j') | KeyCode::Down, true) => self.scroll(1),
            (KeyCode::Char('k') | KeyCode::Up, true) => self.scroll(-1),
            (KeyCode::PageDown | KeyCode::Char(' '), true) => self.scroll(page),
            (KeyCode::PageUp, true) => self.scroll(-page),
            (KeyCode::Char('g'), true) => self.top = 0,
            (KeyCode::Char('G'), true) => self.scroll(isize::MAX),
            (KeyCode::Tab, true) => self.next_link(1),
            (KeyCode::BackTab, true) => self.next_link(-1),
            (KeyCode::Enter, true) => self.follow(),
            (KeyCode::Esc | KeyCode::Char('h'), true) => self.in_page = false,
            _ => {}
        }
        Ask::Nothing
    }

    fn go_back(&mut self) {
        if let Some(at) = self.back.pop() { self.load(at) }
    }

    // A row in up to three parts: before the chosen link, in it, after it.
    pub fn parts(&self, r: &Row) -> [&str; 3] {
        let (a, b) = self.link.map(|l| &self.links[l]).filter(|l| l.line == r.line)
            .map_or((r.end, r.end), |l| (l.start.clamp(r.start, r.end), l.end.clamp(r.start, r.end)));
        let t = &self.lines[r.line];
        [&t[r.start..a], &t[a..b], &t[b..r.end]]
    }
}

pub fn edit(path: &Path, line: usize) -> std::io::Result<()> {
    let cmd = std::env::var("KB_EDITOR").unwrap_or("nvim".into());
    let mut words = cmd.split_whitespace();
    Command::new(words.next().unwrap_or("nvim")).args(words).arg(format!("+{line}")).arg(path).status().map(|_| ())
}

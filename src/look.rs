//! The look of all that kb draws: phactory's neon in a pane of ph, where its shader lights it, and its three colours by place elsewhere.
use std::{io::IsTerminal, os::fd::AsFd};
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

type Rgb = (u8, u8, u8);
/// What ph's shader lights: letters and lines in the first, the ground under them in the second. Not one step off, or it stays dark.
const NEON: Rgb = (184, 44, 255);
const NEON_DEEP: Rgb = (55, 13, 77);
const TURN: [Rgb; 3] = [(168, 112, 255), (0, 176, 255), (255, 94, 135)];
/// The cells that one turn through the three colours takes.
const SPAN: usize = 56;
const GROUND: Rgb = (16, 8, 28);
const ON_GROUND: Rgb = (222, 212, 240);
const QUIET: Rgb = (138, 120, 172);

#[derive(Clone, Copy, PartialEq)]
pub enum Tone {
    Plain,
    Glow,
    Quiet,
    /// The three states, and nothing else has these colours: an error, something that waits for a person, all well.
    Error,
    Note,
    Good,
}

#[derive(Clone)]
pub struct Cell {
    text: String,
    tone: Tone,
    /// A path is cut at its start, since its end says which file it is.
    path: bool,
}

/// Text from pages, names and git, for one line. A control character would steer the terminal or break the list, so it is shown.
fn visible(text: &str) -> String {
    let show = |c: char| match c as u32 {
        n @ 0..=31 => char::from_u32(0x2400 + n).unwrap_or('?').to_string(),
        127 => '\u{2421}'.to_string(),
        n if c.is_control() => format!("\\u{{{n:x}}}"),
        _ => c.to_string(),
    };
    text.chars().map(show).collect()
}

pub fn cell(tone: Tone, text: impl ToString) -> Cell {
    Cell { text: visible(&text.to_string()), tone, path: false }
}
pub fn plain(text: impl ToString) -> Cell {
    cell(Tone::Plain, text)
}
pub fn glow(text: impl ToString) -> Cell {
    cell(Tone::Glow, text)
}
pub fn quiet(text: impl ToString) -> Cell {
    cell(Tone::Quiet, text)
}

impl Cell {
    pub fn path(self) -> Cell {
        Cell { path: true, ..self }
    }

    pub fn cut(&self, width: usize) -> Cell {
        if self.text.width() <= width {
            return self.clone();
        }
        let (mut kept, mut used) = (vec![], 1);
        let all: Vec<&str> = self.text.graphemes(true).collect();
        let mut from: Box<dyn Iterator<Item = &&str>> = if self.path { Box::new(all.iter().rev()) } else { Box::new(all.iter()) };
        while let Some(g) = from.next().filter(|g| used + g.width() <= width) {
            used += g.width();
            kept.push(*g);
        }
        kept.push("…");
        if self.path {
            kept.reverse();
        }
        Cell { text: kept.concat(), ..self.clone() }
    }
}

fn wrap(text: &str, width: usize) -> Vec<String> {
    let mut lines = vec![String::new()];
    for word in text.split(' ') {
        let line = lines.last_mut().expect("it begins with one");
        if !line.is_empty() && line.width() + 1 + word.width() > width {
            lines.push(word.into());
        } else {
            line.push_str(if line.is_empty() { "" } else { " " });
            line.push_str(word);
        }
    }
    lines
}

/// Builds what one command prints. In a pipe it only joins the texts.
pub struct Screen {
    pub terminal: bool,
    color: bool,
    neon: bool,
    width: usize,
    row: usize,
    pub out: String,
}

impl Screen {
    /// For text that goes into JSON, whatever standard output is.
    pub fn pipe() -> Screen {
        Screen { terminal: false, color: false, neon: false, width: 80, row: 0, out: String::new() }
    }

    pub fn new(stream: &(impl IsTerminal + AsFd)) -> Screen {
        let set = |name| std::env::var_os(name).is_some_and(|v| !v.is_empty());
        let terminal = stream.is_terminal();
        let width = rustix::termios::tcgetwinsize(stream).map_or(0, |s| s.ws_col as usize);
        let width = if width == 0 { 80 } else { width };
        Screen { terminal, color: terminal && !set("NO_COLOR"), neon: set("PH_PANE"), width, row: 0, out: String::new() }
    }

    fn color(&self, tone: Tone, x: usize) -> Option<Rgb> {
        Some(match tone {
            Tone::Plain => return None,
            Tone::Glow if self.neon => NEON,
            Tone::Glow => {
                let at = ((x + self.row) % SPAN) as f32 / SPAN as f32 * 3.0;
                let (a, b) = (TURN[at as usize], TURN[(at as usize + 1) % 3]);
                let mix = |a: u8, b: u8| (a as f32 + (b as f32 - a as f32) * at.fract()).round() as u8;
                (mix(a.0, b.0), mix(a.1, b.1), mix(a.2, b.2))
            }
            Tone::Quiet => QUIET,
            Tone::Error => (255, 92, 92),
            Tone::Note => (251, 183, 41),
            Tone::Good => (41, 201, 121),
        })
    }

    fn paint(&mut self, cells: &[Cell], ground: Option<Rgb>) {
        let (mut x, mut now) = (0, (None, None));
        for c in cells {
            for g in c.text.graphemes(true) {
                let want = (self.color(c.tone, x).or(ground.map(|_| ON_GROUND)), ground);
                // A blank shows only its ground, so it needs no new code.
                if self.color && want != now && !(g == " " && want.1 == now.1) {
                    self.out.push_str(if now == (None, None) { "" } else { "\x1b[0m" });
                    for (kind, (r, g, b)) in [(38, want.0), (48, want.1)].into_iter().filter_map(|(k, c)| Some((k, c?))) {
                        self.out.push_str(&format!("\x1b[{kind};2;{r};{g};{b}m"));
                    }
                    now = want;
                }
                self.out.push_str(g);
                x += if g == "\t" { 8 - x % 8 } else { g.width() };
            }
        }
        self.out.push_str(if now == (None, None) { "\n" } else { "\x1b[0m\n" });
        self.row += x.div_ceil(self.width).max(1);
    }

    /// One line, cut to the window.
    pub fn line(&mut self, cells: &[Cell]) {
        let mut left = if self.terminal { self.width } else { usize::MAX };
        let mut fitted = vec![];
        for c in cells {
            if left == 0 {
                break;
            }
            fitted.push(c.cut(left));
            left = left.saturating_sub(c.text.width());
        }
        self.paint(&fitted, None);
    }

    /// Prose, broken between words.
    pub fn prose(&mut self, tone: Tone, text: &str) {
        for part in if self.terminal { wrap(text, self.width) } else { vec![text.into()] } {
            self.paint(&[cell(tone, part)], None);
        }
    }

    /// Prose with something before its first line.
    pub fn prose_after(&mut self, first: Cell, text: &str) {
        let width = first.text.width();
        let parts = if self.terminal { wrap(text, self.width.saturating_sub(width)) } else { vec![text.into()] };
        for (i, part) in parts.into_iter().enumerate() {
            self.paint(&[if i == 0 { first.clone() } else { plain(" ".repeat(width)) }, plain(part)], None);
        }
    }

    /// The first line: what this is, on a ground of its own from edge to edge.
    pub fn title(&mut self, cells: &[Cell]) {
        let mut all = vec![];
        for c in cells {
            all.extend([
                plain(if all.is_empty() && self.terminal {
                    " "
                } else if all.is_empty() {
                    ""
                } else {
                    "  "
                }),
                c.clone(),
            ]);
        }
        if !self.terminal {
            return self.paint(&all, None);
        }
        let (mut left, mut fitted) = (self.width, vec![]);
        for c in all {
            let c = c.cut(left);
            left -= c.text.width().min(left);
            fitted.push(c);
        }
        fitted.push(plain(" ".repeat(left)));
        let ground = if self.neon { NEON_DEEP } else { GROUND };
        self.paint(&fitted, Some(ground).filter(|_| self.color));
    }

    /// Rows in columns that fit the window. The last column is broken between words when it may wrap, and else the widest are cut.
    pub fn table(&mut self, rows: &[Vec<Cell>], indent: usize, wraps: bool) {
        let columns = rows.iter().map(Vec::len).max().unwrap_or(0);
        let mut widths: Vec<usize> = (0..columns).map(|i| rows.iter().filter_map(|r| Some(r.get(i)?.text.width())).max().unwrap_or(0)).collect();
        let space = self.width.saturating_sub(indent + 2 * columns.saturating_sub(1));
        while self.terminal && widths.iter().sum::<usize>() > space {
            let last = columns - 1;
            let widest = if wraps && widths[last] > 24 { last } else { (0..columns).max_by_key(|i| widths[*i]).unwrap_or(0) };
            if widths[widest] <= 1 {
                break;
            }
            widths[widest] -= 1;
        }
        for row in rows {
            let filled = row.iter().rposition(|c| !c.text.is_empty()).map_or(0, |i| i + 1);
            let mut lines = vec![vec![plain(" ".repeat(indent))]];
            for (i, c) in row[..filled].iter().enumerate() {
                let parts = if self.terminal && wraps && i + 1 == columns { wrap(&c.text, widths[i]) } else { vec![c.text.clone()] };
                for (n, part) in parts.into_iter().enumerate() {
                    if n > 0 {
                        lines.push(vec![plain(" ".repeat(indent + widths[..i].iter().map(|w| w + 2).sum::<usize>()))]);
                    }
                    let c = Cell { text: part, ..c.clone() };
                    let c = if self.terminal { c.cut(widths[i]) } else { c };
                    let pad = if i + 1 < filled { widths[i] - c.text.width() + 2 } else { 0 };
                    lines[n].extend([c, plain(" ".repeat(pad))]);
                }
            }
            lines.iter().for_each(|l| self.paint(l, None));
        }
    }

    /// The text of a page: exact in a pipe. On a terminal it is made harmless, and its headings glow.
    pub fn text(&mut self, text: &str) {
        if !self.terminal {
            self.out.push_str(text);
            if !text.is_empty() && !text.ends_with('\n') {
                self.out.push('\n');
            }
            return;
        }
        let mut code = false;
        for line in text.lines() {
            code ^= line.trim_start().starts_with("```") || line.trim_start().starts_with("~~~");
            let heading = !code && line.starts_with('#') && line.trim_start_matches('#').starts_with(' ');
            let text = line.split('\t').map(visible).collect::<Vec<_>>().join("\t");
            self.paint(&[Cell { text, tone: if heading { Tone::Glow } else { Tone::Plain }, path: false }], None);
        }
    }
}

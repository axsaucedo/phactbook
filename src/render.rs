//! A page as it is read: Markdown becomes rows of a given width, and each row knows its place in the source.
use crate::{
    base::Base,
    look::{Ink, Tone, Under, visible},
    pages::{Page, To, text},
};
use pulldown_cmark::{Alignment, Event, HeadingLevel, Options, Parser, Tag, TagEnd};
use ratatui::style::Modifier;
use regex::Regex;
use std::ops::Range;
use unicode_segmentation::UnicodeSegmentation;
use unicode_width::UnicodeWidthStr;

#[derive(Clone, Default)]
pub struct Bit {
    pub text: String,
    pub ink: Ink,
    pub link: Option<usize>,
    pub hit: Option<usize>,
}

pub fn bit(text: impl Into<String>, ink: Ink) -> Bit {
    Bit { text: text.into(), ink, ..Bit::default() }
}

#[derive(Default)]
pub struct Row {
    /// Where its text begins in the source, in bytes and in lines from 1.
    pub at: usize,
    pub line: usize,
    pub bits: Vec<Bit>,
}

pub struct Goal {
    pub target: String,
    pub line: usize,
    pub row: usize,
    pub page: Option<String>,
    pub to: To,
}

#[derive(Default)]
pub struct Drawn {
    pub rows: Vec<Row>,
    pub links: Vec<Goal>,
    /// The row of each match of the search.
    pub hits: Vec<usize>,
    /// The anchor of each heading, with its row.
    pub heads: Vec<(String, usize)>,
}

/// Text that runs on until its block ends. A piece of it begins at a byte of the text and has a place in the source.
#[derive(Clone, Default)]
struct Flow {
    text: String,
    runs: Vec<Run>,
}

#[derive(Clone)]
struct Run {
    from: usize,
    ink: Ink,
    link: Option<usize>,
    at: usize,
}

impl Flow {
    fn push(&mut self, text: &str, ink: Ink, link: Option<usize>, at: usize) {
        self.runs.push(Run { from: self.text.len(), ink, link, at });
        self.text.push_str(&visible(&text.replace('\t', "    ")));
    }

    fn run(&self, byte: usize) -> Option<&Run> {
        self.runs[..self.runs.partition_point(|r| r.from <= byte)].last()
    }

    /// The place in the source of a byte of the text.
    fn at(&self, byte: usize) -> Option<usize> {
        self.run(byte).map(|r| r.at + byte - r.from)
    }

    /// The lines of the text, broken between words, or inside one that is too long.
    fn wrap(&self, width: usize) -> Vec<Range<usize>> {
        let (mut out, mut start, mut used, mut space) = (vec![], 0, 0, None);
        for (i, g) in self.text.grapheme_indices(true) {
            // A blank may hang over the edge, where nobody sees it.
            if used + g.width() > width && g != " " && i > start {
                let end = space.filter(|s| *s > start).unwrap_or(i);
                out.push(start..end);
                start = end;
                used = self.text[start..i].width();
            }
            used += g.width();
            if g == " " {
                space = Some(i + 1);
            }
        }
        out.push(start..self.text.len());
        out
    }

    fn bits(&self, part: Range<usize>, hits: &[Range<usize>], first: usize) -> Vec<Bit> {
        let mut cuts: Vec<usize> = self.runs.iter().map(|r| r.from).chain(hits.iter().flat_map(|h| [h.start, h.end])).collect();
        cuts.retain(|c| part.contains(c));
        cuts.extend([part.start, part.end]);
        cuts.sort();
        cuts.dedup();
        let piece = |w: &[usize]| {
            let run = self.run(w[0])?;
            let hit = hits.iter().position(|h| h.contains(&w[0])).map(|n| first + n);
            Some(Bit { text: self.text[w[0]..w[1]].into(), ink: run.ink, link: run.link, hit })
        };
        cuts.windows(2).filter_map(piece).collect()
    }
}

/// What stands before the lines of a block: the bar of a quote, or the mark of a list item on its first line only.
struct Before {
    first: Option<Bit>,
    rest: Bit,
}

#[derive(Default)]
struct Table {
    aligned: Vec<Alignment>,
    rows: Vec<(usize, Vec<Flow>)>,
}

struct Drawer<'a> {
    page: &'a Page,
    base: &'a Base,
    words: Option<&'a Regex>,
    width: usize,
    /// The place of each line break.
    breaks: Vec<usize>,
    before: Vec<Before>,
    inks: Vec<Ink>,
    link: Option<usize>,
    flow: Flow,
    table: Option<Table>,
    lists: Vec<Option<u64>>,
    /// Links and images so far, since the page counts both.
    seen: usize,
    /// Matches so far.
    found: usize,
    out: Drawn,
}

/// The widest that prose gets. A longer line is hard to read.
const MEASURE: usize = 100;

pub fn render(base: &Base, page: &Page, width: usize, words: Option<&Regex>) -> Drawn {
    let mut d = Drawer {
        page,
        base,
        words,
        width: width.max(1),
        breaks: vec![],
        before: vec![],
        inks: vec![Ink::default()],
        link: None,
        flow: Flow::default(),
        table: None,
        lists: vec![],
        seen: 0,
        found: 0,
        out: Drawn::default(),
    };
    if let Some(why) = &page.unread {
        d.flow.push(why, Ink::new(Tone::Error), None, 0);
        d.end(0);
        return d.out;
    }
    let whole = text(&page.raw);
    let source = whole.strip_prefix('\u{feff}').unwrap_or(&whole);
    d.breaks = source.match_indices('\n').map(|m| m.0).collect();
    let mut opts = Options::ENABLE_TABLES | Options::ENABLE_FOOTNOTES | Options::ENABLE_YAML_STYLE_METADATA_BLOCKS;
    opts |= Options::ENABLE_TASKLISTS | Options::ENABLE_STRIKETHROUGH;
    opts.set(Options::ENABLE_WIKILINKS, base.links() == crate::base::Links::Wiki);
    let mut hidden = false;
    for (event, range) in Parser::new_ext(source, opts).into_offset_iter() {
        match event {
            Event::Start(Tag::MetadataBlock(_)) => hidden = true,
            Event::End(TagEnd::MetadataBlock(_)) => hidden = false,
            _ if hidden => {}
            event => d.take(event, range),
        }
    }
    d.end(source.len());
    for (n, row) in d.out.rows.iter().enumerate() {
        for bit in &row.bits {
            if let Some(link) = bit.link
                && d.out.links[link].row == usize::MAX
            {
                d.out.links[link].row = n;
            }
            if bit.hit == Some(d.out.hits.len()) {
                d.out.hits.push(n);
            }
        }
    }
    // A link without a text is on no row.
    d.out.links.iter_mut().filter(|l| l.row == usize::MAX).for_each(|l| l.row = d.out.rows.iter().rposition(|r| r.line <= l.line).unwrap_or(0));
    d.out
}

impl Drawer<'_> {
    fn ink(&self) -> Ink {
        self.inks.last().copied().unwrap_or_default()
    }

    fn push(&mut self, text: &str, ink: Ink, at: usize) {
        let link = self.link;
        self.flow.push(text, ink, link, at);
    }

    fn row(&mut self, at: usize, bits: Vec<Bit>) {
        let line = self.breaks.partition_point(|b| *b < at) + 1;
        let mut all: Vec<Bit> = self.before.iter_mut().map(|b| b.first.take().unwrap_or_else(|| b.rest.clone())).collect();
        all.extend(bits);
        self.out.rows.push(Row { at, line, bits: all });
    }

    fn room(&self) -> usize {
        self.width.saturating_sub(self.before.iter().map(|b| b.rest.text.width()).sum()).max(1)
    }

    /// One blank row between two blocks, but none at the top and none after the mark of a list item.
    fn space(&mut self, at: usize) {
        self.end(at);
        if !self.out.rows.is_empty() && self.before.iter().all(|b| b.first.is_none()) {
            // It stands for the break before the block, so that a place in the source means the block and not the blank.
            self.row(at.saturating_sub(1), vec![]);
        }
    }

    fn hits(&self, flow: &Flow) -> Vec<Range<usize>> {
        self.words.into_iter().flat_map(|w| w.find_iter(&flow.text)).map(|m| m.range()).collect()
    }

    /// Draws the text that has gathered, if there is any.
    fn end(&mut self, at: usize) {
        if !self.flow.text.is_empty() {
            self.draw(at, false);
        }
    }

    fn draw(&mut self, at: usize, code: bool) {
        let flow = std::mem::take(&mut self.flow);
        let room = if code { self.room().saturating_sub(2).max(1) } else { self.room().min(MEASURE) };
        let hits = self.hits(&flow);
        let first = self.found;
        self.found += hits.len();
        for part in flow.wrap(room) {
            // The blank at which a line breaks would show the ground of code.
            let end = if code { part.end } else { part.start + flow.text[part.clone()].trim_end().len() };
            let mut bits = flow.bits(part.start..end, &hits, first);
            if code {
                let ground = Ink::default().on(Under::Code);
                let rest = room.saturating_sub(flow.text[part.clone()].width());
                bits.insert(0, bit(" ", ground));
                bits.push(bit(" ".repeat(rest + 1), ground));
            }
            self.row(flow.at(part.start).unwrap_or(at), bits);
        }
    }

    fn line(&mut self, at: usize) {
        let width = self.room().min(MEASURE);
        self.row(at, vec![bit("─".repeat(width), Ink::new(Tone::Faint))]);
    }

    fn take(&mut self, event: Event, range: Range<usize>) {
        let (at, ink) = (range.start, self.ink());
        match event {
            Event::Start(tag) => self.start(tag, at),
            Event::End(tag) => self.finish(tag, at, range.end),
            Event::Text(t) if ink.under == Under::Code => {
                let mut from = at;
                for part in t.split_inclusive('\n') {
                    self.push(part.trim_end_matches(['\n', '\r']), ink, from);
                    if part.ends_with('\n') {
                        self.draw(from, true);
                    }
                    from += part.len();
                }
            }
            Event::Text(t) => self.push(&t, ink, at),
            // The ticks are not drawn, so the text begins after them.
            Event::Code(t) => self.push(&t, ink.on(Under::Code), at + 1),
            Event::SoftBreak => self.push(" ", ink, at),
            Event::HardBreak if self.table.is_none() => self.end(at),
            Event::InlineHtml(t) if t.starts_with("<br") => self.push(" ", ink, at),
            Event::HardBreak => self.push(" ", ink, at),
            Event::InlineHtml(t) => self.push(&t, Ink::new(Tone::Quiet), at),
            Event::Html(t) => {
                self.push(t.trim_end(), Ink::new(Tone::Quiet), at);
                self.end(at);
            }
            Event::FootnoteReference(name) => self.push(&format!("[{name}]"), Ink::new(Tone::Quiet), at),
            Event::Rule => {
                self.space(at);
                self.line(at);
            }
            Event::TaskListMarker(done) => {
                let (mark, tone) = if done { ("✓ ", Tone::Good) } else { ("○ ", Tone::Quiet) };
                if let Some(item) = self.before.last_mut() {
                    item.first = Some(bit(mark, Ink::new(tone)));
                }
            }
            _ => {}
        }
    }

    fn start(&mut self, tag: Tag, at: usize) {
        let ink = self.ink();
        match tag {
            Tag::Paragraph | Tag::HtmlBlock => self.space(at),
            Tag::Heading { level, .. } => {
                self.space(at);
                let tone = match level {
                    HeadingLevel::H1 | HeadingLevel::H2 => Tone::Glow,
                    HeadingLevel::H3 => Tone::Plain,
                    _ => Tone::Quiet,
                };
                self.inks.push(Ink::new(tone).how(Modifier::BOLD));
            }
            Tag::BlockQuote(_) => {
                self.space(at);
                let bar = bit("▎ ", Ink::new(Tone::Link));
                self.before.push(Before { first: Some(bar.clone()), rest: bar });
                self.inks.push(ink.how(Modifier::ITALIC));
            }
            Tag::CodeBlock(_) => {
                self.space(at);
                self.inks.push(Ink::default().on(Under::Code));
            }
            Tag::List(from) => {
                if self.lists.is_empty() {
                    self.space(at)
                } else {
                    self.end(at)
                }
                self.lists.push(from);
            }
            Tag::Item => {
                self.end(at);
                let deep = self.lists.len();
                let mark = match self.lists.last_mut() {
                    Some(Some(n)) => {
                        *n += 1;
                        format!("{}. ", *n - 1)
                    }
                    _ => ["• ", "◦ ", "▪ "][deep.saturating_sub(1) % 3].into(),
                };
                let rest = bit(" ".repeat(mark.width()), Ink::default());
                self.before.push(Before { first: Some(bit(mark, Ink::new(Tone::Glow))), rest });
            }
            Tag::FootnoteDefinition(name) => {
                self.space(at);
                let mark = format!("[{name}] ");
                let rest = bit(" ".repeat(mark.width()), Ink::default());
                self.before.push(Before { first: Some(bit(mark, Ink::new(Tone::Quiet))), rest });
            }
            Tag::Table(aligned) => {
                self.space(at);
                self.table = Some(Table { aligned, rows: vec![] });
            }
            Tag::TableHead | Tag::TableRow => {
                if let Some(table) = &mut self.table {
                    table.rows.push((at, vec![]));
                }
                let head = matches!(tag, Tag::TableHead);
                self.inks.push(if head { Ink::new(Tone::Glow).how(Modifier::BOLD) } else { ink });
            }
            Tag::Emphasis => self.inks.push(ink.how(Modifier::ITALIC)),
            Tag::Strong => self.inks.push(ink.how(Modifier::BOLD)),
            Tag::Strikethrough => self.inks.push(ink.how(Modifier::CROSSED_OUT)),
            Tag::Link { .. } => {
                let mut tone = Tone::Link;
                if let Some(link) = self.page.links.get(self.seen) {
                    let to = self.base.resolve(&self.page.path, link);
                    if to == To::Nowhere {
                        tone = Tone::Error;
                    }
                    self.link = Some(self.out.links.len());
                    let page = self.base.page_of(&to);
                    self.out.links.push(Goal { target: link.target.clone(), line: link.line, row: usize::MAX, page, to });
                }
                self.seen += 1;
                self.inks.push(Ink { tone, ..ink }.how(Modifier::UNDERLINED));
            }
            Tag::Image { .. } => {
                self.seen += 1;
                self.push("▣ ", Ink::new(Tone::Quiet), at);
                self.inks.push(Ink::new(Tone::Quiet).how(Modifier::ITALIC));
            }
            _ => {}
        }
    }

    fn finish(&mut self, tag: TagEnd, at: usize, end: usize) {
        match tag {
            TagEnd::Heading(level) => {
                let slug = |c: char| if c == ' ' { Some('-') } else { Some(c).filter(|c| c.is_alphanumeric() || "-_".contains(*c)) };
                self.out.heads.push((self.flow.text.to_lowercase().chars().filter_map(slug).collect(), self.out.rows.len()));
                self.inks.pop();
                self.end(at);
                if level == HeadingLevel::H1 {
                    self.line(at);
                }
            }
            TagEnd::BlockQuote(_) => {
                self.end(at);
                self.inks.pop();
                self.before.pop();
            }
            TagEnd::CodeBlock => {
                if !self.flow.text.is_empty() {
                    self.draw(at, true);
                }
                self.inks.pop();
            }
            TagEnd::List(_) => {
                self.lists.pop();
            }
            TagEnd::Item | TagEnd::FootnoteDefinition => {
                self.end(at);
                // An item without a text still has its mark.
                if self.before.last().is_some_and(|b| b.first.is_some()) {
                    self.row(at, vec![]);
                }
                self.before.pop();
            }
            TagEnd::TableHead | TagEnd::TableRow => {
                self.inks.pop();
            }
            TagEnd::TableCell => {
                let cell = std::mem::take(&mut self.flow);
                if let Some((_, row)) = self.table.as_mut().and_then(|t| t.rows.last_mut()) {
                    row.push(cell);
                }
            }
            TagEnd::Table => self.table(end),
            TagEnd::Link => {
                self.link = None;
                self.inks.pop();
            }
            TagEnd::Emphasis | TagEnd::Strong | TagEnd::Strikethrough | TagEnd::Image => {
                self.inks.pop();
            }
            TagEnd::Paragraph | TagEnd::HtmlBlock => self.end(at),
            _ => {}
        }
    }

    /// Straight columns. When they do not fit, each keeps its longest word, and the rest of the room goes where the most text is.
    fn table(&mut self, end: usize) {
        let Some(table) = self.table.take() else { return };
        let columns = table.aligned.len();
        let wide = |i: usize| table.rows.iter().filter_map(|(_, r)| Some(r.get(i)?.text.width())).max().unwrap_or(0).max(1);
        let mut widths: Vec<usize> = (0..columns).map(wide).collect();
        let room = self.room().saturating_sub(3 * columns.saturating_sub(1));
        let full: usize = widths.iter().sum();
        if full > room {
            let word =
                |i: usize| table.rows.iter().filter_map(|(_, r)| r.get(i)?.text.split(' ').map(UnicodeWidthStr::width).max()).max().unwrap_or(1);
            let least: Vec<usize> = (0..columns).map(|i| word(i).clamp(1, 20).min(widths[i])).collect();
            let (spare, wanted) = (room.saturating_sub(least.iter().sum()), full - least.iter().sum::<usize>());
            widths = widths.iter().zip(&least).map(|(w, l)| l + (w - l) * spare / wanted.max(1)).collect();
        }
        while widths.iter().sum::<usize>() > room {
            match widths.iter_mut().max() {
                Some(w) if *w > 1 => *w -= 1,
                _ => break,
            }
        }
        let thin = Ink::new(Tone::Faint);
        let line = widths.iter().map(|w| "─".repeat(*w)).collect::<Vec<_>>().join("─┼─");
        for (n, (at, row)) in table.rows.iter().enumerate() {
            let parts: Vec<Vec<Range<usize>>> = row.iter().zip(&widths).map(|(cell, w)| cell.wrap(*w)).collect();
            let hits: Vec<_> = row.iter().map(|cell| self.hits(cell)).collect();
            let firsts: Vec<usize> = hits.iter().scan(&mut self.found, |found, h| Some(std::mem::replace(*found, **found + h.len()))).collect();
            for k in 0..parts.iter().map(Vec::len).max().unwrap_or(0) {
                let mut bits = vec![];
                for i in 0..columns {
                    if i > 0 {
                        bits.push(bit(" │ ", thin));
                    }
                    let part = parts.get(i).and_then(|p| p.get(k)).cloned().unwrap_or(0..0);
                    let cell =
                        row.get(i).map_or(vec![], |c| c.bits(part.start..part.start + c.text[part.clone()].trim_end().len(), &hits[i], firsts[i]));
                    let rest = widths[i].saturating_sub(cell.iter().map(|b| b.text.width()).sum());
                    let left = match table.aligned[i] {
                        Alignment::Right => rest,
                        Alignment::Center => rest / 2,
                        _ => 0,
                    };
                    bits.push(bit(" ".repeat(left), Ink::default()));
                    bits.extend(cell);
                    bits.push(bit(" ".repeat(rest - left), Ink::default()));
                }
                self.row(*at, bits);
            }
            // Wrapped rows need a line between them, or nobody sees where one ends.
            let next = table.rows.get(n + 1).map(|r| r.0);
            if n == 0 || (full > room && next.is_some()) {
                self.row(next.unwrap_or(end).saturating_sub(1), vec![bit(&line, thin)]);
            }
        }
    }
}

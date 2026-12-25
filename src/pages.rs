//! The pages of a base: which files they are, what is in them, and where their links lead.
use crate::{
    Res,
    base::{Base, Links},
    git,
    git::Repo,
    wrong,
};
use pulldown_cmark::{Event, HeadingLevel, LinkType, Options, Parser, Tag, TagEnd};
use serde::Serialize;
use std::{
    collections::{BTreeSet, HashMap},
    fs,
    path::{Component, Path, PathBuf},
    sync::Arc,
};
use unicode_normalization::UnicodeNormalization;

fn may_be_page(path: &str) -> bool {
    path.ends_with(".md") && !path.split('/').any(|part| part.starts_with('.'))
}

/// Whether a path really lies below a folder, and not behind a link that leads out of it. Its last parts need not be there.
pub fn inside(root: &Path, path: &str) -> bool {
    let near = root.join(path).ancestors().skip(1).find_map(|a| a.canonicalize().ok());
    near.zip(root.canonicalize().ok()).is_some_and(|(near, root)| near.starts_with(root))
}

/// Files as git lists them, or as they lie on disk where git has no say. The repository is None in that case.
fn files(root: &Path) -> Res<(BTreeSet<String>, Option<Repo>)> {
    let mut repo = git::repo(root)?;
    let mut found = BTreeSet::new();
    if repo.is_some() {
        let r = git::run(root, &["ls-files", "-z", "-co", "--exclude-standard"], b"")?;
        if !r.status.success() {
            return Err(wrong(format!("{}: {}", root.display(), String::from_utf8_lossy(&r.stderr).trim())));
        }
        // A folder that its repository ignores is not in git in any useful sense.
        if r.stdout.is_empty() && git::ask(root, &["check-ignore", "-q", "."])?.is_some() {
            repo = None;
        }
        found.extend(String::from_utf8_lossy(&r.stdout).split('\0').map(String::from));
    }
    if repo.is_none() {
        found = walk(root, "", &|name| name.starts_with('.')).into_iter().collect();
    }
    Ok((found, repo))
}

/// The pages among them.
pub fn list(root: &Path) -> Res<(Vec<String>, Option<Repo>)> {
    let (mut found, repo) = files(root)?;
    // git lists deleted files and symbolic links too, and neither is a page.
    found.retain(|p| may_be_page(p) && fs::symlink_metadata(root.join(p)).is_ok_and(|m| m.is_file()));
    // A folder may have become a link since git took in its files.
    let mut folders = HashMap::new();
    found.retain(|p| *folders.entry(p.rsplit_once('/').map(|f| f.0.to_string())).or_insert_with(|| inside(root, p)));
    Ok((found.into_iter().collect(), repo))
}

/// Every file below a folder. Links to folders are not followed, so a loop does no harm.
pub fn walk(root: &Path, rel: &str, skip: &dyn Fn(&str) -> bool) -> Vec<String> {
    let mut out = vec![];
    for e in fs::read_dir(root.join(rel)).into_iter().flatten().flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if skip(&name) {
            continue;
        }
        if e.file_type().is_ok_and(|t| t.is_dir()) {
            out.extend(walk(root, &format!("{rel}{name}/"), skip));
        } else {
            out.push(format!("{rel}{name}"));
        }
    }
    out
}

/// Joins a path to a folder as text, so that '..' works through a folder that does not exist.
pub fn fold(from: &Path, path: &str) -> PathBuf {
    let mut at = if path.starts_with('/') { PathBuf::from("/") } else { from.to_path_buf() };
    for part in path.split('/') {
        match part {
            "" | "." => {}
            ".." => {
                at.pop();
            }
            part => at.push(part),
        }
    }
    at
}

pub struct Link {
    pub target: String,
    pub line: usize,
    pub wiki: bool,
    image: bool,
    /// Whether it stands in a list item or in a table row.
    pub listed: bool,
}

impl Link {
    pub fn to(target: &str) -> Link {
        Link { target: target.into(), line: 0, wiki: false, image: false, listed: false }
    }
}

/// A paragraph, a list item or a table row, which may state a claim, or a heading, which only may hold a grade.
#[derive(Default)]
pub struct Block {
    pub heading: bool,
    pub text: String,
    /// The bold texts and the pieces of code in it.
    pub marked: Vec<String>,
}

#[derive(Default)]
struct Blocks {
    all: Vec<Block>,
    /// The places in all of those that are open.
    open: Vec<usize>,
}

impl Blocks {
    fn start(&mut self, heading: bool) {
        self.open.push(self.all.len());
        self.all.push(Block { heading, ..Block::default() });
    }
    fn inner(&mut self) -> Option<&mut Block> {
        self.open.last().map(|i| &mut self.all[*i])
    }
}

#[derive(Default)]
pub struct Page {
    pub path: String,
    pub title: String,
    pub raw: Vec<u8>,
    pub unread: Option<String>,
    pub links: Vec<Link>,
    pub blocks: Vec<Block>,
    joplin_id: Option<String>,
    /// A date of the front matter, for the order of a list and to be shown.
    pub updated: Option<String>,
}

#[derive(Serialize)]
pub struct Row {
    pub page: String,
    pub base: String,
    pub path: String,
    pub title: String,
    pub archived: bool,
}

/// The text of a page. UTF-16 with its mark is read as what it is, all else as UTF-8.
pub fn text(raw: &[u8]) -> String {
    let wide = |f: fn([u8; 2]) -> u16| {
        let units: Vec<u16> = raw[2..].chunks_exact(2).map(|b| f([b[0], b[1]])).collect();
        String::from_utf16_lossy(&units)
    };
    match raw {
        [0xff, 0xfe, ..] => wide(u16::from_le_bytes),
        [0xfe, 0xff, ..] => wide(u16::from_be_bytes),
        _ => String::from_utf8_lossy(raw).into_owned(),
    }
}

/// The file name of a note: spike 02.
pub fn slug(title: &str) -> String {
    let mut out = String::new();
    for c in title.nfc().flat_map(char::to_lowercase) {
        let c = if c.is_alphanumeric() { c } else { '-' };
        if out.len() + c.len_utf8() > 100 {
            break;
        }
        if c != '-' || !(out.is_empty() || out.ends_with('-')) {
            out.push(c);
        }
    }
    let out = out.trim_end_matches('-');
    if out.is_empty() { "untitled".into() } else { out.into() }
}

fn line_at(raw: &[u8], number: usize) -> String {
    let line = raw.split(|b| *b == b'\n').nth(number - 1).unwrap_or_default();
    String::from_utf8_lossy(line.strip_suffix(b"\r").unwrap_or(line)).into_owned()
}

/// Unicode counts more than a line feed as white space, and some of it breaks a line on a terminal.
pub fn one_line(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// One value of the front matter. Not all of YAML, only what stands behind a key at the top level.
pub fn field(front: &str, key: &str) -> Option<String> {
    let mut lines = front.lines();
    let value = lines.find_map(|l| l.strip_prefix(key)?.strip_prefix(':'))?.trim();
    let value = match value.chars().next()? {
        '"' => {
            let end = value.rfind('"').filter(|e| *e > 0)?;
            let exact = serde_json::from_str::<String>(&value[..=end]).unwrap_or_else(|_| value[1..end].to_string());
            // A tab is part of a title. A line break is not, since a title is shown on one line.
            return Some(exact.lines().map(str::trim).collect::<Vec<_>>().join(" ").trim().to_string()).filter(|v| !v.is_empty());
        }
        '\'' => value[1..].rsplit_once('\'')?.0.replace("''", "'"),
        '|' | '>' => lines.take_while(|l| l.starts_with(' ') || l.is_empty()).map(str::trim).collect::<Vec<_>>().join(" "),
        '#' | '~' => String::new(),
        _ => value.split(" #").next()?.to_string(),
    };
    Some(one_line(&value)).filter(|v| !v.is_empty() && v != "null")
}

/// How a page is read, for its links and for drawing alike: a difference would shift the links that the browser shows.
pub fn options(wikilinks: bool) -> Options {
    let mut opts = Options::ENABLE_TABLES | Options::ENABLE_FOOTNOTES | Options::ENABLE_YAML_STYLE_METADATA_BLOCKS;
    opts |= Options::ENABLE_TASKLISTS | Options::ENABLE_STRIKETHROUGH;
    opts.set(Options::ENABLE_WIKILINKS, wikilinks);
    opts
}

impl Page {
    pub fn parse(path: &str, raw: Vec<u8>, wikilinks: bool) -> Page {
        let whole = text(&raw);
        let text = whole.strip_prefix('\u{feff}').unwrap_or(&whole);
        let breaks: Vec<usize> = text.match_indices('\n').map(|m| m.0).collect();
        let mut links: Vec<Link> = vec![];
        let mut b = Blocks::default();
        // A paragraph in a list item belongs to the item, and opens no block of its own.
        let (mut paragraphs, mut in_item): (Vec<bool>, Vec<usize>) = (vec![], vec![]);
        let (mut bold, mut heading, mut front) = (None::<String>, String::new(), String::new());
        let (mut quiet, mut in_front, mut in_title) = (false, false, false);
        let mut in_row = false;
        for (event, range) in Parser::new_ext(text, options(wikilinks)).into_offset_iter() {
            let line = breaks.partition_point(|b| *b < range.start) + 1;
            match event {
                Event::Start(Tag::MetadataBlock(_)) => in_front = true,
                Event::End(TagEnd::MetadataBlock(_)) => in_front = false,
                Event::Text(t) if in_front => front.push_str(&t),
                Event::Start(Tag::Item) => {
                    b.start(false);
                    in_item.push(b.open.len());
                }
                Event::Start(Tag::TableRow) => {
                    b.start(false);
                    in_row = true;
                }
                Event::Start(Tag::Paragraph) => {
                    let new = in_item.last() != Some(&b.open.len());
                    paragraphs.push(new);
                    if new {
                        b.start(false);
                    }
                }
                Event::Start(Tag::Heading { level, .. }) => {
                    in_title = level == HeadingLevel::H1 && heading.is_empty();
                    b.start(true);
                }
                Event::End(end @ (TagEnd::Item | TagEnd::TableRow | TagEnd::Heading(_) | TagEnd::Paragraph)) => {
                    (in_title, in_row) = (false, false);
                    if end == TagEnd::Item {
                        in_item.pop();
                    }
                    if end != TagEnd::Paragraph || paragraphs.pop() == Some(true) {
                        b.open.pop();
                    }
                }
                Event::Start(Tag::CodeBlock(_)) => quiet = true,
                Event::End(TagEnd::CodeBlock | TagEnd::Link) => quiet = false,
                Event::Start(tag @ (Tag::Link { .. } | Tag::Image { .. })) => {
                    let image = matches!(tag, Tag::Image { .. });
                    if let Tag::Link { link_type, dest_url, .. } | Tag::Image { link_type, dest_url, .. } = tag {
                        // A bare address is no text of the page, so its digits are no claim.
                        quiet = matches!(link_type, LinkType::Autolink | LinkType::Email);
                        links.push(Link {
                            target: dest_url.to_string(),
                            line,
                            wiki: matches!(link_type, LinkType::WikiLink { .. }),
                            image,
                            listed: in_row || !in_item.is_empty(),
                        });
                    }
                }
                Event::Start(Tag::Strong) => bold = Some(String::new()),
                Event::End(TagEnd::Strong) => {
                    if let (Some(text), Some(block)) = (bold.take(), b.inner()) {
                        block.marked.push(text);
                    }
                }
                Event::Code(t) => {
                    if in_title {
                        heading.push_str(&t);
                    }
                    if let Some(block) = b.inner() {
                        // The tick holds the place, so that what follows does not seem to come first in a table cell.
                        block.text.push('`');
                        block.marked.push(t.to_string());
                    }
                }
                Event::Text(_) | Event::SoftBreak | Event::HardBreak | Event::Start(Tag::TableCell) if !quiet => {
                    let text = match &event {
                        Event::Text(t) => &t[..],
                        Event::Start(_) => "| ",
                        _ => " ",
                    };
                    if in_title {
                        heading.push_str(text);
                    }
                    if let Some(bold) = &mut bold {
                        bold.push_str(text);
                    }
                    if let Some(block) = b.inner() {
                        block.text.push_str(text);
                    }
                }
                _ => {}
            }
        }
        let heading = Some(one_line(&heading)).filter(|h| !h.is_empty());
        let name = path.rsplit('/').next().unwrap_or(path);
        let title = field(&front, "title").or(heading).unwrap_or_else(|| name.strip_suffix(".md").unwrap_or(name).to_string());
        let updated = field(&front, "updated").filter(|d| d.starts_with(|c: char| c.is_ascii_digit()));
        Page { path: path.into(), title, raw, unread: None, links, blocks: b.all, joplin_id: field(&front, "joplin_id"), updated }
    }

    pub fn row(&self, base: &Base) -> Row {
        let page = format!("{}/{}", base.name, self.path);
        Row { page, base: base.name.clone(), path: self.path.clone(), title: one_line(&self.title), archived: self.path.starts_with("archive/") }
    }
}

/// Where a link leads. Paths are inside the base.
#[derive(PartialEq)]
pub enum To {
    /// Another program's business: a web address, a mail, a file outside the base.
    Away,
    File(String),
    Folder(String),
    Nowhere,
}

/// A percent sign that is not followed by two hex digits stays as it is.
fn decode(s: &str) -> String {
    let (b, mut out, mut i) = (s.as_bytes(), vec![], 0);
    let hex = |k: usize| b.get(k).and_then(|c| (*c as char).to_digit(16));
    while i < b.len() {
        if let (b'%', Some(h), Some(l)) = (b[i], hex(i + 1), hex(i + 2)) {
            out.push((h * 16 + l) as u8);
            i += 3;
        } else {
            out.push(b[i]);
            i += 1;
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

impl Base {
    pub fn is_page(&self, path: &str) -> bool {
        self.pages.binary_search_by(|p| p.as_str().cmp(path)).is_ok() || self.imagined.as_deref() == Some(path)
    }

    /// Treats a page as if it were there, so that links to it resolve before it is written and after it is gone.
    pub fn imagine(&mut self, path: &str) {
        self.imagined = Some(path.into());
        self.folders.take();
    }

    /// The line of a text of the index that belongs to a page: the first item or row with a link to it, else the first line with one.
    pub fn line_of(&self, index: &str, raw: &[u8], page: &str) -> Option<String> {
        let text = Page::parse(index, raw.to_vec(), self.links() == Links::Wiki);
        let mut to: Vec<&Link> = text.links.iter().filter(|l| self.page_of(&self.resolve(index, l)).as_deref() == Some(page)).collect();
        to.sort_by_key(|l| !l.listed);
        to.first().map(|l| line_at(raw, l.line))
    }

    /// The last line that links to a page in the same folder.
    pub fn last_line_beside(&self, index: &str, raw: &[u8], page: &str) -> Option<String> {
        let folder = |p: &str| p.rsplit_once('/').map_or(String::new(), |(f, _)| f.into());
        let text = Page::parse(index, raw.to_vec(), self.links() == Links::Wiki);
        let beside = |l: &&Link| self.page_of(&self.resolve(index, l)).is_some_and(|p| p != index && folder(&p) == folder(page));
        text.links.iter().filter(beside).map(|l| l.line).max().map(|n| line_at(raw, n))
    }

    pub fn read(&self, path: &str) -> Page {
        self.read_as(path, self.links() == Links::Wiki)
    }

    pub fn read_as(&self, path: &str, wikilinks: bool) -> Page {
        match fs::read(self.root.join(path)) {
            Ok(raw) => Page::parse(path, raw, wikilinks),
            Err(e) => Page { unread: Some(e.to_string()), ..Page::parse(path, vec![], false) },
        }
    }

    /// The files that are no pages, without those that git or kb have for themselves.
    pub fn others(&self) -> Res<Vec<String>> {
        let mut found: Vec<String> = files(&self.root)?.0.into_iter().collect();
        found.retain(|f| f != "kb.toml" && !f.is_empty() && !f.split('/').any(|part| part.starts_with('.')));
        found.retain(|f| self.pages.binary_search(f).is_err() && fs::symlink_metadata(self.root.join(f)).is_ok());
        Ok(found)
    }

    pub fn read_all(&self) -> Vec<Page> {
        self.pages.iter().map(|p| self.read(p)).collect()
    }

    /// The names in a folder, and whether each is a folder. The disk's own "does it exist" would say yes to the wrong case.
    fn names(&self, dir: &Path) -> Arc<HashMap<String, bool>> {
        if let Some(known) = self.folders.borrow().get(dir) {
            return known.clone();
        }
        let entries = fs::read_dir(dir).into_iter().flatten().flatten();
        let names = entries.filter_map(|e| Some((e.file_name().to_string_lossy().into_owned(), fs::metadata(e.path()).ok()?.is_dir())));
        let mut names = names.collect::<HashMap<_, _>>();
        let imagined = self.imagined.as_ref().map(|p| self.root.join(p));
        if let Some(Component::Normal(next)) = imagined.as_ref().and_then(|p| p.strip_prefix(dir).ok()?.components().next()) {
            names.entry(next.to_string_lossy().into()).or_insert(imagined != Some(dir.join(next)));
        }
        let names = Arc::new(names);
        self.folders.borrow_mut().insert(dir.into(), names.clone());
        names
    }

    /// Whether a path inside the base is a folder, or None when nothing has exactly that name.
    pub fn kind(&self, path: &str) -> Option<bool> {
        let (mut at, mut folder) = (self.root.clone(), true);
        for part in path.split('/').filter(|_| !path.is_empty()) {
            if !folder {
                return None;
            }
            folder = *self.names(&at).get(part)?;
            at.push(part);
        }
        Some(folder)
    }

    pub fn resolve(&self, page: &str, link: &Link) -> To {
        if link.wiki { self.wiki(page, &link.target) } else { self.path(page, &link.target, link.image, self.links()) }
    }

    pub fn path(&self, page: &str, target: &str, image: bool, style: Links) -> To {
        let cut = target.split(['#', '?']).next().unwrap_or_default();
        if let Some(id) = cut.strip_prefix(":/") {
            let ids = self.joplin.get_or_init(|| self.read_all().into_iter().filter_map(|p| Some((p.joplin_id?, p.path))).collect());
            return ids.get(id).map_or(To::Nowhere, |p| To::File(p.clone()));
        }
        let scheme = target.split_once(':').is_some_and(|(s, _)| {
            s.starts_with(|c: char| c.is_ascii_alphabetic()) && s.chars().all(|c| c.is_ascii_alphanumeric() || "+.-".contains(c))
        });
        if scheme || target.starts_with("//") {
            return To::Away;
        }
        let path = decode(cut);
        if path.is_empty() {
            return To::File(page.into());
        }
        let from = if path.starts_with('/') { self.root.clone() } else { fold(&self.root, page.rsplit_once('/').map_or("", |(dir, _)| dir)) };
        let (to, slash) = (fold(&from, path.trim_start_matches('/')), path.ends_with('/'));
        // Letter case is not checked out there: nobody lists folders that are not part of the base.
        let inside = to.strip_prefix(&self.root).ok().map(|p| p.to_string_lossy().into_owned());
        let kind = |extension: &str| match &inside {
            Some(p) => self.kind(&format!("{p}{extension}")),
            None => fs::metadata(format!("{}{extension}", to.display())).ok().map(|m| m.is_dir()),
        };
        let good = |extension: &str| match &inside {
            Some(p) => To::File(format!("{p}{extension}")),
            None => To::Away,
        };
        let found = kind("");
        if !slash && found == Some(false) {
            return good("");
        }
        if style == Links::NoExtension && !slash && !image && kind(".md") == Some(false) {
            return good(".md");
        }
        match (found, inside) {
            (Some(true), Some(p)) => To::Folder(p),
            (Some(true), None) => To::Away,
            _ => To::Nowhere,
        }
    }

    /// The file whose path ends with the target, at a folder boundary, in any letter case. The fewest folders win, then the shortest.
    fn wiki(&self, page: &str, target: &str) -> To {
        // The parser leaves the backslash of an escaped bar in a table at the end of the target.
        let cut = target.split(['|', '#']).next().unwrap_or_default().trim_end_matches('\\').trim().to_lowercase();
        if cut.is_empty() {
            return To::File(page.into());
        }
        let files = self.files.get_or_init(|| {
            let there = walk(&self.root, "", &|name| name == ".git").into_iter();
            let mut all: Vec<_> = there.chain(self.imagined.clone()).map(|f| (f.to_lowercase(), f)).collect();
            all.sort_by_cached_key(|(_, f)| (f.matches('/').count(), f.chars().count(), f.clone()));
            all
        });
        let find = |end: String| files.iter().find(|(f, _)| f.strip_suffix(&end).is_some_and(|rest| rest.is_empty() || rest.ends_with('/')));
        find(format!("{cut}.md")).or_else(|| find(cut)).map_or(To::Nowhere, |(_, f)| To::File(f.clone()))
    }

    /// The page behind a link. A folder stands for the index.md or README.md in it.
    pub fn page_of(&self, to: &To) -> Option<String> {
        match to {
            To::File(f) => self.is_page(f).then(|| f.clone()),
            To::Folder(f) => {
                let inside = |name| if f.is_empty() { String::from(name) } else { format!("{f}/{name}") };
                ["index.md", "README.md"].map(inside).into_iter().find(|p| self.is_page(p))
            }
            _ => None,
        }
    }
}

#[derive(Serialize)]
pub struct Shown {
    #[serde(flatten)]
    pub row: Row,
    pub text: String,
    pub version: String,
    pub links: Vec<ShownLink>,
    pub backlinks: Vec<Backlink>,
}

#[derive(Serialize)]
pub struct ShownLink {
    pub target: String,
    pub page: Option<String>,
    pub line: usize,
}

#[derive(Serialize, PartialEq)]
pub struct Backlink {
    pub page: String,
    pub line: usize,
}

pub fn show(base: &Base, path: &str) -> Res<Shown> {
    let page = base.read(path);
    if let Some(why) = &page.unread {
        return Err(wrong(format!("{}/{path}: {why}", base.name)));
    }
    // From the bytes that were read, not from the file, which may have changed since.
    let version = git::version(&base.root, &page.raw)?;
    let id = |p: String| format!("{}/{p}", base.name);
    let link = |l: &Link| ShownLink { target: l.target.clone(), page: base.page_of(&base.resolve(path, l)).map(id), line: l.line };
    let mut backlinks = vec![];
    for other in base.read_all().iter().filter(|p| p.path != path) {
        for l in other.links.iter().filter(|l| base.page_of(&base.resolve(&other.path, l)).as_deref() == Some(path)) {
            backlinks.push(Backlink { page: id(other.path.clone()), line: l.line });
        }
    }
    backlinks.dedup();
    let row = Row { title: page.title.clone(), ..page.row(base) };
    Ok(Shown { text: text(&page.raw), version, links: page.links.iter().map(link).collect(), backlinks, row })
}

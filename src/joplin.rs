//! The import from Joplin: its database is read once and never written, and each note becomes a page. Spike 02 has the format and the cases.
use crate::{
    Args, Fail, Res,
    base::{Base, World, expand},
    change::{day, ours},
    git, out,
    pages::{slug, walk},
    refused,
    write::{Change, PRIVATE, Plan, land, unmarked},
    wrong,
};
use rusqlite::{
    Connection, OpenFlags,
    types::{Value, ValueRef},
};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::{self, File},
    io::Read,
    path::Path,
    sync::LazyLock,
    time::Duration,
};
use unicode_normalization::UnicodeNormalization;

/// The front matter, in the order in which it is written.
const KEYS: [&str; 13] =
    ["title", "created", "updated", "todo", "due", "done", "author", "source", "markup", "notebook", "joplin_id", "joplin_version_of", "joplin_seen"];
const ATTRIBUTES: &str = "* -text";

/// A time of Joplin, in milliseconds since 1970, as a page holds it.
pub fn time(ms: i64) -> String {
    let (s, ms) = (ms.div_euclid(1000), ms.rem_euclid(1000));
    format!("{}T{:02}:{:02}:{:02}.{ms:03}Z", day(s.div_euclid(86_400)), s.rem_euclid(86_400) / 3600, s.rem_euclid(3600) / 60, s.rem_euclid(60))
}

/// The way back. A person may leave out the end of a time, or the whole time of a day.
fn millis(text: &str) -> Option<i64> {
    const FORM: &str = r"^(-?\d{4,6})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:\.(\d{3}))?)?)?Z?$";
    static TIME: LazyLock<regex::Regex> = LazyLock::new(|| regex::Regex::new(FORM).expect("a fixed pattern"));
    let found = TIME.captures(text)?;
    let n = |i: usize| found.get(i).map_or(Some(0), |m| m.as_str().parse::<i64>().ok());
    let (year, month, date) = (n(1)?, n(2)?, n(3)?);
    // The inverse of day(), by the same eras.
    let y = if month <= 2 { year - 1 } else { year };
    let in_year = (153 * (month + if month > 2 { -3 } else { 9 }) + 2) / 5 + date - 1;
    let (era, y) = (y.div_euclid(400), y.rem_euclid(400));
    let days = era * 146_097 + y * 365 + y / 4 - y / 100 + in_year - 719_468;
    let ms = (((days * 24 + n(4)?) * 60 + n(5)?) * 60 + n(6)?) * 1000 + n(7)?;
    // A day such as the 31st of April comes out as another one.
    time(ms).starts_with(found.get(0)?.as_str().get(..10)?).then_some(ms)
}

fn list(names: &[String]) -> String {
    format!("[{}]", names.iter().map(|n| out::quoted(n)).collect::<Vec<_>>().join(", "))
}

/// A value without its comment and without quotes around it.
fn bare(value: &str) -> &str {
    let value = value.split(" #").next().unwrap_or_default().trim_end();
    let inner = |q: char| value.strip_prefix(q)?.strip_suffix(q);
    inner('"').or(inner('\'')).unwrap_or(value)
}

/// The text of a value on one line, or None for a form that kb does not write, such as a list or a folded text.
fn plain(value: &str) -> Option<String> {
    match value.chars().next() {
        Some('"') => serde_json::from_str(value).ok(),
        Some('\'') => {
            let text = value[1..].strip_suffix('\'')?;
            (!text.replace("''", "").contains('\'')).then(|| text.replace("''", "'"))
        }
        Some('[' | '{' | '|' | '>' | '&' | '*' | '!' | '#' | '%' | '@' | '`') => None,
        _ => Some(value.into()),
    }
}

/// A page that came from Joplin: its front matter as the import writes it, the lines that a person added, and the body.
#[derive(Clone, Default)]
pub struct Sheet {
    fields: BTreeMap<usize, String>,
    pub extra: Vec<String>,
    pub body: Vec<u8>,
}

fn key(name: &str) -> usize {
    KEYS.iter().position(|k| *k == name).expect("a key of the list above")
}

impl Sheet {
    pub fn get(&self, name: &str) -> Option<&str> {
        self.fields.get(&key(name)).map(String::as_str)
    }
    fn set(&mut self, name: &str, value: impl ToString) {
        self.fields.insert(key(name), value.to_string());
    }
    /// One of the texts, as it was in Joplin. None when it is not there, or not written as kb writes it.
    pub fn exact(&self, name: &str) -> Option<String> {
        serde_json::from_str(self.get(name)?).ok()
    }
    pub fn text(&self, name: &str) -> String {
        self.exact(name).unwrap_or_default()
    }
    pub fn time(&self, name: &str) -> Option<i64> {
        millis(self.get(name)?)
    }
    pub fn notebook(&self) -> Option<Vec<String>> {
        serde_json::from_str(self.get("notebook")?).ok()
    }

    /// The keys whose value kb cannot read, since it reads only what it writes and not all of YAML.
    pub fn unread(&self) -> Vec<&'static str> {
        let read = |name: &str, v: &str| match name {
            "title" | "author" | "source" => self.exact(name).is_some(),
            "notebook" => self.notebook().is_some(),
            "created" | "updated" | "due" | "done" => v.is_empty() || millis(v).is_some(),
            "todo" => ["", "true", "false"].contains(&&v.to_lowercase()[..]),
            "markup" => ["", "1", "2"].contains(&v),
            _ => true,
        };
        self.fields.iter().filter(|(i, v)| !read(KEYS[**i], v)).map(|(i, _)| KEYS[*i]).collect()
    }

    /// Reads a page, or gives None when it has no mark of Joplin.
    pub fn parse(raw: &[u8]) -> Option<Sheet> {
        Sheet::read(raw).filter(|s| !s.own())
    }

    /// Whether the page never was in Joplin.
    pub fn own(&self) -> bool {
        self.get("joplin_id").or(self.get("joplin_version_of")).is_none()
    }

    /// Reads any page with front matter. Text between two rules, without a key, is no front matter.
    pub fn read(raw: &[u8]) -> Option<Sheet> {
        let raw = raw.strip_prefix(b"\xef\xbb\xbf").unwrap_or(raw);
        let (mut sheet, mut at, mut last) = (Sheet::default(), 0, None);
        for (i, line) in raw.split_inclusive(|b| *b == b'\n').enumerate() {
            at += line.len();
            let line = String::from_utf8_lossy(line).trim_end_matches(['\n', '\r']).to_string();
            match (i, line.trim_end()) {
                (0, "---") => continue,
                (0, _) | (1, "") => return None,
                (_, "---" | "...") => {
                    sheet.body = raw[at..].to_vec();
                    return Some(sheet).filter(|s| !s.fields.is_empty() || s.extra.iter().any(|l| l.contains(':')));
                }
                _ => {}
            }
            let known = line.split_once(':').and_then(|(k, v)| Some((KEYS.iter().position(|n| *n == k)?, v.trim())));
            match (known, last.and_then(|i| sheet.fields.get_mut(&i))) {
                (Some((i, v)), _) => {
                    let value = match KEYS[i] {
                        // An empty title in Joplin has its quotes, so this one is only missing.
                        "title" if v.is_empty() => v.into(),
                        // A person may write a title by hand, without quotes. That is no change.
                        "title" | "author" | "source" => plain(v).map_or(v.into(), |t| out::quoted(&t)),
                        "notebook" => serde_json::from_str(v).map_or(v.into(), |names: Vec<String>| list(&names)),
                        "todo" if bare(v).eq_ignore_ascii_case("true") => "true".into(),
                        _ => bare(v).into(),
                    };
                    sheet.fields.insert(i, value);
                    last = Some(i);
                }
                (None, Some(more)) if line.starts_with([' ', '-']) => more.push_str(&format!("\n{line}")),
                _ => {
                    sheet.extra.push(line);
                    last = None;
                }
            }
        }
        None
    }

    fn write(&self, extra: &[String]) -> Vec<u8> {
        let lines = self.fields.iter().map(|(i, v)| format!("{}: {v}\n", KEYS[*i]));
        let head: String = lines.chain(extra.iter().map(|l| format!("{l}\n"))).collect();
        // The body starts right after the closing line and runs to the end, so no byte of it needs a rule.
        [b"---\n", head.as_bytes(), b"---\n", &self.body].concat()
    }

    /// The hash of the page as the import would write it. When it is the same, nothing that the import cares for has changed.
    pub fn seen(&self) -> String {
        let mut bare = self.clone();
        bare.fields.remove(&key("joplin_seen"));
        hex(&bare.write(&[]), 16)
    }

    /// The folder in which the import puts such a page.
    fn folder(&self) -> Option<String> {
        let archive = (self.get("todo") == Some("true") && self.get("done").is_some()).then(|| "archive".to_string());
        Some(archive.into_iter().chain(self.notebook()?.iter().map(|n| slug(n))).collect::<Vec<_>>().join("/"))
    }
}

pub fn hex(bytes: &[u8], digits: usize) -> String {
    let all: String = Sha256::digest(bytes).iter().map(|b| format!("{b:02x}")).collect();
    all[..digits].into()
}

/// A row of a table of Joplin, by its columns.
struct Item(HashMap<&'static str, Value>);

impl Item {
    fn text(&self, column: &str) -> &str {
        if let Value::Text(t) = &self.0[column] { t } else { "" }
    }
    /// Some columns hold whole numbers in one row and broken ones in the next.
    fn number(&self, column: &str) -> f64 {
        match self.0[column] {
            Value::Integer(n) => n as f64,
            Value::Real(n) => n,
            _ => 0.0,
        }
    }
    fn whole(&self, column: &str) -> i64 {
        self.number(column) as i64
    }
    fn is(&self, column: &str) -> bool {
        self.number(column) != 0.0
    }
}

/// Text that is not valid UTF-8 stays bytes, so that the note and the column can be named.
fn value(v: ValueRef) -> Value {
    match v {
        ValueRef::Text(t) => String::from_utf8(t.to_vec()).map_or_else(|e| Value::Blob(e.into_bytes()), Value::Text),
        v => v.try_into().unwrap_or(Value::Blob(vec![])),
    }
}

struct Profile {
    notes: Vec<Item>,
    books: HashMap<String, Item>,
    attachments: usize,
    tags: usize,
}

const NOTE: &str = "id parent_id title body user_created_time user_updated_time is_todo todo_due todo_completed author source_url markup_language \
                    encryption_applied is_conflict deleted_time source_application latitude longitude altitude";

/// How Joplin writes the id of a note or a notebook.
fn is_id(id: &str) -> bool {
    id.len() == 32 && id.bytes().all(|b| b.is_ascii_hexdigit())
}

/// Refuses a value of another kind than its column has, which would else become an empty text or the year 1970 without a word.
/// And an id of another form, since the id of a note becomes a part of the name of its page.
fn sound(p: &Profile) -> Res<()> {
    const TEXT: [&str; 7] = ["id", "parent_id", "title", "body", "author", "source_url", "source_application"];
    for (what, item) in p.notes.iter().map(|n| ("note", n)).chain(p.books.values().map(|b| ("notebook", b))) {
        let good = |column: &str, value: &Value| match value {
            Value::Null => true,
            Value::Text(t) => TEXT.contains(&column) || t.is_empty(),
            Value::Blob(_) => false,
            _ => !TEXT.contains(&column),
        };
        if let Some((column, _)) = item.0.iter().find(|(c, v)| !good(c, v)) {
            let kind = if TEXT.contains(column) { "stored as text in UTF-8" } else { "a number" };
            let row = format!("the {what} {} has a {column} that is not {kind}", item.text("id"));
            return Err(refused(format!("{row}, so kb cannot take it over whole, and nothing was imported")));
        }
        if !is_id(item.text("id")) {
            // Shown as a string of Rust, since such an id may hold anything.
            let row = format!("a {what} has the id {:?}, which is not 32 hex digits as Joplin writes them", item.text("id"));
            return Err(refused(format!("{row}, so this is no database that Joplin made, and nothing was imported")));
        }
    }
    Ok(())
}

/// Reads all rows in one short transaction, since Joplin cannot write while it is open.
fn profile(folder: &str) -> Res<Profile> {
    let path = expand(folder).join("database.sqlite");
    let fail = |e: String| wrong(format!("{}: {e}", path.display()));
    let mut head = [0; 19];
    File::open(&path).and_then(|mut f| f.read_exact(&mut head)).map_err(|e| fail(format!("no database of Joplin can be read here: {e}")))?;
    if head[18] == 2 {
        // Even a reader would leave files beside it, and Joplin itself never uses this mode.
        return Err(refused(format!("{} is in WAL mode, and kb reads it only as Joplin leaves it", path.display())));
    }
    let read = || -> rusqlite::Result<Profile> {
        let mut con = Connection::open_with_flags(&path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        con.busy_timeout(Duration::from_secs(10))?;
        let con = con.transaction()?;
        let rows = |table: &str, columns: &'static str| -> rusqlite::Result<Vec<Item>> {
            let columns: Vec<&str> = columns.split_whitespace().collect();
            let mut found = con.prepare(&format!("select {} from {table}", columns.join(", ")))?;
            found
                .query_map([], |r| columns.iter().enumerate().map(|(i, c)| Ok((*c, value(r.get_ref(i)?)))).collect::<Result<_, _>>().map(Item))?
                .collect()
        };
        let mut notes = rows("notes", NOTE)?;
        // A fixed order gives the same names in every first import.
        notes.sort_by_cached_key(|n| (n.whole("user_created_time"), n.text("id").to_string()));
        let books = rows("folders", "id parent_id title deleted_time encryption_applied")?.into_iter().map(|b| (b.text("id").into(), b)).collect();
        Ok(Profile { notes, books, attachments: rows("resources", "id")?.len(), tags: rows("note_tags", "id")?.len() })
    };
    let profile = read().map_err(|e| match e.sqlite_error().map(|e| e.extended_code.get()) {
        Some(rusqlite::ffi::SQLITE_READONLY_ROLLBACK) => {
            refused(format!("Joplin stopped in the middle of a write to {}. Start Joplin and close it once, then import again", path.display()))
        }
        _ => match e {
            // The text of this error holds the whole statement too.
            rusqlite::Error::SqlInputError { msg, .. } => {
                fail(format!("this database is older than kb knows, or newer: {msg}. Open it once with a current Joplin, then import again"))
            }
            e => fail(e.to_string()),
        },
    })?;
    sound(&profile)?;
    Ok(profile)
}

/// The notebooks of a note. If it is left out, the first reason that holds for it or for a notebook above it.
fn place(note: &Item, books: &HashMap<String, Item>) -> Result<Vec<String>, &'static str> {
    if note.is("encryption_applied") {
        return Err("encrypted");
    } else if note.is("is_conflict") {
        return Err("conflict");
    } else if note.is("deleted_time") {
        return Err("trash");
    }
    let (mut names, mut at, mut met) = (vec![], note.text("parent_id"), HashSet::new());
    while !at.is_empty() {
        let book = books.get(at).filter(|_| met.insert(at)).ok_or("no_notebook")?;
        if book.is("deleted_time") {
            return Err("trash");
        } else if book.is("encryption_applied") {
            return Err("encrypted");
        }
        names.insert(0, book.text("title").to_string());
        at = book.text("parent_id");
    }
    if names.is_empty() { Err("no_notebook") } else { Ok(names) }
}

/// Notebooks that no page tells of, since no note that is taken over lies in them or below them.
fn empty_notebooks(p: &Profile) -> usize {
    let up = |id: &str| {
        let (mut at, mut way) = (id.to_string(), vec![]);
        while let Some(book) = p.books.get(&at).filter(|_| !way.contains(&at)) {
            way.push(std::mem::replace(&mut at, book.text("parent_id").into()));
        }
        way
    };
    let used: HashSet<String> = p.notes.iter().filter(|n| place(n, &p.books).is_ok()).flat_map(|n| up(n.text("parent_id"))).collect();
    p.books.keys().filter(|id| !used.contains(&id[..]) && up(id).iter().all(|b| !p.books[b].is("deleted_time"))).count()
}

/// The front matter and the columns that stand behind it.
const TEXTS: [(&str, &str); 3] = [("title", "title"), ("author", "author"), ("source", "source_url")];
const TIMES: [(&str, &str); 4] =
    [("created", "user_created_time"), ("updated", "user_updated_time"), ("due", "todo_due"), ("done", "todo_completed")];

impl Item {
    fn sheet(&self, notebook: &[String]) -> Sheet {
        let mut s = Sheet { body: self.text("body").into(), ..Sheet::default() };
        for (name, column) in TEXTS.into_iter().filter(|(n, c)| *n == "title" || !self.text(c).is_empty()) {
            s.set(name, out::quoted(self.text(column)));
        }
        for (name, column) in TIMES.into_iter().filter(|(_, c)| c.starts_with("user_") || self.is(c)) {
            s.set(name, time(self.whole(column)));
        }
        if self.is("is_todo") {
            s.set("todo", true);
        }
        if self.whole("markup_language") != 1 {
            s.set("markup", self.whole("markup_language"));
        }
        s.set("notebook", list(notebook));
        s.set("joplin_id", self.text("id"));
        s.set("joplin_seen", s.seen());
        s
    }

    /// Whether a page says what the row says. It reads the page back, value by value, and does not trust what wrote it.
    fn equals(&self, notebook: &[String], raw: &[u8]) -> bool {
        Sheet::parse(raw).is_some_and(|s| {
            s.body == self.text("body").as_bytes()
                && TEXTS.iter().all(|(name, column)| s.text(name) == self.text(column))
                && TIMES.iter().all(|(name, column)| s.time(name).unwrap_or(0) == self.whole(column))
                && (s.get("todo") == Some("true")) == self.is("is_todo")
                && s.get("markup").unwrap_or("1") == self.whole("markup_language").to_string()
                && s.notebook().as_deref() == Some(notebook)
                && s.get("joplin_id").or(s.get("joplin_version_of")) == Some(self.text("id"))
        })
    }
}

#[derive(Serialize)]
pub struct Report {
    /// None when it is not about one page.
    pub page: Option<String>,
    /// The id of a note that was left out.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
    pub message: String,
}

#[derive(Default)]
struct Done {
    counts: BTreeMap<&'static str, usize>,
    reports: Vec<Report>,
    changes: Vec<Change>,
    /// Each page that holds a row of Joplin now, with the place of its note and its notebooks.
    wrote: Vec<(String, usize, Vec<String>)>,
}

/// Two names with one such key are one file on a disk that ignores letter case and Unicode form.
fn fold(name: &str) -> String {
    name.nfd().flat_map(char::to_uppercase).flat_map(char::to_lowercase).nfd().collect()
}

/// The names that are free in a base, each given once.
struct Names<'a> {
    root: &'a Path,
    taken: HashSet<String>,
    /// How many bytes a path in the base may have, so that each place where it is written can hold it.
    room: usize,
}

impl Names<'_> {
    fn take(&mut self, folder: &str, names: &[String], id: &str) -> Res<String> {
        let up = Path::new(folder).ancestors().filter(|a| !a.as_os_str().is_empty()).map(|a| self.root.join(a));
        if up.into_iter().any(|a| fs::symlink_metadata(a).is_ok_and(|m| !m.is_dir())) {
            return Err(refused(format!("the note {id} needs a folder where a file or a link stands")));
        }
        let paths = names.iter().map(|n| format!("{folder}/{n}.md").trim_start_matches('/').to_string());
        for path in paths {
            if path.len() > self.room {
                let why = format!("lies so deep in notebooks (parent_id) that its path would have more than {} bytes", self.room);
                return Err(refused(format!("the note {id} {why}. Move it up in Joplin, then import again. Nothing was imported")));
            }
            if fs::symlink_metadata(self.root.join(&path)).is_err() && self.taken.insert(fold(&path)) {
                return Ok(path);
            }
        }
        Err(refused(format!("the note {id} finds no free name")))
    }

    fn page(&mut self, sheet: &Sheet, id: &str) -> Res<String> {
        let name = slug(&sheet.text("title"));
        let mut names = vec![format!("{name}-{}", id.get(..8).unwrap_or(id)), format!("{name}-{id}")];
        // These mean something in a base, or to agents.
        if !["index", "log", "readme", "agents", "claude"].contains(&&name[..]) {
            names.insert(0, name);
        }
        self.take(&sheet.folder().unwrap_or_default(), &names, id)
    }

    /// The name of Joplin's version beside a page.
    fn beside(&mut self, page: &str, seen: &str, id: &str) -> Res<String> {
        let (folder, name) = page.rsplit_once('/').unwrap_or(("", page));
        let name = name.trim_end_matches(".md");
        self.take(folder, &[format!("{name}.joplin-{}", &seen[..8]), format!("{name}.joplin-{seen}")], id)
    }
}

/// Decides for each note what happens to its page.
fn compare(base: &Base, head: &str, p: &Profile, with_exported: bool) -> Res<Done> {
    let mut done = Done::default();
    let repo = ours(base)?;
    let (top, inside) = (&repo.top, if repo.prefix.is_empty() { "." } else { &repo.prefix });
    // git status is silent about a page that git was told to look away from, which ls-files -v shows by a small letter or an S. One that is
    // not on the disk, as in a sparse checkout, is not deleted, so it keeps its mark.
    let tracked = git::must(top, &["--literal-pathspecs", "ls-files", "-v", "-z", "--", inside])?;
    let marked = tracked.split('\0').filter(|r| r.starts_with(|c: char| c == 'S' || c.is_lowercase())).filter_map(|r| r.get(2..));
    let marked: String = marked.filter(|p| top.join(p).exists()).map(|p| format!("{p}\0")).collect();
    let look = if marked.is_empty() { None } else { Some(unmarked(repo, &repo.dir.join("index"), &marked)?) };
    let args = ["--literal-pathspecs", "status", "--porcelain", "-z", "-uall", "--no-renames", "--", inside];
    let status = git::good(git::start(top, &args, Ok(b""), look.as_deref())?, &args)?;
    let dirty: HashSet<&str> = status.split('\0').filter_map(|r| r.get(3..)).collect();
    let mut blobs: Vec<String> = vec![];
    let mut taken: HashSet<String> = dirty.iter().map(|d| d.to_string()).collect();
    if !head.is_empty() {
        let mut args = vec!["ls-tree", "-r", "-z", "--full-tree", head];
        args.extend((!repo.prefix.is_empty()).then_some(inside));
        for (about, path) in git::must(top, &args)?.split('\0').filter_map(|r| r.split_once('\t')) {
            taken.insert(path.into());
            if path.ends_with(".md") && fs::symlink_metadata(top.join(path)).is_err() {
                blobs.extend(about.split(' ').nth(2).map(String::from));
            }
        }
        // What was deleted here is read from git, so that nobody has to keep a list of it.
        let args =
            ["--literal-pathspecs", "log", "-m", "--no-renames", "--diff-filter=D", "--raw", "--no-abbrev", "--format=", "-z", head, "--", inside];
        let raw = git::must(top, &args)?;
        let fields: Vec<&str> = raw.split('\0').collect();
        blobs.extend(fields.chunks_exact(2).filter(|f| f[1].ends_with(".md")).filter_map(|f| f[0].split(' ').nth(2)).map(String::from));
    }
    blobs.sort();
    blobs.dedup();
    let mut taken: HashSet<String> = taken.iter().filter_map(|t| t.strip_prefix(&repo.prefix)).map(fold).collect();
    for file in walk(&base.root, "", &|name| name == ".git") {
        taken.extend(Path::new(&file).ancestors().map(|a| fold(&a.to_string_lossy())));
    }
    // A path of macOS has at most 1,023 bytes. The name for writing has 8 more, and git writes the files once in our own folder.
    let built = repo.dir.join("kb/out").join(&repo.prefix);
    let room = 1023usize.saturating_sub(base.root.as_os_str().len().max(built.as_os_str().len()) + 10);
    let mut names = Names { root: &base.root, taken, room };

    // Our pages by their note, and each version of a note that this base has or had.
    let (mut mine, mut known) = (HashMap::<String, (String, String, Sheet)>::new(), HashMap::<String, HashSet<String>>::new());
    let pages: Vec<&String> = base.pages.iter().filter(|p| !p.contains('\n')).collect();
    let versions = git::versions(top, &pages.iter().map(|p| base.in_repo(p)).collect::<Vec<_>>())?;
    let id = |page: &str| Some(format!("{}/{page}", base.name));
    for (page, version) in pages.into_iter().zip(versions) {
        let Some(sheet) = fs::read(base.root.join(page)).ok().and_then(|raw| Sheet::read(&raw)) else { continue };
        if sheet.get("joplin_id").map_or_else(|| sheet.own() && sheet.extra.iter().any(|l| l.contains("joplin_id")), |id| !is_id(id)) {
            let message = "has a joplin_id that kb cannot read, so its note counts as one without a page. Write it as one line, joplin_id: ID";
            done.reports.push(Report { page: id(page), note: None, message: message.into() });
            continue;
        }
        let seen = sheet.get("joplin_seen").unwrap_or_default().to_string();
        if let Some(note) = sheet.get("joplin_id").map(String::from) {
            if let Some((first, ..)) = mine.get(&note) {
                let message =
                    format!("carries the joplin_id of {first} too, so the import leaves this page alone. Delete one of them, or its joplin_id");
                done.reports.push(Report { page: id(page), note: None, message });
            } else {
                mine.insert(note, (page.clone(), version, sheet));
            }
        } else if let Some(note) = sheet.get("joplin_version_of") {
            known.entry(note.into()).or_default().insert(seen);
        }
    }
    for sheet in git::blobs(top, &blobs, None)?.into_iter().flatten().filter_map(|b| Sheet::parse(&b.1)) {
        if let Some(note) = sheet.get("joplin_id").or(sheet.get("joplin_version_of")) {
            known.entry(note.into()).or_default().insert(sheet.get("joplin_seen").unwrap_or_default().into());
        }
    }

    let mut normal = HashSet::new();
    for (i, note) in p.notes.iter().enumerate() {
        let id_of = note.text("id");
        let known = known.get(id_of);
        if note.text("source_application") == "kb" && !with_exported {
            // Its page, if there is one, is not gone.
            normal.insert(id_of);
            *done.counts.entry("from_kb").or_default() += 1;
            continue;
        }
        let notebook = match place(note, &p.books) {
            Err(what) => {
                *done.counts.entry(what).or_default() += 1;
                // The trash was meant, and an encrypted note is one of Joplin's own cases. These two are live, and nobody may know of them.
                let why = match what {
                    "no_notebook" => "its notebook does not exist. Move it into another one in Joplin, then import again",
                    "conflict" => "Joplin marked it as a conflict. Look at it there, since its text may stand nowhere else",
                    _ => continue,
                };
                let page = mine.get(id_of).and_then(|(page, ..)| id(page));
                done.reports.push(Report { page, note: Some(id_of.into()), message: format!("the note {id_of} is left out: {why}") });
                continue;
            }
            Ok(names) => names,
        };
        normal.insert(id_of);
        *done.counts.entry("coordinates").or_default() += ["latitude", "longitude", "altitude"].iter().any(|c| note.is(c)) as usize;
        let theirs = note.sheet(&notebook);
        let now = theirs.get("joplin_seen").unwrap_or_default().to_string();
        let mut version = theirs.clone();
        version.fields.remove(&key("joplin_id"));
        version.set("joplin_version_of", id_of);
        let mut put = |path: &str, old: Option<String>, new: Option<Vec<u8>>, row: bool| {
            done.changes.push(Change { path: base.in_repo(path), old, new, saved: false, runs: false });
            if row {
                done.wrote.push((path.into(), i, notebook.clone()));
            }
        };
        let what = match (mine.get(id_of), known) {
            (None, None) => {
                put(&names.page(&theirs, id_of)?, None, Some(theirs.write(&[])), true);
                "new"
            }
            (None, Some(seen)) if seen.contains(&now) => "deleted",
            (None, Some(_)) => {
                let page = format!("{}/{}.md", theirs.folder().unwrap_or_default(), slug(note.text("title")));
                let path = names.beside(&page, &now, id_of)?;
                put(&path, None, Some(version.write(&[])), true);
                let message = "was deleted here and has changed in Joplin since. This is Joplin's version. Delete it if you do not want it";
                done.reports.push(Report { page: id(&path), note: None, message: message.into() });
                "both"
            }
            (Some((page, ..)), _) if dirty.contains(&base.in_repo(page)[..]) => {
                let message = "has changes that are not committed, so the import left it alone. Commit them, and import again";
                done.reports.push(Report { page: id(page), note: None, message: message.into() });
                "uncommitted"
            }
            (Some((page, version_here, sheet)), _) => {
                let (old, here) = (sheet.get("joplin_seen").unwrap_or_default(), sheet.seen());
                let but_time = |s: &Sheet| {
                    let mut s = s.clone();
                    s.set("updated", "");
                    s.seen()
                };
                if now == old {
                    if here == old { "same" } else { "ours" }
                } else if here == old || but_time(sheet) == but_time(&theirs) {
                    let (folder, text) = (page.rsplit_once('/').map_or("", |(f, _)| f), theirs.write(&sheet.extra));
                    // Moved in Joplin, and not moved here.
                    if sheet.folder().as_deref() == Some(folder) && theirs.folder() != sheet.folder() {
                        put(page, Some(version_here.clone()), None, false);
                        put(&names.page(&theirs, id_of)?, None, Some(text), true);
                    } else {
                        put(page, Some(version_here.clone()), Some(text), true);
                    }
                    "changed"
                } else {
                    let path = names.beside(page, &now, id_of)?;
                    put(&path, None, Some(version.write(&[])), true);
                    // Ours now counts as made on top of this version, so it is reported once.
                    let mut ours = sheet.clone();
                    ours.set("joplin_seen", &now);
                    put(page, Some(version_here.clone()), Some(ours.write(&sheet.extra)), false);
                    let message = format!(
                        "changed here and in Joplin. Yours stays, and Joplin's version is {}/{path}. Take from it what you want, then delete it",
                        base.name
                    );
                    done.reports.push(Report { page: id(page), note: None, message });
                    "both"
                }
            }
        };
        *done.counts.entry(what).or_default() += 1;
    }

    let left = mine.iter().filter(|(note, _)| !normal.contains(&note[..]));
    let mut left: Vec<_> = left.map(|(_, (page, _, sheet))| (page, sheet.get("joplin_seen") == Some(&sheet.seen()))).collect();
    left.sort();
    done.counts.insert("gone", left.len());
    done.reports.extend(left.into_iter().map(|(page, same)| {
        let why =
            "its note is no longer in Joplin, or its notebook does not exist, or it is in the trash, a conflict or encrypted there. The page stays.";
        let what = if same { "Delete it if you do not want it" } else { "It was changed here, and what was changed may stand nowhere else" };
        Report { page: id(page), note: None, message: format!("{why} {what}") }
    }));
    // Without this git may change line ends, by the settings of whoever clones.
    let path = base.root.join(".gitattributes");
    let there = fs::read(&path).ok();
    if !there.as_ref().is_some_and(|t| String::from_utf8_lossy(t).lines().any(|l| l.trim() == ATTRIBUTES)) {
        let old = if there.is_some() { git::versions(top, &[base.in_repo(".gitattributes")])?.pop() } else { None };
        let mut text = there.unwrap_or_default();
        if text.last().is_some_and(|b| *b != b'\n') {
            text.push(b'\n');
        }
        text.extend(format!("{ATTRIBUTES}\n").bytes());
        done.changes.push(Change { path: base.in_repo(".gitattributes"), old, new: Some(text), saved: false, runs: false });
    }
    Ok(done)
}

const LOG: &str = "kb-import.log";

/// The name of a page is the title of a note, a hook may print its text, and somebody may paste a message somewhere. So a message that
/// comes from git or a hook, or that holds a part of one of these names, goes to a file, and only its kind is said. Without a list
/// each message with a path does.
fn discreet(f: Fail, dir: &Path, names: Option<&[String]>) -> Fail {
    // Only where a path has it, and not above the base, or a note with the title "merge" would hide what kb says about a merge.
    let said = f.message.replace(&*dir.parent().unwrap_or(dir).to_string_lossy(), "");
    let holds = |part: &str| {
        let starts = |s: &str| s.is_empty() || s.ends_with('/');
        let ends = |c: Option<char>| c.is_none_or(|c| !c.is_alphanumeric() && c != '-');
        said.match_indices(part).any(|(at, _)| starts(said[..at].trim_end_matches('.')) && ends(said[at + part.len()..].chars().next()))
    };
    let hook = f.message.starts_with("a hook said no");
    let parts = |n: &String| n.split('/').map(|p| p.trim_end_matches(".md")).any(|p| !p.is_empty() && p != ".gitattributes" && holds(p));
    if !hook && !f.message.starts_with("git ") && !names.map_or(f.message.contains('/'), |n| n.iter().any(parts)) {
        return f;
    }
    let landed = f.message.strip_prefix("the write landed as ").and_then(|m| m.split(',').next());
    let kind = match landed {
        Some(commit) => format!("the write landed as {commit}, but its files are not in place yet"),
        None if hook => "a hook said no to the import".into(),
        None if f.message.starts_with("git ") => "git could not do its part of the import".into(),
        None => "a page or a folder stands in the way of the import".into(),
    };
    // Of the words of git only this path is said. A file below .git is never named after a note.
    let lock = f.message.split_once("Unable to create '").and_then(|(_, m)| m.split_once("': File exists")).map(|(path, _)| path);
    let lock = lock.filter(|l| f.message.starts_with("git ") && l.ends_with(".lock") && Path::new(l).exists()).and_then(|l| l.rsplit_once("/.git/"));
    let stale = lock.map_or(String::new(), |(_, l)| {
        format!(" The file .git/{l} is in the way. If no git is running, a killed one left it, and you may delete it.")
    });
    let system = f.message.rsplit(": ").next().filter(|m| m.contains("(os error")).map(|m| format!(": {m}")).unwrap_or_default();
    let log = dir.join(LOG);
    let more = match fs::write(&log, format!("{}\n", f.message)) {
        Ok(()) => format!("All of the message is in {}, since it may hold the title of a note", log.display()),
        Err(_) => "The rest is left out, since it may hold the title of a note".into(),
    };
    let next = if landed.is_some() { " The next import finishes it." } else { "" };
    Fail { message: format!("{kind}{system}.{next}{stale} {more}"), ..f }
}

pub fn import(a: &Args) -> Res<i32> {
    let world = World::new()?;
    let place = world.base(&a.words[1])?;
    let dir = git::repo(&place.root)?.map(|r| r.dir).unwrap_or_default();
    world.heal(&place).map_err(|f| discreet(f, &dir, None))?;
    let base = world.load(&place)?;
    let repo = ours(&base)?;
    if base.rules.log.is_some() || base.rules.index.is_some() {
        return Err(refused(format!("{} has a log or an index, and notes from Joplin go into a base without them", base.name)));
    }
    if !a.has("--allow-remote") && !git::must(&repo.top, &["remote"])?.is_empty() {
        let why = "has a remote, so private notes could be pushed from there. Say --allow-remote if that is what you want";
        return Err(refused(format!("the repository {} {why}", repo.top.display())));
    }
    let profile = profile(&a.words[0])?;
    let mut done = Done::default();
    let mut names = vec![];
    let landed = land(repo, &base.root, |head| {
        // Read again for each try, because the pages may have changed with the branch.
        done = compare(&world.load(&place)?, head, &profile, a.has("--with-exported"))?;
        let changes = std::mem::take(&mut done.changes);
        names = changes.iter().map(|c| c.path.clone()).collect();
        let notes = done.wrote.len();
        let message = format!("docs: import {notes} note{} from Joplin", if notes == 1 { "" } else { "s" });
        Ok(Plan { name: format!("{} {PRIVATE}", base.name), message, changes, edits: vec![] })
    });
    names.extend(base.pages.iter().cloned());
    let landed = landed.map_err(|f| discreet(f, &dir, Some(&names)))?;

    // On disk and in the commit, against the row it came from.
    let at = landed.commit.clone().unwrap_or_default();
    let stored = done.wrote.iter().map(|(p, ..)| format!("{at}:{}", base.in_repo(p))).collect::<Vec<_>>();
    let stored = git::blobs(&repo.top, &stored, None).map_err(|f| discreet(f, &dir, None))?;
    fs::remove_file(dir.join(LOG)).ok();
    let mut wrong_pages = 0;
    for ((path, i, notebook), blob) in done.wrote.iter().zip(stored) {
        let equals = |raw: &[u8]| profile.notes[*i].equals(notebook, raw);
        if !blob.is_some_and(|b| equals(&b.1)) || !fs::read(base.root.join(path)).is_ok_and(|raw| equals(&raw)) {
            wrong_pages += 1;
            let message = "differs from its note in Joplin. Do not rely on it".into();
            done.reports.push(Report { page: Some(format!("{}/{path}", base.name)), note: None, message });
        }
    }
    let counts = &mut done.counts;
    counts.extend([("notes", profile.notes.len()), ("attachments", profile.attachments), ("tags", profile.tags)]);
    counts.insert("compared", done.wrote.len() - wrong_pages);
    counts.insert("empty_notebooks", empty_notebooks(&profile));
    out::import(&base.name, &landed, counts, &done.reports, a.json);
    if wrong_pages > 0 {
        return Err(wrong(format!("{wrong_pages} of the {} pages that were written differ from their notes", done.wrote.len())));
    }
    Ok(0)
}

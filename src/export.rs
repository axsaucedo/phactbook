//! The way back to Joplin: a new folder of files that its own import takes. Spike 03 has the format, and what that import does to it.
use crate::{
    Args, Res,
    base::{Base, World, expand},
    joplin::{Report, Sheet, hex, time},
    out,
    pages::{Link, options, slug},
    refused, wrong,
};
use pulldown_cmark::{Event, LinkType, Parser, Tag};
use regex::Regex;
use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs,
    ops::Range,
    path::PathBuf,
    sync::LazyLock,
    time::{SystemTime, UNIX_EPOCH},
};

static JOPLIN_LINK: LazyLock<Regex> = LazyLock::new(|| Regex::new(":/([0-9a-f]{32})").expect("a fixed pattern"));

static HTML_LINK: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r#"(?i)\b(?:href|src)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))"#).expect("a fixed pattern"));

/// How many links in HTML are relative, which Joplin does not follow.
fn relative(html: &str) -> usize {
    let targets = HTML_LINK.captures_iter(html).filter_map(|c| c.iter().skip(1).flatten().next().map(|m| m.as_str().trim()));
    // What has a colon before any slash has a scheme, or is a note of Joplin.
    let away = |t: &str| t.is_empty() || t.starts_with('#') || t.starts_with("//") || t.split_once(':').is_some_and(|(s, _)| !s.contains('/'));
    targets.filter(|t| !away(t)).count()
}

/// An id of our own for a page. It is not its joplin_id, because the import also replaces an id that a text holds as plain text.
fn id(what: &str) -> String {
    hex(format!("kb {what}").as_bytes(), 32)
}

/// Writes what Joplin's import undoes, in a title too, where its own export forgets it.
fn escape(text: &str) -> String {
    text.replace("\\n", "\\\\n").replace("\\r", "\\\\r").replace('\n', "\\n").replace('\r', "\\r")
}

fn item(title: &str, body: &str, props: &[(&str, String)]) -> String {
    let props: Vec<String> = props.iter().map(|(k, v)| format!("{k}: {}", escape(v))).collect();
    let body = if body.is_empty() { String::new() } else { format!("{body}\n\n") };
    format!("{}\n\n{body}{}", escape(title), props.join("\n"))
}

/// Where the target stands in the text of a link or of a definition, behind the last such mark that fits.
fn target(text: &str, mark: &str, target: &str) -> Option<Range<usize>> {
    text.rmatch_indices(mark).find_map(|(at, _)| {
        let rest = &text[at + mark.len()..];
        let start = at + mark.len() + (rest.len() - rest.trim_start().len());
        let rest = &text[start..];
        let (start, raw) = match rest.strip_prefix('<') {
            Some(inner) => (start + 1, inner.split('>').next()?),
            None => {
                let raw = rest.split(char::is_whitespace).next()?;
                (start, if raw.len() == rest.len() && mark == "](" { raw.strip_suffix(')')? } else { raw })
            }
        };
        (raw == target || raw.replace('\\', "") == target).then(|| start..start + raw.len())
    })
}

/// The text with its links led to the exported notes, the links that lead out of the export, whether it has wikilinks, and how many
/// links in HTML are relative.
fn relink(base: &Base, page: &str, text: &str, html: bool, ids: &HashMap<String, String>) -> (String, Vec<String>, bool, usize) {
    let (mut found, mut outside, mut wiki, mut loose) = (vec![], vec![], false, 0);
    let parser = Parser::new_ext(text, options(base.links() == crate::base::Links::Wiki));
    let in_html = |range: Range<usize>| {
        let hits = JOPLIN_LINK.find_iter(&text[range.clone()]);
        hits.map(|m| (range.start + m.start()..range.start + m.end(), m.as_str().to_string())).collect::<Vec<_>>()
    };
    if html {
        found = in_html(0..text.len());
        loose = relative(text);
    } else {
        for (_, def) in parser.reference_definitions().iter() {
            let range = target(&text[def.span.clone()], "]:", &def.dest).map(|r| def.span.start + r.start..def.span.start + r.end);
            found.extend(range.map(|r| (r, def.dest.to_string())));
        }
        for (event, range) in parser.into_offset_iter() {
            match event {
                Event::Start(Tag::Link { link_type, dest_url, .. } | Tag::Image { link_type, dest_url, .. }) => match link_type {
                    LinkType::Inline => match target(&text[range.clone()], "](", &dest_url) {
                        Some(r) => found.push((range.start + r.start..range.start + r.end, dest_url.to_string())),
                        None => outside.push(dest_url.to_string()),
                    },
                    LinkType::WikiLink { .. } => wiki = true,
                    _ => {}
                },
                Event::Html(_) | Event::InlineHtml(_) => {
                    loose += relative(&text[range.clone()]);
                    found.extend(in_html(range));
                }
                _ => {}
            }
        }
    }
    found.sort_by_key(|(r, _)| r.start);
    let (mut out, mut at) = (String::new(), 0);
    for (range, dest) in found {
        let away = dest.split_once(':').is_some_and(|(s, _)| s.starts_with(|c: char| c.is_ascii_alphabetic()));
        if away || dest.starts_with(['#']) || dest.starts_with("//") || dest.is_empty() {
            continue;
        }
        let to = base.page_of(&base.resolve(page, &Link::to(&dest)));
        let Some(to) = to.and_then(|to| ids.get(&to)) else {
            outside.push(dest);
            continue;
        };
        out.push_str(&text[at..range.start]);
        out.push_str(&format!(":/{to}{}", dest.find('#').map_or("", |i| &dest[i..])));
        at = range.end;
    }
    out.push_str(&text[at..]);
    (out, outside, wiki, loose)
}

/// The folder of a page without archive/, which is no notebook.
fn below(page: &str) -> &str {
    let folder = page.rsplit_once('/').map_or("", |(f, _)| f);
    if folder == "archive" { "" } else { folder.strip_prefix("archive/").unwrap_or(folder) }
}

/// The notebooks of the front matter, if the page still lies in their folder.
fn notebooks(page: &str, sheet: &Sheet) -> Option<Vec<String>> {
    let path = |names: &Vec<String>| names.iter().map(|n| slug(n)).collect::<Vec<_>>().join("/");
    sheet.notebook().filter(|names| path(names) == below(page) || page.rsplit_once('/').is_some_and(|(f, _)| f == path(names)))
}

/// The new folder, as a full path. Its text goes between quotes into the lines that Joplin reads.
fn target_folder(word: &str, base: &Base) -> Res<PathBuf> {
    let path = std::path::absolute(expand(word)).map_err(|e| wrong(format!("{word}: {e}")))?;
    let (Some(parent), Some(name)) = (path.parent(), path.file_name()) else { return Err(wrong(format!("{word} cannot be a new folder"))) };
    let parent = parent.canonicalize().map_err(|e| wrong(format!("{}: {e}", parent.display())))?;
    let path = parent.join(name);
    if path.to_string_lossy().contains(['"', '\\', '\n', '\r']) {
        return Err(refused(
            "the path of the folder has a double quote mark, a backslash or a line break, which Joplin would read as something else",
        ));
    }
    if path.starts_with(&base.root) {
        return Err(refused(format!("{} lies in the base itself", path.display())));
    }
    if fs::symlink_metadata(&path).is_ok() {
        return Err(refused(format!("{} is there already, and an export goes into a new folder", path.display())));
    }
    Ok(path)
}

pub fn export(a: &Args) -> Res<i32> {
    let world = World::new()?;
    let base = world.load(&world.base(&a.words[0])?)?;
    let folder = target_folder(&a.words[1], &base)?;
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis() as i64;
    let clock = time(now);
    let root = format!("From kb {} {}", &clock[..10], clock[11..19].replace(':', ""));
    let (mut reports, mut counts) = (vec![], BTreeMap::from([("notes", 0), ("notebooks", 0), ("unchanged", 0), ("versions", 0)]));
    let mut report = |page: &str, message: String| reports.push(Report { page: Some(format!("{}/{page}", base.name)), note: None, message });

    let mut chosen = vec![];
    // The notebooks of the imported pages in a folder, or None when they do not agree on one.
    let mut beside: HashMap<String, Option<Vec<String>>> = HashMap::new();
    for page in base.read_all() {
        let sheet = Sheet::read(&page.raw);
        let theirs = sheet.as_ref().filter(|s| !s.own());
        if let Some(names) = theirs.and_then(|s| notebooks(&page.path, s)) {
            let known = beside.entry(below(&page.path).into()).or_insert(Some(names.clone()));
            known.take_if(|k| *k != names);
        }
        if theirs.is_some_and(|s| s.get("joplin_id").is_none()) {
            *counts.entry("versions").or_default() += 1;
        } else if a.has("--changed") && theirs.is_some_and(|s| s.get("joplin_seen") == Some(&s.seen())) {
            *counts.entry("unchanged").or_default() += 1;
        } else if page.unread.is_some() || std::str::from_utf8(&page.raw).is_err() {
            report(&page.path, "is not UTF-8 text, so it is left out".into());
        } else {
            chosen.push((page, sheet));
        }
    }
    let ids: HashMap<String, String> = chosen.iter().map(|(p, _)| (p.path.clone(), id(&p.path))).collect();

    let (mut files, mut books): (Vec<(String, String)>, HashSet<Vec<String>>) = (vec![], HashSet::new());
    let (mut wikis, mut others, mut keys, mut lines, mut html) = (0, 0, HashSet::new(), vec![], vec![]);
    for (page, sheet) in &chosen {
        let raw = String::from_utf8_lossy(&page.raw);
        let body = sheet.as_ref().map_or(raw.clone(), |s| String::from_utf8_lossy(&s.body));
        let theirs = sheet.as_ref().filter(|s| !s.own());
        // The exact title may have line breaks. The other one is what kb pages shows.
        let title = theirs.and_then(|s| s.exact("title")).unwrap_or(page.title.clone());
        // Our own title is always that one, so nothing of it is lost.
        let unread: Vec<&str> = sheet.iter().flat_map(|s| s.unread()).filter(|k| *k != "title" || theirs.is_some()).collect();
        if !unread.is_empty() {
            let title = if unread[0] == "title" { ". The title is the one that 'kb pages' shows" } else { "" };
            report(&page.path, format!("has keys that kb cannot read, and the note goes without them: {}{title}", unread.join(", ")));
        }
        let get = |name: &str| sheet.as_ref().and_then(|s| s.get(name)).unwrap_or_default();
        let (body, outside, wiki, loose) = relink(&base, &page.path, &body, get("markup") == "2", &ids);
        wikis += wiki as usize;
        html.extend((loose > 0).then_some((loose, &page.path)));
        if !outside.is_empty() {
            report(&page.path, format!("links to what is not in this export, and that link will lead nowhere: {}", outside.join(", ")));
        }
        if title.contains("\\\n") || title.contains("\\\r") {
            report(&page.path, "has a backslash before a line break in its title, which Joplin's import changes".into());
        }
        // A line that begins with a space or a dash belongs to the one above it.
        let (mut found, mut bare, mut keyed) = (vec![], 0, false);
        for line in sheet.iter().flat_map(|s| &s.extra).filter(|l| !l.trim().is_empty() && !l.starts_with('#')) {
            let more = line.starts_with([' ', '-']);
            let key = line.split_once(':').filter(|_| !more);
            keyed = key.is_some() || more && keyed;
            found.extend(key.map(|(key, _)| key.to_string()));
            bare += !keyed as usize;
        }
        others += !found.is_empty() as usize;
        keys.extend(found);
        lines.extend((bare > 0).then_some((bare, &page.path)));

        let mut path = vec![root.clone()];
        let folder = below(&page.path);
        let named = sheet.as_ref().and_then(|s| notebooks(&page.path, s));
        // One that only cannot be read must not make a second notebook beside that of its neighbours.
        let unnamed = theirs.is_none_or(|s| s.notebook().is_none());
        // A page at the top lies in the new notebook itself.
        let near = beside.get(folder).filter(|_| unnamed && page.path.contains('/'));
        let named = named.or_else(|| near.cloned().flatten());
        path.extend(named.unwrap_or_else(|| folder.split('/').filter(|f| !f.is_empty()).map(String::from).collect()));
        for n in 1..=path.len() {
            books.insert(path[..n].to_vec());
        }
        let when = |name: &str| sheet.as_ref().and_then(|s| s.time(name));
        let (created, updated) = (when("created").unwrap_or(now), when("updated").unwrap_or(now));
        let mut props = vec![("id", ids[&page.path].clone()), ("parent_id", id(&format!("notebook {path:?}")))];
        props.extend([("created_time", time(created)), ("updated_time", time(updated))]);
        if sheet.is_some() {
            props.extend((get("todo") == "true").then(|| ("is_todo", "1".to_string())));
            props.extend([("todo_due", when("due")), ("todo_completed", when("done"))].into_iter().filter_map(|(k, v)| Some((k, v?.to_string()))));
            let texts =
                [("author", "author"), ("source_url", "source")].map(|(k, name)| (k, sheet.as_ref().map(|s| s.text(name)).unwrap_or_default()));
            props.extend(texts.into_iter().filter(|(_, v)| !v.is_empty()));
            props.extend(get("markup").parse::<u8>().ok().map(|m| ("markup_language", m.to_string())));
        }
        props.extend([("source_application", "kb".into()), ("type_", "1".into())]);
        files.push((format!("{}.md", ids[&page.path]), item(&title, &body, &props)));
    }
    if wikis > 0 {
        let message = format!("{wikis} pages have wikilinks. Joplin has no such links, so they stay as text");
        reports.push(Report { page: None, note: None, message });
    }
    if others > 0 {
        let mut keys: Vec<String> = keys.into_iter().collect();
        keys.sort();
        let message =
            format!("{others} pages have lines in their front matter that Joplin has no place for, and these are left out: {}", keys.join(", "));
        reports.push(Report { page: None, note: None, message });
    }
    let files_left = base.others()?;
    let sum = |found: &[(usize, &String)]| found.iter().map(|(n, _)| n).sum::<usize>();
    counts.extend([("front_lines", sum(&lines)), ("html_links", sum(&html)), ("files", files_left.len())]);
    let left = [
        (sum(&lines), "line", "in the front matter without a key that kb can read, left out", lines.iter().map(|l| l.1).collect()),
        (sum(&html), "relative link", "in HTML, which will lead nowhere in Joplin", html.iter().map(|l| l.1).collect()),
        (files_left.len(), "file", "beside the pages, left out", files_left.iter().collect::<Vec<_>>()),
    ];
    for (n, one, what, at) in left.into_iter().filter(|l| l.0 > 0) {
        let at: Vec<String> = at.iter().take(3).map(|f| format!("{}/{f}", base.name)).collect();
        reports.push(Report { page: None, note: None, message: format!("{} {what}. The first: {}", out::many(n, one), at.join(", ")) });
    }
    for path in &books {
        let id_of = |path: &[String]| if path.is_empty() { String::new() } else { id(&format!("notebook {path:?}")) };
        let props = [("id", id_of(path)), ("parent_id", id_of(&path[..path.len() - 1])), ("updated_time", clock.clone()), ("type_", "2".into())];
        files.push((format!("{}.md", id_of(path)), item(&path[path.len() - 1], "", &props)));
    }
    counts.extend([("notes", chosen.len()), ("notebooks", books.len())]);
    if chosen.is_empty() {
        out::export(None, &root, &counts, &reports, a.json);
        return Ok(0);
    }
    // Written last, so a folder that is not whole has nothing that a person could start. Joplin skips what does not end in .md. The
    // command after the import gives it time: a client that ends right behind an import can lose the last notes.
    let line = format!("import --format raw \"{}\"", folder.display());
    files.push(("into-empty.txt".into(), format!("{line}\nstatus\n")));
    files.push(("into-used.txt".into(), format!("mkbook \"{root}\"\n{line} \"{root}\"\nstatus\n")));
    let write = || files.iter().try_for_each(|(name, text)| fs::write(folder.join(name), text));
    fs::create_dir(&folder).map_err(|e| wrong(format!("{}: {e}", folder.display())))?;
    if let Err(e) = write() {
        fs::remove_dir_all(&folder).ok();
        return Err(wrong(format!("{}: {e}", folder.display())));
    }
    out::export(Some(&folder), &root, &counts, &reports, a.json);
    Ok(0)
}

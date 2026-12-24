//! Throwaway for spike 04. Usage: mdlinks BASE markdown|wikilink|noext
//! Prints {pages, links, blocks} as JSON. The rules for resolving are the ones in 04-links.md.
use pulldown_cmark::{Event, LinkType, Options, Parser, Tag, TagEnd};
use serde_json::{json, Value};
use std::{collections::BTreeSet, fs, path::Path};

fn walk(dir: &Path, rel: &str, files: &mut BTreeSet<String>, dirs: &mut BTreeSet<String>) {
    for e in fs::read_dir(dir).unwrap().flatten() {
        let name = format!("{rel}{}", e.file_name().to_string_lossy());
        if e.path().is_dir() {
            walk(&e.path(), &format!("{name}/"), files, dirs);
            dirs.insert(name);
        } else {
            files.insert(name);
        }
    }
}

/// A percent sign that is not followed by two hex digits stays as it is.
fn decode(s: &str) -> String {
    let (b, mut out, mut i) = (s.as_bytes(), vec![], 0);
    while i < b.len() {
        let hex = |k: usize| b.get(k).and_then(|c| (*c as char).to_digit(16));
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

struct Base { root: String, style: String, files: BTreeSet<String>, dirs: BTreeSet<String> }

impl Base {
    /// (verdict, the file or folder it leads to)
    fn path(&self, page: &str, dest: &str, image: bool) -> (&'static str, String) {
        let scheme = dest.split_once(':').is_some_and(|(s, _)| {
            s.starts_with(|c: char| c.is_ascii_alphabetic()) && s.chars().all(|c| c.is_ascii_alphanumeric() || "+.-".contains(c))
        });
        if scheme || dest.starts_with("//") { return ("external", String::new()); }
        let p = decode(dest.split(['#', '?']).next().unwrap());
        if p.is_empty() { return ("ok", page.into()); }
        let mut at: Vec<&str> = if p.starts_with('/') { vec![] } else { page.split('/').collect() };
        at.pop();
        let mut up = 0;
        for part in p.split('/') {
            match part {
                "" | "." => {}
                ".." => if at.pop().is_none() { up += 1 },
                x => at.push(x),
            }
        }
        let (to, folder) = (at.join("/"), p.ends_with('/'));
        if up > 0 {
            let full = format!("{}/{}{to}", self.root, "../".repeat(up));
            return (if Path::new(&full).exists() { "ok" } else { "broken" }, "outside".into());
        }
        if !folder && self.files.contains(&to) { return ("ok", to); }
        let page = format!("{to}.md");
        if self.style == "noext" && !folder && !image && self.files.contains(&page) { return ("ok", page); }
        if to.is_empty() || self.dirs.contains(&to) { return ("ok", to + "/"); }
        ("broken", to)
    }

    /// The page whose path ends with the target, at a folder boundary, whatever the case. The shortest path wins.
    fn wiki(&self, page: &str, dest: &str) -> (&'static str, String) {
        let t = dest.split(['|', '#']).next().unwrap().trim_end_matches('\\').trim().to_lowercase();
        if t.is_empty() { return ("ok", page.into()); }
        let find = |t: String| {
            let mut hits: Vec<_> = self.files.iter().filter(|f| {
                let f = f.to_lowercase();
                f == t || f.ends_with(&format!("/{t}"))
            }).collect();
            hits.sort_by_key(|f| (f.matches('/').count(), f.len()));
            hits.first().map(|f| f.to_string())
        };
        match find(format!("{t}.md")).or_else(|| find(t.clone())) {
            Some(f) => ("ok", f),
            None => ("broken", t),
        }
    }
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let mut b = Base { root: a[1].clone(), style: a[2].clone(), files: BTreeSet::new(), dirs: BTreeSet::new() };
    walk(Path::new(&a[1]), "", &mut b.files, &mut b.dirs);
    let mut opts = Options::ENABLE_TABLES | Options::ENABLE_FOOTNOTES | Options::ENABLE_YAML_STYLE_METADATA_BLOCKS;
    if b.style == "wikilink" { opts |= Options::ENABLE_WIKILINKS; }
    // hidden files can be linked to, but are not pages: zk leaves its .zk/templates out too
    let pages: Vec<&String> = b.files.iter().filter(|f| f.to_lowercase().ends_with(".md") && !f.split('/').any(|x| x.starts_with('.'))).collect();
    let (mut links, mut blocks): (Vec<Value>, Vec<Value>) = (vec![], vec![]);
    for page in &pages {
        let raw = fs::read(format!("{}/{page}", b.root)).unwrap();
        let text = String::from_utf8_lossy(&raw);
        let line = |at: usize| text[..at].matches('\n').count() + 1;
        // stack holds places in "blocks"; a paragraph inside a list item belongs to the item
        let (mut stack, mut opened): (Vec<usize>, Vec<bool>) = (vec![], vec![]);
        let (mut strong, mut quiet, mut heading, mut section) = (None::<String>, 0, false, 0);
        for (e, r) in Parser::new_ext(&text, opts).into_offset_iter() {
            let kind = match &e {
                Event::Start(Tag::Item) => "item",
                Event::Start(Tag::TableRow) => "row",
                Event::Start(Tag::Paragraph) if stack.last().is_some_and(|i| blocks[*i]["kind"] == "item") => { opened.push(false); "" }
                Event::Start(Tag::Paragraph) => { opened.push(true); "paragraph" }
                _ => "",
            };
            if !kind.is_empty() {
                blocks.push(json!({"page": page, "line": line(r.start), "kind": kind, "section": section, "parent": stack.last(), "text": "", "bold": [], "code": []}));
                stack.push(blocks.len() - 1);
            }
            match e {
                Event::Start(Tag::Link { link_type, dest_url, .. }) => {
                    let (v, to) = match link_type {
                        LinkType::WikiLink { .. } => b.wiki(page, &dest_url),
                        _ => b.path(page, &dest_url, false),
                    };
                    if matches!(link_type, LinkType::Autolink | LinkType::Email) { quiet += 1 }
                    links.push(json!({"page": page, "line": line(r.start), "dest": &*dest_url, "wiki": matches!(link_type, LinkType::WikiLink{..}), "image": false, "verdict": v, "to": to}));
                }
                Event::End(TagEnd::Link) => quiet = 0,
                Event::Start(Tag::Image { link_type, dest_url, .. }) => {
                    let wiki = matches!(link_type, LinkType::WikiLink { .. });
                    let (v, to) = if wiki { b.wiki(page, &dest_url) } else { b.path(page, &dest_url, true) };
                    links.push(json!({"page": page, "line": line(r.start), "dest": &*dest_url, "wiki": wiki, "image": true, "verdict": v, "to": to}));
                }
                Event::Start(Tag::Heading { .. }) => { heading = true; section += 1; }
                Event::End(TagEnd::Heading(_)) => heading = false,
                Event::Start(Tag::Strong) => strong = Some(String::new()),
                Event::End(TagEnd::Strong) => if let (Some(s), Some(i)) = (strong.take(), stack.last()) { blocks[*i]["bold"].as_array_mut().unwrap().push(json!(s)) },
                Event::Text(t) if !heading && quiet == 0 => {
                    if let Some(s) = &mut strong { s.push_str(&t) }
                    if let Some(i) = stack.last() { let s = blocks[*i]["text"].as_str().unwrap().to_string() + &t; blocks[*i]["text"] = json!(s) }
                }
                Event::Code(t) => if let Some(i) = stack.last() { blocks[*i]["code"].as_array_mut().unwrap().push(json!(&*t)) },
                Event::SoftBreak | Event::HardBreak | Event::Start(Tag::TableCell) => if let Some(i) = stack.last() { let s = blocks[*i]["text"].as_str().unwrap().to_string() + if matches!(e, Event::Start(_)) { "| " } else { " " }; blocks[*i]["text"] = json!(s) },
                Event::End(TagEnd::Item | TagEnd::TableRow) => { stack.pop(); }
                Event::End(TagEnd::Paragraph) => if opened.pop().unwrap() { stack.pop(); },
                _ => {}
            }
        }
    }
    println!("{}", json!({"pages": pages, "links": links, "blocks": blocks}));
}

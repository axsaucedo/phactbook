//! The search: every word somewhere on the page, in any letter case, as spike 05 defines it. No options and no index.
use crate::{
    Args, Res,
    base::Links,
    look::Tone,
    out, over,
    pages::{Page, Row, text},
    wrong,
};
use regex::bytes::{Regex, RegexBuilder};
use serde::Serialize;
use std::{borrow::Cow, collections::BTreeMap, fs};

#[derive(Serialize)]
pub struct Found {
    #[serde(flatten)]
    pub row: Row,
    pub matches: Vec<Match>,
    /// Whether the file name alone holds every word. Such pages come first.
    #[serde(skip)]
    named: bool,
}

#[derive(Serialize)]
pub struct Match {
    pub line: usize,
    pub text: String,
}

pub fn word(w: &str) -> Res<Regex> {
    if w.is_empty() || w.contains(['\n', '\r']) {
        return Err(wrong("a word may not be empty or hold a line break"));
    }
    RegexBuilder::new(&regex::escape(w)).case_insensitive(true).build().map_err(|e| wrong(e.to_string()))
}

pub fn find(a: &Args) -> Res<i32> {
    let words = a.words.iter().map(|w| word(w)).collect::<Res<Vec<Regex>>>()?;
    let base: Vec<String> = a.get("--base").map(String::from).into_iter().collect();
    let (mut found, mut unread) = (vec![], false);
    let code = over(&base, |b| {
        for path in &b.pages {
            match fs::read(b.root.join(path)) {
                Ok(raw) => {
                    if let Some((matches, named)) = on_page(path, &raw, &words) {
                        found.push(Found { row: Page::parse(path, raw, b.links() == Links::Wiki).row(&b), matches, named });
                    }
                }
                Err(e) => {
                    out::say(Tone::Error, &format!("{}/{path}: {e}", b.name));
                    unread = true;
                }
            }
        }
        Ok(())
    })?;
    found.sort_by_key(|f| !f.named);
    out::found(&found, a);
    Ok(if unread { 2 } else { code.max(found.is_empty() as i32) })
}

/// The first line for each word, and whether the file name holds them all, or None when a word is neither in the text nor in the file name.
pub fn on_page(path: &str, raw: &[u8], words: &[Regex]) -> Option<(Vec<Match>, bool)> {
    let name = path.rsplit('/').next()?.strip_suffix(".md")?;
    // The bytes are searched as they are, so that a page in another encoding still gives its plain words.
    let bytes =
        if raw.starts_with(&[0xff, 0xfe]) || raw.starts_with(&[0xfe, 0xff]) { Cow::Owned(text(raw).into_bytes()) } else { Cow::Borrowed(raw) };
    let (mut lines, mut named) = (BTreeMap::new(), true);
    for word in words {
        let in_name = word.is_match(name.as_bytes());
        named &= in_name;
        match word.find(&bytes) {
            Some(hit) => {
                let start = bytes[..hit.start()].iter().rposition(|b| *b == b'\n').map_or(0, |i| i + 1);
                let end = bytes[start..].iter().position(|b| *b == b'\n').map_or(bytes.len(), |i| start + i);
                let number = 1 + bytes[..start].iter().filter(|b| **b == b'\n').count();
                let line = String::from_utf8_lossy(&bytes[start..end]);
                lines.insert(number, line.trim_start_matches('\u{feff}').trim_end_matches('\r').to_string());
            }
            None if in_name => {}
            None => return None,
        }
    }
    Some((lines.into_iter().map(|(line, text)| Match { line, text }).collect(), named))
}

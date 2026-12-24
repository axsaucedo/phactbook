// Throwaway program for spike 05: the search rule, as small as it can be.
// find BASE [naive] < queries    one query per line, words split by tabs, prints the pages of each on one line
use regex::bytes::RegexBuilder;
use std::{fs, io, path::Path, process::Command, time::Instant};

fn pages(base: &Path) -> Vec<String> {
    let out = Command::new("git")
        .arg("-C").arg(base)
        .args(["ls-files", "-z", "-co", "--exclude-standard"])
        .output().unwrap().stdout;
    let mut v: Vec<String> = String::from_utf8(out).unwrap().split('\0')
        .filter(|p| p.ends_with(".md") && !p.split('/').any(|x| x.starts_with('.')))
        // git lists deleted files and symbolic links too, and neither is a page
        .filter(|p| fs::symlink_metadata(base.join(p)).is_ok_and(|m| m.is_file()))
        .map(String::from).collect();
    v.sort();
    v.dedup();
    v
}

fn text(raw: Vec<u8>) -> Vec<u8> {
    let wide = |f: fn([u8; 2]) -> u16| {
        let units: Vec<u16> = raw[2..].chunks_exact(2).map(|b| f([b[0], b[1]])).collect();
        String::from_utf16_lossy(&units).into_bytes()
    };
    if raw.starts_with(&[0xff, 0xfe]) { wide(u16::from_le_bytes) }
    else if raw.starts_with(&[0xfe, 0xff]) { wide(u16::from_be_bytes) }
    else { raw }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let base = Path::new(&args[1]);
    let naive = args.len() > 2;
    let t = Instant::now();
    let names = pages(base);
    let listed = t.elapsed();
    let t = Instant::now();
    let files: Vec<(String, Vec<u8>)> = names.into_iter()
        .map(|n| { let raw = fs::read(base.join(&n)).unwrap(); (n, if naive { raw } else { text(raw) }) })
        .collect();
    let read = t.elapsed();
    let t = Instant::now();
    let mut count = 0;
    for line in io::stdin().lines() {
        let line = line.unwrap();
        count += 1;
        let words: Vec<&str> = line.split('\t').collect();
        let hit: Vec<&str> = if naive {
            // what one writes without thinking: skip what is not UTF-8, lower both sides
            files.iter().filter(|(_, b)| std::str::from_utf8(b).is_ok_and(|s| {
                let s = s.to_lowercase();
                words.iter().all(|w| s.contains(&w.to_lowercase()))
            })).map(|(n, _)| n.as_str()).collect()
        } else {
            let res: Vec<_> = words.iter()
                .map(|w| RegexBuilder::new(&regex::escape(w)).case_insensitive(true).build().unwrap())
                .collect();
            files.iter().filter(|(n, b)| {
                let name = n.rsplit('/').next().unwrap().strip_suffix(".md").unwrap();
                res.iter().all(|r| r.is_match(b) || r.is_match(name.as_bytes()))
            }).map(|(n, _)| n.as_str()).collect()
        };
        println!("{}", hit.join("\t"));
    }
    let bytes: usize = files.iter().map(|f| f.1.len()).sum();
    eprintln!("{} pages, {} bytes, list {:?}, read {:?}, {} searches {:?}", files.len(), bytes, listed, read, count, t.elapsed());
}

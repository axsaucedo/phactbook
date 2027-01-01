//! kb: knowledge bases of Markdown pages, for a person and for agents.
mod add;
mod base;
mod browse;
mod change;
mod check;
mod export;
mod find;
mod git;
mod joplin;
mod log;
mod look;
mod out;
mod pages;
mod render;
mod write;

use base::{Config, World};
use look::Tone;
use std::collections::HashMap;
use toml_edit::{Item, Table};

/// Why a command stops, with its exit code: 2 for a wrong call or an error, 3 for a refusal that changed nothing.
#[derive(Debug)]
pub struct Fail {
    pub code: i32,
    pub message: String,
}
pub type Res<T> = Result<T, Fail>;

pub fn wrong(message: impl Into<String>) -> Fail {
    Fail { code: 2, message: message.into() }
}

pub fn refused(message: impl Into<String>) -> Fail {
    Fail { code: 3, message: message.into() }
}

pub struct Command {
    pub name: &'static str,
    pub args: &'static str,
    /// The fewest and the most words it takes.
    pub words: (usize, usize),
    pub help: &'static str,
    /// Name, placeholder of the value or nothing, help.
    pub options: &'static [(&'static str, &'static str, &'static str)],
    /// The fields of its JSON, for the skill.
    pub json: &'static str,
    run: fn(&Args) -> Res<i32>,
}

impl Command {
    pub fn call(&self) -> String {
        format!("kb {} {}", self.name, self.args).trim_end().into()
    }
}

pub const CODES: &str =
    "Exit codes: 0 done, 1 a finding that is an error or a search without a result, 2 a wrong call or an error, 3 refused and nothing changed.";

/// What every command that writes gives.
const WRITES: &str = "`page`, `commit` (or null), `branch`, `folder`, `repaired` (the page of a killed write, or null)";

/// Every command with its help. The help and the skill are printed from here.
#[rustfmt::skip]
pub const COMMANDS: &[Command] = &[
    Command { name: "add", args: "PATH", words: (1, 1), run: add::add,
        help: "register a folder, or propose rules for one that has no kb.toml",
        options: &[
            ("--accept", "", "take the proposed rules and keep them in the config"),
            ("--own", "", "with --accept: commit them as kb.toml in the folder"),
            ("--name", "NAME", "the name of the base, else that of its folder"),
            ("--notes", "", "make it the base that 'kb note' writes to"),
        ],
        json: "`name`, `path`, `rules`, `counts` (what is behind them), `accepted`" },
    Command { name: "remove", args: "NAME", words: (1, 1), run: remove,
        help: "forget a base, and leave its folder alone",
        options: &[],
        json: "`name`, `path`" },
    Command { name: "bases", args: "", words: (0, 0), run: bases,
        help: "list the registered bases",
        options: &[],
        json: "a list of `name`, `path`, `own` (whether kb may write there), `notes`, `rules`" },
    Command { name: "pages", args: "[BASE]", words: (0, 1), run: list_pages,
        help: "list the pages of a base, or of all, with their titles",
        options: &[
            ("--all", "", "also the pages in archive/"),
        ],
        json: "a list of `page` (the id that every command takes), `base`, `path`, `title`, `archived`" },
    Command { name: "show", args: "PAGE", words: (1, 1), run: show,
        help: "a page with its version, its links and its backlinks",
        options: &[],
        json: "`page`, `base`, `path`, `title`, `archived`, `text`, `version`, `links` (`target` as written, `page` or null, `line`), `backlinks` (`page`, `line`)" },
    Command { name: "check", args: "[BASE...]", words: (0, usize::MAX), run: run_check,
        help: "what breaks the rules of a base, or of all",
        options: &[],
        json: "a list of `base`, `file`, `line`, `rule`, `severity` (error or note), `message`" },
    Command { name: "find", args: "WORD...", words: (1, usize::MAX), run: find::find,
        help: "the pages that hold every word, in any letter case. A quoted phrase is one word",
        options: &[
            ("--base", "BASE", "search one base and not all, also -b"),
        ],
        json: "a list of `page`, `base`, `path`, `title`, `archived`, `matches` (`line`, `text`: the first line for each word)" },
    Command { name: "open", args: "[PAGE]", words: (0, 1), run: open,
        help: "the browser, for a person",
        options: &[],
        json: "none" },
    Command { name: "write", args: "PAGE", words: (1, 1), run: change::write,
        help: "add or change a page in one commit, with its text from standard input",
        options: &[
            ("--read", "VERSION", "the version you read"),
            ("--new", "", "the page is not there yet"),
            ("--index", "LINE", "its line in the index"),
            ("--log", "LINE", "the line for the log"),
        ],
        json: WRITES },
    Command { name: "history", args: "PAGE", words: (1, 1), run: change::history,
        help: "the commits that changed a page, newest first",
        options: &[],
        json: "a list of `commit`, `date`, `author`, `subject`" },
    Command { name: "diff", args: "PAGE [COMMIT]", words: (1, 2), run: change::diff,
        help: "the uncommitted change of a page, else its last commit or the one named",
        options: &[],
        json: "`page`, `commit` (or null when it is not committed), `diff`" },
    Command { name: "undo", args: "PAGE [COMMIT]", words: (1, 2), run: change::undo,
        help: "take back what a commit, by default the last one, did to a page and its index line",
        options: &[],
        json: WRITES },
    Command { name: "note", args: "TEXT...", words: (1, usize::MAX), run: change::note,
        help: "one thought, one page in the base for notes",
        options: &[],
        json: "as `kb write`" },
    Command { name: "edit", args: "PAGE", words: (1, 1), run: change::edit,
        help: "open a page in $VISUAL or $EDITOR, and commit what was saved",
        options: &[
            ("--log", "LINE", "the line for the log, needed where there is one"),
        ],
        json: "as `kb write`" },
    Command { name: "import", args: "PROFILE BASE", words: (2, 2), run: joplin::import,
        help: "take notes from a Joplin profile, a folder with database.sqlite. Repeatable",
        options: &[
            ("--allow-remote", "", "also into a repository with a remote"),
            ("--with-exported", "", "also notes that kb exported"),
        ],
        json: "`commit` (or null), `counts`, `reports` (`page` or null, `message`, `note`)" },
    Command { name: "export", args: "BASE FOLDER", words: (2, 2), run: export::export,
        help: "write a new folder that Joplin can import",
        options: &[
            ("--changed", "", "only pages new or changed since the import"),
        ],
        json: "`folder` (or null), `counts`, `reports`" },
    Command { name: "skill", args: "", words: (0, 0), run: skill,
        help: "the skill that teaches agents this",
        options: &[],
        json: "one text" },
    Command { name: "help", args: "[COMMAND]", words: (0, 1), run: help,
        help: "this list, or one command",
        options: &[],
        json: "one text" },
];

pub struct Args {
    pub words: Vec<String>,
    options: HashMap<&'static str, String>,
    pub json: bool,
}

impl Args {
    pub fn has(&self, name: &str) -> bool {
        self.options.contains_key(name)
    }
    pub fn get(&self, name: &str) -> Option<&str> {
        self.options.get(name).map(String::as_str)
    }
}

fn command(name: &str) -> Res<&'static Command> {
    COMMANDS.iter().find(|c| c.name == name).ok_or_else(|| wrong(format!("there is no command {name}. 'kb help' lists them")))
}

fn run() -> Res<i32> {
    let mut args = Args { words: vec![], options: HashMap::new(), json: false };
    let (mut chosen, mut wants_help, mut ended) = (None, false, false);
    let mut given = std::env::args_os().skip(1).map(|a| a.into_string().map_err(|a| wrong(format!("{} is not UTF-8", a.display()))));
    while let Some(arg) = given.next() {
        let arg = arg?;
        if ended || !arg.starts_with('-') || arg == "-" {
            match chosen {
                None => chosen = Some(command(&arg)?),
                Some(_) => args.words.push(arg),
            }
            continue;
        }
        let (name, value) = arg.split_once('=').map_or((&arg[..], None), |(n, v)| (n, Some(v.to_string())));
        match name {
            "--" if value.is_none() => ended = true,
            "--json" | "-j" if value.is_none() => args.json = true,
            "--help" | "-h" if value.is_none() => wants_help = true,
            _ => {
                let long = if name == "-b" { "--base" } else { name };
                let known = chosen.and_then(|c| c.options.iter().find(|o| o.0 == long));
                let (key, placeholder, _) = known.ok_or_else(|| wrong(format!("unknown option {name}")))?;
                let value = match (placeholder.is_empty(), value) {
                    (true, None) => String::new(),
                    (true, Some(_)) => return Err(wrong(format!("{name} takes no value"))),
                    (false, Some(v)) => v,
                    (false, None) => match given.next().transpose()? {
                        Some(v) if !v.starts_with("--") => v,
                        _ => return Err(wrong(format!("{name} needs a value: {name} {placeholder}"))),
                    },
                };
                args.options.insert(key, value);
            }
        }
    }
    match chosen {
        Some(c) if wants_help => out::help(Some(c), args.json),
        None if wants_help => out::help(None, args.json),
        None if args.json => return Err(wrong("name a command. 'kb help' lists them")),
        None if browse::terminals() => return browse::open(None),
        // An agent must not hang in a full-screen program.
        None => {
            out::help(None, false);
            return Ok(2);
        }
        Some(c) if args.words.len() < c.words.0 || args.words.len() > c.words.1 => {
            return Err(wrong(format!("the call is: {}", c.call())));
        }
        Some(c) => return (c.run)(&args),
    }
    Ok(0)
}

fn main() {
    let code = run().unwrap_or_else(|f| {
        out::say(Tone::Error, &f.message);
        f.code
    });
    std::process::exit(code);
}

fn open(a: &Args) -> Res<i32> {
    if a.json {
        return Err(wrong("the browser prints no JSON. 'kb show PAGE --json' does"));
    }
    browse::open(a.words.first().map(String::as_str))
}

fn help(a: &Args) -> Res<i32> {
    out::help(a.words.first().map(|w| command(w)).transpose()?, a.json);
    Ok(0)
}

fn skill(a: &Args) -> Res<i32> {
    let mut text = include_str!("skill.md").to_string();
    for c in COMMANDS {
        text.push_str(&format!("\n### {}\n\n{}.\n", c.call(), c.help));
        for (name, value, what) in c.options {
            text.push_str(&format!("- `{}`: {what}\n", format!("{name} {value}").trim_end()));
        }
        text.push_str(&format!("- JSON: {}\n", c.json));
    }
    out::text(&text.replace("CODES", CODES), a.json);
    Ok(0)
}

fn bases(a: &Args) -> Res<i32> {
    let mut rows = vec![];
    let world = World::new()?;
    for (p, e) in world.all().iter().zip(&world.config.bases) {
        let rules = base::rules(&p.root, e.rules.as_ref()).map_err(|f| out::say(Tone::Error, &format!("{}: {}", e.name, f.message))).ok();
        let (rules, own) = rules.map_or((None, false), |(r, own)| (Some(r), own));
        rows.push(out::BaseRow { path: p.root.to_string_lossy().into(), name: e.name.clone(), own, notes: e.notes, rules });
    }
    out::bases(&rows, a.json);
    Ok(0)
}

fn remove(a: &Args) -> Res<i32> {
    let word = &a.words[0];
    let mut gone = None;
    Config::change(|config, doc| {
        let folder = std::path::absolute(base::expand(word)).unwrap_or_default();
        let folder = folder.canonicalize().unwrap_or(folder);
        let bases = &config.bases;
        let at = bases.iter().position(|e| e.name == *word).or_else(|| bases.iter().position(|e| e.dir() == folder));
        let at = at.ok_or_else(|| wrong(format!("{word} is not a registered base")))?;
        gone = Some(config.bases.remove(at));
        let Some(tables) = doc.get_mut("base").and_then(Item::as_array_of_tables_mut) else { return Ok(()) };
        // The comment right above it goes with it. What a blank line parts from it stays.
        let above = tables.get(at).map(|t| base::above(t.decor())).unwrap_or_default();
        tables.remove(at);
        match tables.get_mut(at).map(Table::decor_mut) {
            Some(next) => next.set_prefix(base::kept(&above, &base::above(next))),
            None => {
                let end = base::kept(&above, doc.trailing().as_str().unwrap_or_default());
                doc.set_trailing(if end.trim().is_empty() { "" } else { &end });
            }
        }
        Ok(())
    })?;
    if let Some(e) = gone {
        out::removed(&e.name, &e.path, a.json);
    }
    Ok(0)
}

/// Runs a command over several bases. One that cannot be read is named and the others still count, but the exit code is 2.
pub fn over(bases: &[String], mut each: impl FnMut(base::Base) -> Res<()>) -> Res<i32> {
    let world = World::new()?;
    let places = world.chosen(bases)?;
    if places.is_empty() {
        out::say(Tone::Note, out::NO_BASE);
    }
    let mut failed: Vec<Fail> = places.iter().filter_map(|p| world.load(p).and_then(&mut each).err()).collect();
    // With nothing read at all there is no answer, and standard output stays empty.
    let last = if failed.len() == places.len() { failed.pop() } else { None };
    failed.iter().for_each(|f| out::say(Tone::Error, &f.message));
    last.map_or(Ok(if failed.is_empty() { 0 } else { 2 }), |f| Err(Fail { code: 2, ..f }))
}

fn list_pages(a: &Args) -> Res<i32> {
    let mut rows = vec![];
    let code = over(&a.words, |b| {
        rows.extend(b.read_all().iter().map(|p| p.row(&b)));
        Ok(())
    })?;
    out::pages(&rows, a.json, a.has("--all"));
    Ok(code)
}

fn show(a: &Args) -> Res<i32> {
    let (base, path) = World::new()?.page(&a.words[0])?;
    out::show(&pages::show(&base, &path)?, a.json);
    Ok(0)
}

fn run_check(a: &Args) -> Res<i32> {
    let mut done = vec![];
    let code = over(&a.words, |b| {
        done.push((b.name.clone(), b.pages.len(), check::check(&b)?));
        Ok(())
    })?;
    out::findings(&done, a.json);
    let error = done.iter().any(|(_, _, f)| f.iter().any(|f| f.severity == "error"));
    Ok(if code == 0 && error { 1 } else { code })
}

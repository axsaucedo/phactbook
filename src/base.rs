//! What a base is: its rules, the config that lists the bases, and which base a name or a folder means.
use crate::{Fail, Res, git, git::Repo, pages, refused, write, wrong};
use serde::{Deserialize, Serialize};
use std::{
    cell::{OnceCell, RefCell},
    collections::HashMap,
    fs::{self, File},
    io::{self, Read},
    path::{Component, Path, PathBuf},
    sync::Arc,
};
use toml_edit::{Decor, DocumentMut};

#[derive(Clone, Copy, Default, PartialEq, Serialize, Deserialize)]
pub enum Links {
    #[default]
    #[serde(rename = "markdown")]
    Markdown,
    #[serde(rename = "no-extension")]
    NoExtension,
    #[serde(rename = "wiki")]
    Wiki,
}

#[derive(Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Complete {
    Listed,
    Reached,
}

/// What kb.toml may hold. An unknown key is an error, so that a typo cannot switch a check off.
#[derive(Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rules {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub links: Option<Links>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub index: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub complete: Option<Complete>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub log: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub log_since: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub grades: Option<Vec<String>>,
}

#[derive(Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Entry {
    pub name: String,
    pub path: String,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub notes: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub rules: Option<Rules>,
}

impl Entry {
    pub fn dir(&self) -> PathBuf {
        let path = expand(&self.path);
        path.canonicalize().unwrap_or(path)
    }
}

#[derive(Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    #[serde(default, rename = "base", skip_serializing_if = "Vec::is_empty")]
    pub bases: Vec<Entry>,
}

/// Reads TOML, or None when there is no such file. Every error names the file.
fn read_toml<T: serde::de::DeserializeOwned>(path: &Path) -> Res<Option<T>> {
    let fail = |e: String| wrong(format!("{}: {}", path.display(), e.trim()));
    const MOST: u64 = 1 << 20;
    // With an end, since kb.toml comes with a clone and can be a link to a file that has none.
    match File::open(path).and_then(|f| io::read_to_string(f.take(MOST + 1))) {
        Ok(text) if text.len() as u64 > MOST => Err(fail("larger than one megabyte".into())),
        Ok(text) => match toml::from_str(&text) {
            Ok(value) => Ok(Some(value)),
            Err(e) => {
                let line = e.span().map_or(1, |s| 1 + text[..s.start].matches('\n').count());
                Err(fail(format!("line {line}: {}", e.message())))
            }
        },
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(fail(e.to_string())),
    }
}

impl Config {
    pub fn path() -> Res<PathBuf> {
        let named = std::env::var_os("KB_CONFIG").filter(|v| !v.is_empty());
        let path = named.map_or_else(|| expand("~/.config/kb/config.toml"), PathBuf::from);
        std::path::absolute(&path).map_err(|e| wrong(format!("{}: {e}", path.display())))
    }

    pub fn load() -> Res<Config> {
        let path = Config::path()?;
        let config: Config = read_toml(&path)?.unwrap_or_default();
        for (i, e) in config.bases.iter().enumerate() {
            good_name(&e.name).map_err(|f| wrong(format!("{}: {}", path.display(), f.message)))?;
            if config.bases[..i].iter().any(|o| o.name == e.name) {
                return Err(wrong(format!("{}: two bases have the name {}", path.display(), e.name)));
            }
        }
        Ok(config)
    }

    /// Reads the config again under a lock, so that two agents who register at once both succeed. `edit` makes its change twice,
    /// in the config and in the text, whose comments and order are the owner's.
    pub fn change(edit: impl FnOnce(&mut Config, &mut DocumentMut) -> Res<()>) -> Res<()> {
        let path = Config::path()?;
        let path = path.canonicalize().unwrap_or(path); // a link to a dotfiles folder stays a link
        let folder = path.parent().unwrap_or(Path::new("/"));
        let fail = |e: io::Error| wrong(format!("{}: {e}", path.display()));
        fs::create_dir_all(folder).map_err(fail)?;
        let lock = fs::File::open(folder).map_err(fail)?;
        lock.lock().map_err(fail)?;
        if let Some(text) = Config::changed(edit)? {
            let new = path.with_extension(format!("new-{}", std::process::id()));
            fs::write(&new, text).and_then(|()| fs::rename(&new, &path)).map_err(fail)?;
        }
        Ok(())
    }

    /// The text of the config after a change, and None if it stays the same. It writes nothing.
    pub fn changed(edit: impl FnOnce(&mut Config, &mut DocumentMut) -> Res<()>) -> Res<Option<String>> {
        let path = Config::path()?;
        let before = Config::load()?;
        let mut after = before.clone();
        let old = fs::read_to_string(&path).unwrap_or_default();
        let mut doc = old.replace("\r\n", "\n").parse().map_err(|e| wrong(format!("{}: {e}", path.display())))?; // toml_edit writes only \n
        edit(&mut after, &mut doc)?;
        if after == before {
            return Ok(None);
        }
        let text = doc.to_string();
        if !toml::from_str::<Config>(&text).is_ok_and(|c| c == after) {
            return Err(wrong(format!(
                "{} is written in a way that kb cannot change. The config was not changed, so do it there by hand",
                path.display()
            )));
        }
        let text = text.trim_start();
        Ok(Some(if old.contains("\r\n") { text.replace('\n', "\r\n") } else { text.into() }))
    }

    /// Puts a base at the end.
    pub fn push(&mut self, doc: &mut DocumentMut, entry: Entry) {
        let added = toml::to_string(&Config { bases: vec![entry.clone()] }).unwrap_or_default();
        *doc = format!("{doc}\n{added}").parse().unwrap_or_default(); // an empty one is refused by `change`
        self.bases.push(entry);
    }
}

/// The blanks and comments before a table.
pub fn above(decor: &Decor) -> String {
    decor.prefix().and_then(|p| p.as_str()).unwrap_or_default().into()
}

/// What stays of the blanks and comments above a table that goes, put before those of the next one: all down to the last blank line.
pub fn kept(gone: &str, next: &str) -> String {
    let (mut end, mut at) = (0, 0);
    for line in gone.split_inclusive('\n') {
        at += line.len();
        if line.trim().is_empty() {
            end = at;
        }
    }
    let first = next.split_inclusive('\n').next().unwrap_or_default();
    let twice = end > 0 && !first.is_empty() && first.trim().is_empty();
    format!("{}{}", &gone[..end], if twice { &next[first.len()..] } else { next })
}

pub fn good_name(name: &str) -> Res<()> {
    if name.is_empty() || name == "." || name == ".." || name.contains('/') || name.chars().any(char::is_control) {
        return Err(wrong(format!("'{name}' cannot be the name of a base, choose another with --name")));
    }
    Ok(())
}

pub fn expand(path: &str) -> PathBuf {
    match (path.strip_prefix('~'), std::env::var_os("HOME")) {
        (Some(rest), Some(home)) if rest.is_empty() || rest.starts_with('/') => PathBuf::from(home).join(rest.trim_start_matches('/')),
        _ => path.into(),
    }
}

pub fn folder(path: &str) -> Res<PathBuf> {
    match expand(path).canonicalize() {
        Ok(p) if p.is_dir() => Ok(p),
        Ok(_) => Err(wrong(format!("{path} is not a folder"))),
        Err(e) => Err(wrong(format!("{path}: {e}"))),
    }
}

pub fn folder_name(path: &Path) -> String {
    path.file_name().unwrap_or_default().to_string_lossy().into_owned()
}

/// The rules of a folder, and whether they stand in its own kb.toml.
pub fn rules(root: &Path, stored: Option<&Rules>) -> Res<(Rules, bool)> {
    if !root.is_dir() {
        return Err(wrong(format!("the folder {} is gone", root.display())));
    }
    let (rules, own) = match (read_toml(&root.join("kb.toml"))?, stored) {
        (Some(rules), _) => (rules, true),
        (None, Some(rules)) => (rules.clone(), false),
        // The rules stood there when it was registered. Going on without them would check nothing and say so nowhere.
        (None, None) => return Err(wrong(format!("{}/kb.toml is gone, and with it the rules of this base", root.display()))),
    };
    Ok((rules, own))
}

pub struct Base {
    pub name: String,
    pub root: PathBuf,
    pub rules: Rules,
    pub own: bool,
    pub repo: Option<Repo>,
    /// Paths inside the base, sorted.
    pub pages: Vec<String>,
    pub folders: RefCell<HashMap<PathBuf, Arc<HashMap<String, bool>>>>,
    pub files: OnceCell<Vec<(String, String)>>,
    pub joplin: OnceCell<HashMap<String, String>>,
    /// A page that is not on disk and is treated as if it were.
    pub imagined: Option<String>,
    /// As in its place: the checkout that does not have it.
    pub lacks: Option<PathBuf>,
}

impl Base {
    pub fn load(name: &str, root: &Path, stored: Option<&Rules>) -> Res<Base> {
        let (rules, own) = rules(root, stored)?;
        let (pages, repo) = pages::list(root)?;
        let (name, root) = (name.to_string(), root.to_path_buf());
        let (folders, files, joplin) = Default::default();
        let base = Base { name, root, rules, own, repo, pages, folders, files, joplin, imagined: None, lacks: None };
        base.validate()?;
        Ok(base)
    }

    pub fn links(&self) -> Links {
        self.rules.links.unwrap_or_default()
    }

    /// The path as git knows it, from the top of the repository.
    pub fn in_repo(&self, path: &str) -> String {
        format!("{}{path}", self.repo.as_ref().map_or("", |r| &r.prefix))
    }

    fn validate(&self) -> Res<()> {
        let r = &self.rules;
        let source = if self.own { self.root.join("kb.toml") } else { Config::path()? };
        let fail = |what: String| Err(wrong(format!("{}: the rules of {}: {what}", source.display(), self.name)));
        if let Some(index) = &r.index
            && !self.is_page(index)
        {
            return fail(format!("the index {index} is not a page of this base"));
        }
        if let Some(log) = &r.log
            && self.kind(log) != Some(false)
            && !self.ever(log)?
        {
            return fail(format!("the log {log} is not a file of this base"));
        }
        if let Some(log) = r.log.as_ref().filter(|l| !pages::inside(&self.root, l)) {
            return fail(format!("the log {log} lies outside this base"));
        }
        if r.complete.is_some() && r.index.is_none() {
            return fail("complete needs an index".into());
        }
        if r.grades.as_ref().is_some_and(|g| g.is_empty() || g.iter().any(|w| w.trim_matches(['[', ']', ' ']).is_empty())) {
            return fail("grades needs words, and none may be empty".into());
        }
        if let Some(since) = &r.log_since {
            if r.log.is_none() {
                return fail("log_since needs a log".into());
            }
            // A shallow clone may lack the commit through no fault of the rules, and gets a note from the check.
            let commit = format!("{since}^{{commit}}");
            if let Some(repo) = self.repo.as_ref().filter(|r| !r.shallow)
                && (since.is_empty() || since.starts_with('-') || git::ask(&repo.top, &["rev-parse", "-q", "--verify", &commit])?.is_none())
            {
                return fail(format!("log_since: git knows no commit '{since}'"));
            }
        }
        Ok(())
    }

    /// Whether a commit of HEAD's history had this file. A log that was deleted is a finding and not a typo.
    pub fn ever(&self, path: &str) -> Res<bool> {
        let Some(repo) = &self.repo else { return Ok(false) };
        if !Path::new(path).components().all(|c| matches!(c, Component::Normal(_))) {
            return Ok(false);
        }
        let place = format!(":(top,literal){}", self.in_repo(path));
        // A folder has a history too, so ask for the file itself in the commit before it went away.
        let found = git::ask(&repo.top, &["log", "--full-history", "-m", "--diff-filter=AMD", "--raw", "--format=", "-z", "HEAD", "--", &place])?;
        Ok(found.is_some_and(|out| out.split('\0').any(|p| p == self.in_repo(path))))
    }
}

/// Where a base lies for this call.
#[derive(Clone)]
pub struct Place {
    pub name: String,
    pub root: PathBuf,
    /// Its place in the config, or None for a folder with a kb.toml that nobody registered.
    pub entry: Option<usize>,
    /// The checkout you stand in, when its branch does not have this base. The name then means the registered folder, to be read only.
    pub lacks: Option<PathBuf>,
}

pub struct World {
    pub config: Config,
    pub cwd: PathBuf,
    /// All registered bases, each as it lies for someone who stands here.
    places: Vec<Place>,
    pub here: Option<Place>,
}

impl World {
    pub fn new() -> Res<World> {
        let config = Config::load()?;
        let cwd = std::env::current_dir().and_then(|d| d.canonicalize());
        let cwd = cwd.map_err(|e| wrong(format!("the folder you stand in: {e}")))?;
        let (places, here) = places(&config, &cwd)?;
        let mut world = World { config, cwd, places, here: None };
        world.here = here.map(|h| world.apart(h, &[]));
        Ok(world)
    }

    /// Gives a base that nobody registered a name that no other has here, so that a name never means two pages.
    fn apart(&self, place: Place, others: &[Place]) -> Place {
        if place.entry.is_some() {
            return place;
        }
        if let Some(here) = self.here.iter().find(|h| h.root == place.root) {
            return here.clone();
        }
        let taken = |name: &str| self.places.iter().chain(&self.here).chain(others).any(|p| p.name == name);
        let own = folder_name(&place.root);
        let mut names = std::iter::once(own.clone()).chain((2..).map(|n| format!("{own}-{n}")));
        Place { name: names.find(|n| !taken(n)).unwrap_or(own), ..place }
    }

    pub fn load(&self, place: &Place) -> Res<Base> {
        let stored = place.entry.and_then(|i| self.config.bases[i].rules.as_ref());
        let base = Base::load(&place.name, &place.root, stored).map_err(|f| Fail { message: format!("{}: {}", place.name, f.message), ..f })?;
        let base = Base { lacks: place.lacks.clone(), ..base };
        base.repo.iter().for_each(write::notice);
        Ok(base)
    }

    /// The base that a page's name leads to, with the path in it. The page need not be there.
    fn aim(&self, word: &str) -> Option<(Place, String)> {
        if let Some((name, path)) = word.split_once('/')
            && let Some(place) = self.named(name)
        {
            return Some((place, path.into()));
        }
        let here = self.here.clone()?;
        let path = pages::fold(&self.cwd, word).strip_prefix(&here.root).ok()?.to_string_lossy().into_owned();
        Some((here, path))
    }

    /// Repairs what a killed write left in a base, but never in a checkout that you only read.
    pub fn heal(&self, place: &Place) -> Res<Option<String>> {
        if place.lacks.is_some() { Ok(None) } else { write::repair(&place.root) }
    }

    /// Repairs what a killed write left where this page may lie, and says which page it was.
    pub fn repair(&self, word: &str) -> Res<Option<String>> {
        let places = self.aim(word).map(|(place, _)| place).into_iter().chain(self.here.clone());
        places.map(|p| self.heal(&p)).find(|r| !matches!(r, Ok(None))).unwrap_or(Ok(None))
    }

    /// A page as page() finds it, and by its full name also one that is gone.
    pub fn known(&self, word: &str) -> Res<(Base, String)> {
        let failed = match self.page(word) {
            Err(f) => f,
            found => return found,
        };
        if let Some((place, path)) = self.aim(word) {
            let base = self.load(&place)?;
            for path in [format!("{path}.md"), path].into_iter().filter(|p| p.ends_with(".md")) {
                if base.ever(&path)? {
                    if !pages::inside(&base.root, &path) {
                        return Err(refused(format!("{}/{path} lies outside the base, behind a linked folder", base.name)));
                    }
                    return Ok((base, path));
                }
            }
        }
        Err(failed)
    }

    /// The place of a page that is not there yet.
    pub fn fresh(&self, word: &str) -> Res<(Base, String)> {
        let (place, mut path) = self.aim(word).ok_or_else(|| wrong(format!("{word} lies in no base. Name it BASE/PATH")))?;
        if !path.ends_with(".md") {
            path += ".md";
        }
        if path.split('/').any(|part| part.is_empty() || part.starts_with('.') || part.chars().any(char::is_control)) {
            return Err(wrong(format!("{word} cannot be the name of a page")));
        }
        let base = self.load(&place)?;
        let file = base.root.join(&path);
        let taken = |why: String| Err(refused(format!("{}/{path}: {why}", base.name)));
        let folder = file.ancestors().skip(1).find(|a| fs::symlink_metadata(a).is_ok()).unwrap_or(&base.root);
        // The disk may take two spellings for one folder, and git never does.
        if !folder.is_dir() || folder.canonicalize().ok().as_deref() != Some(folder) {
            return taken(format!("{} is no folder of this name", folder.display()));
        }
        let name = folder_name(&file);
        for other in fs::read_dir(file.parent().unwrap_or(folder)).into_iter().flatten().flatten() {
            let other = other.file_name().to_string_lossy().into_owned();
            if other.to_lowercase() == name.to_lowercase() {
                return taken(format!("{other} is there already. Read it, and write with --read VERSION"));
            }
        }
        if git::ask(&base.root, &["check-ignore", "-q", "--", &path])?.is_some() {
            return taken("git ignores it".into());
        }
        Ok((base, path))
    }

    /// All registered bases.
    pub fn all(&self) -> &[Place] {
        &self.places
    }

    /// The base with this name. A registered one wins over the folder you stand in.
    fn named(&self, name: &str) -> Option<Place> {
        self.places.iter().chain(&self.here).find(|p| p.name == name).cloned()
    }

    /// A base by its name, else by a folder in it.
    pub fn base(&self, word: &str) -> Res<Place> {
        if let Some(place) = self.named(word) {
            return Ok(place);
        }
        let unknown = || wrong(format!("{word} is no registered base and no folder of one. 'kb bases' lists them, 'kb add' registers a folder"));
        let place = places(&self.config, &folder(word).map_err(|_| unknown())?)?.1.ok_or_else(unknown)?;
        Ok(self.apart(place, &[]))
    }

    /// The bases that a command covers: those it names, or all registered ones.
    pub fn chosen(&self, words: &[String]) -> Res<Vec<Place>> {
        let mut out: Vec<Place> = vec![];
        if words.is_empty() {
            for place in &self.places {
                // Two worktrees may be registered by hand, and here both names mean one folder. It is listed under its own.
                match out.iter_mut().find(|p| p.root == place.root) {
                    Some(same) if registered(&self.config, place) => *same = place.clone(),
                    Some(_) => {}
                    None => out.push(place.clone()),
                }
            }
        }
        for word in words {
            let place = self.base(word)?;
            if !out.iter().any(|p| p.root == place.root) {
                out.push(self.apart(place, &out));
            }
        }
        Ok(out)
    }

    /// A page by BASE/PATH, or by a path in the base you stand in: from the folder you are in, else from the top of the base.
    pub fn page(&self, word: &str) -> Res<(Base, String)> {
        let find = |place: &Place, paths: &[String]| -> Res<Option<(Base, String)>> {
            let base = self.load(place)?;
            let page = paths.iter().flat_map(|p| [p.clone(), format!("{p}.md")]).find(|p| base.is_page(p));
            Ok(page.map(|page| (base, page)))
        };
        let mut tries = vec![];
        if let Some((name, path)) = word.split_once('/')
            && let Some(place) = self.named(name)
        {
            tries.push(find(&place, &[path.to_string()]));
        }
        if let Some(here) = &self.here {
            let near = pages::fold(&self.cwd, word);
            let near = near.strip_prefix(&here.root).map(|p| p.to_string_lossy().into_owned());
            tries.push(find(here, &near.into_iter().chain([word.to_string()]).collect::<Vec<_>>()));
        }
        let (mut found, mut failed): (Vec<(Base, String)>, Option<Fail>) = (vec![], None);
        for one in tries {
            match one {
                Ok(Some((base, page))) if !found.iter().any(|(b, p)| b.root == base.root && *p == page) => found.push((base, page)),
                Ok(_) => {}
                Err(f) => failed = Some(f),
            }
        }
        // The full id always works. Lists print it, and else there would be no way to name such a page.
        let full = |(b, p): &(Base, String)| format!("{}/{p}", b.name) == word;
        if found.iter().filter(|f| full(f)).count() == 1 {
            found.retain(full);
        }
        match found.len() {
            1 => Ok(found.remove(0)),
            0 => Err(failed.unwrap_or_else(|| wrong(format!("there is no page {word}")))),
            _ => {
                let all: Vec<String> = found.iter().map(|(b, p)| format!("{}/{p} in {}", b.name, b.root.display())).collect();
                Err(wrong(format!("{word} may be {}", all.join(", or "))))
            }
        }
    }
}

/// Whether a place is the very folder that was registered, and not that of another checkout.
fn registered(config: &Config, place: &Place) -> bool {
    place.entry.is_some_and(|i| config.bases[i].dir() == place.root)
}

/// What the name of each registered base means for someone in this folder, and the base that holds the folder.
/// That is the nearest kb.toml upwards, else a registered base.
fn places(config: &Config, dir: &Path) -> Res<(Vec<Place>, Option<Place>)> {
    let repo = git::repo(dir)?;
    let mut places = vec![];
    for (i, e) in config.bases.iter().enumerate() {
        let mut place = Place { name: e.name.clone(), root: e.dir(), entry: Some(i), lacks: None };
        // The registered folder may be gone from its own branch, and still be in this one.
        let near = place.root.ancestors().find(|a| a.is_dir()).unwrap_or(Path::new("/"));
        if let Some(here) = &repo
            && may_share(near, here)
            && let Some(other) = git::repo(near)?
            && other.common == here.common
            && other.top != here.top
        {
            let rest = place.root.strip_prefix(near).unwrap_or(Path::new(""));
            // Joining an empty path would put a slash at the end.
            let spot: PathBuf = here.top.join(other.prefix).join(rest).components().collect();
            if spot.is_dir() && (e.rules.is_some() || spot.join("kb.toml").exists()) {
                place.root = spot;
            } else {
                place.lacks = Some(here.top.clone());
            }
        }
        places.push(place);
    }
    let mut own = None;
    for a in dir.ancestors() {
        if a.join("kb.toml").is_file() {
            own = Some(a.to_path_buf());
            break;
        }
        if repo.as_ref().is_some_and(|r| r.top == a) {
            break;
        }
    }
    let holds = |p: &&Place| p.lacks.is_none() && own.as_ref().map_or(dir.starts_with(&p.root), |o| *o == p.root);
    let best = places.iter().filter(holds).max_by_key(|p| (p.root.components().count(), registered(config, p))).cloned();
    let here = best.or(own.map(|root| Place { name: folder_name(&root), root, entry: None, lacks: None }));
    Ok((places, here))
}

/// Spares a call of git for each base that plainly lies in another repository.
fn may_share(path: &Path, repo: &Repo) -> bool {
    let git = path.ancestors().map(|a| a.join(".git")).find(|g| g.exists());
    path.is_dir() && git.is_some_and(|g| !g.is_dir() || g.canonicalize().is_ok_and(|g| g == repo.common))
}

pub fn taken(name: &str, path: &str) -> Fail {
    refused(format!("the name {name} belongs to {path}. Choose another with --name"))
}

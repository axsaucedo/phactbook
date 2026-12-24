"""Write the pages of a base as files that Joplin's own import takes. The smallest code that shows it can be done. It never runs Joplin.

    warnings = write_raw(read_base("tmp/x/base"), "tmp/x/out", "From kb 2026-12-24")
"""
import hashlib, posixpath, re, sys, tarfile, time
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "02-profile-and-pages"))
from pages import parse, quoted, seen, time_out

NOTE, FOLDER = 1, 2


def new_id(text):
    """Joplin gives every item a new id anyway. Ours only has to be the same wherever this export names the page.
    It is not the page's joplin_id: the import also replaces an id that stands in the body as plain text, and ours cannot stand there."""
    return hashlib.sha256(("kb " + text).encode()).hexdigest()[:32]


def read_base(base):
    """Path -> page. A page of our own, which never was in Joplin, has its path as notebook and its file name as title."""
    pages = {}
    for f in sorted(Path(base).rglob("*.md")):
        path = f.relative_to(base).as_posix()
        p, _ = parse(f.read_bytes())
        if p is None:
            p = {"title": f.stem, "notebook": path.split("/")[:-1], "body": f.read_bytes().decode()}
        pages[path] = p
    return pages


def changed(p):
    """New here, or edited here since the import."""
    return "joplin_seen" not in p or seen(p) != p["joplin_seen"]


def escape(text):
    """What Joplin's import undoes, in a title too. Its own export forgets the title, which is why C:\\new breaks there and not here."""
    return re.sub(r"\\([nr])", r"\\\\\1", text).replace("\n", "\\n").replace("\r", "\\r")


def links(path, p, pages):
    """Links between exported pages, as Joplin writes them. Also returns the ids of what is linked and not in the export."""
    by_joplin_id = {q["joplin_id"]: new_id(o) for o, q in pages.items() if "joplin_id" in q}
    body = re.sub(r":/([0-9a-f]{32})", lambda m: ":/" + by_joplin_id.get(m[1], m[1]), p["body"])

    def relative(m):
        to = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(m[1])))
        return f"](:/{new_id(to)}{m[2] or ''})" if to in pages else m[0]
    body = re.sub(r"\]\(([^)#:\s]+\.md)(#[^)\s]*)?\)", relative, body)
    ours = {new_id(o) for o in pages}
    return body, [i for i in re.findall(r":/([0-9a-f]{32})", body) if i not in ours]


def item(title, body, **props):
    text = "\n".join(f"{k}: {escape(str(v))}" for k, v in props.items())
    return "\n\n".join([escape(title)] + ([body] if body else []) + [text]).encode()


def write_raw(pages, out, root=None):
    out, warnings = Path(out), []
    out.mkdir(parents=True)
    books, now = {}, time.time_ns() // 1000000

    def book(path):
        if path not in books:
            books[path] = i = new_id("notebook " + repr(path))
            (out / f"{i}.md").write_bytes(item(path[-1], "", id=i, parent_id=book(path[:-1]) if path[:-1] else "", updated_time=time_out(now), type_=FOLDER))
        return books[path]

    for path, p in pages.items():
        body, outside = links(path, p, pages)
        warnings += [f"{path}: links to {i}, which is not in the export" for i in outside]
        if re.search(r"\\[\n\r]", p["title"]):
            warnings.append(f"{path}: a backslash before a line break in the title does not survive")
        for k in ("author", "source"):
            if p.get(k, "") != p.get(k, "").strip():
                warnings.append(f"{path}: spaces at the ends of {k} are cut")
        props = {"id": new_id(path), "parent_id": book(((root,) if root else ()) + tuple(p["notebook"] or ["kb"]))}
        # updated_time is the one property the import cannot do without. The two times the user sees are filled in from these.
        for name, k in (("created_time", "created"), ("updated_time", "updated")):
            props[name] = time_out(p.get(k, now))
        if p.get("todo"):
            props["is_todo"] = 1
        for name, k in (("todo_due", "due"), ("todo_completed", "done"), ("author", "author"), ("source_url", "source"), ("markup_language", "markup")):
            if k in p:
                props[name] = p[k]
        (out / f"{props['id']}.md").write_bytes(item(p["title"], body, **props, source_application="kb", type_=NOTE))
    # Joplin skips files that do not end in .md. The status command says how many notes there are now, and gives the client time:
    # one that ends right after an import can lose the last notes.
    folder = f'import --format raw "{out.resolve()}"'
    (out / "into-empty.txt").write_text(f"{folder}\nstatus\n")
    if root:
        (out / "into-used.txt").write_text(f'mkbook "{root}"\n{folder} "{root}"\nstatus\n')
    return warnings


def write_jex(pages, out, root=None):
    """A JEX file is a tar of the raw folder."""
    folder = Path(str(out) + ".raw")
    warnings = write_raw(pages, folder, root)
    with tarfile.open(out, "w") as tar:
        for f in sorted(folder.iterdir()):
            tar.add(f, f.name)
    return warnings


def write_md(pages, out, with_id=False):
    """Markdown with Joplin's own front matter. Notebooks are folders, so their names lose what a file name cannot hold."""
    for n, (path, p) in enumerate(pages.items()):
        folder = Path(out, *(re.sub(r"[/\\:]", "_", t) for t in p["notebook"]))
        folder.mkdir(parents=True, exist_ok=True)
        head = [f"title: {quoted(p['title'])}"]
        head += [f"{k}: {quoted(p[k])}" for k in ("source", "author") if k in p]
        head += [f"{k}: {time_out(p[k])}" for k in ("updated", "created") if k in p]
        if p.get("todo"):
            head.append("completed?: " + ("yes" if p.get("done") else "no"))
        if "due" in p:
            head.append(f"due: {time_out(p['due'])}")
        if with_id and "joplin_id" in p:
            head.append(f"id: {p['joplin_id']}")
        (folder / f"{n}.{'html' if p.get('markup') == 2 else 'md'}").write_bytes(("\n".join(["---", *head, "---", "", ""]) + p["body"]).encode())
    return []

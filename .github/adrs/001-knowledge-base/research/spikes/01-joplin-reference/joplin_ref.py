"""Joplin's terminal client as a live reference, on throwaway profiles only.

Copy this file and no-keychain.js together. Standard library only.

    p = Profile("tmp/x/a")            # made new; refused outside a folder named tmp
    with p.server():
        book = p.api("POST", "/folders", {"title": "Book"})["id"]
        p.api("POST", "/notes", {"title": "t", "body": "b", "parent_id": book})
    p.export("raw", "tmp/x/raw")
    items = parse_raw("tmp/x/raw")    # {"note": {id: {field: value}}, "folder": {...}, ...}
    Profile("tmp/x/b").import_("raw", "tmp/x/raw")

Do not POST a body with an image on http, https, file or data: the client then fetches it.
"""
import contextlib, json, os, re, secrets, shutil, socket, sqlite3, subprocess, time, urllib.parse, urllib.request
from pathlib import Path

# Where Joplin's own instructions put the terminal client. JOPLIN_CLIENT names another place.
CLIENT = Path(os.environ.get("JOPLIN_CLIENT") or Path.home() / ".joplin-bin/bin/joplin")
PRELOAD = Path(__file__).resolve().with_name("no-keychain.js")
MARK = "made-by-joplin-ref"
DEFAULT_PORTS = range(41184, 41195), range(27583, 27594)  # a real client, and one with --env dev, look here
TYPES = {1: "note", 2: "folder", 4: "resource", 5: "tag", 6: "note_tag"}


class Refused(Exception):
    pass


def throwaway(path):
    """The resolved path, or Refused. Symlinks are followed first, so a link in tmp cannot lead out of it."""
    p = Path(path).resolve()
    if "tmp" not in p.parent.parts:
        raise Refused(f"{p} is not inside a folder named tmp")
    if any(part == ".config" or part.startswith(".joplin") or part.startswith("joplin-desktop") for part in p.parts):
        raise Refused(f"{p} looks like a real profile")
    if p.exists() and not (p / MARK).is_file():
        raise Refused(f"{p} exists and was not made by this module")
    return p


class Profile:
    def __init__(self, path, new=True):
        self.dir = throwaway(path)
        if new and self.dir.exists():
            shutil.rmtree(self.dir)
        (self.dir / "home").mkdir(parents=True, exist_ok=True)
        (self.dir / MARK).touch()
        self.data = self.dir / "profile"
        self.port = self.token = self.process = None

    def command(self, *args):
        return ["node", "-r", str(PRELOAD), str(CLIENT), "--update-geolocation-disabled", "--env", "dev",
                "--profile", str(self.data), *map(str, args)]

    def env(self):
        # Nothing of the caller's environment but PATH, so no variable can point at a real profile.
        return {"PATH": os.environ["PATH"], "HOME": str(self.dir / "home"), "TMPDIR": str(self.dir), "LANG": "en_US.UTF-8"}

    def run(self, *args, ok=True):
        throwaway(self.dir)
        p = subprocess.run(self.command(*args), env=self.env(), cwd=self.dir, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=300)
        said = (p.stdout + p.stderr).strip()
        if ok and p.returncode:
            raise RuntimeError(f"joplin {args[0]} exit {p.returncode}: {said[-800:]}")
        return said

    @contextlib.contextmanager
    def server(self):
        while True:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.port = s.getsockname()[1]
            if not any(self.port in ports for ports in DEFAULT_PORTS):
                break
        self.token = secrets.token_hex(16)
        self.run("config", "api.port", self.port)
        self.run("config", "api.token", self.token)
        throwaway(self.dir)
        self.process = subprocess.Popen(self.command("server", "start"), env=self.env(), cwd=self.dir,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(240):
                if self.process.poll() is not None:
                    raise RuntimeError("the server ended early")
                try:
                    # Only our own process knows the random token, so an answer proves it is this server.
                    self.api("GET", "/folders")
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                raise RuntimeError("the server did not start")
            yield self
        finally:
            self.process.terminate()
            try:
                self.process.wait(60)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def api(self, method, path, body=None, **query):
        url = f"http://127.0.0.1:{self.port}{path}?" + urllib.parse.urlencode({"token": self.token, **query})
        data = None if body is None else json.dumps(body).encode()
        return self._send(urllib.request.Request(url, data, method=method))

    def attach(self, name, content, **props):
        """Create a resource. The API takes it as a form with two parts."""
        cut = "cut" + secrets.token_hex(8)
        head = (f'--{cut}\r\nContent-Disposition: form-data; name="props"\r\n\r\n{json.dumps({"title": name, **props})}\r\n'
                f'--{cut}\r\nContent-Disposition: form-data; name="data"; filename="{name}"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n')
        url = f"http://127.0.0.1:{self.port}/resources?" + urllib.parse.urlencode({"token": self.token})
        return self._send(urllib.request.Request(url, head.encode() + content + f"\r\n--{cut}--\r\n".encode(),
                                                 {"Content-Type": f"multipart/form-data; boundary={cut}"}, method="POST"))

    def _send(self, request):
        with urllib.request.urlopen(request, timeout=120) as r:
            text = r.read().decode()
        try:
            return json.loads(text)
        except ValueError:
            return text

    def all(self, path, **query):
        items, page = [], 1
        while True:
            r = self.api("GET", path, page=page, limit=100, **query)
            items += r["items"]
            if not r["has_more"]:
                return items
            page += 1

    def export(self, form, target):
        return self.run("export", "--format", form, Path(target).resolve())

    def import_(self, form, source, *notebook):
        return self.run("import", "--format", form, Path(source).resolve(), *notebook)

    def rows(self, table):
        """What the database of this throwaway profile holds. Call it with the server stopped."""
        throwaway(self.dir)
        db = sqlite3.connect(self.data / "database.sqlite")
        db.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in db.execute(f"select * from {table}")]
        finally:
            db.close()


def unescape(value):
    return re.sub(r"\\\\([nr])|\\([nr])", lambda m: "\\" + m[1] if m[1] else {"n": "\n", "r": "\r"}[m[2]], value)


def parse_raw(folder):
    """Every item of a raw export by type and id. Values are text; a resource also gets its bytes as "content"."""
    items = {name: {} for name in TYPES.values()}
    for f in Path(folder).glob("*.md"):
        head, _, props = f.read_bytes().decode().rpartition("\n\n")
        item = {k: unescape(v) for k, _, v in (line.partition(": ") for line in props.split("\n"))}
        kind = TYPES[int(item["type_"])]
        if kind == "note":
            item["title"], _, item["body"] = head.partition("\n\n")
        elif kind != "note_tag":
            item["title"] = head
        if kind == "resource":
            found = list(Path(folder, "resources").glob(item["id"] + "*"))
            item["content"] = found[0].read_bytes() if found else None
        items[kind][item["id"]] = item
    return items

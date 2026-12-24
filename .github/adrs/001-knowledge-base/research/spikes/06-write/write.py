"""Spike 06: land a page, its index line and its log line as one commit, or not at all.

  write.py METHOD REPO write PAGE EXPECT BODYFILE INDEXLINE LOGLINE
  write.py METHOD REPO next              any later command: repair or report first
  write.py plumb REPO undo COMMIT LOGLINE

METHOD is plain, careful or plumb. EXPECT is the blob id of the page as it was read, or "new".
Exit 0: landed. Exit 3: refused, nothing changed. Only the git program and calls that Rust's std has too.
"""
import fcntl, json, os, signal, subprocess, sys, time

INDEX, LOG = "index.md", "log.md"


class Refused(Exception):
    pass


class Retry(Exception):
    pass


def say(text):
    print(text, flush=True)


def point(name):
    """A named place where the harness kills us, or holds us while it does something else."""
    if os.environ.get("KB_KILL") == name:
        os.kill(os.getpid(), signal.SIGKILL)
    if os.environ.get("KB_PAUSE") == name:
        flag = os.environ["KB_FLAG"]
        open(flag, "w").close()
        while os.path.exists(flag):
            time.sleep(0.02)


class Repo:
    def __init__(self, top):
        self.top = top
        self.lock = None
        self.dir = self.git("rev-parse", "--absolute-git-dir").decode().strip()
        self.kb = self.dir + "/kb"
        os.makedirs(self.kb, exist_ok=True)
        self.lock = open(self.kb + "/lock", "a+")
        end = time.time() + 60
        while True:
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() > end:
                    raise Refused("another write has been running for 60 s")
                time.sleep(0.05)

    def git(self, *args, index=None, ok=(0,)):
        env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE")}
        if index:
            env["GIT_INDEX_FILE"] = index
        # The lock is the child's stdin, so a git that outlives us still holds it.
        r = subprocess.run(["git", "-C", self.top, *args], env=env, stdin=self.lock or subprocess.DEVNULL, capture_output=True)
        if r.returncode not in ok:
            raise RuntimeError(f"git {args[0]}: {r.stderr.decode().strip()}")
        return r.stdout if r.returncode == 0 else None

    def path(self, name):
        return os.path.join(self.top, name)

    def head(self):
        return self.git("rev-parse", "HEAD").decode().strip()

    def in_commit(self, commit, name):
        out = self.git("rev-parse", "-q", "--verify", f"{commit}:{name}", ok=(0, 1, 128))
        return out.decode().strip() if out else None

    def staged(self, name, index=None):
        out = self.git("ls-files", "-s", "--", name, index=index).decode().splitlines()
        if len(out) > 1:
            raise Refused(f"{name} has an unresolved merge")
        return out[0].split()[1] if out else None

    def on_disk(self, name):
        if not os.path.lexists(self.path(name)):
            return None
        return self.git("hash-object", "--path", name, self.path(name)).decode().strip()

    def blob(self, oid):
        return self.git("cat-file", "blob", oid)

    def store(self, data):
        tmp = self.kb + "/blob"
        with open(tmp, "wb") as f:
            f.write(data)
        return self.git("hash-object", "-w", "--no-filters", tmp).decode().strip()

    def tmp(self, name):
        head, tail = os.path.split(self.path(name))
        return os.path.join(head, f".{tail}.kb-tmp")

    def replace(self, name, data, kill="", was=False):
        """Write beside the file and rename, so a reader never sees half a file. False if the file is no longer was."""
        tmp = self.tmp(name)
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(data)
        point(kill)
        if was is not False and was != (read(self.path(name)) if os.path.lexists(self.path(name)) else None):
            os.unlink(tmp)
            return False
        os.rename(tmp, self.path(name))
        return True

    def save(self, journal):
        with open(self.kb + "/journal.tmp", "w") as f:
            json.dump(journal, f)
        os.rename(self.kb + "/journal.tmp", self.kb + "/journal")

    def journal(self):
        try:
            return json.loads(read(self.kb + "/journal"))
        except FileNotFoundError:
            return None


def drop(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def read(path):
    with open(path, "rb") as f:
        return f.read()


# The two line edits. They run on three texts: HEAD's, the staged one and the one on disk.

def get_line(text, page):
    key = b"](" + page.encode() + b")"
    return next((l for l in text.splitlines() if key in l), None)


def set_line(text, page, line):
    if get_line(text, page) is None:
        return text if line is None else add_line(text, line)
    eol = b"\r\n" if b"\r\n" in text else b"\n"
    lines = text.splitlines(True)
    at = next(i for i, l in enumerate(lines) if b"](" + page.encode() + b")" in l)
    lines[at] = b"" if line is None else line + eol
    return b"".join(lines)


def add_line(text, line):
    eol = b"\r\n" if b"\r\n" in text else b"\n"
    if text and not text.endswith(b"\n"):
        text += eol
    return text + line + eol


# Method plumb: build the commit beside everything, move the branch only if it still is where we read it.

def plumb(repo, ch):
    for _ in range(8):
        try:
            return plumb_once(repo, ch)
        except Retry as e:
            say(f"again: {e}")
    raise Refused("the branch kept moving")


def plumb_once(repo, ch):
    page, expect, body, line, log = ch["page"], ch["expect"], ch["body"], ch["line"], ch["log"]
    for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
        if os.path.exists(f"{repo.dir}/{name}"):
            raise Refused(f"git is in the middle of something ({name})")
    old = repo.head()
    if repo.in_commit(old, page) != expect:
        raise Refused(f"{page} changed since it was read")
    index = repo.blob(repo.in_commit(old, INDEX))
    was = get_line(index, page)
    if "was" in ch and was != ch["was"]:
        raise Refused(f"the index line of {page} changed since")
    check_page_free(repo, page, expect)
    if None in (repo.staged(INDEX), repo.staged(LOG)) or not all(os.path.isfile(repo.path(n)) for n in (INDEX, LOG)):
        raise Refused("the index or the log is deleted, but not committed")
    for text in (repo.blob(repo.staged(INDEX)), read(repo.path(INDEX))):
        if get_line(text, page) != was:
            raise Refused(f"the index line of {page} has uncommitted changes")

    new_page = None if body is None else repo.store(body)
    mine = repo.kb + "/commit-index"
    repo.git("read-tree", old, index=mine)
    put(repo, page, new_page, line, log, mine)
    tree = repo.git("write-tree", index=mine)
    message = repo.kb + "/message"
    with open(message, "w") as f:
        f.write(ch["message"] + "\n")
    point("before the hooks")
    try:
        repo.git("hook", "run", "--ignore-missing", "pre-commit", index=mine)
        repo.git("hook", "run", "--ignore-missing", "commit-msg", "--", message, index=mine)
    except RuntimeError as e:
        raise Refused(f"a hook said no: {e}")
    if repo.git("write-tree", index=mine) != tree:
        raise Refused("a hook changed the commit")
    commit = repo.git("commit-tree", tree.decode().strip(), "-p", old, "-F", message).decode().strip()
    point("commit built")

    # The next staging area: theirs, with our three changes in it.
    before = read(repo.dir + "/index")
    ours = repo.kb + "/index"
    with open(ours, "wb") as f:
        f.write(before)
    put(repo, page, new_page, line, log, ours)
    point("staging prepared")
    repo.save({"old": old, "new": commit, "page": page, "was": was and was.decode(), "line": line and line.decode(), "log": log.decode()})
    point("journal written")
    # git's own lock on the staging area. A hard link appears whole or fails, and its inode says it is ours.
    end = time.time() + 5
    while True:
        try:
            os.link(ours, repo.dir + "/index.lock")
            break
        except FileExistsError:
            if time.time() > end:
                abandon(repo)
                raise Refused(f"{repo.dir}/index.lock exists: another git is running, or died")
            time.sleep(0.05)
    point("staging locked")
    try:
        if read(repo.dir + "/index") != before:
            raise Retry("the staging area changed")
        check_page_free(repo, page, expect)
        point("before the branch moves")
        try:
            repo.git("update-ref", "-m", "kb: " + ch["message"].splitlines()[0], "HEAD", commit, old)
        except RuntimeError as e:
            if repo.head() != old:
                raise Retry("the branch moved")
            raise Refused(str(e))
    except (Retry, Refused):
        abandon(repo)
        raise
    point("branch moved")
    finish(repo, repo.journal())
    return commit


def check_page_free(repo, page, expect):
    if repo.staged(page) != expect or repo.on_disk(page) != expect:
        raise Refused(f"{page} has uncommitted changes")


def put(repo, page, oid, line, log, index=None):
    """Make our three changes in one of git's index files."""
    blobs = {INDEX: repo.store(set_line(repo.blob(repo.staged(INDEX, index)), page, line)),
             LOG: repo.store(add_line(repo.blob(repo.staged(LOG, index)), log))}
    if oid:
        blobs[page] = oid
    else:
        repo.git("update-index", "--force-remove", "--", page, index=index)
    args = [a for name, blob in blobs.items() for a in ("--cacheinfo", f"100644,{blob},{name}")]
    repo.git("update-index", "--add", *args, index=index)


def lock_is_ours(repo):
    try:
        return os.stat(repo.dir + "/index.lock").st_ino == os.stat(repo.kb + "/index").st_ino
    except FileNotFoundError:
        return False


def abandon(repo):
    if lock_is_ours(repo):
        os.unlink(repo.dir + "/index.lock")
    drop(repo.kb + "/journal")


def finish(repo, j):
    """The commit has landed. Bring the files on disk and the staging area after it. Safe to run twice."""
    page, new = j["page"], j["new"]
    was, line, log = (j[k] and j[k].encode() for k in ("was", "line", "log"))
    old_page, new_page = repo.in_commit(j["old"], page), repo.in_commit(new, page)
    for name in (page, INDEX, LOG):
        drop(repo.tmp(name))

    held = read(repo.path(page)) if os.path.lexists(repo.path(page)) else None
    disk = repo.on_disk(page)
    if disk == old_page != new_page:
        if new_page is None:
            os.unlink(repo.path(page))
            disk = None
        elif repo.replace(page, repo.git("cat-file", "--filters", f"{new}:{page}"), "page half written", was=held):
            disk = new_page
    if disk != new_page:
        say(f"report: {page} on disk was changed by somebody else and is left as it is; the write is in {new[:9]}")
    point("page written")

    text = read(repo.path(INDEX))
    while get_line(text, page) == was != line:
        repo.replace(INDEX, set_line(text, page, line), "index half written", was=text)
        text = read(repo.path(INDEX))
    if get_line(text, page) != line:
        say(f"report: the index line of {page} on disk was changed by somebody else and is left as it is")
    point("index written")

    text = read(repo.path(LOG))
    if text.splitlines().count(log) < repo.blob(repo.in_commit(new, LOG)).splitlines().count(log):
        # Append in place: this can never lose a line that somebody adds at the same moment.
        with open(repo.path(LOG), "ab") as f:
            f.write(add_line(text, log)[len(text):])
    point("log written")

    if lock_is_ours(repo):
        os.rename(repo.dir + "/index.lock", repo.dir + "/index")
    elif repo.staged(page) == old_page != new_page:
        # Somebody removed our lock by hand, as git's message advises. Do the same edits through git.
        put(repo, page, new_page, line, log)
    point("staging in place")
    drop(repo.kb + "/journal")
    point("journal removed")


def plumb_next(repo):
    j = repo.journal()
    if j:
        # Our lock is held by every git child too, so nobody is still working on this.
        for name in ("HEAD", repo.git("rev-parse", "--symbolic-full-name", "HEAD").decode().strip()):
            lock = os.path.join(repo.top, repo.git("rev-parse", "--git-path", name + ".lock").decode().strip())
            if os.path.exists(lock):
                text = read(lock).decode().strip()
                if text == j["new"]:
                    os.unlink(lock)
                    say(f"repaired: removed {name}.lock, which holds our commit")
                else:
                    say(f"report: {lock} exists and is not provably ours (holds {text!r})")
        if repo.git("merge-base", "--is-ancestor", j["new"], "HEAD", ok=(0, 1)) is None:
            abandon(repo)
            say(f"repaired: the write of {j['page']} had not landed, nothing of it is left")
        elif repo.in_commit("HEAD", j["page"]) != repo.in_commit(j["new"], j["page"]):
            # Only possible when somebody deleted our index.lock and committed from the old staging area.
            abandon(repo)
            say(f"report: the write of {j['page']} landed as {j['new'][:9]}, but a later commit took it out again")
        else:
            finish(repo, j)
            say(f"repaired: the write of {j['page']} had landed as {j['new'][:9]}, its files are now in place")
    for name in os.listdir(repo.kb):
        if name not in ("lock", "journal"):
            os.unlink(f"{repo.kb}/{name}")


def undo(repo, commit, log):
    commit = repo.git("rev-parse", commit).decode().strip()
    names = repo.git("diff-tree", "--no-commit-id", "--name-only", "-r", "-z", commit).decode().split("\0")
    page, = [n for n in names if n and n not in (INDEX, LOG)]
    before = repo.in_commit(commit + "^", page)
    was, line = [get_line(repo.blob(repo.in_commit(c, INDEX)), page) for c in (commit, commit + "^")]
    return plumb(repo, {"page": page, "expect": repo.in_commit(commit, page), "body": repo.blob(before) if before else None,
                        "was": was, "line": line, "log": log, "message": f"take back {commit[:9]} ({page})"})


# Method plain: edit the files, add them, commit those paths. What one would write first.

def plain(repo, ch):
    if repo.on_disk(ch["page"]) != ch["expect"]:
        raise Refused(f"{ch['page']} changed since it was read")
    return edit_and_commit(repo, ch)


def edit_and_commit(repo, ch):
    page = ch["page"]
    repo.replace(page, ch["body"], "page half written")
    point("page written")
    repo.replace(INDEX, set_line(read(repo.path(INDEX)), page, ch["line"]), "index half written")
    point("index written")
    repo.replace(LOG, add_line(read(repo.path(LOG)), ch["log"]))
    point("log written")
    repo.git("add", "--", page, INDEX, LOG)
    point("files added")
    repo.git("commit", "-q", "-m", ch["message"], "--only", "--", page, INDEX, LOG)
    point("branch moved")
    return repo.head()


# Method careful: plain, but it refuses when any of the three files is dirty, and keeps a journal to go back.

def careful(repo, ch):
    page = ch["page"]
    old = repo.head()
    if repo.in_commit(old, page) != ch["expect"]:
        raise Refused(f"{page} changed since it was read")
    if repo.git("status", "--porcelain", "-uall", "--", page, INDEX, LOG):
        raise Refused("the page, the index or the log has uncommitted changes")
    after = {page: ch["body"], INDEX: set_line(read(repo.path(INDEX)), page, ch["line"]), LOG: add_line(read(repo.path(LOG)), ch["log"])}
    mark = f"kb-{os.getpid()}-{time.time_ns()}"
    ch = {**ch, "message": ch["message"] + "\n\n" + mark}
    repo.save({"old": old, "mark": mark, "page": page, "after": {n: repo.store(b) for n, b in after.items()}})
    point("journal written")
    try:
        commit = edit_and_commit(repo, ch)
    except RuntimeError as e:
        careful_next(repo)
        raise Refused(str(e))
    drop(repo.kb + "/journal")
    point("journal removed")
    return commit


def careful_next(repo):
    j = repo.journal()
    if not j:
        return
    for name in j["after"]:
        drop(repo.tmp(name))
    if os.path.exists(repo.dir + "/index.lock"):
        raise Refused(f"{repo.dir}/index.lock exists and nobody can say whose it is")
    if repo.git("log", "--format=%H", "--grep", j["mark"], f"{j['old']}..HEAD"):
        say(f"repaired: the write of {j['page']} had landed")
    else:
        for name, oid in j["after"].items():
            before = repo.in_commit(j["old"], name)
            if repo.on_disk(name) != oid:
                if repo.on_disk(name) != before:
                    say(f"report: {name} was changed by somebody else and is left as it is")
            elif before:
                repo.replace(name, repo.git("cat-file", "--filters", f"{j['old']}:{name}"))
            else:
                os.unlink(repo.path(name))
        repo.git("reset", "-q", "--", *j["after"], ok=(0, 1))
        say(f"repaired: the write of {j['page']} had not landed, its files are taken back")
    drop(repo.kb + "/journal")


def main():
    method, top, command, *args = sys.argv[1:]
    write, nxt = {"plain": (plain, lambda r: None), "careful": (careful, careful_next), "plumb": (plumb, plumb_next)}[method]
    try:
        repo = Repo(top)
        point("lock taken")
        nxt(repo)
        if command == "write":
            page, expect, body, line, log = args
            commit = write(repo, {"page": page, "expect": None if expect == "new" else expect, "body": read(body),
                                  "line": line.encode(), "log": log.encode(), "message": f"write {page}"})
            say(f"landed: {commit}")
        elif command == "undo":
            say(f"landed: {undo(repo, args[0], args[1].encode())}")
    except Refused as e:
        say(f"refused: {e}")
        sys.exit(3)


main()

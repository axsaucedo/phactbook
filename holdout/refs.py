"""What the holdout checks compare kb with: git, lychee and ripgrep, and the rules of the ADRs where no program knows them.

The JSON shapes that the ADRs leave open are read in Box wherever that is possible, so an answer in the ADRs changes few places.
"""
import collections, json, os, pty, re, struct, subprocess, fcntl, termios, tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
KB = Path(os.environ.get("KB_BIN") or REPO / "target/release/kb").resolve()
SLOW = 120  # Seconds. The machine is shared, so this only ends a hang.
# Two real bases, in checkouts of two other repositories, beside this one or in the folder that KB_REAL_BASES names.
REAL = Path(os.environ.get("KB_REAL_BASES") or REPO.parent)
WIKI = REAL / "software-factories/.github/adrs/001-software-factories/research"
PHACTORY = REAL / "agentic-multiplexer/kb"
TOOLS = os.environ["PATH"]  # kb never gets this PATH, only the references do
# Anything below a space but tab and line ends, DEL, and the second set of control codes.
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class Box:
    """A throwaway home, config and git identity, and folders to make bases in."""

    def __init__(self, root):
        self.root, self.home, self.config = root, root / "home", root / "settings" / "kb-config.toml"
        self.home.mkdir(parents=True)
        # Settings a real person has. A program that reads git's output must not trip over them.
        (self.home / ".gitconfig").write_text(
            "[user]\n name = Holdout\n email = holdout@example.invalid\n[init]\n defaultBranch = main\n"
            "[color]\n ui = always\n[log]\n showSignature = true\n[diff]\n noprefix = true\n[commit]\n gpgSign = false\n"
            # A commit starts git's housekeeping in the background, and that changes .git while a check compares it.
            "[maintenance]\n auto = false\n[gc]\n auto = 0\n")
        # A named environment and never ours. The PATH holds git and no reference program.
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "KB_CONFIG": str(self.config), "LANG": "en_US.UTF-8",
                    "TERM": "xterm-256color", "GIT_OPTIONAL_LOCKS": "0", "GIT_CEILING_DIRECTORIES": str(root)}

    def run(self, *args, cwd=None, env=None, data=None):
        if not KB.is_file():
            pytest.fail(f"no program at {KB}: build it first")
        return subprocess.run([KB, *map(str, args)], cwd=cwd or self.root, env={**self.env, **(env or {})},
                              capture_output=True, timeout=SLOW, **({"stdin": subprocess.DEVNULL} if data is None else {"input": data}))

    def kb(self, *args, code=0, own_codes=False, **more):
        """Run kb into a pipe and return what it prints. Wants the exit code, a reason for a failure and no control code.

        own_codes: the pages themselves hold control codes, and those may come through a pipe."""
        r = self.run(*args, **more)
        out, err = r.stdout.decode(), r.stderr.decode()
        assert r.returncode == code, f"kb {args}: exit {r.returncode}, not {code}\n{out[-3000:]}\n{err[-3000:]}"
        assert own_codes or not CONTROL.search(out + err), f"kb {args}: a control code in a pipe: {out + err!r}"[:3000]
        assert code < 2 or err.strip() and not out, f"kb {args}: exit {code} has to say why on standard error, and only there: {out!r}"
        return out

    def kb_error(self, *args, code, **more):
        """The reason that kb gives for a failure."""
        r = self.run(*args, **more)
        assert r.returncode == code and r.stderr.strip() and not r.stdout, (args, r)
        return r.stderr.decode()

    def json(self, *args, **more):
        return json.loads(self.kb(*args, "--json", **more))

    def git(self, folder, *args, ok=True):
        r = subprocess.run(["git", "-C", folder, *map(str, args)], env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=SLOW)
        assert r.returncode == 0 or not ok, (args, r.stderr)
        return r.stdout.decode()

    def commit(self, folder, message="x"):
        self.git(folder, "add", "-A", ".")
        self.git(folder, "commit", "-qm", message)

    def base(self, name, files, rules="", git=True):
        """Make a folder of pages under the box. rules is the text of its kb.toml, None for a folder without one."""
        at = self.root / name
        at.mkdir(parents=True, exist_ok=True)
        for f, text in files.items():
            put(at / f, text)
        if rules is not None:
            put(at / "kb.toml", rules)
        if git:
            self.git(at, "init", "-q")
            self.commit(at)
        return at

    def add(self, path, *more):
        """Register a folder and return the name kb gave it."""
        self.kb("add", path, *more)
        return next(b["name"] for b in self.bases() if Path(b["path"]) == Path(path).resolve())

    def bases(self):
        return self.json("bases")

    def pages(self, *args, **more):
        """Pages as kb lists them, without the name of the base in front. Archived ones are among them."""
        got = self.json("pages", *args, **more)
        assert all(p["page"] == f"{p['base']}/{p['path']}" for p in got), got
        return [p["path"] for p in got]

    def find(self, *args, **more):
        """Pages found, as BASE/PATH, in kb's order. Exit 1 has to mean that there are none."""
        r = self.run("find", "--json", *args, **more)
        assert r.returncode in (0, 1), (args, r.returncode, r.stderr.decode()[-3000:])
        got = [p["page"] for p in json.loads(r.stdout)]
        assert r.returncode == (0 if got else 1), (args, r.returncode, got[:5])
        return got

    def check(self, *args, **more):
        """Findings of kb check. Exit 1 has to mean that one of them is an error."""
        r = self.run("check", *args, "--json", **more)
        assert r.returncode in (0, 1), (args, r.returncode, r.stderr.decode()[-3000:])
        got = json.loads(r.stdout)
        for f in got:
            assert {"base", "file", "line", "rule", "severity", "message"} <= set(f), f
            assert f["severity"] == ("error" if f["rule"] in ("broken-link", "log-rewritten") else "note"), f
            assert isinstance(f["line"], int) and f["line"] >= 1, f
        assert r.returncode == any(f["severity"] == "error" for f in got), (r.returncode, got[:5])
        return got

    def tty(self, *args, **env):
        """What kb writes to a terminal of 100 by 30, as bytes."""
        if not KB.is_file():
            pytest.fail(f"no program at {KB}: build it first")
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        p = subprocess.Popen([KB, *map(str, args)], cwd=self.root, env={**self.env, **env}, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        raw = b""
        try:
            while data := os.read(master, 65536):
                raw += data
        except OSError:  # Linux says the end this way, macOS with an empty read.
            pass
        os.close(master)
        p.wait(SLOW)
        return raw


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())


def edit(path, old, new):
    """A real edit by hand. Fails if there is nothing to change."""
    text = path.read_bytes().decode()
    assert old in text, (path, old)
    path.write_bytes(text.replace(old, new, 1).encode())


def only(findings, rule):
    """Files that a rule names, each with how often."""
    return collections.Counter(f["file"] for f in findings if f["rule"] == rule)


def places(findings, rule="broken-link"):
    return collections.Counter((f["file"], f["line"]) for f in findings if f["rule"] == rule)


def tree(*folders):
    """Every file below, .git included, with its bytes and time: equal before and after means nothing was written."""
    return {str(p): (p.lstat().st_mtime_ns, b"" if p.is_symlink() or p.is_dir() else p.read_bytes())
            for f in folders for p in sorted(Path(f).rglob("*"))}


def toml(path):
    return tomllib.loads(path.read_text())


# The references. Each is started as its spike says.

def ref(cmd, cwd, codes, data=b""):
    try:
        r = subprocess.run(cmd, cwd=cwd, input=data, capture_output=True, timeout=SLOW,
                           env={"PATH": TOOLS, "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1", "GIT_OPTIONAL_LOCKS": "0"})
    except FileNotFoundError:
        pytest.skip(f"not run: the reference {cmd[0]} is not here")
    assert r.returncode in codes, (cmd, r.returncode, r.stderr[-2000:])
    return r.stdout.decode()


def git_pages(base):
    """The list of pages of ADR-001, from git and the disk."""
    names = set(ref(["git", "ls-files", "-coz", "--exclude-standard"], base, (0,)).split("\0")) - {""}
    return {n for n in names if n.endswith(".md") and not any(p.startswith(".") for p in Path(n).parts)
            and (base / n).is_file() and not (base / n).is_symlink()}


def lychee(base, *more):
    """Broken links of the pages, as how often each (page, line) occurs."""
    out = json.loads(ref(["lychee", "--offline", "-n", "-T", "2", "--format", "json", "--no-ignore", "--hidden",
                          "--root-dir", str(base), *more, "."], base, (0, 2)))
    pages = git_pages(base)
    return collections.Counter((p, h["span"]["line"]) for page, hits in out["error_map"].items()
                               if (p := os.path.normpath(page)) in pages for h in hits)


def rg(base, *words):
    """Pages that hold every word in their text or in their file name."""
    # Pages are picked by name afterwards: a glob or a type would bring hidden and ignored files back.
    start = ["rg", "--no-config", "--no-ignore-dot", "--text"]
    listed = sorted(n.removeprefix("./") for n in ref([*start, "--files", "."], base, (0,)).splitlines() if n.endswith(".md"))
    stems = "".join(Path(n).stem + "\n" for n in listed).encode()
    found = set(listed)
    for w in words:
        text = ref([*start, "-l", "-i", "-F", "-e", w, "."], base, (0, 1)).splitlines()
        name = ref(["rg", "--no-config", "-n", "-i", "-F", "-e", w, "-"], base, (0, 1), stems).splitlines()
        found &= {n.removeprefix("./") for n in text} | {listed[int(h.split(":")[0]) - 1] for h in name}
    return found

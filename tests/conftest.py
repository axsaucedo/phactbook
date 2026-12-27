import json, os, shutil, subprocess
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "target/release/kb"
# Two real bases, in checkouts of two other repositories. They are read and never written.
# They are looked for beside this checkout, or in the folder that KB_REAL_BASES names. Without them their checks do not run.
REAL = Path(os.environ.get("KB_REAL_BASES") or ROOT.parent)
WIKI = REAL / "software-factories/.github/adrs/001-software-factories/research"
PHACTORY = REAL / "agentic-multiplexer/kb"


class Kb:
    """The built program, in a folder of its own, with its own HOME, config and git identity."""

    def __init__(self, folder):
        self.folder = folder
        self.config = folder / "config.toml"
        (folder / "home").mkdir(parents=True)
        # A named environment and never a copy of ours, so that nothing of the owner's is read or written.
        self.env = {"PATH": os.environ["PATH"], "HOME": str(folder / "home"), "KB_CONFIG": str(self.config),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(folder)}
        for who in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{who}_NAME"], self.env[f"GIT_{who}_EMAIL"] = "check", "check@example.invalid"

    def __call__(self, *args, at=None, code=0, env=None):
        r = subprocess.run([KB, *map(str, args)], cwd=at or self.folder, capture_output=True, stdin=subprocess.DEVNULL,
                           timeout=120, env={**self.env, **(env or {})})
        r.out, r.err = r.stdout.decode(), r.stderr.decode()
        assert code in (None, r.returncode), (args, r.returncode, r.out[-2000:], r.err)
        return r

    def json(self, *args, **more):
        return json.loads(self(*args, "--json", **more).out)

    def git(self, repo, *args, ok=True):
        r = subprocess.run(["git", "-C", str(repo), *map(str, args)], capture_output=True, env=self.env)
        assert not ok or r.returncode == 0, (args, r.stderr)
        return r.stdout.decode(errors="replace")

    def base(self, name, files, git=True, rules=None):
        """A folder of files, committed when git is true, with kb.toml when rules are given."""
        root = self.folder / name
        root.mkdir(parents=True)
        for path, text in {**files, **({} if rules is None else {"kb.toml": rules})}.items():
            put(root / path, text)
        if git:
            self.git(root, "init", "-q", "-b", "main")
            if files or rules is not None:
                self.commit(root)
        return root

    def commit(self, root, message="x"):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-qm", message)


def need(there, what):
    """Ends the check when its reference is not there. sources.py counts that as not run, and never as passed."""
    if not there:
        pytest.skip(f"{what} is not here")


def lychee(base, *more):
    """The lines of the broken links on each page, by lychee. Its config, ignore files and hidden folders play no part."""
    need(shutil.which("lychee"), "lychee")
    base = Path(base)
    r = subprocess.run(["lychee", "--offline", "-n", "-T", "2", "--format", "json", "-vv", "--no-ignore", "--hidden", "--root-dir", base, *more, base],
                       capture_output=True, text=True, timeout=300)
    assert r.stdout.lstrip().startswith("{"), r.stderr[:2000]
    out = defaultdict(list)
    for page, hits in json.loads(r.stdout)["error_map"].items():
        out[str(Path(page).relative_to(base))] = sorted(h["span"]["line"] for h in hits)
    return out


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())


@pytest.fixture
def kb(tmp_path):
    return Kb(tmp_path / "kb")


@pytest.fixture(scope="module")
def shared_kb(tmp_path_factory):
    return Kb(tmp_path_factory.mktemp("shared") / "kb")

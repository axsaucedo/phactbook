"""Spike 06: run write.py through every case, from outside, on throwaway repositories.

  python3 check.py TMPDIR [RANDOM_KILLS [WORD]]    prints the table; TMPDIR must be new; WORD picks cases

What git says is the truth here: every verdict comes from git show, git log, git diff and git fsck, and from the files.
"""
import os, random, re, shutil, signal, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = os.path.abspath(sys.argv[1])
RANDOM = int(sys.argv[2]) if len(sys.argv) > 2 else 40
WORD = sys.argv[3] if len(sys.argv) > 3 else ""
# No global config, and a repository that is missing must not be looked for further up.
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": TMP}
METHODS = ("plain", "careful", "plumb")
LINE, LOGLINE, BODY = "- [New](new.md) OURS", "- 2026-12-24 wrote new.md OURS", "# New\n\nOURS\n"
results = []


def git(repo, *args, ok=True):
    r = subprocess.run(["git", "-C", repo, *args], env=ENV, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if ok and r.returncode:
        raise RuntimeError(f"git {args}: {r.stderr}")
    return r.stdout if ok else r


def put(repo, name, text, mode="a"):
    with open(f"{repo}/{name}", mode, newline="") as f:
        f.write(text)


def text(repo, name):
    with open(f"{repo}/{name}", newline="") as f:
        return f.read()


def fresh(name):
    repo = f"{TMP}/{name}"
    if not os.path.exists(TMP + "/template"):
        os.makedirs(TMP + "/template")
        t = TMP + "/template"
        git(t, "init", "-q", "-b", "main")
        git(t, "config", "user.name", "Spike")
        git(t, "config", "user.email", "spike@example.invalid")
        put(t, "index.md", "# Index\n\n- [A](a.md) first\n- [B](b.md) second\n")
        put(t, "log.md", "# Log\n\n- 2026-12-01 start\n")
        for n in ("a.md", "b.md", "other.md"):
            put(t, n, f"# {n}\n\ntext\n")
        git(t, "add", ".")
        git(t, "commit", "-q", "-m", "start")
    shutil.copytree(TMP + "/template", repo)
    return repo


def start(method, repo, page="new.md", expect="new", body=BODY, line=LINE, log=LOGLINE, command=None, **env):
    put(TMP, os.path.basename(repo) + "." + page + ".body", body, "w")
    args = command or ["write", page, expect, f"{TMP}/{os.path.basename(repo)}.{page}.body", line, log]
    return subprocess.Popen([sys.executable, HERE + "/write.py", method, repo, *args], env={**ENV, **env},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL, start_new_session=True)


def run(*args, **kw):
    p = start(*args, **kw)
    out = p.communicate(timeout=300)[0]
    return p.returncode, out.strip()


def next_command(method, repo):
    return run(method, repo, command=["next"])


def wait_for(path, there=True):
    end = time.time() + 120
    while os.path.exists(path) != there:
        if time.time() > end:
            raise RuntimeError(f"waited too long for {path}")
        time.sleep(0.02)


def landed(repo, line=LINE, log=LOGLINE, page="new.md", body=BODY):
    have = [git(repo, "show", f"HEAD:{page}", ok=False).stdout == body,
            line in git(repo, "show", "HEAD:index.md").splitlines(), log in git(repo, "show", "HEAD:log.md").splitlines()]
    return "all" if all(have) else "none" if not any(have) else "PART"


def problems(repo, foreign=()):
    """What is wrong after the next command has run. foreign: (where, file) pairs whose FOREIGN text must still be there."""
    bad = []
    if "FOREIGN" in git(repo, "log", "--all", "-p", "--format="):
        bad.append("somebody's uncommitted text was committed")
    for where, name in foreign:
        now = text(repo, name) if where == "disk" else git(repo, "show", ":" + name)
        if "FOREIGN" not in now:
            bad.append(f"somebody's text in {name} ({where}) was lost")
    for args in (["diff", "HEAD"], ["diff", "--cached"]):
        for l in git(repo, *args, "-U0").splitlines():
            if l[:1] in "+-" and l[:3] not in ("+++", "---") and "FOREIGN" not in l:
                bad.append(f"git {' '.join(args)} shows {l!r}")
    for l in git(repo, "status", "--porcelain", "-uall").splitlines():
        if l.startswith("??") and "FOREIGN" not in l:
            bad.append("left behind: " + l[3:])
    for top, _, names in os.walk(repo + "/.git"):
        bad += ["left behind: " + n for n in names if n.endswith(".lock") or n == "journal"]
    if git(repo, "fsck", "--no-dangling", ok=False).returncode:
        bad.append("git fsck fails")
    return bad


def record(case, method, outcome, bad):
    outcome, *bad = [re.sub(re.escape(TMP) + r"/[^/ ]*/", "", s).replace("\n", " / ") for s in (outcome, *bad)]
    results.append((case, method, outcome, bad))


def verdict(case, method, repo, want=None, foreign=(), outcome="", **what):
    state = landed(repo, **what)
    bad = problems(repo, foreign)
    if state == "PART":
        bad.insert(0, "HEAD holds only a part")
    if want and state != want:
        bad.insert(0, f"HEAD holds {state}, wanted {want}")
    record(case, method, f"{state}{' - ' + outcome if outcome else ''}", bad)


# Cases. Each takes a method and a fresh repository.

def dirty(kind):
    def case(method, repo, name):
        foreign, args = [], {}
        kinds = ["other", "other staged", "index", "index staged", "log", "log staged"] if kind == "everything" else [kind]
        for k in kinds:
            file = {"other": "other.md", "index": "index.md", "log": "log.md", "page": "a.md"}[k.split()[0]]
            stage = k.endswith("staged")
            put(repo, file, f"- FOREIGN {k}\n")
            if stage:
                git(repo, "add", file)
            foreign.append(("staged" if stage else "disk", file))
        if kind.startswith("page"):
            args = {"page": "a.md", "expect": git(repo, "hash-object", "a.md").strip(), "line": "- [A](a.md) OURS"}
        code, out = run(method, repo, **args)
        next_command(method, repo)
        args.pop("expect", None)
        verdict(name, method, repo, foreign=foreign, outcome=out.splitlines()[-1][:90] if code else "", **args)
    return case


def change(method, repo, name):
    a = {"page": "a.md", "line": "- [A](a.md) OURS"}
    run(method, repo, expect=git(repo, "rev-parse", "HEAD:a.md").strip(), **a)
    verdict(name, method, repo, "all", **a)


def stale(method, repo, name):
    a = {"page": "a.md", "line": "- [A](a.md) OURS"}
    read = git(repo, "rev-parse", "HEAD:a.md").strip()
    put(repo, "a.md", "newer\n")
    git(repo, "commit", "-qam", "somebody else")
    code, out = run(method, repo, expect=read, **a)
    verdict(name, method, repo, "none", outcome=out[:90], **a)


def hook(which):
    def case(method, repo, name):
        put(repo, ".git/hooks/" + which, "#!/bin/sh\necho no >&2\nexit 1\n", "w")
        os.chmod(f"{repo}/.git/hooks/{which}", 0o755)
        code, out = run(method, repo)
        next_command(method, repo)
        verdict(name, method, repo, "none", outcome=out.splitlines()[-1][:60])
    return case


def writers(method, repo, name):
    ps = [start(method, repo, page=f"n{i}.md", body=f"n{i}\n", line=f"- [N](n{i}.md)", log=f"- wrote n{i}") for i in range(2)]
    codes = [(p.communicate(timeout=300), p.returncode)[1] for p in ps]
    bad = problems(repo) + [f"writer {i} holds {s}" for i in range(2)
                            if (s := landed(repo, f"- [N](n{i}.md)", f"- wrote n{i}", f"n{i}.md", f"n{i}\n")) != "all"]
    record(name, method, f"exits {codes}, {git(repo, 'rev-list', '--count', 'HEAD').strip()} commits", bad)


def same_page(method, repo, name):
    read = git(repo, "rev-parse", "HEAD:a.md").strip()
    ps = [start(method, repo, page="a.md", expect=read, body=BODY, line="- [A](a.md) OURS", log=LOGLINE) for _ in range(2)]
    codes = sorted((p.communicate(timeout=300), p.returncode)[1] for p in ps)
    bad = problems(repo) + ([] if codes == [0, 3] else ["not exactly one landed"])
    record(name, method, f"exits {codes}", bad)


def while_paused(at, act, foreign=()):
    """Hold the writer at a named point, let somebody else act, let it go on."""
    def case(method, repo, name):
        flag = repo + ".flag"
        p = start(method, repo, KB_PAUSE=at[method], KB_FLAG=flag)
        wait_for(flag)
        act(repo)
        os.unlink(flag)
        while p.poll() is None:  # a second try stops at the same point
            if os.path.exists(flag):
                os.unlink(flag)
            time.sleep(0.02)
        out = p.stdout.read().strip()
        next_command(method, repo)
        verdict(name, method, repo, foreign=foreign, outcome=out.splitlines()[0][:80])
    return case


def page_race(method, repo, name):
    while_paused({"plumb": "page half written"}, lambda r: put(r, "new.md", "FOREIGN page\n"))(method, repo, name)
    # HEAD has our page, the disk has theirs, so git must show theirs as a change of ours.
    bad = [] if text(repo, "new.md") == "FOREIGN page\n" and landed(repo) == "all" else ["somebody's page was lost"]
    results[-1] = (name, method, "all, their page stays on disk as an uncommitted change", bad)


def move_branch(repo):
    tree = git(repo, "rev-parse", "HEAD^{tree}").strip()
    c = git(repo, "commit-tree", tree, "-p", "HEAD", "-m", "somebody else").strip()
    git(repo, "update-ref", "refs/heads/main", c)


def commit_other(repo):
    put(repo, "other.md", "somebody's commit\n")
    git(repo, "commit", "-qm", "somebody else", "--", "other.md")


def edit_both(repo):
    put(repo, "index.md", "- FOREIGN index\n")
    put(repo, "log.md", "- FOREIGN log\n")


BUILT = {"plain": "lock taken", "careful": "journal written", "plumb": "commit built"}
LAST = {"plain": "log written", "careful": "log written", "plumb": "before the branch moves"}
AFTER = {"plain": "branch moved", "careful": "branch moved", "plumb": "branch moved"}
POINTS = {
    "plain": ["lock taken", "page half written", "page written", "index half written", "index written", "log written", "files added", "branch moved"],
    "careful": ["lock taken", "journal written", "page half written", "page written", "index half written", "index written", "log written", "files added", "branch moved", "journal removed"],
    "plumb": ["lock taken", "before the hooks", "commit built", "staging prepared", "journal written", "staging locked", "before the branch moves",
              "branch moved", "page half written", "page written", "index half written", "index written", "log written", "staging in place", "journal removed"],
}


def killed(at):
    def case(method, repo, name):
        foreign = []
        if method == "plumb":  # the other two refuse or sweep these, which is shown above
            for file in ("other.md", "index.md", "log.md"):
                put(repo, file, f"- FOREIGN {file}\n")
                foreign.append(("disk", file))
            git(repo, "add", "log.md")
            foreign.append(("staged", "log.md"))
        code, _ = run(method, repo, KB_KILL=at)
        if code != -signal.SIGKILL:
            return record(name, method, "", [f"was not killed, exit {code}"])
        left = ", ".join(n for n in ("index.lock", "kb/journal") if os.path.exists(f"{repo}/.git/{n}"))
        out = next_command(method, repo)[1]
        next_command(method, repo)
        verdict(name, method, repo, foreign=foreign, outcome=f"left {left or 'nothing'}; next: {out or 'nothing to do'}"[:170])
    return case


def in_git(which, group):
    """Kill while a git child is stopped inside itself: in a hook, or with the branch locked and not yet moved."""
    def case(method, repo, name):
        flag = repo + ".flag"
        test = '[ "$1" = prepared ] && grep -q refs/heads/main || exit 0\n' if which == "reference-transaction" else ""
        put(repo, ".git/hooks/" + which, f'#!/bin/sh\n{test}echo > "{flag}"\nsleep 3\n', "w")
        os.chmod(f"{repo}/.git/hooks/{which}", 0o755)
        p = start(method, repo)
        wait_for(flag)
        locks = [os.path.relpath(f"{t}/{n}", repo) + ("" if os.path.getsize(f"{t}/{n}") else " (empty)")
                 for t, _, ns in os.walk(repo + "/.git") for n in ns if n.endswith(".lock")]
        (os.killpg if group else os.kill)(p.pid, signal.SIGKILL)
        p.wait()
        os.unlink(f"{repo}/.git/hooks/{which}")
        out = next_command(method, repo)[1]
        p.stdout.close()
        said, missing = f"locks then: {', '.join(locks) or 'none'}; next: {out or 'nothing to do'}", []
        stale = [n for n in ("HEAD.lock", "index.lock") if os.path.exists(f"{repo}/.git/{n}")]
        if stale:  # not repaired, so it must be reported: a write names the file, and all is well once a person removes it
            code, out = run(method, repo)
            if code != 3 or not any(n in out for n in stale):
                missing = ["a stale lock is not reported"]
            for t, _, ns in os.walk(repo + "/.git"):
                for n in ns:
                    if n.endswith(".lock"):
                        os.unlink(f"{t}/{n}")
            next_command(method, repo)
            said += f"; REPORTED, a person must delete {' and '.join(stale)}"
        verdict(name, method, repo, outcome=said)
        results[-1][3].extend(missing)
    return case


def random_kills(method, repo, name):
    """Kill the writer and its git children at any moment, not only where we thought of it."""
    rng, states, bad, repaired = random.Random(RANDOM), {}, [], 0
    t = time.time()
    run(method, repo, page="time.md", line="- [T](time.md)", log="- time")
    took = time.time() - t
    for i in range(RANDOM):
        a = {"page": f"r{i}.md", "body": f"r{i}\n", "line": f"- [R](r{i}.md)", "log": f"- wrote r{i}"}
        p = start(method, repo, **a)
        time.sleep(rng.uniform(0.1, 1.1) * took)
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.wait()
        p.stdout.close()
        out = next_command(method, repo)[1]
        repaired += "repaired:" in out
        state = landed(repo, **a)
        states[state] = states.get(state, 0) + 1
        wrong = problems(repo)
        if state == "PART" or wrong:
            bad.append(f"kill {i}: {state}, {wrong[:2]}, next said {out[-120:]!r}")
            shutil.rmtree(repo)
            fresh(os.path.basename(repo))
    record(name, method, f"{RANDOM} kills, write takes {took:.1f} s, HEAD held {states}, {repaired} left something that next repaired", bad)


def lock_removed(method, repo, name):
    run(method, repo, KB_KILL="branch moved")
    os.unlink(repo + "/.git/index.lock")
    out = next_command(method, repo)[1]
    verdict(name, method, repo, "all", outcome=out[:90])


def person_first(remove):
    """After a kill, a person commits a staged file of their own before our next command runs."""
    def case(method, repo, name):
        put(repo, "other.md", "a person's line\n")
        git(repo, "add", "other.md")
        run(method, repo, KB_KILL="branch moved")
        if remove:
            os.unlink(repo + "/.git/index.lock")
        r = git(repo, "commit", "-qm", "a person", ok=False)
        said = "the person's commit went in" if r.returncode == 0 else "git told the person: " + r.stderr.strip().splitlines()[0][-70:]
        out = next_command(method, repo)[1]
        if r.returncode:
            git(repo, "commit", "-qm", "a person")
        # With the lock gone nothing can stop the person's git from taking our write out. Then it has to be reported.
        verdict(name, method, repo, "none" if remove else "all", outcome=f"{said}; next: {out}")
        if remove and "report:" not in out:
            results[-1][3].append("not reported")
    return case


def middle(method, repo, name):
    git(repo, "checkout", "-qb", "side")
    put(repo, "a.md", "side\n")
    git(repo, "commit", "-qam", "side")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    out = run(method, repo)[1]
    git(repo, "merge", "--abort")
    verdict(name, method, repo, "none", outcome=out.splitlines()[-1][:90])


def crlf(method, repo, name):
    git(repo, "config", "core.autocrlf", "true")
    for n in ("index.md", "log.md", "a.md", "b.md", "other.md"):
        os.unlink(f"{repo}/{n}")
    git(repo, "checkout", "--", ".")
    run(method, repo)
    verdict(name, method, repo, "all", outcome="page on disk has CRLF" if text(repo, "new.md") == BODY.replace("\n", "\r\n") else "page on disk has LF")


def log_check(repo):
    """The rule of the research page: a removed line anywhere in the log's history is a finding."""
    return [l for l in git(repo, "log", "--numstat", "--format=", "--", "log.md").splitlines() if l and l.split()[1] != "0"]


def no_newline(method, repo, name):
    put(repo, "log.md", "- last line without an end")
    git(repo, "commit", "-qam", "a log without a final newline")
    run(method, repo)
    found = log_check(repo)
    verdict(name, method, repo, "all", outcome=f"the log check then reports {found}")


def take_back(method, repo, name):
    read = git(repo, "rev-parse", "HEAD:a.md").strip()
    before = git(repo, "show", "HEAD:a.md")
    a = {"page": "a.md", "line": "- [A](a.md) OURS"}
    run(method, repo, expect=read, **a)
    first = git(repo, "rev-parse", "HEAD").strip()
    run(method, repo, page="later.md", line="- [Later](later.md)", log="- wrote later.md")
    run(method, repo, page="b.md", expect=git(repo, "rev-parse", "HEAD:b.md").strip(), body="b2\n", line="- [B](b.md) later", log="- changed b.md")
    put(repo, "index.md", "- FOREIGN\n")
    r = git(repo, "stash", "-q", ok=False)
    reverted = git(repo, "revert", "--no-edit", first, ok=False)
    seen = "conflict" if reverted.returncode else "no conflict, old log line " + ("kept" if LOGLINE in text(repo, "log.md") else "gone")
    git(repo, "revert", "--abort", ok=False) if reverted.returncode else git(repo, "reset", "-q", "--hard", "HEAD~1")
    git(repo, "stash", "pop", "-q")
    git(repo, "stash", "clear")
    code, out = run(method, repo, command=["undo", first, "- took back a.md"])
    index, log = git(repo, "show", "HEAD:index.md"), git(repo, "show", "HEAD:log.md")
    bad = problems(repo, [("disk", "index.md")]) + log_check(repo)
    for ok, what in ((code == 0, "undo failed: " + out[-200:]), (git(repo, "show", "HEAD:a.md") == before, "page not back"),
                     ("- [A](a.md) first" in index and "OURS" not in index, "index line not back"),
                     ("- [Later](later.md)" in index and "- [B](b.md) later" in index, "a later index line is gone"),
                     (LOGLINE in log and log.endswith("- took back a.md\n"), "log is wrong")):
        if not ok:
            bad.append(what)
    record(name, method, f"plain git revert: {seen}", bad)


def take_back_new(method, repo, name):
    run(method, repo)
    first = git(repo, "rev-parse", "HEAD").strip()
    code, out = run(method, repo, command=["undo", first, "- took back new.md"])
    bad = problems(repo) + log_check(repo) + ([] if code == 0 else [out[-200:]])
    if os.path.exists(repo + "/new.md") or "new.md" in git(repo, "show", "HEAD:index.md"):
        bad.append("the page or its index line is still there")
    record(name, method, "page and index line gone", bad)


def take_back_late(method, repo, name):
    run(method, repo)
    first = git(repo, "rev-parse", "HEAD").strip()
    run(method, repo, expect=git(repo, "rev-parse", "HEAD:new.md").strip(), body="newer\n", log="- changed new.md")
    code, out = run(method, repo, command=["undo", first, "- took back new.md"])
    record(name, method, out[:90], problems(repo) + ([] if code == 3 and text(repo, "new.md") == "newer\n" else ["not refused"]))


ALL, ONLY = METHODS, ("plumb",)
CASES = [
    ("a new page, nothing else going on", ALL, lambda m, r, n: (run(m, r), verdict(n, m, r, "all"))),
    ("a changed page", ALL, change),
    *[(f"uncommitted text: {k}", ALL, dirty(k)) for k in ("other", "other staged", "index", "index staged", "log", "log staged", "page", "page staged", "everything")],
    ("page changed since it was read", ALL, stale),
    ("pre-commit hook fails", ALL, hook("pre-commit")),
    ("commit-msg hook fails", ALL, hook("commit-msg")),
    ("two writers at once, two pages", ALL, writers),
    ("two writers at once, one page", ALL, same_page),
    ("somebody commits another file before we commit", ALL, while_paused(BUILT, commit_other)),
    ("the branch moves at the last moment", ALL, while_paused(LAST, move_branch)),
    ("somebody edits index and log just before the commit", ALL, while_paused(LAST, edit_both, [("disk", "index.md"), ("disk", "log.md")])),
    ("somebody edits index and log just after the commit", ALL, while_paused(AFTER, edit_both, [("disk", "index.md"), ("disk", "log.md")])),
    ("somebody edits index and log while we replace the index", ALL, while_paused({m: "index half written" for m in METHODS}, edit_both, [("disk", "index.md"), ("disk", "log.md")])),
    ("somebody makes the same page while we write it", ONLY, page_race),
    ("a merge is in progress", ALL, middle),
    ("core.autocrlf is true", ALL, crlf),
    ("the log has no final newline", ALL, no_newline),
    *[(f"killed: {p}", (m,), killed(p)) for m in METHODS for p in POINTS[m]],
    *[(f"killed inside {w}, {'with' if g else 'without'} its git", ("careful", "plumb"), in_git(w, g)) for w in ("pre-commit", "reference-transaction") for g in (True, False)],
    ("killed after the branch moved, then a person removes index.lock", ONLY, lock_removed),
    ("killed after the branch moved, then a person commits", ("careful", "plumb"), person_first(False)),
    ("the same, and the person removes index.lock first", ONLY, person_first(True)),
    ("killed at random moments", ("careful", "plumb"), random_kills),
    ("take back after later writes", ONLY, take_back),
    ("take back a new page", ONLY, take_back_new),
    ("take back when the page changed later", ONLY, take_back_late),
]


def main():
    os.makedirs(TMP)
    fresh("first")
    jobs = [(i, name, m, f) for i, (name, ms, f) in enumerate(CASES) for m in ms if WORD in name]

    def one(job):
        i, name, m, f = job
        try:
            f(m, fresh(f"{i:02}-{m}"), name)
        except Exception as e:
            record(name, m, "", [f"harness: {type(e).__name__} {e}"])

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, jobs))
    order = {(name, m): i for i, name, m, _ in jobs}
    for case, method, outcome, bad in sorted(results, key=lambda r: (order[r[0], r[1]], METHODS.index(r[1]))):
        print(f"| {case} | {method} | {'FAIL' if bad else 'pass'} | {outcome}{' -- ' + '; '.join(bad[:3]) if bad else ''} |")
    for m in METHODS:
        mine = [r for r in results if r[1] == m]
        print(f"{m}: {sum(not r[3] for r in mine)} of {len(mine)} pass")


main()

"""Holdout checks: written from the intents and the ADRs before the program exists. Its builder never reads this folder."""
import collections
from pathlib import Path

import pytest

import harbor as joplin
from joplin_ref import CLIENT
from refs import REPO, Box

SOURCES = {"live": "a real program runs beside kb", "recorded": "recorded real data", "spec": "a published text", "rule": "only our own rule"}


def pytest_configure(config):
    for name, what in SOURCES.items():
        config.addinivalue_line("markers", f"{name}: the expected answer comes from: {what}")
    # Temp files stay in the repository's own ./tmp.
    if not config.option.basetemp:
        (REPO / "tmp").mkdir(exist_ok=True)
        config.option.basetemp = REPO / "tmp" / "holdout"


def pytest_collection_modifyitems(items):
    for item in items:
        named = [m.name for m in item.iter_markers() if m.name in SOURCES]
        if len(named) != 1:
            raise pytest.UsageError(f"{item.nodeid} names {len(named)} sources of truth, not one")
        item.user_properties.append(("source", named[0]))


def pytest_terminal_summary(terminalreporter):
    """How many checks rest on each source. One that did not run is never counted as passed."""
    count = collections.Counter()
    for state in ("passed", "failed", "error", "skipped"):
        for r in terminalreporter.stats.get(state, []):
            # A whole file that did not run has no properties.
            count[dict(getattr(r, "user_properties", ())).get("source", "file"), "not run" if state == "skipped" else state] += 1
    for s in SOURCES:
        said = ", ".join(f"{n} {state}" for (t, state), n in sorted(count.items(), key=str) if t == s)
        terminalreporter.write_line(f"{s:9} {said or 'none'}")
    if lost := count["file", "not run"]:
        terminalreporter.write_line(f"NOT RUN: {lost} whole files, with all their checks")


@pytest.fixture
def box(tmp_path):
    return Box(Path(tmp_path).resolve())


@pytest.fixture
def sit(box):
    """Sit down at kb: sit("open", "sea/tides", cols=80). Every program started so is stopped at the end."""
    from browse import Browser  # It needs pyte, and the checks of the other phases do not.
    started = []

    def start(*args, **how):
        started.append(Browser(box, *args, **how))
        return started[-1]

    yield start
    for t in started:
        t.close()


@pytest.fixture(scope="session")
def harbor(tmp_path_factory):
    """One running Joplin for all checks, since a start costs seconds. A check makes notes of its own in it, under names of its own."""
    if not CLIENT.exists():
        pytest.skip(f"not run: the reference {CLIENT} is not here")
    h = joplin.Harbor(Path(tmp_path_factory.mktemp("harbor")).resolve() / "live")
    with h.server():
        joplin.fill(h)
        h.still = joplin.stopped(h, h.dir.parent / "still")
        # The truth about the notes that are not left out: Joplin's own export of that copy.
        h.raw = joplin.raw_export(joplin.copy(h.still, h.dir.parent / "exporter"), h.dir.parent / "raw")
        yield h


@pytest.fixture
def still(harbor):
    """The filled profile with no client running. No check changes it."""
    before = joplin.stat(harbor.still.data)
    yield harbor.still
    assert joplin.stat(harbor.still.data) == before, "the profile is not the same to the byte"

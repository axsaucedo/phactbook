"""Counts the checks by where their expected answer comes from, as the last line of a run. A pytest plugin, so tests/ and holdout/ share it."""
import os
from collections import Counter

SOURCES = ("live", "recorded", "spec", "rule")
source, passed, absent = {}, Counter(), Counter()


def pytest_collection_modifyitems(items):
    for item in items:
        marks = [s for s in SOURCES if item.get_closest_marker(s)]
        source[item.nodeid] = marks[0] if len(marks) == 1 else "without one source"


def pytest_runtest_logreport(report):
    if report.when == "call" and report.passed:
        passed[source[report.nodeid]] += 1
    elif report.skipped:
        # a skip is a reference that is not there; it must never look like a pass
        absent[report.longrepr[2].removeprefix("Skipped: ")] += 1


def pytest_sessionfinish(session):
    if "without one source" in source.values() and session.exitstatus == 0:
        session.exitstatus = 1
    # make test-all wants every reference. Only a real base has no default.
    if os.environ.get("KB_ALL") and session.exitstatus == 0 and any("KB_REAL_BASE" not in why for why in absent):
        session.exitstatus = 1


def pytest_unconfigure():
    if not source:
        return
    counts = [f"{passed[s]} {s}" for s in SOURCES]
    if n := sum(s == "without one source" for s in source.values()):
        counts.append(f"{n} WITHOUT ONE SOURCE")
    missing = "; ".join(f"{why} ({n})" for why, n in absent.items()) or "nothing"
    print(f"passed by source of truth: {', '.join(counts)}. Not run: {missing}.")

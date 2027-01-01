"""The last lines of make test-all. Adds up what each part left in tmp/all, and counts apart from it how many checks there are."""
import re
import subprocess
import sys
from collections import Counter
from html import unescape
from pathlib import Path

LEFT = Path("tmp/all")
KEYS = ("tests", "failures", "errors", "skipped")


def main(parts):
    ran, absent, bad, worst = dict.fromkeys(KEYS, 0), Counter(), [], 0
    for part in parts:
        code, log, xml = (LEFT / f"{part.replace('/', '-')}.{end}" for end in ("code", "log", "xml"))
        ended = int(code.read_text()) if code.is_file() else 1
        # pytest writes the counts of a part into the first tag. In a text of a check a < is always escaped.
        text = xml.read_text() if xml.is_file() else ""
        tag = re.search(r"<testsuite [^>]*>", text)
        absent.update(unescape(why) for why in re.findall(r'<skipped [^>]*message="([^"]*)"', text))
        for key in KEYS if tag else ():
            ran[key] += int(re.search(rf' {key}="(\d+)"', tag[0])[1])
        if ended or not tag:
            worst = max(worst, ended or 1)
            bad.append(part)
            print(f"\n== {part}, exit code {ended}\n{log.read_text() if log.is_file() else 'it never began'}")
    there, held = 0, set()
    for folder in ("tests", "holdout"):
        listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-p", "no:cacheprovider", folder], capture_output=True, text=True)
        checks = [line for line in listed.stdout.splitlines() if "::" in line]
        there += len(checks)
        held |= {line.split("::")[0] for line in checks}
        worst = max(worst, abs(listed.returncode))  # below 0 when a signal ended it
    for part in parts:
        if part != "timed" and part not in held:
            worst = worst or 1
            print(f"red: {part} holds no check")
    failed = ran["failures"] + ran["errors"]
    if ran["tests"] != there:
        worst = worst or 1
        print(f"{ran['tests']} checks came to an end, but there are {there}")
    missing = ": " + "; ".join(f"{why} ({n})" for why, n in absent.items()) if absent else ""
    for part in bad:
        print(f"red: {part}, tmp/all/{part.replace('/', '-')}.log")
    print(f"test-all: {len(parts)} parts, {there} checks: {ran['tests'] - failed - ran['skipped']} passed, {failed} failed, "
          f"{ran['skipped']} not run{missing}. Exit code {worst}")
    return worst


sys.exit(main(sys.argv[1:]))

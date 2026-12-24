"""CPU time and memory of idle programs: idle.py SECONDS BASE PROGRAM..."""
import os, subprocess, sys, time
from term import Term

secs, base = int(sys.argv[1]), sys.argv[2]
ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "TERM": "xterm-256color", "LANG": "en_US.UTF-8"}


def used(t):
    return subprocess.run(["/bin/ps", "-o", "time=,rss=", "-p", str(t.p.pid)], capture_output=True, text=True).stdout.split()


terms = {p: Term([p, base], env=ENV) for p in sys.argv[3:]}
for t in terms.values():
    t.see("50 pages")
    t.press("\r")  # the page of 5,000 lines is open
before = {p: (used(t), len(t.raw)) for p, t in terms.items()}
end = time.monotonic() + secs
while time.monotonic() < end:
    time.sleep(min(5, max(0, end - time.monotonic())))
for p, t in terms.items():
    while t.pump(0):
        pass
    (cpu0, rss0), sent = before[p]
    wrote = len(t.raw) - sent
    cpu1, rss1 = used(t)
    t.send("q")
    # The exact total comes from the kernel when the program ends. ps shows hundredths only.
    pid = 0
    while not pid:
        t.pump(0.1)
        pid, _, r = os.wait4(t.p.pid, os.WNOHANG)
    print(f"{os.path.basename(p)}: ps CPU {cpu0} then {cpu1}, RSS {rss0} then {rss1} KB, wrote {wrote} bytes while idle; "
          f"whole life {(r.ru_utime + r.ru_stime) * 1000:.1f} ms CPU, {r.ru_nvcsw} + {r.ru_nivcsw} context switches", flush=True)

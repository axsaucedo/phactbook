"""The look: exact colours, a selection that moves without holding up a key, its cost and its rest.
look_check.py PROGRAM BASE. The colours come from the owner's docs/look.md for phactory."""
import ctypes, os, statistics, sys, time
from term import Term

prog, base = (os.path.abspath(a) for a in sys.argv[1:3])
ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "TERM": "xterm-256color", "LANG": "en_US.UTF-8"}
NEON, DEEP, SELECT, GROUND = "b82cff", "370d4d", "32224d", "10081c"
failed = []


class Usage(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in
                ("user", "system", "idle_wakes", "wakes", "pageins", "wired", "resident", "footprint", "start", "exit")]


class Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
base_time = Timebase()
lib.mach_timebase_info(ctypes.byref(base_time))


def usage(pid):
    """CPU milliseconds and wake-ups so far, from the kernel."""
    u = Usage()
    assert lib.proc_pid_rusage(pid, 0, ctypes.byref(u)) == 0
    return (u.user + u.system) * base_time.numer / base_time.denom / 1e6, u.idle_wakes + u.wakes


def check(what, good, note=""):
    failed.extend([] if good else [what])
    print("ok  " if good else "FAIL", what, note, flush=True)


def cell(t, x, y):
    return t.screen.buffer[y][x]


def grounds(t):
    return [cell(t, 5, y).bg for y in range(1, 29)]


def still_at(t, n, ground):
    want = [SELECT if y == n else ground for y in range(28)]
    t.wait(lambda: grounds(t) == want, f"the selection at rest on row {n}")


def start(**more):
    t = Term([prog, base], env={**ENV, **more})
    t.see("1 of 50")
    return t


t = start(PH_PANE="p1")
check("title in neon on the deep ground", {(cell(t, x, 0).fg, cell(t, x, 0).bg) for x in range(30)} == {(NEON, DEEP)})
check("selected row on its ground, at rest", grounds(t) == [SELECT] + ["default"] * 27)
check("line at rest is not neon", {cell(t, 30, y).fg for y in range(29)} == {"544078"})
t.press("\r")
check("line of the focused page in neon", {cell(t, 30, y).fg for y in range(29)} == {NEON})
check("the page's title in neon", cell(t, 31, 0).fg == NEON and cell(t, 31, 1).fg == "ded4f0")
t.press("h")

seen, n0 = set(), t.frames()
began = time.monotonic()
t.send("jjjjjjjjjj")
t.see("11 of 50")
told = time.monotonic() - began
while grounds(t) != [SELECT if y == 10 else "default" for y in range(28)]:
    t.pump(1)
    seen.add(tuple(grounds(t)))
arrived = time.monotonic() - began
check("ten keys at once are all taken before the move ends", told < arrived, f"told after {told * 1000:.0f} ms, at rest after {arrived * 1000:.0f} ms, {t.frames() - n0} frames, {len(seen)} different pictures")

late = []
for n in range(20):
    key, row = ("j", 11) if n % 2 == 0 else ("k", 10)
    began = time.monotonic()
    t.send(key)
    t.see(f"{row + 1} of 50")
    late.append((time.monotonic() - began) * 1000)
check("a key during a move shows at once", statistics.median(late) < 50, f"median {statistics.median(late):.1f} ms, worst {max(late):.1f} ms")
still_at(t, 10, "default")

cpu, wakes = usage(t.p.pid)
n0, sent = t.frames(), len(t.raw)
for n in range(40):
    t.send("j" if n % 2 == 0 else "k")
    still_at(t, 11 if n % 2 == 0 else 10, "default")
cpu1, wakes1 = usage(t.p.pid)
print(f"note one move: {(cpu1 - cpu) / 40:.2f} ms CPU, {(t.frames() - n0) / 40:.1f} frames, {(len(t.raw) - sent) / 40:.0f} bytes, {(wakes1 - wakes) / 40:.1f} wake-ups")
t.pump(0.5)
cpu, wakes = usage(t.p.pid)
sent = len(t.raw)
end = time.monotonic() + 60
while time.monotonic() < end:
    t.pump(end - time.monotonic())
cpu1, wakes1 = usage(t.p.pid)
check("60 seconds of rest after a move", (wakes1 - wakes, len(t.raw) - sent) == (0, 0), f"{wakes1 - wakes} wake-ups, {cpu1 - cpu:.3f} ms CPU, {len(t.raw) - sent} bytes")
t.close()

t = start()
check("outside ph the title turns: purple, then towards blue", cell(t, 0, 0).fg == "a870ff" and cell(t, 28, 0).fg == "8087c3", f"{cell(t, 0, 0).fg} {cell(t, 28, 0).fg}")
check("outside ph the ground is very dark purple", grounds(t) == [SELECT] + [GROUND] * 27)
check("outside ph no neon signal colour is sent", b"184;44;255" not in t.raw and b"55;13;77" not in t.raw)
t.close()
print("failed:", failed)

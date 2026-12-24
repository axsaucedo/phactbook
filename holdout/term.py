"""Drive a full-screen program in a pseudo-terminal and read its screen, colours included. From spike 07, with more to see."""
import copy, ctypes, fcntl, os, pty, re, select, signal, struct, subprocess, termios, time

import pytest

pyte = pytest.importorskip("pyte", reason="not run: pyte is not here, it belongs into pyproject.toml")
from wcwidth import iter_graphemes, wcswidth  # pyte brings it along

FRAME_ON, FRAME_OFF = b"\x1b[?2026h", b"\x1b[?2026l"


class Screen(pyte.Screen):
    """pyte drops the rest of a text after a joiner or a selector, gives a flag four cells, and its display fails on
    half a wide character. Here one visible character is one cluster, as the programs and ph count it."""

    def draw(self, data):
        if data.isascii():
            return super().draw(data)
        for g in iter_graphemes(data):
            if len(g) == 1:
                super().draw(g)
                continue
            wide = wcswidth(g) == 2
            super().draw("\N{IDEOGRAPHIC SPACE}" if wide else "x")
            row, x = self.buffer[self.cursor.y], self.cursor.x - 1 - wide
            row[x] = row[x]._replace(data=g)

    def set_mode(self, *modes, **kw):
        # pyte has one screen only. The second one starts empty, and ratatui relies on that.
        if 1049 in modes and kw.get("private"):
            self.main = copy.deepcopy(self.buffer)
            self.erase_in_display(2)
        super().set_mode(*modes, **kw)

    def reset_mode(self, *modes, **kw):
        if 1049 in modes and kw.get("private") and hasattr(self, "main"):
            self.buffer = self.main
            del self.main
            self.dirty.update(range(self.lines))
        super().reset_mode(*modes, **kw)

    def select_graphic_rendition(self, *attrs, private=False, **kw):
        # vim asks for something with a private form of this code, and pyte would fail on it.
        if not private:
            super().select_graphic_rendition(*attrs, **kw)

    @property
    def display(self):
        rows = []
        for y in range(self.lines):
            row, x, out = self.buffer[y], 0, ""
            while x < self.columns:
                cell = row[x].data or " "
                out += cell
                x += 2 if wcswidth(cell) == 2 else 1
            rows.append(out)
        return rows


class Term:
    def __init__(self, argv, cols=100, rows=30, env=None, cwd=None):
        self.master, self.slave = pty.openpty()
        self.size(cols, rows)
        # Read at our own end: macOS revokes the other one when the program ends.
        self.modes = termios.tcgetattr(self.master)
        self.screen = Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        # A real terminal answers when a program asks where the cursor is or what it is talking to.
        self.screen.write_process_input = self.send
        self.raw, self.last = b"", time.monotonic()  # last: when the program last wrote something
        # A named environment and not ours: nothing of the owner's reaches the program or its editor.
        self.p = subprocess.Popen(argv, stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env, cwd=cwd,
                                  start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))

    def size(self, cols, rows):
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def resize(self, cols, rows):
        n = self.frames()
        self.screen.resize(rows, cols)
        self.size(cols, rows)
        return n

    def pump(self, secs):
        """Sleep until the program writes or secs pass, and take in what it wrote."""
        if not select.select([self.master], [], [], secs)[0]:
            return False
        try:
            data = os.read(self.master, 65536)
        except OSError:  # Linux says the end this way.
            return False
        if not data:  # macOS takes the terminal away when its first program ends, and then every read is empty.
            return False
        self.raw += data
        self.last = time.monotonic()
        self.stream.feed(data)
        return True

    def frames(self):
        return self.raw.count(FRAME_OFF)

    def wait(self, true, what="", timeout=30):
        """Until true() holds on a whole frame. It wakes on output, so it never sleeps blindly."""
        end = time.monotonic() + timeout
        while not (self.raw.rfind(FRAME_ON) <= self.raw.rfind(FRAME_OFF) and true()):
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"{what or 'condition'} not met in {timeout} s. The screen:\n{self.text()}")
            if not self.pump(min(left, 0.5)) and self.p.poll() is not None:
                raise EOFError(f"the program ended with {self.p.returncode} before {what or 'condition'}:\n{self.text()}")

    def see(self, text, timeout=30):
        self.wait(lambda: text in self.text(), repr(text), timeout)

    def quiet(self, secs=0.3, timeout=30):
        """Until the program has written nothing for secs. For what may take several frames, as a movement does."""
        end, since = time.monotonic() + timeout, time.monotonic()
        while time.monotonic() - max(self.last, since) < secs:
            assert time.monotonic() < end, f"the program never comes to rest:\n{self.text()}"
            self.pump(secs / 4)

    def until(self, true, what, timeout=60):
        """Until true() holds, for what is not on the screen, as a commit. The program is read on meanwhile."""
        end = time.monotonic() + timeout
        while not true():
            if time.monotonic() > end:
                raise TimeoutError(f"{what} did not happen in {timeout} s. The screen:\n{self.text()}")
            self.pump(0.1)

    def send(self, data):
        os.write(self.master, data.encode())

    def press(self, *keys):
        """Send keys one by one, each after the frame the last one caused. Then the screen is settled."""
        for k in keys:
            n = self.frames()
            self.send(k)
            self.wait(lambda: self.frames() > n, f"a frame after {k!r}")

    def text(self):
        return "\n".join(self.screen.display)

    def end(self, timeout=30):
        """Wait for the program to end and return its exit code."""
        stop = time.monotonic() + timeout
        while self.p.poll() is None and time.monotonic() < stop:
            self.pump(0.1)
        while self.pump(0):
            pass
        return self.p.poll()

    def modes_left(self):
        """Every private mode that the program ever touched, and whether it is on now."""
        now = {}
        for names, how in re.findall(rb"\x1b\[\?([\d;]+)([hl])", self.raw):
            now.update({int(n): how == b"h" for n in names.split(b";")})
        return now

    def restored(self):
        """What is wrong with the terminal that the program leaves. Empty is right: line mode as before, main screen, cursor
        shown, and nothing on that was off, as reports of the focus, of the mouse or of a paste."""
        shown_from_the_start = {7, 25}
        wrong = [f"mode {n} is {'on' if on else 'off'}" for n, on in sorted(self.modes_left().items()) if on != (n in shown_from_the_start)]
        if termios.tcgetattr(self.master) != self.modes:
            wrong.append("the line mode is not as before")
        if self.raw.count(b"\x1b[>1u") > self.raw.count(b"\x1b[<1u") + self.raw.count(b"\x1b[<u"):
            wrong.append("the keyboard still speaks another protocol")
        return wrong

    # What stands where. Colours are six hex digits, or "default".

    def cells(self):
        """All cells as (x, y, cell). The second half of a wide letter has no letter of its own."""
        return [(x, y, self.screen.buffer[y][x]) for y in range(self.screen.lines) for x in range(self.screen.columns)]

    def runs(self, ground):
        """The texts that stand on this ground, one for each unbroken run of cells, from the top."""
        got = []
        for y in range(self.screen.lines):
            out = None
            for x in range(self.screen.columns + 1):
                cell = self.screen.buffer[y][x] if x < self.screen.columns else None
                if cell and cell.bg == ground:
                    out = (out or "") + cell.data
                elif out is not None:
                    got.append(out)
                    out = None
        return got

    def where(self, text):
        """The cells (x, y) at which text begins, by what the terminal shows and not by counting letters."""
        got = []
        for y in range(self.screen.lines):
            row = [(x, self.screen.buffer[y][x].data) for x in range(self.screen.columns)]
            line, starts = "", []
            for x, data in row:
                starts += [x] * len(data)
                line += data
            got += [(starts[m.start()], y) for m in re.finditer(re.escape(text), line)]
        return got

    def close(self):
        if self.p.poll() is None:
            os.killpg(self.p.pid, signal.SIGKILL)
            # Read on: macOS does not let a program finish ending while its output lies unread.
            self.end()
        os.close(self.master)
        os.close(self.slave)


class Usage(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in
                ("user", "system", "idle_wakes", "wakes", "pageins", "wired", "resident", "footprint", "start", "exit")]


def wakes(pid):
    """How often the process has woken up so far, by the kernel's own count."""
    u = Usage()
    assert ctypes.CDLL("/usr/lib/libSystem.B.dylib").proc_pid_rusage(pid, 0, ctypes.byref(u)) == 0
    return u.idle_wakes + u.wakes

"""Drive a full-screen program in a pseudo-terminal and read its screen. Needs pyte."""
import copy, fcntl, os, pty, select, signal, struct, subprocess, termios, time
import pyte
from wcwidth import iter_graphemes, wcswidth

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

    def select_graphic_rendition(self, *attrs, private=False):
        # vim asks for its keys with a private form of this, which no terminal takes for a colour.
        if not private:
            super().select_graphic_rendition(*attrs)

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
    def __init__(self, argv, cols=100, rows=30, env=None):
        self.master, self.slave = pty.openpty()
        self.size(cols, rows)
        # Read at our own end: macOS revokes the other one when the program ends.
        self.modes = termios.tcgetattr(self.master)
        self.screen = Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        # A real terminal answers when a program asks where the cursor is or what it is talking to.
        self.screen.write_process_input = self.send
        self.raw = b""
        # A named environment and not ours: nothing of the owner's reaches the program or its editor.
        self.p = subprocess.Popen(argv, stdin=self.slave, stdout=self.slave, stderr=self.slave, env=env,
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
        data = os.read(self.master, 65536)
        if not data:  # macOS takes the terminal away when its first program ends, and then every read is empty.
            return False
        self.raw += data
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

    def restored(self):
        """What a terminal is left with: line mode as before, main screen, cursor shown."""
        def last_off(on, off):
            return self.raw.rfind(off) > self.raw.rfind(on)
        return {
            "modes": termios.tcgetattr(self.master) == self.modes,
            "main screen": last_off(b"\x1b[?1049h", b"\x1b[?1049l"),
            "cursor": last_off(b"\x1b[?25l", b"\x1b[?25h"),
        }

    def close(self):
        if self.p.poll() is None:
            os.killpg(self.p.pid, signal.SIGKILL)
            # Read on: macOS does not let a program finish ending while its output lies unread.
            self.end()
        os.close(self.master)
        os.close(self.slave)

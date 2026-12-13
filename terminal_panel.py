import os
import pty
import fcntl
import termios
import struct
import signal
import codecs
import pyte
from PySide6.QtCore import Qt, QSocketNotifier, Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit

class TerminalView(QPlainTextEdit):
    typed = Signal(bytes)
    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier and mods & Qt.KeyboardModifier.ShiftModifier:
            if key == Qt.Key.Key_C:
                self.copy()
                return
            if key == Qt.Key.Key_V:
                from PySide6.QtWidgets import QApplication
                self.typed.emit(QApplication.clipboard().text().encode())
                return
        mapping = {Qt.Key.Key_Return: b'\r', Qt.Key.Key_Enter: b'\r',
                   Qt.Key.Key_Backspace: b'\x7f', Qt.Key.Key_Tab: b'\t',
                   Qt.Key.Key_Escape: b'\x1b', Qt.Key.Key_Up: b'\x1b[A',
                   Qt.Key.Key_Down: b'\x1b[B', Qt.Key.Key_Right: b'\x1b[C',
                   Qt.Key.Key_Left: b'\x1b[D', Qt.Key.Key_Delete: b'\x1b[3~',
                   Qt.Key.Key_Home: b'\x1b[H', Qt.Key.Key_End: b'\x1b[F'}
        if mods & Qt.KeyboardModifier.ControlModifier and Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            self.typed.emit(bytes([key - Qt.Key.Key_A + 1]))
        elif key in mapping:
            self.typed.emit(mapping[key])
        elif event.text():
            self.typed.emit(event.text().encode())

class TerminalPanel(QWidget):
    to_chat = Signal(str, int)
    def __init__(self, cwd=None):
        super().__init__()
        self.initial_cwd = cwd or os.getcwd()
        self.output_log = ''
        self.copied_offset = 0
        self.pending = False
        self.fd = None
        self.pid = None
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.screen = pyte.HistoryScreen(100, 25, history=3000)
        self.stream = pyte.Stream(self.screen)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Terminal — Bash"))
        bar.addStretch()
        self.send_button = QPushButton("New → ChatGPT")
        self.send_button.clicked.connect(self.send_new)
        bar.addWidget(self.send_button)
        layout.addLayout(bar)
        self.view = TerminalView()
        self.view.setReadOnly(True)
        self.view.setFont(QFont("Monospace", 10))
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.typed.connect(self.write)
        layout.addWidget(self.view)
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self.start()

    def start(self):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(self.initial_cwd if os.path.isdir(self.initial_cwd) else os.path.expanduser("~"))
            os.environ["TERM"] = "xterm"
            os.execvp("bash", ["bash", "-i"])
        os.set_blocking(self.fd, False)
        self.notifier = QSocketNotifier(self.fd, QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)
        self.resize_terminal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_terminal()

    def resize_terminal(self):
        if self.fd is None:
            return
        metrics = self.view.fontMetrics()
        cols = max(10, self.view.viewport().width() // max(1, metrics.horizontalAdvance("M")))
        rows = max(2, self.view.viewport().height() // max(1, metrics.height()))
        self.screen.resize(lines=rows, columns=cols)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def write(self, data):
        if self.fd is not None:
            try:
                os.write(self.fd, data)
            except OSError:
                pass

    def read(self, *_):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.notifier.setEnabled(False)
            return
        decoded = self.decoder.decode(data)
        self.output_log += decoded
        self.stream.feed(decoded)
        history = ["".join(line[x].data for x in range(self.screen.columns)).rstrip() for line in self.screen.history.top]
        self.view.setPlainText("\n".join(history + self.screen.display))
        cursor = self.view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, len(history) + self.screen.cursor.y)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, self.screen.cursor.x)
        self.view.setTextCursor(cursor)
        self.view.ensureCursorVisible()

    def working_directory(self):
        try:
            return os.readlink(f'/proc/{self.pid}/cwd') if self.pid else self.initial_cwd
        except OSError:
            return self.initial_cwd

    def stage_code(self, code):
        if self.fd is None:
            return
        code = code.replace('\r\n', '\n').replace('\r', '\n')
        if any((ord(ch) < 32 and ch not in '\n\t') or ord(ch) == 127 for ch in code):
            return
        self.write(b'\x1b[200~' + code.rstrip('\n').encode('utf-8') + b'\x1b[201~')
        self.view.setFocus()

    def send_new(self):
        if self.pending:
            return
        import re
        end = len(self.output_log)
        raw = self.output_log[self.copied_offset:end]
        clean = re.sub(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)', '', raw)
        clean = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', clean)
        clean = clean.replace('\r\n', '\n').replace('\r', '\n')
        clean = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', clean)
        if not clean.strip():
            return
        self.pending = True
        self.send_button.setEnabled(False)
        self.to_chat.emit(clean, end)

    def acknowledge(self, end, success):
        if success:
            self.copied_offset = end
        self.pending = False
        self.send_button.setEnabled(True)

    def stop(self):
        if self.fd is not None:
            self.notifier.setEnabled(False)
            os.close(self.fd)
            self.fd = None
        if self.pid:
            try:
                os.kill(self.pid, signal.SIGHUP)
                os.waitpid(self.pid, os.WNOHANG)
            except (ProcessLookupError, ChildProcessError):
                pass
            self.pid = None

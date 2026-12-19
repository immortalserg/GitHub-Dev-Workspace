from ui_icons import icon_button
from i18n import tr, language
import os
import sys
import subprocess
import pty
import fcntl
import termios
import struct
import signal
import codecs
import pyte
from PySide6.QtCore import Qt, QSocketNotifier, Signal, QSettings, QTimer
from PySide6.QtGui import QFont, QTextCursor, QTextCharFormat, QColor, QFontDatabase
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QFontDialog, QMessageBox

class TerminalView(QPlainTextEdit):
    typed = Signal(bytes)
    zoom_requested = Signal(int)
    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            super().wheelEvent(event)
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
    LOG_LIMIT = 2_000_000
    def __init__(self, cwd=None):
        super().__init__()
        self.initial_cwd = cwd or os.getcwd()
        self.output_log = ''
        self.copied_offset = 0
        self.pending = False
        self.fd = None
        self.pid = None
        self.bracketed_paste = False
        self.mode_tail = b''
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.screen = pyte.HistoryScreen(100, 25, history=3000)
        self.stream = pyte.Stream(self.screen)
        self.render_timer = QTimer(self)
        self.render_timer.setSingleShot(True)
        self.render_timer.setInterval(40)
        self.render_timer.timeout.connect(self.render)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        bar.addWidget(QLabel(tr("Terminal — Bash")))
        bar.addStretch()
        self.send_button = icon_button(tr("New → ChatGPT"))
        self.send_button.clicked.connect(self.send_new)
        self.clear_button = icon_button(tr("Clear terminal"))
        self.clear_button.clicked.connect(self.clear_terminal)
        bar.addWidget(self.clear_button)
        bar.addWidget(self.send_button)
        layout.addLayout(bar)
        self.view = TerminalView()
        self.view.setReadOnly(True)
        self.view.setUndoRedoEnabled(False)
        self.font_settings = QSettings("ImmortalSerg", "GitHubDevWorkspace")
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(10)
        saved = self.font_settings.value("terminal_font", "")
        if saved:
            font.fromString(saved)
        self.view.setFont(font)
        self.view.zoom_requested.connect(self.zoom_font)
        font_button = icon_button(tr("Font…"))
        font_button.clicked.connect(self.choose_font)
        bar.insertWidget(1, font_button)
        self.view.setStyleSheet("QPlainTextEdit { background: #15181d; color: #e4e7eb; }")
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.typed.connect(self.write)
        layout.addWidget(self.view)
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self.start()

    def clear_terminal(self):
        if self.pending:
            return
        self.render_timer.stop()
        self.output_log = ''
        self.copied_offset = 0
        self.screen.erase_in_display(3)
        self.screen.erase_in_display(2)
        self.screen.cursor_position()
        self.render()
        # Redraw the Bash prompt without executing or interrupting a command.
        if self.fd is not None and self.bracketed_paste:
            try:
                if os.tcgetpgrp(self.fd) == self.pid:
                    self.write(b'\x0c')
            except OSError:
                pass
        self.view.setFocus()

    def choose_font(self):
        ok, font = QFontDialog.getFont(self.view.font(), self, tr("Terminal font"), QFontDialog.FontDialogOption.MonospacedFonts)
        if ok:
            self.apply_font(font)

    def zoom_font(self, delta):
        font = self.view.font()
        font.setPointSize(max(6, min(32, font.pointSize() + delta)))
        self.apply_font(font)

    def apply_font(self, font):
        self.view.setFont(font)
        self.font_settings.setValue("terminal_font", font.toString())
        QTimer.singleShot(0, self.resize_terminal)

    def start(self):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(self.initial_cwd if os.path.isdir(self.initial_cwd) else os.path.expanduser("~"))
            os.environ["TERM"] = "xterm-256color"
            # OpenSSH protocol keepalives for this workspace only. No shell
            # input is sent to the remote PTY; ~/.ssh/config is not modified.
            # An existing user function is preserved. "command ssh" bypasses
            # these defaults when a connection needs custom options.
            os.environ.setdefault("BASH_FUNC_ssh%%",
                '() { command ssh -o ServerAliveInterval=30 -o ServerAliveCountMax=6 "$@"; }')
            bash = next((p for p in ("/opt/homebrew/bin/bash", "/usr/local/bin/bash") if sys.platform == "darwin" and os.access(p, os.X_OK)), "bash")
            os.execvp(bash, [bash, "-i"])
        os.set_blocking(self.fd, False)
        self.notifier = QSocketNotifier(self.fd, QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)
        self.resize_terminal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.resize_terminal)

    def resize_terminal(self):
        if self.fd is None:
            return
        metrics = self.view.fontMetrics()
        cols = max(10, self.view.viewport().width() // max(1, metrics.horizontalAdvance("M")))
        rows = max(2, self.view.viewport().height() // max(1, metrics.height()))
        if (rows, cols) == (self.screen.lines, self.screen.columns):
            return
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
            self.stop()
            return
        import re
        modes = self.mode_tail + data
        for match in re.finditer(rb'\x1b\[\?2004([hl])', modes):
            if match.end() > len(self.mode_tail):
                self.bracketed_paste = match.group(1) == b'h'
        self.mode_tail = modes[-8:]
        decoded = self.decoder.decode(data)
        self.output_log += decoded
        self.trim_output()
        self.stream.feed(decoded)
        if not self.render_timer.isActive():
            self.render_timer.start()

    def render(self):
        history = list(self.screen.history.top)
        lines = history + [self.screen.buffer[y] for y in range(self.screen.lines)]
        scroll = self.view.verticalScrollBar()
        old_scroll = scroll.value()
        follow = old_scroll >= scroll.maximum() - 2
        document = self.view.document()
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.removeSelectedText()
        palette = {"black":"#20242b","red":"#ef6666","green":"#86d98a","brown":"#e6c36a","yellow":"#e6c36a","blue":"#82aaff","magenta":"#d99af5","cyan":"#75d9df","white":"#e4e7eb","brightblack":"#777f89","brightred":"#ff8888","brightgreen":"#a5efa5","brightyellow":"#ffe08a","brightblue":"#a5c7ff","brightmagenta":"#efb4ff","brightcyan":"#a5f4f4","brightwhite":"#ffffff"}
        def color(value, default):
            if value == "default":
                return QColor(default)
            result = QColor(palette.get(value, "#" + value if len(value) == 6 else value))
            return result if result.isValid() else QColor(default)
        formats = {}
        for index, line in enumerate(lines):
            if index:
                cursor.insertBlock()
            previous = None
            chunk = []
            for x in range(self.screen.columns):
                cell = line[x]
                key = (cell.fg, cell.bg, cell.bold, cell.italics, cell.underscore, cell.strikethrough, cell.reverse)
                if key != previous and chunk:
                    cursor.insertText("".join(chunk), formats[previous])
                    chunk = []
                if key not in formats:
                    fg, bg, bold, italic, underline, strike, reverse = key
                    foreground = color(fg, "#e4e7eb")
                    background = color(bg, "#15181d")
                    fmt = QTextCharFormat()
                    fmt.setForeground(background if reverse else foreground)
                    fmt.setBackground(foreground if reverse else background)
                    fmt.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
                    fmt.setFontItalic(italic)
                    fmt.setFontUnderline(underline)
                    fmt.setFontStrikeOut(strike)
                    formats[key] = fmt
                previous = key
                chunk.append(cell.data)
            if chunk:
                cursor.insertText("".join(chunk), formats[previous])
        cursor.endEditBlock()
        cursor = self.view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, len(history) + self.screen.cursor.y)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, self.screen.cursor.x)
        self.view.setTextCursor(cursor)
        if follow:
            self.view.ensureCursorVisible()
        else:
            scroll.setValue(old_scroll)

    def working_directory(self):
        try:
            if sys.platform == 'darwin' and self.pid:
                result = subprocess.run(['/usr/sbin/lsof', '-a', '-p', str(self.pid), '-d', 'cwd', '-Fn'], capture_output=True, text=True, timeout=2)
                return next((line[1:] for line in result.stdout.splitlines() if line.startswith('n/')), self.initial_cwd)
            return os.readlink(f'/proc/{self.pid}/cwd') if self.pid else self.initial_cwd
        except (OSError, subprocess.TimeoutExpired):
            return self.initial_cwd

    def foreground_is_ssh(self, group):
        try:
            result = subprocess.run(["ps", "-p", str(group), "-o", "comm="],
                                    capture_output=True, text=True, timeout=1)
            return result.returncode == 0 and os.path.basename(result.stdout.strip()) == "ssh"
        except (OSError, subprocess.TimeoutExpired):
            return False

    def stage_code(self, code):
        if self.fd is None:
            return
        code = code.replace('\r\n', '\n').replace('\r', '\n').rstrip('\n')
        if not code or any((ord(ch) < 32 and ch not in '\n\t') or ord(ch) == 127 for ch in code):
            return
        try:
            group = os.tcgetpgrp(self.fd)
        except OSError:
            group = -1
        if group == self.pid and self.bracketed_paste:
            payload = b'\x1b[200~' + code.encode('utf-8') + b'\x1b[201~'
        elif group > 0 and self.foreground_is_ssh(group):
            if ('\n' in code or '\t' in code) and not self.bracketed_paste:
                QMessageBox.warning(self, tr("Terminal"), tr("SSH: remote shell must enable bracketed paste for multiline commands."))
                return
            # The workspace already handles optional command confirmation.
            # SSH fallback sends printable single-line text without Enter.
            try:
                if self.fd is None or os.tcgetpgrp(self.fd) != group or not self.foreground_is_ssh(group):
                    return
            except OSError:
                return
            payload = (b'\x1b[200~' + code.encode('utf-8') + b'\x1b[201~') if self.bracketed_paste else code.encode('utf-8')
        else:
            QMessageBox.warning(self, tr("Terminal"), tr("Wait for the Bash prompt before inserting commands."))
            return
        self.write(payload)
        self.view.setFocus()

    def trim_output(self):
        if self.pending:
            return
        excess = len(self.output_log) - self.LOG_LIMIT
        if excess <= 0:
            return
        # Preserve a visible notice if unsent output must be discarded.
        if excess > self.copied_offset:
            notice = "[Earlier terminal output truncated]\n"
            self.output_log = notice + self.output_log[-(self.LOG_LIMIT - len(notice)):]
            self.copied_offset = 0
        else:
            self.output_log = self.output_log[excess:]
            self.copied_offset -= excess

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
        self.clear_button.setEnabled(False)
        self.to_chat.emit(clean, end)

    def acknowledge(self, end, success):
        if success:
            self.copied_offset = end
        self.pending = False
        self.send_button.setEnabled(True)
        self.clear_button.setEnabled(True)
        self.trim_output()

    def stop(self):
        if self.fd is not None:
            self.notifier.setEnabled(False)
            os.close(self.fd)
            self.fd = None
        self.bracketed_paste = False
        pid, self.pid = self.pid, None
        if not pid:
            return
        try:
            if os.waitpid(pid, os.WNOHANG)[0]:
                return
            os.kill(pid, signal.SIGHUP)
        except (ProcessLookupError, ChildProcessError):
            return

        def reap(attempt=0):
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
                if attempt >= 10:
                    os.kill(pid, signal.SIGKILL)
                QTimer.singleShot(100, lambda: reap(attempt + 1))
            except (ProcessLookupError, ChildProcessError):
                return
        reap()

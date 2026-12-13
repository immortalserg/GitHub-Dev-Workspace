import unittest
from unittest.mock import patch, Mock
from PySide6.QtWidgets import QApplication
from terminal_panel import TerminalPanel

class TerminalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.panel = TerminalPanel()
        self.panel.fd = 42
        self.panel.pid = 123
        self.panel.bracketed_paste = True
        self.panel.write = Mock()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.panel.fd = None
        self.panel.pid = None
        self.panel.deleteLater()

    @patch("terminal_panel.os.tcgetpgrp", return_value=123)
    def test_multiline_staging(self, foreground):
        self.panel.stage_code("echo one\r\necho two\n")
        self.panel.write.assert_called_once_with(b"\x1b[200~echo one\necho two\x1b[201~")

    @patch("terminal_panel.os.tcgetpgrp", return_value=456)
    @patch("terminal_panel.QMessageBox.warning")
    def test_busy_terminal(self, warning, foreground):
        self.panel.stage_code("echo test")
        self.panel.write.assert_not_called()
        warning.assert_called_once()

    @patch("terminal_panel.os.tcgetpgrp", return_value=123)
    @patch("terminal_panel.QMessageBox.warning")
    def test_disabled_paste_mode(self, warning, foreground):
        self.panel.bracketed_paste = False
        self.panel.stage_code("echo test")
        self.panel.write.assert_not_called()

    @patch("terminal_panel.os.tcgetpgrp", return_value=123)
    def test_control_characters(self, foreground):
        self.panel.stage_code("echo test\x1b")
        self.panel.write.assert_not_called()

    def test_incremental_transfer(self):
        received = []
        self.panel.to_chat.connect(lambda text, end: received.append((text, end)))
        self.panel.output_log = "\x1b[32mfirst\x1b[0m\n"
        self.panel.send_new()
        self.assertEqual(received[-1][0], "first\n")
        self.panel.acknowledge(received[-1][1], True)
        self.panel.output_log += "second\n"
        self.panel.send_new()
        self.assertEqual(received[-1][0], "second\n")
        self.panel.acknowledge(received[-1][1], False)
        self.panel.send_new()
        self.assertEqual(received[-1][0], "second\n")

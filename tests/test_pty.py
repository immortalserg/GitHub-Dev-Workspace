import os
import pty
import select
import signal
import tempfile
import time
import unittest
from pathlib import Path

class BashIntegrationTests(unittest.TestCase):
    def test_bracketed_paste(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "executed"
            pid, fd = pty.fork()
            if pid == 0:
                os.environ["TERM"] = "xterm-256color"
                os.environ["INPUTRC"] = "/dev/null"
                os.environ["PS1"] = "TEST> "
                os.execlp("bash", "bash", "--noprofile", "--norc", "-i")
            def read_until(token, timeout=5):
                data = b""
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if select.select([fd], [], [], 0.1)[0]:
                        data += os.read(fd, 65536)
                        if token in data:
                            return data
                self.fail("Expected terminal output: " + repr(token) + "; got " + repr(data))
            try:
                read_until(b"TEST> ")
                os.write(fd, b"bind 'set enable-bracketed-paste on'\r")
                read_until(b"\x1b[?2004h")
                command = ("echo first\n touch '" + str(marker) + "'").encode()
                os.write(fd, b"\x1b[200~" + command + b"\x1b[201~")
                time.sleep(0.3)
                self.assertFalse(marker.exists())
                os.write(fd, b"\r")
                deadline = time.monotonic() + 5
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker.exists())
            finally:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                os.close(fd)
                os.waitpid(pid, 0)

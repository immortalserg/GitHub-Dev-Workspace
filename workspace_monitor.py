import json
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QProcess, QTimer, QSettings, Signal
from PySide6.QtWidgets import QApplication

class WorkspaceMonitor(QObject):
    latest = Signal(str, str, str)
    def __init__(self, targets, parent=None):
        super().__init__(parent)
        self.targets = targets
        self.preferences = QSettings("ImmortalSerg", "GitHubDevWorkspace")
        self.seen = {}
        self.notified = set()
        self.queue = []
        self.process = QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.timer = QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def refresh(self):
        if self.process.state() != QProcess.ProcessState.NotRunning or self.queue:
            return
        self.queue = sorted(set(self.targets()))
        self.next_target()

    def next_target(self):
        if not self.queue:
            return
        self.key = self.queue.pop(0)
        repo, branch = self.key
        args = ["api", "--method", "GET", "repos/" + repo + "/actions/runs", "-f", "per_page=30"]
        if branch:
            args += ["-f", "branch=" + branch]
        self.process.start("gh", args)

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            QTimer.singleShot(0, self.next_target)

    def finished(self, code, _status):
        output = bytes(self.process.readAllStandardOutput())
        self.process.readAllStandardError()
        if not code:
            try:
                runs = json.loads(output)["workflow_runs"]
                self.consume(self.key, runs)
            except (ValueError, KeyError, TypeError):
                pass
        QTimer.singleShot(0, self.next_target)

    def consume(self, key, runs):
        latest = runs[0] if runs else {}
        self.latest.emit(key[0], key[1], latest.get("conclusion") or latest.get("status") or "")
        previous = self.seen.get(key)
        current = {}
        for run in runs:
            ident = (run.get("id"), run.get("run_attempt", 1))
            state = run.get("conclusion") if run.get("status") == "completed" else None
            current[ident] = state
            if previous is None or not state or previous.get(ident) == state:
                continue
            token = (key[0], ident, state)
            if token in self.notified:
                continue
            self.notified.add(token)
            if len(self.notified) > 10000:
                self.notified.pop()
            success = state == "success"
            if not success and state not in ("failure", "timed_out", "action_required"):
                continue
            if not self.preferences.value("notify_success" if success else "notify_failure", True, type=bool):
                continue
            title = "GitHub Actions — " + ("SUCCESS" if success else "FAILED")
            icon = Path(__file__).resolve().parent / "icons" / ("success.svg" if success else "failure.svg")
            message = key[0] + " — " + str(run.get("name") or "Workflow") + " [" + str(run.get("head_branch") or "") + "]"
            if sys.platform == "darwin":
                QProcess.startDetached("/usr/bin/osascript", ["-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", title, message])
            else:
                QProcess.startDetached("notify-send", ["-a", "GitHub Dev Workspace", "-i", str(icon), "-u", "normal" if success else "critical", title, message])
            if self.preferences.value("notify_sound", False, type=bool):
                QApplication.beep()
        self.seen[key] = current


    def stop(self):
        self.timer.stop()
        self.queue.clear()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)

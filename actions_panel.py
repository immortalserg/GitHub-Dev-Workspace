import json
from PySide6.QtCore import QProcess, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem)

class ActionsPanel(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("GitHub Actions"))
        bar = QHBoxLayout()
        self.repo = QLineEdit(settings.value("actions_repo", "immortalserg/GitHub-Dev-Workspace"))
        self.branch = QLineEdit(settings.value("actions_branch", ""))
        self.branch.setPlaceholderText("All branches")
        refresh = QPushButton("Refresh")
        bar.addWidget(self.repo, 3)
        bar.addWidget(self.branch, 1)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        self.status = QLabel("Waiting for GitHub")
        layout.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Status", "Workflow", "Branch", "Updated"])
        self.tree.setRootIsDecorated(False)
        layout.addWidget(self.tree)
        self.tree.itemDoubleClicked.connect(self.open_run)
        self.process = QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(lambda _: self.status.setText(self.process.errorString()))
        self.timer = QTimer(self)
        self.timer.setInterval(10000)
        self.timer.timeout.connect(self.refresh)
        refresh.clicked.connect(self.refresh)
        self.repo.returnPressed.connect(self.refresh)
        self.branch.returnPressed.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def refresh(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        repo = self.repo.text().strip()
        branch = self.branch.text().strip()
        if not repo or repo.count("/") != 1:
            self.status.setText("Enter owner/repository")
            return
        self.settings.setValue("actions_repo", repo)
        self.settings.setValue("actions_branch", branch)
        args = ["api", "--method", "GET", "repos/" + repo + "/actions/runs", "-f", "per_page=30"]
        if branch:
            args += ["-f", "branch=" + branch]
        self.request_key = (repo, branch)
        self.process.start("gh", args)

    def finished(self, code, _status):
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        error = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        if self.request_key != (self.repo.text().strip(), self.branch.text().strip()):
            return
        if code:
            self.status.setText("GitHub error: " + error.strip()[:300])
            return
        try:
            runs = json.loads(output)["workflow_runs"]
        except (ValueError, KeyError, TypeError):
            self.status.setText("Invalid GitHub response")
            return
        self.tree.clear()
        for run in runs:
            state = run.get("conclusion") or run.get("status", "")
            item = QTreeWidgetItem([state, run.get("name") or "", run.get("head_branch") or "", run.get("updated_at") or ""])
            item.setData(0, 256, run.get("html_url", ""))
            from PySide6.QtGui import QColor
            color = "#86efac" if state == "success" else "#fca5a5" if state in ("failure", "timed_out") else "#facc15" if state in ("queued", "in_progress", "waiting") else "#cbd5e1"
            item.setForeground(0, QColor(color))
            self.tree.addTopLevelItem(item)
        self.status.setText(f"{len(runs)} runs · auto refresh 10 s")

    def open_run(self, item, _column):
        url = QUrl(item.data(0, 256) or "")
        if url.scheme() == "https" and url.host() == "github.com":
            QDesktopServices.openUrl(url)

    def stop(self):
        self.timer.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)

import json
from pathlib import Path
from PySide6.QtCore import QProcess, QTimer, QUrl, Signal, QSettings
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QComboBox, QPushButton, QTreeWidget, QTreeWidgetItem, QCheckBox, QApplication)

class ActionsPanel(QWidget):
    latest_changed = Signal(str)
    seen = {}
    notified = set()
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.preferences = QSettings('ImmortalSerg', 'GitHubDevWorkspace')
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("GitHub Actions"))
        bar = QHBoxLayout()
        self.repo = QComboBox()
        self.repo.setEditable(True)
        self.repo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.repo.setEditText(settings.value("actions_repo", "immortalserg/GitHub-Dev-Workspace"))
        self.repo.setMinimumWidth(180)
        reload_repos = QPushButton("↻")
        reload_repos.setToolTip("Reload repositories")
        self.branch = QLineEdit(settings.value("actions_branch", ""))
        self.branch.setPlaceholderText("All branches")
        refresh = QPushButton("Refresh")
        bar.addWidget(self.repo, 3)
        bar.addWidget(reload_repos)
        bar.addWidget(self.branch, 1)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        options = QHBoxLayout()
        for key, label, default in (("notify_success", "Success", True), ("notify_failure", "Errors", True), ("notify_sound", "Sound", False)):
            check = QCheckBox(label)
            check.setChecked(self.preferences.value(key, default, type=bool))
            check.toggled.connect(lambda value, k=key: self.preferences.setValue(k, value))
            options.addWidget(check)
        layout.addLayout(options)
        self.monitor = QProcess(self)
        self.monitor.finished.connect(self.monitor_finished)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(15000)
        self.monitor_timer.timeout.connect(self.monitor_refresh)
        self.monitor_timer.start()
        QTimer.singleShot(0, self.monitor_refresh)
        self.repo_status = QLabel("Loading repositories…")
        self.repo_status.setWordWrap(True)
        layout.addWidget(self.repo_status)
        self.run_id = None
        self.back = QPushButton("← Back to runs")
        self.back.hide()
        self.back.clicked.connect(self.back_to_runs)
        layout.addWidget(self.back)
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
        self.repo.lineEdit().returnPressed.connect(self.back_to_runs)
        self.repo.activated.connect(lambda _: self.back_to_runs())
        self.repo_process = QProcess(self)
        self.repo_process.finished.connect(self.repositories_loaded)
        self.repo_process.errorOccurred.connect(lambda _: self.repo_status.setText(self.repo_process.errorString()))
        reload_repos.clicked.connect(self.load_repositories)
        QTimer.singleShot(0, self.load_repositories)
        self.branch.returnPressed.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def monitor_refresh(self):
        if self.monitor.state() != QProcess.ProcessState.NotRunning:
            return
        repo = self.repo.currentText().strip()
        branch = self.branch.text().strip()
        if repo.count("/") != 1:
            return
        self.monitor_key = (repo, branch)
        args = ["api", "--method", "GET", "repos/" + repo + "/actions/runs", "-f", "per_page=30"]
        if branch:
            args += ["-f", "branch=" + branch]
        self.monitor.start("gh", args)

    def monitor_finished(self, code, _status):
        output = bytes(self.monitor.readAllStandardOutput())
        self.monitor.readAllStandardError()
        if code or self.monitor_key != (self.repo.currentText().strip(), self.branch.text().strip()):
            return
        try:
            runs = json.loads(output)["workflow_runs"]
        except (ValueError, KeyError, TypeError):
            return
        latest = runs[0] if runs else {}
        self.latest_changed.emit(latest.get("conclusion") or latest.get("status") or "")
        key = self.monitor_key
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
            success = state == "success"
            if not success and state not in ("failure", "timed_out", "action_required"):
                continue
            if not self.preferences.value("notify_success" if success else "notify_failure", True, type=bool):
                continue
            title = "GitHub Actions — " + ("SUCCESS" if success else "FAILED")
            icon = Path(__file__).resolve().parent / "icons" / ("success.svg" if success else "failure.svg")
            message = key[0] + " — " + str(run.get("name") or "Workflow") + " [" + str(run.get("head_branch") or "") + "]"
            QProcess.startDetached("notify-send", ["-a", "GitHub Dev Workspace", "-i", str(icon), "-u", "normal" if success else "critical", title, message])
            if self.preferences.value("notify_sound", False, type=bool):
                QApplication.beep()
        self.seen[key] = current

    def load_repositories(self):
        if self.repo_process.state() == QProcess.ProcessState.NotRunning:
            self.repo_process.start("gh", ["api", "--paginate", "user/repos?per_page=100&affiliation=owner,collaborator,organization_member&sort=full_name"])

    def repositories_loaded(self, code, _status):
        output = bytes(self.repo_process.readAllStandardOutput()).decode("utf-8", "replace")
        error = bytes(self.repo_process.readAllStandardError()).decode("utf-8", "replace")
        if code:
            self.repo_status.setText("Repository list error: " + error[:300])
            return
        try:
            decoder = json.JSONDecoder()
            pages = []
            remaining = output.strip()
            while remaining:
                page, end = decoder.raw_decode(remaining)
                pages.extend(page)
                remaining = remaining[end:].strip()
            names = sorted({repo["full_name"] for repo in pages}, key=str.casefold)
        except (ValueError, KeyError, TypeError):
            self.repo_status.setText("Invalid repository list response")
            return
        current = self.repo.currentText()
        self.repo.blockSignals(True)
        self.repo.clear()
        self.repo.addItems(names)
        self.repo.setEditText(current)
        self.repo.blockSignals(False)
        self.repo_status.setText(f"{len(names)} accessible repositories")

    def refresh(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        repo = self.repo.currentText().strip()
        branch = self.branch.text().strip()
        if not repo or repo.count("/") != 1:
            self.status.setText("Enter owner/repository")
            return
        self.settings.setValue("actions_repo", repo)
        self.settings.setValue("actions_branch", branch)
        args = ["api", "--method", "GET", "repos/" + repo + "/actions/runs", "-f", "per_page=30"]
        if branch:
            args += ["-f", "branch=" + branch]
        if self.run_id is not None:
            args = ["api", "--method", "GET", f"repos/{repo}/actions/runs/{self.run_id}/jobs", "-f", "per_page=100"]
        self.request_key = (repo, branch, self.run_id)
        self.process.start("gh", args)

    def finished(self, code, _status):
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        error = bytes(self.process.readAllStandardError()).decode("utf-8", "replace")
        if self.request_key != (self.repo.currentText().strip(), self.branch.text().strip(), self.run_id):
            QTimer.singleShot(0, self.refresh)
            return
        if code:
            self.status.setText("GitHub error: " + error.strip()[:300])
            return
        try:
            data = json.loads(output)
            runs = data["jobs" if self.run_id is not None else "workflow_runs"]
        except (ValueError, KeyError, TypeError):
            self.status.setText("Invalid GitHub response")
            return
        self.tree.clear()
        if self.run_id is not None:
            self.tree.setHeaderLabels(["Status", "Job / Step", "Number", "Completed"])
            self.tree.setRootIsDecorated(True)
            for job in runs:
                item = QTreeWidgetItem([job.get("conclusion") or job.get("status", ""), job.get("name", ""), "", job.get("completed_at") or ""])
                item.setData(0, 256, str(job.get("id", "")))
                self.tree.addTopLevelItem(item)
                for step in job.get("steps", []):
                    item.addChild(QTreeWidgetItem([step.get("conclusion") or step.get("status", ""), step.get("name", ""), str(step.get("number", "")), step.get("completed_at") or ""]))
                item.setExpanded(True)
            self.status.setStyleSheet("")
            self.status.setText(f"Run {self.run_id} · {len(runs)} jobs · auto refresh 10 s")
            return
        self.tree.setHeaderLabels(["Status", "Workflow", "Branch", "Updated"])
        self.tree.setRootIsDecorated(False)
        for run in runs:
            state = run.get("conclusion") or run.get("status", "")
            item = QTreeWidgetItem([state, run.get("name") or "", run.get("head_branch") or "", run.get("updated_at") or ""])
            item.setData(0, 256, str(run.get("id", "")))
            from PySide6.QtGui import QColor
            color = "#86efac" if state == "success" else "#fca5a5" if state in ("failure", "timed_out") else "#facc15" if state in ("queued", "in_progress", "waiting") else "#cbd5e1"
            item.setForeground(0, QColor(color))
            self.tree.addTopLevelItem(item)
        latest = runs[0] if runs else {}
        state = latest.get("conclusion") or latest.get("status", "")
        completed = latest.get("status") == "completed"
        summary = ("Completed: " if completed else "Not completed: ") + state if latest else "No runs"
        self.status.setText(f"Latest: {summary} · {len(runs)} runs · auto refresh 10 s")
        self.status.setStyleSheet("color: " + ("#86efac" if state == "success" else "#fca5a5" if state in ("failure", "timed_out") else "#facc15" if latest and not completed else "#cbd5e1"))

    def open_run(self, item, _column):
        if self.run_id is not None:
            return
        run_id = item.data(0, 256)
        if run_id and str(run_id).isdigit():
            self.run_id = run_id
            self.back.show()
            self.tree.clear()
            self.refresh()

    def back_to_runs(self):
        self.run_id = None
        self.back.hide()
        self.tree.clear()
        self.refresh()

    def stop(self):
        self.timer.stop()
        self.monitor_timer.stop()
        if self.monitor.state() != QProcess.ProcessState.NotRunning:
            self.monitor.kill()
            self.monitor.waitForFinished(1000)
        if self.repo_process.state() != QProcess.ProcessState.NotRunning:
            self.repo_process.kill()
            self.repo_process.waitForFinished(1000)
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)

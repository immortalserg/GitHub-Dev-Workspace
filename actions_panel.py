from ui_icons import icon_button
from flow_layout import FlowLayout
from i18n import tr, language
import json
from pathlib import Path
from PySide6.QtCore import QProcess, QTimer, QUrl, Signal, QSettings, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QComboBox, QPushButton, QTreeWidget, QTreeWidgetItem, QCheckBox, QApplication, QHeaderView)

class RepositoryCombo(QComboBox):
    def showPopup(self):
        view = self.view()
        metrics = view.fontMetrics()
        width = max([self.width()] + [metrics.horizontalAdvance(self.itemText(i)) + 48 for i in range(self.count())])
        screen = self.screen()
        if screen:
            width = min(width, screen.availableGeometry().width() - 24)
        view.setMinimumWidth(width)
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        super().showPopup()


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
        bar = FlowLayout()
        self.repo = RepositoryCombo()
        self.repo.setEditable(True)
        self.repo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.repo.setEditText(settings.value("actions_repo", "immortalserg/GitHub-Dev-Workspace"))
        self.repo.setMinimumWidth(100)
        self.repo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.repo.setMinimumContentsLength(12)
        self.repo.setToolTip(self.repo.currentText())
        self.repo.currentTextChanged.connect(self.repo.setToolTip)
        reload_repos = icon_button("↻")
        reload_repos.setToolTip(tr("Reload repositories"))
        self.branch = QLineEdit(settings.value("actions_branch", ""))
        self.branch.setPlaceholderText(tr("All branches"))
        refresh = icon_button(tr("Refresh"))
        bar.addWidget(self.repo, 3)
        bar.addWidget(reload_repos)
        bar.addWidget(self.branch, 1)
        bar.addWidget(refresh)
        layout.addLayout(bar)
        options = FlowLayout()
        for key, label, default in (("notify_success", tr("Success"), True), ("notify_failure", tr("Errors"), True), ("notify_sound", tr("Sound"), False)):
            check = QCheckBox(label)
            check.setChecked(self.preferences.value(key, default, type=bool))
            check.toggled.connect(lambda value, k=key: self.preferences.setValue(k, value))
            options.addWidget(check)
        layout.addLayout(options)
        self.repo_status = QLabel(tr("Loading repositories…"))
        self.repo_status.setWordWrap(True)
        layout.addWidget(self.repo_status)
        self.run_id = None
        self.back = icon_button(tr("← Back to runs"))
        self.back.hide()
        self.back.clicked.connect(self.back_to_runs)
        layout.addWidget(self.back)
        self.status = QLabel(tr("Waiting for GitHub"))
        layout.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["CI №", tr("Status"), tr("Workflow"), tr("Branch"), tr("Updated")])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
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

    def load_repositories(self):
        if self.repo_process.state() == QProcess.ProcessState.NotRunning:
            self.repo_process.start("gh", ["api", "--paginate", "user/repos?per_page=100&affiliation=owner,collaborator,organization_member&sort=full_name"])

    def repositories_loaded(self, code, _status):
        output = bytes(self.repo_process.readAllStandardOutput()).decode("utf-8", "replace")
        error = bytes(self.repo_process.readAllStandardError()).decode("utf-8", "replace")
        if code:
            self.repo_status.setText(tr("Repository list error: ") + error[:300])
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
            self.repo_status.setText(tr("Invalid repository list response"))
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
            self.status.setText(tr("Enter owner/repository"))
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
            self.status.setText(tr("GitHub error: ") + error.strip()[:300])
            return
        try:
            data = json.loads(output)
            runs = data["jobs" if self.run_id is not None else "workflow_runs"]
        except (ValueError, KeyError, TypeError):
            self.status.setText(tr("Invalid GitHub response"))
            return
        self.tree.clear()
        if self.run_id is not None:
            self.tree.setColumnCount(4)
            self.tree.setHeaderLabels([tr("Status"), tr("Job / Step"), tr("Number"), tr("Completed")])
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
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["CI №", tr("Status"), tr("Workflow"), tr("Branch"), tr("Updated")])
        self.tree.setRootIsDecorated(False)
        for run in runs:
            state = run.get("conclusion") or run.get("status", "")
            item = QTreeWidgetItem(["#" + str(run["run_number"]) if run.get("run_number") is not None else "", state, run.get("name") or "", run.get("head_branch") or "", run.get("updated_at") or ""])
            item.setData(0, 256, str(run.get("id", "")))
            from PySide6.QtGui import QColor
            color = "#86efac" if state == "success" else "#fca5a5" if state in ("failure", "timed_out") else "#facc15" if state in ("queued", "in_progress", "waiting") else "#cbd5e1"
            item.setForeground(1, QColor(color))
            for column in range(5):
                item.setToolTip(column, item.text(column))
            self.tree.addTopLevelItem(item)
        latest = runs[0] if runs else {}
        state = latest.get("conclusion") or latest.get("status", "")
        completed = latest.get("status") == "completed"
        summary = ("Completed: " if completed else "Not completed: ") + state if latest else "No runs"
        self.status.setText(f"Latest #{latest.get('run_number', '')}: {summary} · {len(runs)} runs · auto refresh 10 s")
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
        if self.repo_process.state() != QProcess.ProcessState.NotRunning:
            self.repo_process.kill()
            self.repo_process.waitForFinished(1000)
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)

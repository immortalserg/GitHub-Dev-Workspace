from pathlib import Path
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QProcess, QObject, QProcessEnvironment
from PySide6.QtWidgets import QMessageBox
from i18n import tr

class Updater(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.root = str(Path(__file__).resolve().parent)
        self.process = QProcess(self)
        self.process.setWorkingDirectory(self.root)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("GIT_TERMINAL_PROMPT", "0")
        self.process.setProcessEnvironment(env)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.phase = ""
        self.busy = False

    def run(self, phase, args):
        self.phase = phase
        self.busy = True
        self.process.start("git", args)

    def check(self):
        if getattr(sys, "frozen", False):
            if QMessageBox.question(self.window, tr("Check updates"), tr("Open releases to download an updated application?")) == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl("https://github.com/immortalserg/GitHub-Dev-Workspace/releases"))
            return
        if not self.busy:
            self.run("status", ["status", "--porcelain", "--untracked-files=normal"])

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.busy = False
            QMessageBox.warning(self.window, tr("Check updates"), self.process.errorString())

    def finished(self, code, status):
        out = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace").strip()
        err = bytes(self.process.readAllStandardError()).decode("utf-8", "replace").strip()
        self.busy = False
        if code or status != QProcess.ExitStatus.NormalExit:
            QMessageBox.warning(self.window, tr("Check updates"), err or out or "Git error")
            return
        if self.phase == "status":
            if out:
                QMessageBox.warning(self.window, tr("Check updates"), tr("Local changes detected. Update cancelled."))
                return
            self.run("remote", ["remote", "get-url", "--all", "origin"])
        elif self.phase == "remote":
            trusted = {"https://github.com/immortalserg/GitHub-Dev-Workspace" + suffix for suffix in ("", ".git")}
            trusted.update({"git@github.com:immortalserg/GitHub-Dev-Workspace" + suffix for suffix in ("", ".git")})
            if out not in trusted:
                QMessageBox.warning(self.window, tr("Check updates"), tr("Untrusted update remote. Update cancelled."))
                return
            self.run("branch", ["branch", "--show-current"])
        elif self.phase == "branch":
            if out != "main":
                QMessageBox.warning(self.window, tr("Check updates"), tr("Updates require the main branch."))
                return
            self.run("fetch", ["fetch", "origin", "refs/heads/main:refs/remotes/origin/main"])
        elif self.phase == "fetch":
            self.run("compare", ["rev-list", "--left-right", "--count", "HEAD...refs/remotes/origin/main"])
        elif self.phase == "compare":
            try:
                ahead, behind = map(int, out.split())
            except ValueError:
                QMessageBox.warning(self.window, tr("Check updates"), out)
                return
            if ahead:
                QMessageBox.warning(self.window, tr("Check updates"), tr("Local commits detected. Update cancelled."))
            elif not behind:
                QMessageBox.information(self.window, tr("Check updates"), tr("No updates available."))
            elif QMessageBox.question(self.window, tr("Check updates"), tr("New commits available: ") + str(behind) + "\n" + tr("Install update? Restart the application afterwards.")) == QMessageBox.StandardButton.Yes:
                self.run("recheck", ["status", "--porcelain", "--untracked-files=normal"])
        elif self.phase == "recheck":
            if out:
                QMessageBox.warning(self.window, tr("Check updates"), tr("Local changes detected. Update cancelled."))
            else:
                self.run("merge", ["merge", "--ff-only", "refs/remotes/origin/main"])
        elif self.phase == "merge":
            QMessageBox.information(self.window, tr("Check updates"), tr("Update installed. Close all windows and restart."))

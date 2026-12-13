import sys
from terminal_panel import TerminalPanel
import json
from actions_panel import ActionsPanel
import os
from PySide6.QtCore import QUrl, QStandardPaths
from PySide6.QtWidgets import QPushButton, QHBoxLayout
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QMainWindow, QSplitter, QWidget,
    QVBoxLayout, QLabel, QPlainTextEdit, QComboBox)

class Workspace(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GitHub Dev Workspace — 0.4.1")
        self.settings = QSettings("ImmortalSerg", "GitHubDevWorkspace")
        self.resize(1500, 900)
        self.horizontal = QSplitter(Qt.Orientation.Horizontal)
        self.vertical = QSplitter(Qt.Orientation.Vertical)
        self.horizontal.setChildrenCollapsible(False)
        self.vertical.setChildrenCollapsible(False)
        chat = self.chat_panel()
        self.actions = ActionsPanel(self.settings)
        actions = self.actions
        self.terminal = TerminalPanel()
        self.terminal.to_chat.connect(self.insert_chat_text)
        terminal = self.terminal
        self.horizontal.addWidget(chat)
        self.vertical.addWidget(actions)
        self.vertical.addWidget(terminal)
        self.horizontal.addWidget(self.vertical)
        self.setCentralWidget(self.horizontal)
        self.horizontal.setSizes([750, 750])
        self.vertical.setSizes([350, 550])
        for key, restore in (("geometry", self.restoreGeometry),
                             ("horizontal", self.horizontal.restoreState),
                             ("vertical", self.vertical.restoreState)):
            value = self.settings.value(key)
            if value is not None:
                restore(value)
    def chat_panel(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            layout.addWidget(QLabel("ChatGPT (headless test)"))
            return widget
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        self.browser = QWebEngineView(widget)
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        self.profile = QWebEngineProfile("chatgpt", self)
        self.profile.setPersistentStoragePath(os.path.join(root, "browser"))
        self.profile.setCachePath(os.path.join(root, "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.browser.setPage(QWebEnginePage(self.profile, self.browser))
        for title, action in (("ChatGPT", lambda: self.browser.setUrl(QUrl("https://chatgpt.com/"))),
                              ("Back", self.browser.back), ("Reload", self.browser.reload)):
            button = QPushButton(title)
            button.clicked.connect(action)
            toolbar.addWidget(button)
        toolbar.addStretch()
        layout.addWidget(self.browser)
        url = QUrl(self.settings.value("chat_url", "https://chatgpt.com/"))
        if url.scheme() != "https" or url.host() != "chatgpt.com":
            url = QUrl("https://chatgpt.com/")
        self.browser.setUrl(url)
        self.browser.urlChanged.connect(self.remember_chat)
        return widget

    def insert_chat_text(self, text, end):
        if not hasattr(self, "browser") or self.browser.url().host() != "chatgpt.com" or self.browser.url().scheme() != "https":
            self.terminal.acknowledge(end, False)
            self.statusBar().showMessage("Open ChatGPT first", 5000)
            return
        if not text.strip():
            self.terminal.acknowledge(end, False)
            return
        script = """(() => {
            if (location.origin !== 'https://chatgpt.com') return false;
            const el = document.querySelector('#prompt-textarea');
            if (!el) return false;
            el.focus();
            const selection = window.getSelection();
            const range = document.createRange();
            range.selectNodeContents(el);
            range.collapse(false);
            selection.removeAllRanges();
            selection.addRange(range);
            return document.execCommand('insertText', false, TEXT);
        })()""".replace("TEXT", json.dumps("\n" + text))
        def done(ok):
            self.terminal.acknowledge(end, bool(ok))
            self.statusBar().showMessage("Terminal output inserted into draft" if ok else "Could not insert output; open a chat and retry", 5000)
        self.browser.page().runJavaScript(script, done)

    def remember_chat(self, url):
        if url.scheme() == "https" and url.host() == "chatgpt.com" and (url.path() == "/" or url.path().startswith("/c/")):
            self.settings.setValue("chat_url", url.toString())

    def panel(self, title, placeholder):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.addWidget(QLabel(title))
        body = QPlainTextEdit()
        body.setReadOnly(True)
        body.setPlaceholderText(placeholder)
        layout.addWidget(body)
        return widget
    def closeEvent(self, event):
        self.actions.stop()
        self.terminal.stop()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("horizontal", self.horizontal.saveState())
        self.settings.setValue("vertical", self.vertical.saveState())
        super().closeEvent(event)

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet("QWidget { background: #20242b; color: #e4e7eb; } QPlainTextEdit { background: #15181d; border: 1px solid #414854; } QSplitter::handle { background: #555d69; }")
    window = Workspace()
    window.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())

import sys
from terminal_panel import TerminalPanel
import json
from actions_panel import ActionsPanel
import os
from PySide6.QtCore import QUrl, QStandardPaths
from PySide6.QtWidgets import QPushButton, QHBoxLayout, QCheckBox
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QMainWindow, QSplitter, QWidget,
    QVBoxLayout, QLabel, QPlainTextEdit, QComboBox)

class Workspace(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GitHub Dev Workspace — 0.5.4")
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
        confirm = QCheckBox("Confirm commands")
        confirm.setChecked(self.settings.value("confirm_commands", True, type=bool))
        confirm.toggled.connect(lambda checked: self.settings.setValue("confirm_commands", checked))
        toolbar.addWidget(confirm)
        toolbar.addStretch()
        layout.addWidget(self.browser)
        url = QUrl(self.settings.value("chat_url", "https://chatgpt.com/"))
        if url.scheme() != "https" or url.host() != "chatgpt.com":
            url = QUrl("https://chatgpt.com/")
        self.browser.setUrl(url)
        self.browser.urlChanged.connect(self.remember_chat)
        self.browser.loadFinished.connect(self.install_code_buttons)
        self.browser.page().titleChanged.connect(self.receive_code)
        return widget

    def install_code_buttons(self, ok):
        if not ok or self.browser.url().host() != "chatgpt.com":
            return
        self.browser.page().runJavaScript("""(() => {
            if (location.origin !== 'https://chatgpt.com' || window.__workspaceButtons) return;
            window.__workspaceButtons = true;
            const scan = () => {
                for (const pre of document.querySelectorAll('pre')) {
                    if (pre.dataset.workspaceButton) continue;
                    const code = pre.querySelector('code');
                    if (!code) continue;
                    pre.dataset.workspaceButton = '1';
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.textContent = '→ Terminal';
                    button.style.cssText = 'display:block;margin:4px 8px;padding:4px 10px;border:1px solid #777;border-radius:6px;color:inherit;background:transparent;cursor:pointer;font-size:12px';
                    button.addEventListener('click', event => {
                        event.preventDefault();
                        event.stopPropagation();
                        document.title = 'WORKSPACE_CODE:' + JSON.stringify({text:code.innerText, nonce:Date.now()});
                    });
                    let parent = pre.parentElement;
                    let anchor = null;
                    const codeRect = code.getBoundingClientRect();
                    for (let depth = 0; parent && depth < 8; depth++, parent = parent.parentElement) {
                        if (parent.querySelectorAll('pre').length !== 1) break;
                        const candidates = Array.from(parent.querySelectorAll('button,[role="button"]')).filter(b => {
                            const rect = b.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0 && rect.bottom <= codeRect.top + 8 && rect.left > codeRect.left + codeRect.width / 2;
                        });
                        if (candidates.length) {
                            candidates.sort((a,b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right);
                            anchor = candidates[0];
                            break;
                        }
                    }
                    button.style.cssText = 'display:inline-flex;align-items:center;padding:3px 8px;border:1px solid #777;border-radius:6px;color:inherit;background:transparent;cursor:pointer;font-size:12px;white-space:nowrap';
                    if (anchor) {
                        anchor.before(button);
                    } else {
                        const wrapper = pre.parentElement;
                        wrapper.style.position = 'relative';
                        button.style.position = 'absolute';
                        button.style.right = '72px';
                        button.style.top = '4px';
                        button.style.zIndex = '10';
                        wrapper.appendChild(button);
                    }
                }
            };
            new MutationObserver(scan).observe(document.body, {childList:true, subtree:true});
            scan();
        })()""")

    def receive_code(self, title):
        if not title.startswith("WORKSPACE_CODE:") or self.browser.url().host() != "chatgpt.com" or self.browser.url().scheme() != "https":
            return
        try:
            code = json.loads(title[len("WORKSPACE_CODE:"):])["text"]
        except (ValueError, KeyError, TypeError):
            return
        if not isinstance(code, str) or not code.strip():
            return
        if not self.settings.value("confirm_commands", True, type=bool):
            self.terminal.stage_code(code)
            return
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        dialog = QDialog(self)
        dialog.setWindowTitle("Review code before inserting into terminal")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Review the command. Nothing is executed automatically."))
        editor = QPlainTextEdit(code)
        layout.addWidget(editor)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(700, 400)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.terminal.stage_code(editor.toPlainText())

    def insert_chat_text(self, text, end):
        if not hasattr(self, "browser") or self.browser.url().host() != "chatgpt.com" or self.browser.url().scheme() != "https":
            self.terminal.acknowledge(end, False)
            self.statusBar().showMessage("Open ChatGPT first", 5000)
            return
        if not text.strip():
            self.terminal.acknowledge(end, False)
            return
        script = """(() => {
            if (location.origin !== 'https://chatgpt.com') return null;
            const el = document.querySelector('#prompt-textarea[contenteditable=true], [contenteditable=true][data-placeholder], textarea#prompt-textarea, form [contenteditable=true]');
            if (!el) return null;
            el.focus();
            if (el.tagName === 'TEXTAREA') {
                el.setSelectionRange(el.value.length, el.value.length);
            } else {
                const range = document.createRange();
                range.selectNodeContents(el);
                range.collapse(false);
                const selection = window.getSelection();
                selection.removeAllRanges();
                selection.addRange(range);
            }
            return el.innerText || el.value || '';
        })()"""
        def finish(ok):
            self.terminal.acknowledge(end, ok)
            self.statusBar().showMessage("Terminal output inserted into draft" if ok else "Could not verify insertion; check draft before retrying", 5000)
        def focused(before):
            if before is None:
                finish(False)
                return
            clipboard = QApplication.clipboard()
            clipboard.setText(("\n" if before.strip() else "") + text.lstrip("\n"))
            self.browser.setFocus()
            self.browser.page().triggerAction(QWebEnginePage.WebAction.Paste)
            from PySide6.QtCore import QTimer
            def verify():
                check = """(() => {
                    const el = document.querySelector('#prompt-textarea[contenteditable=true], [contenteditable=true][data-placeholder], textarea#prompt-textarea, form [contenteditable=true]');
                    return el ? (el.innerText || el.value || '') : null;
                })()"""
                def checked(after):
                    normalize = lambda s: " ".join(s.split())
                    finish(isinstance(after, str) and normalize(after).endswith(normalize(text)) and len(normalize(after)) > len(normalize(before)))
                self.browser.page().runJavaScript(check, checked)
            QTimer.singleShot(500, verify)
        self.browser.page().runJavaScript(script, focused)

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

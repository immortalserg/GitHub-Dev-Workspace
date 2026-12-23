from ui_icons import icon_button
from flow_layout import FlowLayout
from updater import Updater
from settings_backup import export_settings, read_backup, apply_backup
from i18n import tr, language
import sys
from terminal_tabs import TerminalTabs
import json
import uuid
from actions_panel import ActionsPanel
from workspace_monitor import WorkspaceMonitor
import os
from PySide6.QtCore import QUrl, QStandardPaths, QLockFile, QDir, QTimer
from PySide6.QtWidgets import QPushButton, QHBoxLayout, QCheckBox, QStackedWidget, QInputDialog, QMessageBox, QSystemTrayIcon, QMenu, QStyle, QFileDialog, QSizeGrip
from PySide6.QtGui import QShortcut, QKeySequence, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings, QWebEnginePermission, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QMainWindow, QSplitter, QWidget,
    QVBoxLayout, QLabel, QPlainTextEdit, QComboBox, QLineEdit)

MICROPHONE_SCRIPT = r"""(() => {
    if (!['https://chatgpt.com', 'https://claude.ai'].includes(location.origin)) return;
    const media = navigator.mediaDevices;
    if (!media || !media.getUserMedia) return;
    const selected = __SELECTIONS__[location.host] || '';
    if (window.__workspaceMicrophone) {
        window.__workspaceMicrophone.selected = selected;
        return;
    }
    const original = media.getUserMedia.bind(media);
    const state = window.__workspaceMicrophone = {selected, result: null};
    media.getUserMedia = async function(constraints) {
        if (!state.selected || !constraints || !constraints.audio) {
            return original(constraints);
        }
        const audio = typeof constraints.audio === 'object' ? {...constraints.audio} : {};
        audio.deviceId = {exact: state.selected};
        const stream = await original({...constraints, audio});
        console.info('[Workspace microphone]', stream.getAudioTracks()[0]?.label || '');
        return stream;
    };
    state.discover = async function(token) {
        let stream;
        try {
            let inputs = (await media.enumerateDevices()).filter(d => d.kind === 'audioinput');
            if (!inputs.some(d => d.label && d.deviceId && !['default','communications'].includes(d.deviceId))) {
                // Capture only on explicit request to expose device labels; never send audio.
                stream = await original({audio: true, video: false});
                inputs = (await media.enumerateDevices()).filter(d => d.kind === 'audioinput');
            }
            state.result = {token, devices: inputs.filter(d => d.deviceId && !['default','communications'].includes(d.deviceId))
                .map(d => ({id: d.deviceId, label: d.label}))};
        } catch (error) {
            state.result = {token, error: String(error)};
        } finally {
            if (stream) stream.getTracks().forEach(track => track.stop());
        }
    };
})()"""


LINK_COPY_SCRIPT = r"""(() => {
    if (!['https://chatgpt.com', 'https://claude.ai'].includes(location.origin)) return;
    if (window.__workspaceLinkCopy || !navigator.clipboard) return;
    window.__workspaceLinkCopy = true;
    const clipboard = navigator.clipboard;
    const report = console.info.bind(console);
    const isLink = value => {
        if (typeof value !== 'string' || value.length > 65536 || !/^https?:\/\/\S+$/i.test(value)) return false;
        try { return ['http:', 'https:'].includes(new URL(value).protocol); }
        catch (_) { return false; }
    };
    const copyLink = value => report('WORKSPACE_COPY_LINK:' + JSON.stringify(value));
    if (clipboard.writeText) {
        const original = clipboard.writeText.bind(clipboard);
        clipboard.writeText = function(value) {
            if (navigator.userActivation?.isActive && isLink(value)) {
                copyLink(value);
                return Promise.resolve();
            }
            return original(value);
        };
    }
    if (clipboard.write) {
        const original = clipboard.write.bind(clipboard);
        clipboard.write = async function(items) {
            // Preserve ordinary rich-content and code copying. For a plain
            // text ClipboardItem, also copy URL text through the native bridge.
            const inspect = navigator.userActivation?.isActive && items?.length === 1 &&
                items[0].types.length === 1 && items[0].types[0] === 'text/plain';
            if (!inspect) return original(items);
            let value;
            try { value = await (await items[0].getType('text/plain')).text(); }
            catch (_) {}
            if (isLink(value)) {
                copyLink(value);
                return;
            }
            return original(items);
        };
    }
})()"""


class ProjectSettings:
    GLOBAL = {"confirm_commands"}
    def __init__(self, root, key):
        self.root = root
        self.key = key
    def path(self, name):
        return name if self.key == "default" or name in self.GLOBAL else f"workspace/{self.key}/{name}"
    def value(self, name, *args, **kwargs):
        return self.root.value(self.path(name), *args, **kwargs)
    def setValue(self, name, value):
        self.root.setValue(self.path(name), value)

class DiagnosticWebPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line, source):
        prefix = "WORKSPACE_COPY_LINK:"
        if message.startswith(prefix):
            origin = self.url()
            if origin.scheme() == "https" and origin.host() in ("chatgpt.com", "claude.ai"):
                try:
                    value = json.loads(message[len(prefix):])
                except (ValueError, TypeError):
                    return
                if isinstance(value, str) and len(value) <= 65536 and not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
                    url = QUrl(value)
                    if url.isValid() and url.scheme() in ("https", "http") and url.host():
                        QApplication.clipboard().setText(value)
            return
        if os.environ.get("WORKSPACE_WEB_DEBUG") == "1":
            print("[WEB]", level, message, "line", line, flush=True)
        super().javaScriptConsoleMessage(level, message, line, source)


class Workspace(QMainWindow):
    windows = []
    shared_profile = None
    clipboard_owner = None
    quitting = False
    tray = None

    def __init__(self, project_id=None):
        super().__init__()
        self.setWindowTitle("GitHub Dev Workspace — 1.0.2")
        self.settings = QSettings("ImmortalSerg", "GitHubDevWorkspace")
        self.root_settings = self.settings
        try:
            self.projects = json.loads(self.root_settings.value("projects", "{}"))
        except (ValueError, TypeError):
            self.projects = {}
        if not self.projects:
            self.projects = {"default": "Default"}
        self.project_id = project_id or self.root_settings.value("active_project", "default")
        if self.project_id not in self.projects:
            self.project_id = next(iter(self.projects))
        self.settings = ProjectSettings(self.root_settings, self.project_id)
        self.sessions = {}
        self.windows.append(self)
        self.transfer_pending = False
        self.resize(1500, 900)
        self.horizontal = QSplitter(Qt.Orientation.Horizontal)
        self.vertical = QSplitter(Qt.Orientation.Vertical)
        self.horizontal.setChildrenCollapsible(False)
        self.vertical.setChildrenCollapsible(False)
        chat = self.chat_panel()
        self.actions = ActionsPanel(self.settings)
        self.actions.latest_changed.connect(self.action_title)
        actions = self.actions
        self.terminal = TerminalTabs(self.settings)
        self.terminal.to_chat.connect(self.insert_chat_text)
        self.sessions[self.project_id] = self.terminal
        self.terminal_stack = QStackedWidget()
        self.terminal_stack.addWidget(self.terminal)
        terminal = self.terminal_stack
        self.horizontal.addWidget(chat)
        self.vertical.addWidget(actions)
        self.vertical.addWidget(terminal)
        self.horizontal.addWidget(self.vertical)
        root = QWidget()
        layout = QVBoxLayout(root)
        bar = FlowLayout()

        self.project_picker = QComboBox()
        for key, name in self.projects.items():
            self.project_picker.addItem(name, key)
        self.project_picker.setCurrentIndex(self.project_picker.findData(self.project_id))
        self.project_picker.currentIndexChanged.connect(self.switch_project)
        self.project_picker.hide()
        project_button = icon_button(tr("Workspace"))
        project_button.clicked.connect(self.choose_project_menu)
        bar.addWidget(project_button)
        for label, action in ((tr("+ New"), self.new_project), (tr("Rename"), self.rename_project), (tr("Manage"), self.manage_projects), (tr("New Window"), self.new_window)):
            button = icon_button(label)
            button.clicked.connect(action)
            bar.addWidget(button)
        self.layout_picker = QComboBox()
        self.layout_picker.addItems([tr("Side by side"), tr("Vertical column")])
        self.layout_picker.hide()
        layout_button = icon_button(tr("Change layout"))
        layout_button.clicked.connect(lambda: self.layout_picker.setCurrentIndex(1 - self.layout_picker.currentIndex()))
        bar.addWidget(layout_button)
        self.actions_visible = icon_button(tr("Show Actions"))
        self.actions_visible.setCheckable(True)
        self.terminal_visible = icon_button(tr("Show terminal"))
        self.terminal_visible.setCheckable(True)
        for check in (self.actions_visible, self.terminal_visible):
            check.setStyleSheet("QPushButton:checked { background: #35566d; border: 1px solid #78a8c8; }")
            bar.addWidget(check)
            check.toggled.connect(self.update_panel_visibility)
        lang = QComboBox()
        lang.addItems(['English', 'Русский', 'Français', 'Deutsch'])
        lang.setCurrentIndex(['en', 'ru', 'fr', 'de'].index(language()) if language() in ['en', 'ru', 'fr', 'de'] else 0)
        lang.currentIndexChanged.connect(self.change_language)
        lang.hide()
        lang_button = icon_button(tr("Language"))
        lang_menu = QMenu(lang_button)
        lang_menu.addAction("English", lambda: lang.setCurrentIndex(0))
        lang_menu.addAction("Русский", lambda: lang.setCurrentIndex(1))
        lang_menu.addAction("Français", lambda: lang.setCurrentIndex(2))
        lang_menu.addAction("Deutsch", lambda: lang.setCurrentIndex(3))
        lang_button.setMenu(lang_menu)
        bar.addWidget(lang_button)
        backup = icon_button(tr("Backup settings"))
        menu = QMenu(backup)
        menu.addAction(tr("Export settings"), self.export_backup)
        menu.addAction(tr("Import settings"), self.import_backup)
        backup.setMenu(menu)
        bar.addWidget(backup)
        self.updater = Updater(self)
        update_button = icon_button(tr("Check updates"))
        update_button.clicked.connect(self.updater.check)
        bar.addWidget(update_button)
        self.layout_picker.currentIndexChanged.connect(self.change_layout)
        layout.addLayout(bar)
        layout.addWidget(self.horizontal, 1)
        self.setCentralWidget(root)
        # Keep a native diagonal resize handle visible from the first show.
        status = self.statusBar()
        status.setSizeGripEnabled(True)
        grip = status.findChild(QSizeGrip)
        if grip is not None:
            grip.setFixedSize(24, 24)
        self.horizontal.setSizes([750, 750])
        self.vertical.setSizes([350, 550])
        for key, restore in (("geometry", self.restoreGeometry),
                             ("horizontal", self.horizontal.restoreState),
                             ("vertical", self.vertical.restoreState)):
            value = self.settings.value(key)
            if value is not None:
                restore(value)
        self.layout_picker.setCurrentIndex(self.settings.value("layout_mode", 0, type=int))
        self.change_layout(self.layout_picker.currentIndex())
        self.new_shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        self.new_shortcut.activated.connect(self.new_window)
        self.quit_shortcut = QShortcut(QKeySequence("Ctrl+Q"), self)
        self.quit_shortcut.activated.connect(self.quit_all)
        quit_button = icon_button(tr("Quit All"))
        quit_button.clicked.connect(self.quit_all)
        bar.addWidget(quit_button)
        if QSystemTrayIcon.isSystemTrayAvailable():
            hide_button = icon_button('Hide to tray')
            hide_button.clicked.connect(self.hide_to_tray)
            bar.addWidget(hide_button)
        self.restore_panel_visibility()
        QTimer.singleShot(0, self.ensure_visible)
        QApplication.instance().screenRemoved.connect(self.screen_removed)

    def choose_project_menu(self):
        menu = QMenu(self)
        for index in range(self.project_picker.count()):
            action = menu.addAction(self.project_picker.itemText(index))
            action.setCheckable(True)
            action.setChecked(index == self.project_picker.currentIndex())
            action.triggered.connect(lambda checked=False, i=index: self.project_picker.setCurrentIndex(i))
        from PySide6.QtGui import QCursor
        menu.exec(QCursor.pos())

    def restore_panel_visibility(self):
        for check, key in ((self.actions_visible, "show_actions"), (self.terminal_visible, "show_terminal")):
            check.blockSignals(True)
            check.setChecked(self.settings.value(key, True, type=bool))
            check.blockSignals(False)
        self.update_panel_visibility()

    def update_panel_visibility(self):
        actions = self.actions_visible.isChecked()
        terminal = self.terminal_visible.isChecked()
        self.actions.setVisible(actions)
        self.terminal_stack.setVisible(terminal)
        self.vertical.setVisible(actions or terminal)
        self.settings.setValue("show_actions", actions)
        self.settings.setValue("show_terminal", terminal)

    def export_backup(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Export settings"), "workspace-backup.json", "JSON (*.json)")
        if not path:
            return
        try:
            for window in list(self.windows):
                window.save_project()
                window.settings.setValue("geometry", window.saveGeometry())
                for panel in window.sessions.values():
                    panel.save()
            self.save_windows()
            self.root_settings.sync()
            export_settings(self.root_settings, path)
            QMessageBox.information(self, tr("Export settings"), tr("Backup saved"))
        except Exception as error:
            QMessageBox.warning(self, tr("Export settings"), str(error))

    def import_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Import settings"), "", "JSON (*.json)")
        if not path:
            return
        try:
            values = read_backup(path)
        except Exception as error:
            QMessageBox.warning(self, tr("Import settings"), str(error))
            return
        if any(w.transfer_pending or w.updater.busy for w in self.windows):
            return
        if QMessageBox.question(self, tr("Import settings"), tr("Replace settings and close all terminal sessions? Restart the application afterwards.")) != QMessageBox.StandardButton.Yes:
            return
        root = self.root_settings
        for window in list(self.windows):
            window.save_project()
        self.save_windows()
        try:
            export_settings(root, path + ".before-import.json")
        except Exception as error:
            QMessageBox.warning(self, tr("Import settings"), str(error))
            return
        self.quit_all()
        apply_backup(root, values)

    def change_language(self, index):
        self.root_settings.setValue("language", ["en", "ru", "fr", "de"][index])
        self.root_settings.sync()
        QMessageBox.information(self, "Language / Язык", "Restart the application to apply the language.\nПерезапустите приложение для применения языка.")

    def hide_to_tray(self):
        if Workspace.tray is not None and Workspace.tray.isVisible():
            self.save_project()
            self.hide()

    def screen_removed(self, _):
        QTimer.singleShot(100, self.ensure_visible)

    def ensure_visible(self):
        if not any(s.availableGeometry().intersected(self.frameGeometry()).width() >= 80 and s.availableGeometry().intersected(self.frameGeometry()).height() >= 80 for s in QApplication.screens()):
            area = QApplication.primaryScreen().availableGeometry()
            self.showNormal()
            self.resize(min(self.width(), area.width()), min(self.height(), area.height()))
            self.move(area.topLeft())

    @classmethod
    def save_windows(cls):
        if cls.windows:
            root = cls.windows[0].root_settings
            root.setValue("open_windows", json.dumps([w.project_id for w in cls.windows]))
            root.sync()

    def quit_all(self):
        if any(w.transfer_pending for w in self.windows):
            return
        self.save_windows()
        Workspace.quitting = True
        for window in list(self.windows):
            window.close()

    def action_title(self, state):
        symbol = "✓" if state == "success" else "✗" if state in ("failure", "timed_out", "action_required") else "…" if state in ("queued", "in_progress", "waiting", "pending") else ""
        self.setWindowTitle("GitHub Dev Workspace — " + self.projects[self.project_id] + " — 1.0.2 " + symbol)

    def change_layout(self, mode):
        self.horizontal.setOrientation(Qt.Orientation.Vertical if mode else Qt.Orientation.Horizontal)
        self.settings.setValue("layout_mode", mode)
        state = self.settings.value("layout_sizes_" + str(mode))
        if state is not None:
            self.horizontal.restoreState(state)
        else:
            self.horizontal.setSizes([500, 400] if mode else [750, 750])
        self.vertical.setOrientation(Qt.Orientation.Vertical)
        self.setWindowTitle("GitHub Dev Workspace — " + self.projects[self.project_id] + " — 1.0.2")

    def refresh_projects(self):
        for window in self.windows:
            window.projects = dict(self.projects)
            picker = window.project_picker
            picker.blockSignals(True)
            picker.clear()
            for key, name in self.projects.items():
                picker.addItem(name, key)
            picker.setCurrentIndex(picker.findData(window.project_id))
            picker.blockSignals(False)

    def new_window(self):
        occupied = {key for window in self.windows for key in window.sessions}
        free = [key for key in self.projects if key not in occupied]
        if free:
            names = [self.projects[key] + " [" + key[:8] + "]" for key in free]
            name, ok = QInputDialog.getItem(self, tr("New window"), tr("Workspace"), names, 0, False)
            if not ok:
                return
            key = free[names.index(name)]
        else:
            name, ok = QInputDialog.getText(self, tr("New window"), tr("New workspace name"))
            if not ok or not name.strip():
                return
            key = uuid.uuid4().hex
            self.projects[key] = name.strip()
            self.save_project()
            self.refresh_projects()
        window = Workspace(key)
        if window.settings.value("geometry") is None:
            other = next((s for s in QApplication.screens() if s != self.screen()), self.screen())
            if other:
                area = other.availableGeometry()
                window.resize(min(1500, area.width()), min(900, area.height()))
                window.move(area.topLeft())
        window.show()
        self.save_windows()

    def save_project(self):
        self.settings.setValue("layout_sizes_" + str(self.layout_picker.currentIndex()), self.horizontal.saveState())
        self.settings.setValue("actions_repo", self.actions.repo.currentText())
        self.settings.setValue("actions_branch", self.actions.branch.text())
        self.settings.setValue("horizontal", self.horizontal.saveState())
        self.settings.setValue("vertical", self.vertical.saveState())
        self.terminal.save()
        self.root_settings.setValue("projects", json.dumps(self.projects))
        self.root_settings.setValue("active_project", self.project_id)
        self.root_settings.sync()
        if not Workspace.quitting:
            self.save_windows()

    def new_project(self):
        name, ok = QInputDialog.getText(self, tr("New workspace"), tr("Name"))
        if not ok or not name.strip():
            return
        key = uuid.uuid4().hex
        self.projects[key] = name.strip()
        self.project_picker.addItem(name.strip(), key)
        self.project_picker.setCurrentIndex(self.project_picker.count()-1)
        self.refresh_projects()

    def manage_projects(self):
        names = [self.projects[k] + " [" + k[:8] + "]" for k in self.projects]
        keys = list(self.projects)
        selected, ok = QInputDialog.getItem(self, tr("Manage workspaces"), tr("Workspace"), names, self.project_picker.currentIndex(), False)
        if not ok:
            return
        key = keys[names.index(selected)]
        action, ok = QInputDialog.getItem(self, tr("Manage workspaces"), self.projects[key], [tr("Duplicate"), tr("Move up"), tr("Move down"), tr("Delete")], 0, False)
        if not ok:
            return
        if action == tr("Duplicate"):
            name, ok = QInputDialog.getText(self, tr("Duplicate workspace"), tr("Name"), text=self.projects[key] + " copy")
            if not ok or not name.strip():
                return
            for window in self.windows:
                if window.project_id == key:
                    window.save_project()
            new_key = uuid.uuid4().hex
            source = ProjectSettings(self.root_settings, key)
            target = ProjectSettings(self.root_settings, new_key)
            fields = ["quick_text", "ai_provider", "claude_url", "show_actions", "show_terminal", "chat_url", "actions_repo", "actions_branch", "layout_mode", "layout_sizes_0", "layout_sizes_1", "horizontal", "vertical"]
            for field in fields:
                value = source.value(field)
                if value is not None:
                    target.setValue(field, value)
            prefix = "" if key == "default" else "workspace/" + key + "/"
            for field in self.root_settings.allKeys():
                if field.startswith(prefix + "terminal"):
                    relative = field[len(prefix):]
                    target.setValue(relative, self.root_settings.value(field))
            self.projects[new_key] = name.strip()
        elif action == tr("Delete"):
            if len(self.projects) <= 1 or any(key in w.sessions for w in self.windows):
                QMessageBox.information(self, tr("Delete workspace"), tr("Close the window holding this workspace first. At least one workspace must remain."))
                return
            if QMessageBox.question(self, tr("Delete workspace"), tr("Delete settings for ") + self.projects[key] + tr("? Repository and local files will not be deleted.")) != QMessageBox.StandardButton.Yes:
                return
            del self.projects[key]
            if key != "default":
                self.root_settings.remove("workspace/" + key)
            else:
                for field in self.root_settings.allKeys():
                    if field in ("quick_text", "ai_provider", "claude_url", "show_actions", "show_terminal", "chat_url", "actions_repo", "actions_branch", "layout_mode", "layout_sizes_0", "layout_sizes_1", "horizontal", "vertical", "geometry") or field.startswith("terminal"):
                        self.root_settings.remove(field)
        else:
            index = keys.index(key)
            other = index + (-1 if action == tr("Move up") else 1)
            if 0 <= other < len(keys):
                keys[index], keys[other] = keys[other], keys[index]
                self.projects = {k: self.projects[k] for k in keys}
        self.save_project()
        self.refresh_projects()

    def rename_project(self):
        name, ok = QInputDialog.getText(self, tr("Rename workspace"), tr("Name"), text=self.projects[self.project_id])
        if ok and name.strip():
            self.projects[self.project_id] = name.strip()
            self.project_picker.setItemText(self.project_picker.currentIndex(), name.strip())
            self.save_project()
            self.refresh_projects()

    def switch_project(self, index):
        key = self.project_picker.itemData(index)
        if not key or key == self.project_id:
            return
        if self.transfer_pending or any(key in w.sessions for w in self.windows if w is not self):
            self.statusBar().showMessage("Workspace reserved by another window or transfer pending", 5000)
            self.project_picker.blockSignals(True)
            self.project_picker.setCurrentIndex(self.project_picker.findData(self.project_id))
            self.project_picker.blockSignals(False)
            return
        self.save_project()
        self.project_id = key
        self.settings = ProjectSettings(self.root_settings, key)
        self.actions.settings = self.settings
        self.actions.repo.setEditText(self.settings.value("actions_repo", "immortalserg/GitHub-Dev-Workspace"))
        self.actions.branch.setText(self.settings.value("actions_branch", ""))
        self.actions.back_to_runs()
        if key not in self.sessions:
            panel = TerminalTabs(self.settings)
            panel.to_chat.connect(self.insert_chat_text)
            self.sessions[key] = panel
            self.terminal_stack.addWidget(panel)
        self.terminal = self.sessions[key]
        self.terminal_stack.setCurrentWidget(self.terminal)
        for name, splitter, sizes in (("horizontal", self.horizontal, [750,750]), ("vertical", self.vertical, [350,550])):
            state = self.settings.value(name)
            if state is not None:
                splitter.restoreState(state)
            else:
                splitter.setSizes(sizes)
        self.layout_picker.blockSignals(True)
        self.layout_picker.setCurrentIndex(self.settings.value("layout_mode", 0, type=int))
        self.layout_picker.blockSignals(False)
        self.change_layout(self.layout_picker.currentIndex())
        self.restore_panel_visibility()
        if hasattr(self, "browser"):
            self.restore_chat_zoom()
            self.quick_text.setText(self.settings.value("quick_text", "Дальше"))
            self.ai_picker.blockSignals(True)
            self.ai_picker.setCurrentIndex(1 if self.settings.value("ai_provider", "chatgpt") == "claude" else 0)
            self.ai_picker.blockSignals(False)
            self.browser.setUrl(self.provider_url())
        self.save_project()

    def chat_panel(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            layout.addWidget(QLabel("ChatGPT (headless test)"))
            return widget
        toolbar = FlowLayout()
        layout.addLayout(toolbar)
        self.browser = QWebEngineView(widget)
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if Workspace.shared_profile is None:
            Workspace.shared_profile = QWebEngineProfile("chatgpt", QApplication.instance())
            Workspace.shared_profile.setPersistentStoragePath(os.path.join(root, "browser"))
            Workspace.shared_profile.setCachePath(os.path.join(root, "cache"))
            Workspace.shared_profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            Workspace.shared_profile.setPersistentPermissionsPolicy(
                QWebEngineProfile.PersistentPermissionsPolicy.AskEveryTime)
            Workspace.shared_profile.downloadRequested.connect(Workspace.download_file)
        self.profile = Workspace.shared_profile
        self.browser.setPage(DiagnosticWebPage(self.profile, self.browser))
        self.browser.page().settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        self.browser.page().permissionRequested.connect(self.browser_permission)
        self.install_microphone_script()
        link_script = QWebEngineScript()
        link_script.setName("workspace-link-copy")
        link_script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        link_script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        link_script.setRunsOnSubFrames(False)
        link_script.setSourceCode(LINK_COPY_SCRIPT)
        self.browser.page().scripts().insert(link_script)
        self.ai_picker = QComboBox()
        self.ai_picker.addItems(["ChatGPT", "Claude"])
        self.ai_picker.setCurrentIndex(1 if self.settings.value("ai_provider", "chatgpt") == "claude" else 0)
        self.ai_picker.currentIndexChanged.connect(self.change_provider)
        toolbar.addWidget(self.ai_picker)
        self.microphone_button = icon_button("🎙")
        mic_icon = QIcon.fromTheme("audio-input-microphone")
        if not mic_icon.isNull():
            self.microphone_button.setIcon(mic_icon)
            self.microphone_button.setText("")
        self.microphone_button.setFixedSize(32, 32)
        self.microphone_button.setAccessibleName(tr("Microphone source"))
        self.microphone_button.clicked.connect(self.choose_microphone)
        self.browser.urlChanged.connect(self.update_microphone_tooltip)
        self.update_microphone_tooltip()
        toolbar.addWidget(self.microphone_button)
        for title, action in (("ChatGPT", lambda: self.browser.setUrl(self.provider_url(home=True))),
                              (tr("Back"), self.browser.back), (tr("Reload"), self.browser.reload)):
            button = icon_button(title)
            button.clicked.connect(action)
            toolbar.addWidget(button)
        confirm = icon_button(tr("Confirm commands"))
        confirm.setCheckable(True)
        confirm.setStyleSheet("QPushButton:checked { background: #35566d; border: 1px solid #78a8c8; }")
        confirm.setChecked(self.settings.value("confirm_commands", True, type=bool))
        confirm.toggled.connect(lambda checked: self.settings.setValue("confirm_commands", checked))
        toolbar.addWidget(confirm)
        self.quick_text = QLineEdit(self.settings.value("quick_text", "Дальше"))
        self.quick_text.setPlaceholderText(tr("Quick message"))
        self.quick_text.setMaximumWidth(180)
        self.quick_text.setMinimumWidth(60)
        self.quick_text.textChanged.connect(lambda value: self.settings.setValue("quick_text", value))
        self.quick_text.returnPressed.connect(self.continue_chat)
        toolbar.addWidget(self.quick_text)
        self.chat_zoom = QComboBox()
        self.chat_zoom.setToolTip(tr("Chat font size"))
        for percent in (60, 70, 80, 90, 100, 110, 125, 150, 175, 200):
            self.chat_zoom.addItem(str(percent) + "%", percent)
        self.restore_chat_zoom()
        self.chat_zoom.currentIndexChanged.connect(self.change_chat_zoom)
        toolbar.addWidget(self.chat_zoom)
        layout.addWidget(self.browser, 1)
        self.browser.setUrl(self.provider_url())
        self.browser.urlChanged.connect(self.remember_chat)
        self.browser.loadFinished.connect(self.install_code_buttons)
        self.browser.page().titleChanged.connect(self.receive_code)
        return widget

    def microphone_settings_key(self, host):
        return "microphone/" + host

    def install_microphone_script(self):
        selections = {
            host: self.root_settings.value(self.microphone_settings_key(host) + "/id", "", type=str)
            for host in ("chatgpt.com", "claude.ai")
        }
        source = MICROPHONE_SCRIPT.replace("__SELECTIONS__", json.dumps(selections))
        page = self.browser.page()
        scripts = page.scripts()
        for old in scripts.find("workspace-microphone"):
            scripts.remove(old)
        script = QWebEngineScript()
        script.setName("workspace-microphone")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(source)
        scripts.insert(script)
        # Changes apply to the current document without reloading the chat.
        page.runJavaScript(source)

    def update_microphone_tooltip(self, *_):
        host = self.browser.url().host()
        label = self.root_settings.value(self.microphone_settings_key(host) + "/label", "", type=str)
        self.microphone_button.setToolTip(tr("Microphone source") + ": " + (label or tr("System default")))

    def save_microphone(self, host, device_id, label):
        key = self.microphone_settings_key(host)
        self.root_settings.setValue(key + "/id", device_id)
        self.root_settings.setValue(key + "/label", label)
        self.root_settings.sync()
        for window in list(Workspace.windows):
            if hasattr(window, "microphone_button"):
                window.install_microphone_script()
                window.update_microphone_tooltip()

    def choose_microphone(self):
        host = self.browser.url().host()
        if self.browser.url().scheme() != "https" or host not in ("chatgpt.com", "claude.ai"):
            return
        menu = QMenu(self.microphone_button)
        menu.addAction(tr("System default"), lambda: self.save_microphone(host, "", ""))
        menu.addAction(tr("Choose microphone…"), lambda: self.discover_microphones(host))
        menu.exec(self.microphone_button.mapToGlobal(self.microphone_button.rect().bottomLeft()))

    def discover_microphones(self, host):
        # Qt runJavaScript cannot return a Promise. Poll a per-request result
        # while the user grants permission and the browser enumerates inputs.
        token = uuid.uuid4().hex
        self.microphone_button.setEnabled(False)
        self.microphone_button.setToolTip(tr("Detecting microphones…"))
        page = self.browser.page()
        self.install_microphone_script()
        page.runJavaScript("window.__workspaceMicrophone?.discover(" + json.dumps(token) + ");")
        attempts = 0

        def finish(result):
            self.microphone_button.setEnabled(True)
            self.update_microphone_tooltip()
            if self.browser.url().host() != host:
                return
            if not isinstance(result, dict):
                QMessageBox.warning(self, tr("Microphone source"), tr("Microphone detection timed out."))
                return
            if result.get("error"):
                QMessageBox.warning(self, tr("Microphone source"), result["error"])
                return
            devices = [("", tr("System default"))]
            for i, device in enumerate(result.get("devices", []), 1):
                if device.get("id"):
                    devices.append((device["id"], device.get("label") or tr("Microphone") + " " + str(i)))
            # Prefix with an index so identically named microphones remain selectable.
            labels = [label if i == 0 else str(i) + ". " + label for i, (_, label) in enumerate(devices)]
            saved = self.root_settings.value(self.microphone_settings_key(host) + "/id", "", type=str)
            current = next((i for i, (device_id, _) in enumerate(devices) if device_id == saved), 0)
            if len(devices) == 1:
                QMessageBox.information(self, tr("Microphone source"), tr("No additional microphones detected."))
            choice, ok = QInputDialog.getItem(self, tr("Microphone source"), tr("Choose microphone…"), labels, current, False)
            if ok and self.browser.url().host() == host:
                device_id, label = devices[labels.index(choice)]
                self.save_microphone(host, device_id, label if device_id else "")

        def poll():
            nonlocal attempts
            if self not in Workspace.windows:
                return
            if self.browser.url().host() != host:
                self.microphone_button.setEnabled(True)
                self.update_microphone_tooltip()
                return
            attempts += 1
            def received(raw):
                if self not in Workspace.windows:
                    return
                try:
                    result = json.loads(raw) if raw else None
                except (TypeError, ValueError):
                    result = None
                if isinstance(result, dict) and result.get("token") == token:
                    finish(result)
                elif attempts >= 240:
                    finish(None)
                else:
                    QTimer.singleShot(250, poll)
            page.runJavaScript("JSON.stringify(window.__workspaceMicrophone?.result || null)", received)
        QTimer.singleShot(250, poll)

    def provider_url(self, home=False):
        claude = self.settings.value("ai_provider", "chatgpt") == "claude"
        host = "claude.ai" if claude else "chatgpt.com"
        default = "https://" + host + "/"
        url = QUrl(default if home else self.settings.value("claude_url" if claude else "chat_url", default))
        return url if url.scheme() == "https" and url.host() == host else QUrl(default)

    def change_provider(self, index):
        if self.transfer_pending:
            self.ai_picker.blockSignals(True)
            self.ai_picker.setCurrentIndex(1 if self.settings.value("ai_provider", "chatgpt") == "claude" else 0)
            self.ai_picker.blockSignals(False)
            return
        self.settings.setValue("ai_provider", "claude" if index else "chatgpt")
        self.browser.setUrl(self.provider_url())

    def restore_chat_zoom(self):
        percent = self.settings.value("chat_zoom", 100, type=int)
        index = self.chat_zoom.findData(percent)
        if index < 0:
            index = self.chat_zoom.findData(100)
        self.chat_zoom.blockSignals(True)
        self.chat_zoom.setCurrentIndex(index)
        self.chat_zoom.blockSignals(False)
        self.browser.setZoomFactor(self.chat_zoom.currentData() / 100.0)

    def change_chat_zoom(self, index):
        percent = self.chat_zoom.itemData(index)
        if percent is not None:
            self.browser.setZoomFactor(percent / 100.0)
            self.settings.setValue("chat_zoom", percent)

    def install_code_buttons(self, ok):
        if not ok or self.browser.url().host() not in ("chatgpt.com", "claude.ai"):
            return
        self.browser.page().runJavaScript("""(() => {
            if (!['https://chatgpt.com', 'https://claude.ai'].includes(location.origin) || window.__workspaceButtons) return;
            window.__workspaceButtons = true;
            const scan = () => {
                const editor = document.querySelector('#prompt-textarea, .ProseMirror[contenteditable=true], textarea[data-testid="chat-input"]');
                const composer = editor && (editor.closest('form') || editor.closest('[data-testid="composer"]') || editor.parentElement.parentElement);
                let quick = document.querySelector('[data-workspace-quick-send]');
                const mic = composer && Array.from(composer.querySelectorAll('button')).find(b => /dictat|microphone|микрофон|диктов|mikrofon|microphone/i.test([b.getAttribute('aria-label'), b.getAttribute('title'), b.getAttribute('data-testid')].join(' ')) && b.getBoundingClientRect().width > 0);
                if (mic) {
                    if (!quick) {
                        quick = document.createElement('button');
                        quick.type = 'button';
                        quick.dataset.workspaceQuickSend = '1';
                        quick.title = 'Send quick message';
                        quick.setAttribute('aria-label', quick.title);
                        quick.textContent = '»';
                        quick.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;flex:0 0 26px;border:1px solid currentColor;border-radius:50%;background:transparent;color:inherit;font-size:20px;cursor:pointer;margin:0 3px';
                        quick.addEventListener('click', event => {
                            if (!event.isTrusted) return;
                            event.preventDefault();
                            event.stopPropagation();
                            document.title = 'WORKSPACE_QUICK_SEND:' + Date.now();
                        });
                    }
                    if (quick.nextElementSibling !== mic) mic.before(quick);
                } else if (quick) {
                    quick.remove();
                }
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
                        if (!event.isTrusted) return;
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
            setInterval(scan, 500);
            window.addEventListener("resize", scan);
            window.addEventListener("scroll", scan, true);
            scan();
        })()""")

    def receive_code(self, title):
        if title.startswith("WORKSPACE_QUICK_SEND:"):
            if self.browser.url().scheme() == "https" and self.browser.url().host() in ("chatgpt.com", "claude.ai"):
                self.continue_chat()
            return
        if not title.startswith("WORKSPACE_CODE:") or self.browser.url().host() not in ("chatgpt.com", "claude.ai") or self.browser.url().scheme() != "https":
            return
        try:
            code = json.loads(title[len("WORKSPACE_CODE:"):])["text"]
        except (ValueError, KeyError, TypeError):
            return
        if not isinstance(code, str) or not code.strip() or len(code) > 200000:
            return
        if not self.settings.value("confirm_commands", True, type=bool):
            self.terminal.stage_code(code)
            return
        from PySide6.QtWidgets import QDialog, QDialogButtonBox
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Review code before inserting into terminal"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(tr("Review the command. Nothing is executed automatically.")))
        editor = QPlainTextEdit(code)
        layout.addWidget(editor)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(700, 400)
        target = self.terminal
        original_url = self.browser.url()
        if dialog.exec() == QDialog.DialogCode.Accepted and self.terminal is target and self.browser.url() == original_url:
            target.stage_code(editor.toPlainText())

    def continue_chat(self):
        if self.transfer_pending or Workspace.clipboard_owner is not None:
            return
        if self.browser.url().scheme() != "https" or self.browser.url().host() not in ("chatgpt.com", "claude.ai"):
            return
        message = self.quick_text.text().strip()
        if not message:
            return
        window = self
        original_url = self.browser.url()
        class ContinueTransfer:
            def acknowledge(self, end, ok):
                if not ok or window.browser.url() != original_url:
                    return
                def focused(ready):
                    if not ready or window.browser.url() != original_url:
                        window.statusBar().showMessage(tr("Draft ready; send manually"), 5000)
                        return
                    from PySide6.QtTest import QTest
                    window.browser.setFocus()
                    target = window.browser.focusProxy() or window.browser
                    QTest.keyClick(target, Qt.Key.Key_Return)
                    window.statusBar().showMessage(tr("Continue: Enter pressed"), 5000)
                window.browser.page().runJavaScript("""(() => {
                    if (!['https://chatgpt.com', 'https://claude.ai'].includes(location.origin)) return false;
                    const el = document.querySelector('#prompt-textarea[contenteditable=true], [contenteditable=true][data-placeholder], textarea#prompt-textarea, form [contenteditable=true], [contenteditable=true].ProseMirror, [contenteditable=true][role=textbox]');
                    if (!el || !((el.innerText || el.value || '').trim().endsWith(%s))) return false;
                    if (document.querySelector('[data-testid="stop-button"]')) return false;
                    el.focus();
                    return document.activeElement === el;
                })()""" % json.dumps(message, ensure_ascii=True), focused)
        self.insert_chat_text(ContinueTransfer(), message, 0)

    def insert_chat_text(self, source, text, end):
        if not hasattr(self, "browser") or self.browser.url().host() not in ("chatgpt.com", "claude.ai") or self.browser.url().scheme() != "https":
            source.acknowledge(end, False)
            self.statusBar().showMessage("Open ChatGPT first", 5000)
            return
        if not text.strip():
            source.acknowledge(end, False)
            return
        script = """(() => {
            if (!['https://chatgpt.com', 'https://claude.ai'].includes(location.origin)) return null;
            const el = document.querySelector('#prompt-textarea[contenteditable=true], [contenteditable=true][data-placeholder], textarea#prompt-textarea, form [contenteditable=true], [contenteditable=true].ProseMirror, [contenteditable=true][role=textbox]');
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
        if Workspace.clipboard_owner is not None:
            source.acknowledge(end, False)
            self.statusBar().showMessage("Another transfer is in progress", 5000)
            return
        Workspace.clipboard_owner = self
        self.transfer_pending = True
        def finish(ok):
            Workspace.clipboard_owner = None
            self.transfer_pending = False
            source.acknowledge(end, ok)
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
                    const el = document.querySelector('#prompt-textarea[contenteditable=true], [contenteditable=true][data-placeholder], textarea#prompt-textarea, form [contenteditable=true], [contenteditable=true].ProseMirror, [contenteditable=true][role=textbox]');
                    return el ? (el.innerText || el.value || '') : null;
                })()"""
                def checked(after):
                    normalize = lambda s: " ".join(s.split())
                    finish(isinstance(after, str) and normalize(after).endswith(normalize(text)) and len(normalize(after)) > len(normalize(before)))
                self.browser.page().runJavaScript(check, checked)
            QTimer.singleShot(500, verify)
        self.browser.page().runJavaScript(script, focused)

    @staticmethod
    def download_file(download):
        window = QApplication.activeWindow()
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        suggested = os.path.basename(download.suggestedFileName()) or "download"
        path, _ = QFileDialog.getSaveFileName(window, tr("Save download"), os.path.join(folder, suggested))
        if not path:
            download.cancel()
            return
        download.setDownloadDirectory(os.path.dirname(path))
        download.setDownloadFileName(os.path.basename(path))
        download.accept()

    def browser_permission(self, permission):
        origin = permission.origin()
        if os.environ.get("WORKSPACE_WEB_DEBUG") == "1":
            print("[PERMISSION]", origin.host(), permission.permissionType(), flush=True)
        if origin.scheme() != "https" or origin.host() not in ("claude.ai", "chatgpt.com"):
            permission.deny()
            return
        kind = permission.permissionType()
        if kind == QWebEnginePermission.PermissionType.ClipboardReadWrite:
            title, message = tr("Clipboard"), tr("Allow this chat to access the clipboard?")
        elif kind == QWebEnginePermission.PermissionType.MediaAudioCapture:
            title, message = tr("Microphone"), tr("Allow this chat to use the microphone?")
        else:
            permission.deny()
            return
        if QMessageBox.question(self, title, message) == QMessageBox.StandardButton.Yes:
            permission.grant()
        else:
            permission.deny()

    def remember_chat(self, url):
        if url.scheme() == "https" and url.host() == "chatgpt.com" and (url.path() == "/" or url.path().startswith("/c/")):
            self.settings.setValue("chat_url", url.toString())
        elif url.scheme() == "https" and url.host() == "claude.ai" and (url.path() in ("/", "/new") or url.path().startswith("/chat/")):
            self.settings.setValue("claude_url", url.toString())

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
        if self.updater.busy or self.transfer_pending:
            event.ignore()
            return
        self.save_project()
        self.actions.stop()
        for panel in self.sessions.values():
            panel.stop()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("horizontal", self.horizontal.saveState())
        self.settings.setValue("vertical", self.vertical.saveState())
        self.windows.remove(self)
        if not Workspace.quitting and self.windows:
            self.save_windows()
        self.deleteLater()
        super().closeEvent(event)

def main():
    if sys.platform == "darwin":
        # Finder does not inherit the interactive shell's Homebrew PATH.
        paths = os.environ.get("PATH", "").split(os.pathsep)
        for directory in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"):
            if directory not in paths:
                paths.append(directory)
        os.environ["PATH"] = os.pathsep.join(paths)
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icons', 'app.svg')))
    lock = QLockFile(QDir.tempPath() + "/github-dev-workspace-" + str(os.getuid()) + ".lock")
    socket_name = "github-dev-workspace-" + str(os.getuid())
    if not lock.tryLock(0):
        client = QLocalSocket()
        client.connectToServer(socket_name)
        if client.waitForConnected(1500):
            client.write(b"new")
            client.flush()
            client.waitForBytesWritten(1000)
        else:
            QMessageBox.information(None, "GitHub Dev Workspace", "Already running. Use New Window in the existing application.")
        return 0
    QLocalServer.removeServer(socket_name)
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(socket_name)
    def incoming():
        while server.hasPendingConnections():
            client = server.nextPendingConnection()
            client.disconnectFromServer()
            client.deleteLater()
            if Workspace.windows:
                window = Workspace.windows[-1]
                window.show()
                window.raise_()
                QTimer.singleShot(0, window.new_window)
    server.newConnection.connect(incoming)
    app.setStyle("Fusion")
    app.setStyleSheet("QWidget { background: #20242b; color: #e4e7eb; } QPlainTextEdit { background: #15181d; border: 1px solid #414854; } QSplitter::handle { background: #555d69; }")
    root = QSettings("ImmortalSerg", "GitHubDevWorkspace")
    try:
        keys = json.loads(root.value("open_windows", "[]"))
        projects = json.loads(root.value("projects", "{}"))
        keys = list(dict.fromkeys(k for k in keys if k in projects))
    except (ValueError, TypeError):
        keys = []
    for key in keys or [None]:
        window = Workspace(key)
        window.show()
    Workspace.save_windows()
    def monitor_targets():
        targets = set()
        try:
            projects = json.loads(root.value("projects", "{}"))
        except (ValueError, TypeError):
            projects = {}
        active = {w.project_id for w in Workspace.windows}
        for key in projects:
            if key in active:
                continue
            settings = ProjectSettings(root, key)
            repo = settings.value("actions_repo", "").strip()
            branch = settings.value("actions_branch", "").strip()
            if repo.count("/") == 1:
                targets.add((repo, branch))
        for window in Workspace.windows:
            repo = window.actions.repo.currentText().strip()
            branch = window.actions.branch.text().strip()
            if repo.count("/") == 1:
                targets.add((repo, branch))
        return targets
    monitor = WorkspaceMonitor(monitor_targets, app)
    def latest(repo, branch, state):
        for window in Workspace.windows:
            if (window.actions.repo.currentText().strip(), window.actions.branch.text().strip()) == (repo, branch):
                window.action_title(state)
    monitor.latest.connect(latest)
    app.aboutToQuit.connect(monitor.stop)
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app)
        Workspace.tray = tray
        tray.setIcon(app.windowIcon())
        tray.setToolTip("GitHub Dev Workspace")
        menu = QMenu()
        def restore(window):
            window.show()
            if window.isMinimized():
                window.showNormal()
            window.ensure_visible()
            window.raise_()
            window.activateWindow()
        def show_all():
            for window in list(Workspace.windows):
                restore(window)
        def new_window():
            if Workspace.windows:
                window = Workspace.windows[-1]
                restore(window)
                window.new_window()
        def rebuild():
            menu.clear()
            menu.addAction(tr("Show all windows"), show_all)
            menu.addAction(tr("Hide all windows"), lambda: [w.hide_to_tray() for w in list(Workspace.windows)])
            menu.addSeparator()
            for window in Workspace.windows:
                menu.addAction(window.projects[window.project_id], lambda checked=False, w=window: restore(w))
            menu.addSeparator()
            menu.addAction(tr("New window"), new_window)
            menu.addAction(tr("Quit All"), lambda: Workspace.windows[0].quit_all() if Workspace.windows else app.quit())
        menu.aboutToShow.connect(rebuild)
        rebuild()
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: show_all() if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        tray.show()
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())

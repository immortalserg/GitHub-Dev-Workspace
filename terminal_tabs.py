from ui_icons import icon_button
from i18n import tr, language
import json
import os
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QPushButton, QFileDialog, QInputDialog, QMessageBox)
from terminal_panel import TerminalPanel

class TerminalTabs(QWidget):
    to_chat = Signal(object, str, int)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        for title, action in (("+", self.new_tab), ("Folder…", self.choose_folder), (tr("Rename"), self.rename)):
            button = icon_button(title)
            button.clicked.connect(action)
            bar.addWidget(button)
        bar.addStretch()
        layout.addLayout(bar)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        layout.addWidget(self.tabs)
        try:
            saved = json.loads(settings.value("terminal_tabs", "[]"))
        except (ValueError, TypeError):
            saved = []
        for entry in saved:
            if isinstance(entry, dict):
                self.add_tab(entry.get("name", "Bash"), entry.get("cwd"))
        if not self.tabs.count():
            self.add_tab("Bash", os.getcwd())
        self.tabs.setCurrentIndex(min(max(0, settings.value("terminal_active", 0, type=int)), self.tabs.count()-1))

    def add_tab(self, name, cwd):
        panel = TerminalPanel(cwd)
        panel.to_chat.connect(lambda text, end, p=panel: self.to_chat.emit(p, text, end))
        self.tabs.setCurrentIndex(self.tabs.addTab(panel, name))
        return panel

    def new_tab(self):
        current = self.tabs.currentWidget()
        self.add_tab("Bash", current.working_directory() if current else os.getcwd())

    def choose_folder(self):
        current = self.tabs.currentWidget()
        folder = QFileDialog.getExistingDirectory(self, "Open terminal in folder", current.working_directory() if current else os.getcwd())
        if folder:
            self.add_tab(os.path.basename(folder) or folder, folder)

    def rename(self):
        index = self.tabs.currentIndex()
        if index < 0:
            return
        name, ok = QInputDialog.getText(self, tr("Rename terminal"), tr("Name"), text=self.tabs.tabText(index))
        if ok and name.strip():
            self.tabs.setTabText(index, name.strip())

    def close_tab(self, index):
        panel = self.tabs.widget(index)
        if panel.pending:
            return
        if QMessageBox.question(self, tr("Close terminal"), tr("Close this Bash session and its running processes?")) != QMessageBox.StandardButton.Yes:
            return
        panel.stop()
        self.tabs.removeTab(index)
        panel.deleteLater()
        if not self.tabs.count():
            self.new_tab()

    def stage_code(self, code):
        panel = self.tabs.currentWidget()
        if panel:
            panel.stage_code(code)

    def save(self):
        entries = [{"name": self.tabs.tabText(i), "cwd": self.tabs.widget(i).working_directory()} for i in range(self.tabs.count())]
        self.settings.setValue("terminal_tabs", json.dumps(entries))
        self.settings.setValue("terminal_active", self.tabs.currentIndex())
    def stop(self):
        self.save()
        for i in range(self.tabs.count()):
            self.tabs.widget(i).stop()

import sys
from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QMainWindow, QSplitter, QWidget,
    QVBoxLayout, QLabel, QPlainTextEdit, QComboBox)

class Workspace(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GitHub Dev Workspace — 0.1.0")
        self.settings = QSettings("ImmortalSerg", "GitHubDevWorkspace")
        self.resize(1500, 900)
        self.horizontal = QSplitter(Qt.Orientation.Horizontal)
        self.vertical = QSplitter(Qt.Orientation.Vertical)
        self.horizontal.setChildrenCollapsible(False)
        self.vertical.setChildrenCollapsible(False)
        chat = self.panel("ChatGPT", "Chat integration pending")
        actions = self.panel("GitHub Actions", "API integration pending")
        terminal = self.panel("Terminal", "PTY integration pending")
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

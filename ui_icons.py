from PySide6.QtWidgets import QPushButton
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtCore import QByteArray, QSize
from i18n import tr

PATHS = {"trash":"M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14 M10 10v7 M14 10v7","add":"M12 5v14 M5 12h14","edit":"M4 20l4-1 12-12-4-4L4 15z M14 5l4 4","settings":"M12 3v3 M12 18v3 M3 12h3 M18 12h3 M5 5l2 2 M17 17l2 2 M19 5l-2 2 M7 17l-2 2 M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10","window":"M3 7h14v14H3z M7 3h14v14","power":"M12 3v9 M7 5a9 9 0 1 0 10 0","hide":"M4 4l6 6 M10 4v6H4 M20 20l-6-6 M14 20v-6h6","refresh":"M20 10a8 8 0 1 0-2 8 M20 4v6h-6","back":"M20 12H4 M10 6l-6 6 6 6","home":"M3 11l9-8 9 8 M5 10v11h14V10","folder":"M3 6h7l2 3h9v11H3z","font":"M3 20L10 4l7 16 M6 14h8 M18 11h4 M20 11v9","send":"M3 3l18 9-18 9 4-9z M7 12h14","list":"M3 5h12 M3 10h12 M3 15h7 M17 13v8 M13 17h8"}
LABELS = {"Clear terminal": "trash","Continue chat": "send", "Check updates": "refresh", "Backup settings": "folder", "+ New":"add","Rename":"edit","Manage":"settings","New Window":"window","Quit All":"power","Hide to tray":"hide","ChatGPT":"home","Back":"back","Reload":"refresh","↻":"list","Refresh":"refresh","← Back to runs":"back","New → ChatGPT":"send","Font…":"font","+":"add","Folder…":"folder"}
def icon_button(label):
    key = next((k for k in LABELS if label in (k, tr(k))), label)
    kind = LABELS.get(key)
    button = QPushButton()
    if not kind:
        button.setText(label)
        return button
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"><path d="' + PATHS[kind] + '" fill="none" stroke="#e4e7eb" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix = QPixmap()
    pix.loadFromData(QByteArray(svg.encode()), "SVG")
    button.setIcon(QIcon(pix))
    button.setIconSize(QSize(20, 20))
    button.setFixedSize(32, 32)
    tip = {"↻": "Reload repositories", "+": "New terminal", "Folder…": "Open folder"}.get(key, key)
    button.setToolTip(tr(tip))
    button.setAccessibleName(tr(tip))
    return button

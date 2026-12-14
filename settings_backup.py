import json
import base64
import re
from PySide6.QtCore import QByteArray, QSettings, QSaveFile, QIODevice

GLOBAL = {"projects", "active_project", "open_windows", "language", "confirm_commands", "notify_success", "notify_failure", "notify_sound", "terminal_font"}
PROJECT = {"quick_text", "ai_provider", "claude_url", "show_actions", "show_terminal", "chat_zoom", "chat_url", "actions_repo", "actions_branch", "layout_mode", "layout_sizes_0", "layout_sizes_1", "horizontal", "vertical", "geometry", "terminal_tabs", "terminal_active"}
def allowed(key):
    return key in GLOBAL or key in PROJECT or bool(re.fullmatch(r"workspace/[a-zA-Z0-9_-]+/(" + "|".join(PROJECT) + ")", key))

def export_settings(settings, path):
    values = {}
    for key in settings.allKeys():
        if not allowed(key):
            continue
        value = settings.value(key)
        if isinstance(value, QByteArray):
            value = {"base64": base64.b64encode(bytes(value)).decode("ascii")}
        if isinstance(value, (str, int, bool, float, dict, list)) or value is None:
            values[key] = value
    file = QSaveFile(path)
    if not file.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    data = json.dumps({"format": "github-dev-workspace", "version": 1, "settings": values}, ensure_ascii=False, indent=2).encode("utf-8")
    if file.write(data) != len(data) or not file.commit():
        raise OSError(file.errorString())

def read_backup(path):
    with open(path, "rb") as file:
        raw = file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("Backup too large")
    doc = json.loads(raw)
    if not isinstance(doc, dict) or doc.get("format") != "github-dev-workspace" or doc.get("version") != 1 or not isinstance(doc.get("settings"), dict):
        raise ValueError("Invalid backup format")
    values = {}
    for key, value in doc["settings"].items():
        if not allowed(key):
            raise ValueError("Unknown setting: " + key)
        name = key.rsplit("/", 1)[-1]
        if isinstance(value, dict) and set(value) == {"base64"}:
            if name not in {"horizontal", "vertical", "geometry", "layout_sizes_0", "layout_sizes_1"} or not isinstance(value["base64"], str):
                raise ValueError("Invalid binary setting: " + key)
            value = QByteArray(base64.b64decode(value["base64"], validate=True))
        elif not isinstance(value, (str, int, bool, float)):
            raise ValueError("Invalid setting: " + key)
        if name in {"projects", "active_project", "open_windows", "chat_url", "actions_repo", "actions_branch", "terminal_tabs", "terminal_font", "language"} and not isinstance(value, str):
            raise ValueError("Invalid text setting: " + key)
        values[key] = value
    projects = json.loads(values.get("projects", "{}"))
    if not isinstance(projects, dict) or not projects or any(not re.fullmatch(r"[a-zA-Z0-9_-]+", k) or not isinstance(v, str) for k,v in projects.items()):
        raise ValueError("Invalid projects")
    active = values.get("active_project")
    if active is not None and active not in projects:
        raise ValueError("Unknown active project")
    if "open_windows" in values:
        windows = json.loads(values["open_windows"])
        if not isinstance(windows, list) or any(not isinstance(k, str) or k not in projects for k in windows):
            raise ValueError("Invalid open windows")
    return values

def apply_backup(settings, values):
    for key in settings.allKeys():
        if allowed(key):
            settings.remove(key)
    for key, value in values.items():
        settings.setValue(key, value)
    settings.sync()

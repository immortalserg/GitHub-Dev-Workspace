import json
import tempfile
import unittest
from pathlib import Path
from PySide6.QtCore import QSettings, QByteArray
from settings_backup import allowed, export_settings, read_backup, apply_backup
from main import ProjectSettings

class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = QSettings(str(Path(self.tmp.name) / "settings.ini"), QSettings.Format.IniFormat)
        self.root.setValue("projects", json.dumps({"default": "Default", "other": "Other"}))
        self.path = str(Path(self.tmp.name) / "backup.json")

    def test_project_isolation(self):
        a = ProjectSettings(self.root, "default")
        b = ProjectSettings(self.root, "other")
        a.setValue("chat_url", "first")
        b.setValue("chat_url", "second")
        self.assertEqual(a.value("chat_url"), "first")
        self.assertEqual(b.value("chat_url"), "second")
        a.setValue("confirm_commands", False)
        self.assertFalse(b.value("confirm_commands", True, type=bool))

    def test_backup_roundtrip(self):
        self.root.setValue("geometry", QByteArray(b"test"))
        self.root.setValue("workspace/other/actions_repo", "owner/repo")
        self.root.setValue("secret", "excluded")
        export_settings(self.root, self.path)
        values = read_backup(self.path)
        self.assertNotIn("secret", values)
        self.assertEqual(values["geometry"], QByteArray(b"test"))
        self.root.setValue("workspace/other/actions_repo", "changed")
        apply_backup(self.root, values)
        self.assertEqual(self.root.value("workspace/other/actions_repo"), "owner/repo")
        self.assertEqual(self.root.value("secret"), "excluded")

    def test_invalid_backup(self):
        Path(self.path).write_text(json.dumps({"format": "github-dev-workspace", "version": 1, "settings": {"secret": "bad"}}))
        with self.assertRaises(ValueError):
            read_backup(self.path)

    def test_allowlist(self):
        self.assertTrue(allowed("workspace/other/chat_url"))
        self.assertFalse(allowed("workspace/other/token"))
        self.assertFalse(allowed("workspace/../chat_url"))

if __name__ == "__main__":
    unittest.main()

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from gsheet_desktop.settings import Settings, SettingsStore, settings_path


class SettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "settings.ini")
    def store(self): return SettingsStore(QSettings(self.path, QSettings.Format.IniFormat))

    def test_defaults(self):
        self.assertEqual(self.store().load(), Settings(30, 2))
    def test_round_trip(self):
        self.store().save(Settings(60, 0))
        self.assertEqual(self.store().load(), Settings(60, 0))
    def test_clamped(self):
        self.assertEqual(Settings.clamped(5, 99), Settings(15, 24))
        self.assertEqual(Settings.clamped(9999, -3), Settings(600, 0))
    def test_garbage_and_out_of_range_values(self):
        raw = QSettings(self.path, QSettings.Format.IniFormat)
        raw.setValue("poll_seconds", "abc"); raw.setValue("usage_hours", ""); raw.sync()
        self.assertEqual(self.store().load(), Settings(30, 2))
        raw.setValue("poll_seconds", 3); raw.setValue("usage_hours", 100); raw.sync()
        self.assertEqual(self.store().load(), Settings(15, 24))
    def test_settings_live_in_the_user_config_folder(self):
        with mock.patch.dict(os.environ, {"GSHEET_DESKTOP_HOME": self.dir.name}):
            os.environ.pop("GSHEET_DESKTOP_SETTINGS", None)
            self.assertEqual(settings_path(), Path(self.dir.name) / "settings.ini")

    def test_settings_path(self):
        with mock.patch.dict(os.environ, {"GSHEET_DESKTOP_SETTINGS": self.path}):
            self.assertEqual(settings_path(), Path(self.path))
        with mock.patch.dict(os.environ):
            os.environ.pop("GSHEET_DESKTOP_SETTINGS", None)
            self.assertEqual(settings_path().name, "settings.ini")

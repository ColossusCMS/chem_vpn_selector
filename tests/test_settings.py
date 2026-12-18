import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from gsheet_desktop.settings import POLL_RANGE, Settings, SettingsStore, settings_path


class SettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.path = str(Path(self.dir.name) / "settings.ini")
    def store(self): return SettingsStore(QSettings(self.path, QSettings.Format.IniFormat))

    def test_defaults(self):
        self.assertEqual(Settings().poll_seconds, 15)
        self.assertEqual(self.store().load(), Settings(15, 2))
        self.assertEqual(self.store().load().theme, "daylight")

    def test_theme_round_trip(self):
        self.store().save(Settings(45, 0, "dark-gold"))
        self.assertEqual(self.store().load(), Settings(45, 0, "dark-gold"))

    def test_legacy_settings_preserve_intervals(self):
        raw = QSettings(self.path, QSettings.Format.IniFormat)
        raw.setValue("poll_seconds", 30)
        raw.setValue("usage_hours", 4)
        raw.sync()
        self.assertEqual(self.store().load(), Settings(30, 4, "daylight"))

    def test_invalid_theme_falls_back_without_resetting_other_values(self):
        for value in ("", "unknown"):
            with self.subTest(value=value):
                self.store().save(Settings(90, 3, value))
                self.assertEqual(self.store().load(), Settings(90, 3, "daylight"))

    def test_saved_poll_interval_keeps_previous_default(self):
        self.store().save(Settings(30, 2))
        self.assertEqual(self.store().load(), Settings(30, 2))

    def test_round_trip(self):
        self.store().save(Settings(60, 0))
        self.assertEqual(self.store().load(), Settings(60, 0))
    def test_clamped(self):
        self.assertEqual(POLL_RANGE, (10, 600))
        self.assertEqual(Settings.clamped(9, 99), Settings(10, 24))
        self.assertEqual(Settings.clamped(10, 2), Settings(10, 2))
        self.assertEqual(Settings.clamped(9999, -3), Settings(600, 0))
    def test_garbage_and_out_of_range_values(self):
        raw = QSettings(self.path, QSettings.Format.IniFormat)
        raw.setValue("poll_seconds", "abc"); raw.setValue("usage_hours", ""); raw.sync()
        self.assertEqual(self.store().load(), Settings(15, 2))
        raw.setValue("poll_seconds", 3); raw.setValue("usage_hours", 100); raw.sync()
        self.assertEqual(self.store().load(), Settings(10, 24))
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

import plistlib
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from gsheet_desktop.autostart import (
    MacAutostart, WindowsAutostart, command_line, system_autostart, wants_hidden,
)


EXE = r"C:\Program Files\gsheet desktop\gsheet-desktop.exe"

class AutostartTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        self.run = QSettings(str(Path(self.dir.name) / "run.ini"), QSettings.Format.IniFormat)
        self.plist = Path(self.dir.name) / "LaunchAgents" / "kr.gsheet-desktop.plist"

    def test_wants_hidden(self):
        self.assertTrue(wants_hidden(["gsheet-desktop.exe", "--hidden"]))
        self.assertFalse(wants_hidden(["gsheet-desktop.exe"]))
    def test_command_line_quotes_path(self):
        self.assertEqual(command_line(EXE), f'"{EXE}" --hidden')
    def test_windows_enable(self):
        auto = WindowsAutostart(self.run, EXE); self.assertFalse(auto.is_enabled())
        auto.set_enabled(True)
        self.assertEqual(self.run.value("gsheet-desktop"), f'"{EXE}" --hidden')
        self.assertTrue(auto.is_enabled())
    def test_windows_disable(self):
        auto = WindowsAutostart(self.run, EXE); auto.set_enabled(True); auto.set_enabled(False)
        self.assertFalse(self.run.contains("gsheet-desktop"))
        auto.set_enabled(False)                                    # 없어도 오류가 아니다
    def test_windows_moved_exe_counts_as_off_and_is_overwritten(self):
        WindowsAutostart(self.run, r"C:\old\gsheet-desktop.exe").set_enabled(True)
        auto = WindowsAutostart(self.run, EXE)
        self.assertFalse(auto.is_enabled())
        auto.set_enabled(True)
        self.assertEqual(self.run.value("gsheet-desktop"), f'"{EXE}" --hidden')
    def test_mac_enable_writes_plist(self):
        exe = "/Applications/gsheet-desktop.app/Contents/MacOS/gsheet-desktop"
        auto = MacAutostart(self.plist, exe); self.assertFalse(auto.is_enabled())
        auto.set_enabled(True)
        self.assertEqual(plistlib.loads(self.plist.read_bytes()),
                         {"Label": "kr.gsheet-desktop", "ProgramArguments": [exe, "--hidden"], "RunAtLoad": True})
        self.assertTrue(auto.is_enabled())
        self.assertFalse(MacAutostart(self.plist, "/other/gsheet-desktop").is_enabled())
    def test_mac_disable_removes_plist(self):
        auto = MacAutostart(self.plist, "/x/gsheet-desktop"); auto.set_enabled(True); auto.set_enabled(False)
        self.assertFalse(self.plist.exists())
        auto.set_enabled(False)
    def test_not_available_when_running_from_source(self):
        self.assertIsNone(system_autostart())                      # 테스트는 묶지 않은 상태로 돈다
